"""Local durable LangGraph diagnosis. CLI is synchronous, cancellation is cooperative."""
import json
import math
import os
import re
import sqlite3
import time
import uuid
from contextlib import closing, contextmanager
from pathlib import Path
from typing import TypedDict

from langchain_core.tools import tool
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .analysis import analyze_package, compare_packages
from .packages import (atomic_write, digest, disjoint, encode, import_package,
                       inspect_package, output_path, read_json)
from .reporting import build_report, markdown, validate_citations
from .retrieval import retrieve

TERMINAL = {'completed', 'insufficient_evidence', 'cancelled', 'failed'}
NODES = ['validate', 'metrics', 'compare', 'retrieve', 'diagnose', 'publish']


class State(TypedDict, total=False):
    task_id: str
    question: str
    roots: list[str]
    checks: list[dict]
    analyses: list[dict]
    comparison: dict
    retrieved: list[dict]
    report: dict


@tool
def metric_tool(package_root: str) -> dict:
    """Recompute CARLA metrics from a verified explicit package root without executing evidence."""
    return analyze_package(Path(package_root))


class Cancelled(Exception):
    pass


@contextmanager
def task_lock(path):
    path = output_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b') as handle:
        try:
            if os.fstat(handle.fileno()).st_size == 0:
                handle.write(b'0')
                handle.flush()
            handle.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError('task_busy') from exc
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == 'nt':
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)


def validate_budget(max_steps, wall_seconds):
    if (type(max_steps) is not int or max_steps < 0
            or type(wall_seconds) not in (int, float)
            or wall_seconds < 0):
        raise ValueError('invalid_budget')
    try:
        finite = math.isfinite(wall_seconds)
    except OverflowError as exc:
        raise ValueError('invalid_budget') from exc
    if not finite:
        raise ValueError('invalid_budget')


class Service:
    def __init__(self, workspace: Path):
        self.workspace = output_path(workspace)

    @contextmanager
    def db(self):
        for name in ['tasks.sqlite', 'checkpoints.sqlite', 'imports.sqlite',
                     'packages', 'reports', 'locks']:
            output_path(self.workspace/name)
        self.workspace.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(output_path(self.workspace/'tasks.sqlite'),
                                    timeout=15)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute('CREATE TABLE IF NOT EXISTS tasks '
                '(id TEXT PRIMARY KEY,state TEXT,payload TEXT,report TEXT,error TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS events '
                '(task TEXT,node TEXT,result TEXT,PRIMARY KEY(task,node))')
            yield db

    def status(self, task_id: str) -> dict:
        if not re.fullmatch(r'[0-9a-f]{32}', task_id):
            raise ValueError('invalid_task_id')
        with self.db() as db:
            row = db.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
            if row is None:
                raise ValueError('task_not_found')
            events = db.execute('SELECT node,result FROM events WHERE task=? ORDER BY rowid',
                                (task_id,)).fetchall()
        return {'task_id': task_id, 'state': row['state'], 'error': row['error'],
                'payload': json.loads(row['payload']),
                'events': [{'node': e['node'], 'result': json.loads(e['result'])} for e in events]}

    def create(self, roots: list[Path], question: str, max_steps: int = 10,
               wall_seconds: float = 120) -> dict:
        validate_budget(max_steps, wall_seconds)
        if not roots or len(roots) > 256 or not question.strip():
            raise ValueError('inputs_and_question_required')
        for root in roots:
            disjoint(Path(root), self.workspace)
        task = uuid.uuid4().hex
        payload = {'source_roots': [str(Path(p).resolve()) for p in roots],
                   'question': question, 'max_steps': max_steps, 'wall_seconds': wall_seconds}
        with self.db() as db:
            db.execute('INSERT INTO tasks VALUES (?,?,?,?,?)',
                       (task, 'queued', json.dumps(payload), None, None))
        return self.status(task)

    def _state(self, task, state, error=None):
        with self.db() as db:
            db.execute('UPDATE tasks SET state=?,error=? WHERE id=? '
                       "AND state NOT IN ('cancelled','completed','insufficient_evidence','failed')",
                       (state, error, task))

    def _guard(self, task, node, started):
        while True:
            current = self.status(task)
            if current['state'] == 'cancelled':
                raise Cancelled()
            done = any(e['node'] == node for e in current['events'])
            payload = current['payload']
            if not done and (len(current['events']) >= payload['max_steps']
                             or time.monotonic()-started >= payload['wall_seconds']):
                self._state(task, 'budget_exhausted')
                interrupt({'reason': 'budget_exhausted', 'next_node': node})
                # Resume starts another invocation with a fresh wall budget.
                continue
            return

    def _graph(self, saver, started):
        graph = StateGraph(State)

        def execute(node, state):
            task = state['task_id']
            self._guard(task, node, started)
            if node == 'validate':
                while True:
                    roots, checks, gaps = [], [], []
                    payload = self.status(task)['payload']
                    for source in payload['source_roots']:
                        check = inspect_package(Path(source))
                        if check['state'] != 'verified':
                            gaps.append({'state': check['state'], 'errors': check['errors'],
                                         'gaps': check['gaps']})
                            continue
                        imported = import_package(Path(source), self.workspace)
                        if imported['root'] not in roots:
                            roots.append(imported['root'])
                            checks.append(check)
                    if not gaps:
                        update = {'roots': roots, 'checks': checks}
                        break
                    self._state(task, 'waiting_input')
                    interrupt({'reason': 'waiting_input', 'gaps': gaps})
                    if self.status(task)['state'] == 'cancelled':
                        raise Cancelled()
            elif node == 'metrics':
                update = {'analyses': [metric_tool.invoke({'package_root': r},
                          config={'callbacks': []}) for r in state['roots']]}
            elif node == 'compare':
                update = {'comparison': compare_packages([Path(r) for r in state['roots']])}
            elif node == 'retrieve':
                corpus = self.workspace/'cases.json'
                records = read_json(corpus) if corpus.exists() else []
                if not isinstance(records, list):
                    raise ValueError('invalid_case_corpus')
                inputs = state['checks'][0]['manifest']['inputs']
                identity = {k: inputs.get(k) for k in ['model', 'controller']}
                families = {c['manifest']['experiment_id'] for c in state['checks']}
                update = {'retrieved': retrieve(state['question'], records, identity, families)}
            elif node == 'diagnose':
                update = {'report': build_report(state)}
            else:
                validate_citations(state['roots'], state['report']['citations'])
                report = state['report']
                self._guard(task, node, started)
                # A transaction prevents cancel racing the final publication.
                with self.db() as db:
                    db.execute('BEGIN IMMEDIATE')
                    current = db.execute('SELECT state FROM tasks WHERE id=?', (task,)).fetchone()
                    if current['state'] == 'cancelled':
                        raise Cancelled()
                    directory = output_path(self.workspace/'reports'/task)
                    data = encode(report)
                    md = markdown(report).encode('utf-8')
                    atomic_write(directory/'report.json', data)
                    atomic_write(directory/'report.md', md)
                    receipt = {'json_sha256': digest(data), 'markdown_sha256': digest(md)}
                    db.execute('UPDATE tasks SET state=?,report=? WHERE id=?',
                               (report['state'], json.dumps(receipt), task))
                    db.execute('INSERT OR IGNORE INTO events VALUES (?,?,?)',
                               (task, node, json.dumps({'state': report['state']})))
                return {}
            with self.db() as db:
                db.execute('BEGIN IMMEDIATE')
                row = db.execute('SELECT state FROM tasks WHERE id=?', (task,)).fetchone()
                if row['state'] == 'cancelled':
                    raise Cancelled()
                db.execute('INSERT OR IGNORE INTO events VALUES (?,?,?)',
                           (task, node, json.dumps(update, ensure_ascii=False, allow_nan=False)))
            return update

        for name in NODES:
            graph.add_node(name, lambda state, node=name: execute(node, state))
        graph.add_edge(START, NODES[0])
        for a, b in zip(NODES, NODES[1:]):
            graph.add_edge(a, b)
        graph.add_edge(NODES[-1], END)
        return graph.compile(checkpointer=saver)

    def run(self, task_id: str) -> dict:
        self.status(task_id)
        with task_lock(self.workspace/'locks'/(task_id+'.lock')):
            return self._run_locked(task_id)

    def _run_locked(self, task_id: str) -> dict:
        current = self.status(task_id)
        if current['state'] in TERMINAL:
            return current
        self._state(task_id, 'running')
        try:
            checkpoint_path = output_path(self.workspace/'checkpoints.sqlite')
            with SqliteSaver.from_conn_string(str(checkpoint_path)) as saver:
                graph = self._graph(saver, time.monotonic())
                config = {'configurable': {'thread_id': task_id}, 'recursion_limit': 30,
                          'callbacks': []}
                snapshot = graph.get_state(config)
                if snapshot.values:
                    paused = any(t.interrupts for t in snapshot.tasks)
                    value = Command(resume=True) if paused else None
                else:
                    value = {'task_id': task_id, 'question': current['payload']['question']}
                graph.invoke(value, config=config)
        except Cancelled:
            pass
        except KeyboardInterrupt:
            self._state(task_id, 'waiting_input', 'process_interrupted; resume supported')
        except Exception as exc:
            self._state(task_id, 'failed', type(exc).__name__)
        return self.status(task_id)

    def resume(self, task_id: str, max_steps: int | None = None,
               wall_seconds: float | None = None, roots: list[Path] | None = None) -> dict:
        self.status(task_id)
        with task_lock(self.workspace/'locks'/(task_id+'.lock')):
            current = self.status(task_id)
            if current['state'] in TERMINAL:
                return current
            payload = current['payload']
            if max_steps is not None:
                payload['max_steps'] = max_steps
            if wall_seconds is not None:
                payload['wall_seconds'] = wall_seconds
            validate_budget(payload['max_steps'], payload['wall_seconds'])
            if roots is not None:
                if current['events']:
                    raise ValueError('cannot_replace_validated_inputs')
                if not roots or len(roots) > 256:
                    raise ValueError('inputs_required')
                for root in roots:
                    disjoint(Path(root), self.workspace)
                payload['source_roots'] = [str(Path(p).resolve()) for p in roots]
            with self.db() as db:
                db.execute('UPDATE tasks SET payload=? WHERE id=? '
                           "AND state NOT IN ('cancelled','completed','insufficient_evidence','failed')",
                           (json.dumps(payload, allow_nan=False), task_id))
            return self._run_locked(task_id)

    def cancel(self, task_id: str) -> dict:
        current = self.status(task_id)
        if current['state'] not in TERMINAL:
            self._state(task_id, 'cancelled')
        return self.status(task_id)

    def report(self, task_id: str) -> dict:
        status = self.status(task_id)
        if status['state'] not in {'completed', 'insufficient_evidence'}:
            raise ValueError('report_not_ready')
        with self.db() as db:
            row = db.execute('SELECT report FROM tasks WHERE id=?', (task_id,)).fetchone()
        receipt = json.loads(row['report'])
        directory = self.workspace/'reports'/task_id
        if (digest((directory/'report.json').read_bytes()) != receipt['json_sha256']
                or digest((directory/'report.md').read_bytes()) != receipt['markdown_sha256']):
            raise ValueError('report_corrupt')
        report = read_json(directory/'report.json')
        roots = [str(self.workspace/'packages'/p['manifest_sha256'])
                 for p in report['input_packages']]
        validate_citations(roots, report['citations'])
        return report

"""Grounded rule baseline, citation validation and reproducible report rendering."""
from pathlib import Path

from .packages import inspect_package, read_json, safe_path


def validate_citations(roots: list[str], citations: list[dict]):
    packages = {}
    documents = {}
    for root in roots:
        check = inspect_package(Path(root))
        if check['state'] != 'verified':
            raise ValueError('citation_input_corrupt')
        packages[check['manifest_sha256']] = (Path(root), check['manifest'])
    for ref in citations:
        if ref['manifest_sha256'] not in packages:
            raise ValueError('citation_unknown_package')
        root, manifest = packages[ref['manifest_sha256']]
        if manifest['run_id'] != ref['run_id']:
            raise ValueError('citation_identity_mismatch')
        matches = [a for a in manifest['artifacts'] if a['path'] == ref['path']
                   and a['sha256'] == ref['sha256']]
        if len(matches) != 1:
            raise ValueError('citation_unknown_artifact')
        key = (ref['manifest_sha256'], ref['path'])
        if key not in documents:
            documents[key] = read_json(safe_path(root, ref['path']))
        value = documents[key]
        pointer = ref['json_pointer']
        if not pointer.startswith('/'):
            raise ValueError('invalid_json_pointer')
        try:
            for part in pointer[1:].split('/'):
                part = part.replace('~1', '/').replace('~0', '~')
                value = value[int(part)] if isinstance(value, list) else value[part]
        except (KeyError, IndexError, ValueError, TypeError) as exc:
            raise ValueError('citation_locator_missing') from exc


def build_report(state: dict) -> dict:
    facts, hypotheses, counterevidence, unknowns, experiments, citations = [], [], [], [], [], []
    for item in state['analyses']:
        run = item.get('run_id', 'unknown')
        offset = len(citations)
        citations.extend(item['citations'])
        refs = list(range(offset, len(citations)))
        if item['state'] != 'analyzed':
            unknowns.append({'run_id': run, 'gaps': item['gaps'], 'reason': 'raw不可重算'})
            continue
        facts.append({'run_id': run, 'text': '生产终态与重算指标分别保留；未覆盖生产判定。',
                      'outcome': item['outcome'], 'error_code': item['error_code'],
                      'metrics': item['metrics'], 'citation_ids': refs})
        if item['gaps']:
            unknowns.append({'run_id': run, 'gaps': item['gaps']})
        brake = item['metrics']['brake_response']
        if brake['sample_count'] and brake['mean_response_mps2'] < brake['mean_request_mps2']:
            hypotheses.append({'run_id': run, 'state': 'unverified',
                'text': '观测到下一采样区间制动响应强于请求，需验证执行映射/车辆动态失配。',
                'citation_ids': refs})
            experiments.append({'run_id': run, 'hypothesis': '制动映射与车辆响应是否失配',
                'controls': ['固定车型、起速、路线、控制周期与源码配置'],
                'collect': ['分档制动指令', '下一帧速度/加速度', '轮速与档位'],
                'decision_rule': '独立重复阶跃，比较请求与下一周期减速度，保留失败与离散程度。',
                'execution': '仅建议；人工经生产项目既有受保护入口执行'})
        if item['metrics'].get('solve_deadline_misses', {}).get('value') == 0:
            counterevidence.append({'run_id': run, 'text': '本次有效样本未观测到求解周期超限，'
                '不能据此把超时解释为求解器性能故障。', 'citation_ids': refs})
        if item['outcome'] != 'succeeded' and not brake['sample_count']:
            hypotheses.append({'run_id': run, 'state': 'unverified',
                'text': '失败原因尚需针对配置/执行错误与终点进展分别复核，不据目录名确认根因。',
                'citation_ids': refs})
    comparison = state['comparison']
    if comparison['differences'] or comparison['unknowns']:
        unknowns.append({'reason': '比较条件存在差异或未知，不能证明单变量因果',
                         'differences': comparison['differences'],
                         'unknown_conditions': comparison['unknowns']})
    for check in state['checks']:
        manifest = check['manifest']
        if manifest['integrity']['state'] != 'complete':
            unknowns.append({'run_id': manifest['run_id'],
                             'producer_integrity': manifest['integrity']})
    if not experiments:
        experiments.append({'hypothesis': '配置变化的收益是否跨场景/控制器成立',
            'controls': ['固定场景、参考、初态、版本与验收门槛', '逐控制器与配置分层'],
            'collect': ['所有成功/失败运行、配置摘要、时序、终点误差与停车/清理状态'],
            'decision_rule': '比较同条件重复矩阵，保留退化与不可比项；不混入先导。',
            'execution': '仅建议；人工审查后执行'})
    return {'schema_version': 'diagnosis-report/v1', 'task_id': state['task_id'],
            'question': state['question'], 'diagnostic_mode': 'deterministic_rules',
            'model_calls': 0, 'model': None, 'prompt_version': None,
            'tool_version': 'carla-metrics/v1', 'human_review': 'pending',
            'facts': facts, 'hypotheses': hypotheses, 'counterevidence': counterevidence,
            'unknowns': unknowns, 'next_experiments': experiments,
            'comparison': comparison, 'retrieved_cases': state.get('retrieved', []),
            'citations': citations,
            'input_packages': [{'run_id': c['manifest']['run_id'],
                                'manifest_sha256': c['manifest_sha256']}
                               for c in state['checks']],
            'state': 'completed' if facts else 'insufficient_evidence',
            'limitations': ['规则基线，无真实模型调用', '历史回放不是新仿真或生产联合验收',
                            'completed表示诊断流程结束，不表示实验成功或根因确认']}


def markdown(report: dict) -> str:
    import json
    lines = ['# EvidenceLab 诊断报告', '', f"任务：{report['task_id']}", '',
             f"状态：{report['state']}；模式：规则基线；人工复核：待审核", '']
    for title, key in [('问题', 'question'), ('事实与指标', 'facts'), ('未验证假设', 'hypotheses'),
                       ('反证', 'counterevidence'), ('未知与缺口', 'unknowns'),
                       ('下一实验建议（不自动执行）', 'next_experiments'),
                       ('比较条件', 'comparison'), ('案例检索', 'retrieved_cases'),
                       ('引用', 'citations'), ('边界', 'limitations')]:
        lines += ['## ' + title, '', '```json', json.dumps(report[key], ensure_ascii=False,
                   indent=2).replace('```', '\\u0060\\u0060\\u0060'), '```', '']
    return '\n'.join(lines)

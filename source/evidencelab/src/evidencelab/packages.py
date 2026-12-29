"""Bounded, read-only evidence inspection and content-addressed snapshots."""
import hashlib
import json
import math
import os
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path, PureWindowsPath

from pydantic import ValidationError

from .contracts import Manifest

MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_PACKAGE_BYTES = 128 * 1024 * 1024


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _pairs(items):
    out = {}
    for key, value in items:
        if key in out:
            raise ValueError('duplicate_json_key')
        out[key] = value
    return out


def read_json(path: Path):
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError('file_too_large')
    def finite_float(text):
        value = float(text)
        if not math.isfinite(value):
            raise ValueError('nonfinite_json')
        return value
    return json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=_pairs,
                      parse_float=finite_float,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite_json')))


def encode(data) -> bytes:
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2,
                       allow_nan=False) + '\n').encode('utf-8')


def output_path(path: Path) -> Path:
    """Reject pre-existing output links before resolving away their identity."""
    path = Path(os.path.abspath(path))
    for ancestor in [*reversed(path.parents), path]:
        if ancestor.is_symlink() or ancestor.is_junction():
            raise ValueError('unsafe_output_link')
    return path


def atomic_write(path: Path, data: bytes):
    path = output_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.pending-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def safe_path(root: Path, relative: str) -> Path:
    windows = PureWindowsPath(relative)
    parts = relative.replace('\\', '/').split('/')
    if (not relative or windows.drive or windows.root or ':' in relative
            or any(p in ('', '.', '..') or p.endswith((' ', '.')) for p in parts)):
        raise ValueError('unsafe_path')
    base = root.resolve(strict=True)
    path = base
    for part in parts:
        path /= part
        if path.is_symlink() or path.is_junction():
            raise ValueError('unsafe_link')
    path.resolve().relative_to(base)
    return path


def disjoint(a: Path, b: Path):
    a, b = a.resolve(), b.resolve()
    if a.is_relative_to(b) or b.is_relative_to(a):
        raise ValueError('input_output_overlap')


def inspect_package(root: Path) -> dict:
    root = Path(root)
    errors, gaps = [], []
    try:
        path = safe_path(root, 'manifest.json')
        manifest = Manifest.model_validate(read_json(path)).model_dump(exclude_none=False)
        manifest_hash = digest(path.read_bytes())
    except (ValueError, OSError, ValidationError, RuntimeError) as exc:
        # Do not echo untrusted document contents or private exception values.
        return {'state': 'invalid', 'errors': [{'code': 'invalid_manifest',
                'kind': type(exc).__name__}], 'gaps': []}
    total = 0
    for art in manifest['artifacts']:
        name = art['path']
        try:
            file = safe_path(root, name)
            if not file.is_file():
                errors.append({'code': 'missing_file', 'path': name})
                continue
            size = file.stat().st_size
            total += size
            if size > MAX_FILE_BYTES or total > MAX_PACKAGE_BYTES:
                errors.append({'code': 'file_too_large', 'path': name})
                continue
            if art['size_bytes'] is not None and size != art['size_bytes']:
                errors.append({'code': 'size_mismatch', 'path': name})
            if not art['sha256']:
                gaps.append({'code': 'missing_hash', 'path': name})
            elif digest(file.read_bytes()) != art['sha256']:
                errors.append({'code': 'hash_mismatch', 'path': name})
        except (ValueError, OSError, RuntimeError):
            errors.append({'code': 'unsafe_path', 'path': name})
    return {'state': 'invalid' if errors else 'incomplete' if gaps else 'verified',
            'manifest': manifest, 'manifest_sha256': manifest_hash,
            'errors': errors, 'gaps': gaps}


def import_package(root: Path, workspace: Path) -> dict:
    root, workspace = Path(root).resolve(), output_path(workspace)
    disjoint(root, workspace)
    result = inspect_package(root)
    if result['state'] != 'verified':
        raise ValueError('unverified_package:' + result['state'])
    manifest = result['manifest']
    package_id = result['manifest_sha256']
    workspace.mkdir(parents=True, exist_ok=True)
    database = output_path(workspace / 'imports.sqlite')
    output_path(workspace / 'packages')
    with closing(sqlite3.connect(database)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS imports '
                   '(project TEXT, run TEXT, hash TEXT, PRIMARY KEY(project,run))')
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT hash FROM imports WHERE project=? AND run=?',
                         (manifest['project_id'], manifest['run_id'])).fetchone()
        if row and row[0] != package_id:
            raise ValueError('identity_conflict')
        target = output_path(workspace / 'packages' / package_id)
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            staging = Path(tempfile.mkdtemp(prefix='.import-', dir=target.parent))
            try:
                for name in ['manifest.json', *[a['path'] for a in manifest['artifacts']]]:
                    destination = staging / name.replace('\\', '/')
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(safe_path(root, name).read_bytes())
                copied = inspect_package(staging)
                if copied['state'] != 'verified' or copied['manifest_sha256'] != package_id:
                    raise ValueError('input_changed_during_import')
                staging.rename(target)
            finally:
                if staging.exists():
                    shutil.rmtree(staging)
        checked = inspect_package(target)
        if checked['state'] != 'verified' or checked['manifest_sha256'] != package_id:
            raise ValueError('snapshot_corrupt')
        db.execute('INSERT OR IGNORE INTO imports VALUES (?,?,?)',
                   (manifest['project_id'], manifest['run_id'], package_id))
    return {**result, 'package_id': package_id, 'root': str(target)}

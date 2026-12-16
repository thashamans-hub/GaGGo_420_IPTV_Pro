"""Local, redacted recovery bundles for APEX PRO (V20).

Creates a small ZIP of known text artifacts plus optional caller-supplied
files, redacting every line through ``safe_io.redact()`` before it is stored.
A manifest records size and SHA-256 of the *redacted bytes actually written*;
``verify()`` re-hashes every member and rejects traversal, unexpected members
and oversized payloads.  No network, sockets or subprocesses are used.
"""
import glob
import hashlib
import io
import json
import os
import re
import stat
import zipfile
from datetime import datetime

import safe_io

BUNDLE_NAME = 'apex_recovery'
VERSION = 20
MANIFEST_NAME = 'manifest.json'
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_BUNDLE_BYTES = 64 * 1024 * 1024

WHITELIST = (
    'MEGA_PLAN_V20.md',
    'IPTV_PRO_README.md',
    'DISCOVER_AND_THEME.md',
    'requirements.txt',
    'diagnostics_latest.txt',
    'flow_report.txt',
    'health_report.txt',
)

_SECRET_WORDS = ('password', 'secret', 'token', 'credential', 'vault', 'pin')
_HEX64 = re.compile(r'^[0-9a-f]{64}$')
_DRIVE = re.compile(r'^[A-Za-z]:')
_MODULE_DIR = os.path.dirname(os.path.abspath(__file__))


def _default_dest():
    return os.path.join(_MODULE_DIR, 'backups')


def _safe_member(name):
    """True only for a plain relative, non-secret member path."""
    if not isinstance(name, str):
        return False
    name = name.strip()
    if not name or name == MANIFEST_NAME:
        return False
    if name.endswith(('/', '\\')) or '\x00' in name or ':' in name:
        return False
    if name.startswith(('/', '\\')) or _DRIVE.match(name):
        return False
    if '\\' in name:
        return False
    parts = name.split('/')
    if any(part in ('', '.', '..') for part in parts):
        return False
    lowered = name.lower()
    return not any(word in lowered for word in _SECRET_WORDS)


def _source_safe(path):
    """Never touch a link, directory, missing file or secrets-like file."""
    try:
        full = os.path.abspath(os.fspath(path))
    except (TypeError, ValueError, OSError):
        return False
    if not os.path.isfile(full) or os.path.islink(full):
        return False
    names = (os.path.basename(full), os.path.basename(os.path.realpath(full)))
    for name in names:
        lowered = name.lower()
        if any(word in lowered for word in _SECRET_WORDS):
            return False
    return True


def _pairs(extra_files):
    if extra_files is None:
        return ()
    if isinstance(extra_files, dict):
        return tuple(extra_files.items())
    try:
        return tuple(extra_files)
    except (TypeError, ValueError):
        return ()


def _collect(source_dir, extra_files):
    """Map safe ZIP member names to local source paths."""
    collected = {}
    for name in WHITELIST:
        if name == 'diagnostics_latest.txt':
            continue  # handled below with its backup fallback
        candidate = os.path.join(source_dir, name)
        if _source_safe(candidate):
            collected[name] = candidate

    diagnostics = os.path.join(source_dir, 'diagnostics_latest.txt')
    if _source_safe(diagnostics):
        collected['diagnostics_latest.txt'] = diagnostics
    else:
        candidates = []
        for folder in (source_dir, os.path.join(source_dir, 'backups')):
            for pattern in ('diagnostics_*.txt', 'gaggo420_diag_*.txt'):
                candidates.extend(glob.glob(os.path.join(folder, pattern)))
        valid = [path for path in candidates if _source_safe(path)]
        valid.sort(key=lambda path: (
            _mtime(path), os.path.basename(path)), reverse=True)
        if valid:
            collected['diagnostics_latest.txt'] = valid[0]

    for pair in _pairs(extra_files):
        try:
            member, source = pair
        except (TypeError, ValueError):
            continue
        if not _safe_member(member) or member in collected:
            continue
        if not _source_safe(source):
            continue
        collected[member] = os.path.abspath(os.fspath(source))
    return collected


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def _read_redacted(path):
    """Read at most 2 MB, redact each line, return stored bytes (or None)."""
    try:
        with open(path, 'rb') as handle:
            raw = handle.read(MAX_FILE_BYTES)
    except (OSError, ValueError):
        return None
    lines = raw.decode('utf-8', errors='replace').splitlines()
    clean = '\n'.join(safe_io.redact(line) for line in lines)
    if lines:
        clean += '\n'
    data = clean.encode('utf-8', errors='replace')
    if len(data) > MAX_FILE_BYTES:
        data = data[:MAX_FILE_BYTES].decode('utf-8', 'ignore').encode('utf-8')
    return data


def _unique_path(dest_dir, name):
    base = os.path.join(dest_dir, name)
    if not os.path.exists(base):
        return base
    stem, ext = os.path.splitext(name)
    for number in range(1, 1000):
        candidate = os.path.join(dest_dir, f'{stem}_{number}{ext}')
        if not os.path.exists(candidate):
            return candidate
    return ''


def create(source_dir=None, extra_files=None, dest_dir=None):
    """Build and verify a recovery ZIP; return its path or '' on failure."""
    try:
        source = os.path.abspath(os.fspath(source_dir)) if source_dir else _MODULE_DIR
        dest = os.path.abspath(os.fspath(dest_dir)) if dest_dir else _default_dest()
    except (TypeError, ValueError, OSError):
        return ''
    if not os.path.isdir(source):
        return ''
    try:
        os.makedirs(dest, exist_ok=True)
    except OSError:
        return ''

    stored = {}
    declared = {}
    for name, path in sorted(_collect(source, extra_files).items()):
        data = _read_redacted(path)
        if data is None:
            continue
        stored[name] = data
        declared[name] = {'size': len(data),
                          'sha256': hashlib.sha256(data).hexdigest()}
    if not stored:
        return ''

    manifest = {
        'version': VERSION,
        'created': datetime.now().isoformat(timespec='seconds'),
        'files': declared,
    }
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2,
                                sort_keys=True).encode('utf-8')

    buffer = io.BytesIO()
    try:
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name in sorted(stored):
                archive.writestr(name, stored[name], compress_type=zipfile.ZIP_DEFLATED)
            archive.writestr(MANIFEST_NAME, manifest_bytes,
                             compress_type=zipfile.ZIP_DEFLATED)
        payload = buffer.getvalue()
    except (OSError, ValueError, TypeError, zipfile.LargeZipFile):
        return ''
    if not payload or len(payload) > MAX_BUNDLE_BYTES:
        return ''

    final = _unique_path(dest, f'{BUNDLE_NAME}_{datetime.now():%Y%m%d_%H%M%S}.zip')
    if not final:
        return ''
    written = safe_io.atomic_write(final, payload, binary=True)
    if not written:
        return ''
    ok, _issues = verify(written)
    if not ok:
        try:
            os.unlink(written)
        except OSError:
            pass
        return ''
    return written


def _read_bounded(archive, name):
    """Read one member up to MAX_FILE_BYTES + 1 (overflow flags a bad ZIP)."""
    with archive.open(name) as handle:
        return handle.read(MAX_FILE_BYTES + 1)


def verify(path):
    """Re-check a bundle: (ok, list of human-readable reasons). Never raises."""
    issues = []
    try:
        full = os.path.abspath(os.fspath(path))
    except (TypeError, ValueError, OSError):
        return False, ['ogiltig sökväg']
    if not os.path.isfile(full):
        return False, ['filen finns inte']
    try:
        if os.path.getsize(full) > MAX_BUNDLE_BYTES:
            return False, ['paketet är för stort']
    except OSError:
        return False, ['filen kan inte läsas']

    try:
        with zipfile.ZipFile(full) as archive:
            infos = archive.infolist()
            names = [info.filename for info in infos]
            if len(names) != len(set(names)):
                issues.append('dubblerade medlemmar')
            for info in infos:
                name = info.filename
                if name != MANIFEST_NAME and not _safe_member(name):
                    issues.append(f'osäker medlem: {safe_io.redact(name)[:80]}')
                mode = (info.external_attr >> 16) & 0xFFFF
                if info.is_dir() or (mode and stat.S_ISLNK(mode)):
                    issues.append(f'otillåten post: {safe_io.redact(name)[:80]}')
                declared_size = max(0, int(info.file_size or 0))
                if declared_size > MAX_FILE_BYTES:
                    issues.append(f'för stor medlem: {safe_io.redact(name)[:80]}')
            if sum(max(0, int(i.file_size or 0)) for i in infos) > MAX_BUNDLE_BYTES:
                issues.append('ackumulerad storlek är för stor')
            if issues:
                return False, issues
            if MANIFEST_NAME not in names:
                return False, ['manifest saknas']

            raw_manifest = _read_bounded(archive, MANIFEST_NAME)
            if len(raw_manifest) > MAX_FILE_BYTES:
                return False, ['manifestet är för stort']
            try:
                manifest = json.loads(raw_manifest.decode('utf-8'))
            except (ValueError, UnicodeError):
                return False, ['manifestet är inte giltig JSON']
            if not isinstance(manifest, dict):
                return False, ['manifestet är inte ett objekt']
            if manifest.get('version') != VERSION or isinstance(manifest.get('version'), bool):
                issues.append('fel manifestversion')
            if not isinstance(manifest.get('created'), str):
                issues.append('fel datum i manifest')
            files = manifest.get('files')
            if not isinstance(files, dict):
                return False, ['manifestet saknar fillista']

            expected = set(files)
            actual = set(names) - {MANIFEST_NAME}
            for name in sorted(actual - expected):
                issues.append(f'oväntad medlem: {safe_io.redact(name)[:80]}')
            for name in sorted(expected - actual):
                issues.append(f'saknad medlem: {safe_io.redact(name)[:80]}')
            if issues:
                return False, issues

            for name in sorted(expected):
                if not _safe_member(name):
                    issues.append(f'osäkert namn i manifest: {safe_io.redact(name)[:80]}')
                    continue
                meta = files[name]
                if not isinstance(meta, dict):
                    issues.append(f'fel metadata för {safe_io.redact(name)[:80]}')
                    continue
                try:
                    size = int(meta.get('size', -1))
                except (TypeError, ValueError, OverflowError):
                    size = -1
                digest = meta.get('sha256')
                digest = digest.lower() if isinstance(digest, str) else ''
                if size < 0 or size > MAX_FILE_BYTES:
                    issues.append(f'fel storlek för {safe_io.redact(name)[:80]}')
                if not _HEX64.match(digest):
                    issues.append(f'fel hash för {safe_io.redact(name)[:80]}')
                if issues and issues[-1].startswith(('fel storlek', 'fel hash')):
                    continue
                blob = _read_bounded(archive, name)
                if len(blob) > MAX_FILE_BYTES or len(blob) != size:
                    issues.append(f'storleksavvikelse: {safe_io.redact(name)[:80]}')
                elif hashlib.sha256(blob).hexdigest() != digest:
                    issues.append(f'hashavvikelse: {safe_io.redact(name)[:80]}')
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, EOFError,
            NotImplementedError, zipfile.BadZipFile, zipfile.LargeZipFile) as exc:
        issues.append('ZIP-fel: ' + safe_io.redact(exc)[:200])
    return (not issues), issues


def list_bundles(dest_dir=None):
    """Return recovery bundle paths, newest first."""
    try:
        dest = os.path.abspath(os.fspath(dest_dir)) if dest_dir else _default_dest()
        paths = glob.glob(os.path.join(dest, f'{BUNDLE_NAME}_*.zip'))
    except (TypeError, ValueError, OSError):
        return []
    paths = [os.path.abspath(path) for path in paths if os.path.isfile(path)]
    paths.sort(key=lambda path: (_mtime(path), os.path.basename(path)), reverse=True)
    return paths

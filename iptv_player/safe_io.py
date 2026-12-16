"""Safe local I/O helpers for GaGGo 420 IPTV Pro (V10).

Three small primitives shared by V10 fixes:

* ``atomic_write`` — never leave a half-written state/config file behind.
* ``safe_extract`` — reject ZIP-slip / absolute / device entries on restore.
* ``redact``      — one place that masks credentials in logs, exports and UI.

Everything stays local; no network access in this module.
"""
import os
import re
import stat
import tempfile
import zipfile

# Patterns that must never survive into a log, export, tooltip or report.
_PATTERNS = (
    # user:password@host in any scheme (http, rtmp, udp, ...)
    (re.compile(r'(?i)([a-z][a-z0-9+.\-]*://)([^\s:/@]+):([^\s@/]+)@'),
     r'\1***:***@'),
    # query-string / form / header secrets (V21: ``key: value`` as well as
    # ``key=value``; a four-digit PIN is a secret too).
    (re.compile(r'(?i)\b(api[_-]?key|apikey|token|access[_-]?token|password|'
                r'passwd|pass|pwd|secret|pin)(\s*[:=]\s*)[^\s&;"\']+'), r'\1\2***'),
    # Xtream playback paths: /live/<user>/<pass>/<id>.ts
    (re.compile(r'(?i)(https?://[^\s]+?/(?:live|movie|series|timeshift)/)'
                r'([^/\s?]+)/([^/\s?]+)/(\d+\.[a-z0-9]+)'),
     r'\1***/***/\4'),
    # Xtream panel API: /player_api.php?username=..&password=..
    (re.compile(r'(?i)(player_api\.php\?)([^\s]*)'), r'\1***'),
    # Bearer / basic auth headers (V21: even a short token is a secret)
    (re.compile(r'(?i)\b(bearer\s+)[A-Za-z0-9._\-+/=]+'), r'\1***'),
    (re.compile(r'(?i)\b(basic\s+)[A-Za-z0-9+/=]+'), r'\1***'),
)


def redact(value):
    """Return ``value`` as text with credentials masked. Never raises."""
    text = str(value if value is not None else '')
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def atomic_write(path, data, binary=False):
    """Write ``data`` to ``path`` atomically (same-folder temp + os.replace).

    Returns the final path, or ``''`` on failure. Existing files are replaced
    only after the new one is fully written and flushed.
    """
    path = os.fspath(path)
    folder = os.path.dirname(os.path.abspath(path)) or '.'
    try:
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix='.gaggo_tmp_', dir=folder)
        try:
            mode = 'wb' if binary else 'w'
            kwargs = {} if binary else {'encoding': 'utf-8', 'errors': 'replace'}
            with os.fdopen(fd, mode, **kwargs) as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)
            return path
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    except (OSError, TypeError, ValueError):
        return ''


def _safe_member(name):
    """True when a ZIP member name is a plain relative file path."""
    name = str(name or '')
    if not name or name.endswith('/') or name.endswith('\\'):
        return False
    if '\x00' in name or ':' in name:
        return False
    if name.startswith('/') or name.startswith('\\'):
        return False
    if re.match(r'^[A-Za-z]:', name):
        return False
    norm = name.replace('\\', '/')
    parts = [p for p in norm.split('/') if p not in ('', '.')]
    if not parts or any(p == '..' for p in parts):
        return False
    return True


def _remove_files(paths):
    """Best-effort cleanup of files created by a rejected extraction."""
    for path in paths:
        try:
            os.unlink(path)
        except OSError:
            pass


def safe_extract(zip_path, dest_dir, members=None, max_bytes=256 * 1024 * 1024):
    """Extract only safe, bounded files from ``zip_path`` into ``dest_dir``.

    Returns the list of extracted relative paths. Rejects traversal, absolute
    paths, symlinks, device entries and archives whose declared size is absurd.

    V19: the *whole* archive is validated before the first byte is written.
    V20: every member is staged in a sibling temp file and only moved into
    place after that member passes the byte budget. Destinations that existed
    before the call are never deleted during failure cleanup.
    """
    dest = os.path.abspath(dest_dir)
    written = []
    temps = []
    backups = []
    restored = set()
    staged = []
    preexisting = set()
    completed = False
    try:
        with zipfile.ZipFile(zip_path) as zf:
            selected = []
            total = 0
            for info in zf.infolist():
                if members is not None and info.filename not in members:
                    continue
                if not _safe_member(info.filename):
                    return []
                mode = (info.external_attr >> 16) & 0xFFFF
                if mode and stat.S_ISLNK(mode):
                    return []
                target = os.path.abspath(os.path.join(
                    dest, *info.filename.replace('\\', '/').split('/')))
                if os.path.commonpath([dest, target]) != dest:
                    return []
                size = max(0, int(info.file_size or 0))
                if size > max_bytes:
                    return []
                total += size
                selected.append((info, target))
            if total > max_bytes:
                return []
            # V20/V21: capture this BEFORE any temp file or replacement exists.
            preexisting = {target for _info, target in selected
                           if os.path.exists(target)}
            remaining = max_bytes
            # V21: stage EVERY member first. A later oversized or corrupt
            # member can therefore never overwrite an earlier good file.
            for info, target in selected:
                folder = os.path.dirname(target) or dest
                os.makedirs(folder, exist_ok=True)
                fd, tmp = tempfile.mkstemp(prefix='.gaggo_extract_', dir=folder)
                temps.append(tmp)
                try:
                    try:
                        out = os.fdopen(fd, 'wb')
                    except Exception:
                        try:
                            os.close(fd)
                        except OSError:
                            pass
                        return []
                    overflow = False
                    with out:
                        with zf.open(info) as src:
                            while True:
                                chunk = src.read(1024 * 1024)
                                if not chunk:
                                    break
                                remaining -= len(chunk)
                                if remaining < 0:
                                    overflow = True
                                    break
                                out.write(chunk)
                    if overflow:
                        return []
                    staged.append((info, target, tmp))
                except Exception:
                    return []
            # All bytes are validated. Commit with roll-back copies so a failed
            # os.replace() restores the exact previous content.
            for info, target, tmp in staged:
                folder = os.path.dirname(target) or dest
                if os.path.exists(target):
                    bak_fd, bak = tempfile.mkstemp(
                        prefix='.gaggo_backup_', dir=folder)
                    os.close(bak_fd)
                    os.replace(target, bak)
                    backups.append((target, bak))
                os.replace(tmp, target)
                temps.remove(tmp)
                written.append(target)
            completed = True
            return [info.filename for info, _target in selected]
    except (OSError, ValueError, zipfile.BadZipFile, NotImplementedError):
        return []
    finally:
        if not completed:
            for target, bak in reversed(backups):
                try:
                    if os.path.exists(target):
                        os.unlink(target)
                    os.replace(bak, target)
                except OSError:
                    # B13: keep the only recoverable copy when rollback fails.
                    continue
                restored.add(bak)
            _remove_files([path for path in written if path not in preexisting])
        _remove_files(temps)
        # B13: never delete a backup that was not successfully restored.
        if completed:
            _remove_files([bak for _target, bak in backups])
        else:
            _remove_files([bak for _target, bak in backups if bak in restored])


def safe_member_names(zip_path):
    """Return only the safe member names of a ZIP (for read-only inspection)."""
    try:
        with zipfile.ZipFile(zip_path) as zf:
            return [i.filename for i in zf.infolist() if _safe_member(i.filename)]
    except (OSError, zipfile.BadZipFile):
        return []

"""Local command macros for GaGGo 420 IPTV Pro (V7).

A macro is just a list of *allowlisted* command strings (the same allowlist the
phone remote uses).  Nothing here executes Python, opens URLs itself or touches
credentials — replay is routed through the GUI's existing safe command handler.
"""
import json
import os
import tempfile

from remote_server import _validate_command
import recording_consent

MACROS_FILE = 'macros.json'
MAX_BYTES = 256 * 1024
SLOTS = 9
MAX_STEPS = 48
MAX_DELAY = 5000


def _path(path=None):
    return path or MACROS_FILE


def load(path=None):
    """Return {slot: {'name': str, 'commands': [str], 'delay_ms': int}}."""
    p = _path(path)
    if not os.path.isfile(p) or os.path.getsize(p) > MAX_BYTES:
        return {}
    try:
        with open(p, 'r', encoding='utf-8') as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return {}
        out = {}
        for key, value in data.items():
            slot = int(key)
            if not 1 <= slot <= SLOTS or not isinstance(value, dict):
                continue
            commands = [str(c).strip() for c in (value.get('commands') or [])[:MAX_STEPS]]
            commands = [c for c in commands
                        if c and _validate_command(c)
                        and recording_consent.macro_step_allowed(c)]
            out[slot] = {
                'name': str(value.get('name') or f'Makro {slot}')[:60],
                'commands': commands,
                'delay_ms': max(50, min(MAX_DELAY, int(value.get('delay_ms') or 220))),
            }
        return out
    except (OSError, ValueError, TypeError):
        return {}


def save(data, path=None):
    """Atomically persist macros. Never raises."""
    p = _path(path)
    clean = {}
    for slot, value in (data or {}).items():
        try:
            slot = int(slot)
        except (TypeError, ValueError):
            continue
        if not 1 <= slot <= SLOTS or not isinstance(value, dict):
            continue
        commands = [str(c).strip() for c in (value.get('commands') or [])[:MAX_STEPS]]
        commands = [c for c in commands if c and _validate_command(c)]
        clean[str(slot)] = {
            'name': str(value.get('name') or f'Makro {slot}')[:60],
            'commands': commands,
            'delay_ms': max(50, min(MAX_DELAY, int(value.get('delay_ms') or 220))),
        }
    try:
        folder = os.path.dirname(os.path.abspath(p)) or '.'
        fd, tmp = tempfile.mkstemp(prefix='macros_', suffix='.tmp', dir=folder)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as fh:
                json.dump(clean, fh, ensure_ascii=False, indent=2)
            os.replace(tmp, p)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        return True
    except (OSError, TypeError, ValueError):
        return False


def set_macro(slot, name, commands, delay_ms=220, path=None):
    slot = int(slot)
    if not 1 <= slot <= SLOTS:
        return False
    data = load(path)
    data[slot] = {'name': name, 'commands': list(commands or []), 'delay_ms': delay_ms}
    return save(data, path)


def remove_macro(slot, path=None):
    data = load(path)
    if int(slot) not in data:
        return False
    data.pop(int(slot))
    return save(data, path)


def get(slot, path=None):
    return load(path).get(int(slot))


def record_command(buffer, command):
    """Append only if it is a safe, allowlisted remote command."""
    cmd = str(command or '').strip()
    if (not cmd or not _validate_command(cmd)
            or not recording_consent.macro_step_allowed(cmd)
            or len(buffer) >= MAX_STEPS):
        return False
    buffer.append(cmd)
    return True

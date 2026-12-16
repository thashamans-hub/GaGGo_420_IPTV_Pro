"""Atomic local state snapshots for GaGGo 420 IPTV Pro (V8).

Small JSON documents only — no credentials, no streams, no database dumps.
Writes are atomic (temp file + os.replace) and every read is bounded so a
corrupt snapshot can never prevent the app from starting.
"""
import json
import os

import safe_io

VAULT_FILE = 'state_vault.json'
MAX_BYTES = 512 * 1024
MAX_KEYS = 200
MAX_VALUE_CHARS = 240
MAX_LIST_ITEMS = 24
VALID = {'last_channel', 'last_tab', 'window_geometry', 'mini_visible',
         'split_visible', 'accent', 'font_scale', 'volume', 'ambient_on',
         'guide_channel', 'guide_genre', 'macro_recent', 'shutdown_clean',
         'shutdown_phase'}


def _path(path=None):
    return path or VAULT_FILE


def _clean_value(value):
    """V16: bound and redact every value before it reaches disk or memory."""
    if isinstance(value, str):
        return safe_io.redact(value)[:MAX_VALUE_CHARS]
    if isinstance(value, (list, tuple)):
        out = []
        for item in list(value)[:MAX_LIST_ITEMS]:
            if isinstance(item, str):
                out.append(safe_io.redact(item)[:MAX_VALUE_CHARS])
            elif isinstance(item, (int, float, bool)) or item is None:
                out.append(item)
            else:
                out.append(safe_io.redact(item)[:MAX_VALUE_CHARS])
        return out
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return safe_io.redact(value)[:MAX_VALUE_CHARS]


def load(path=None):
    p = _path(path)
    if not os.path.isfile(p) or os.path.getsize(p) > MAX_BYTES:
        return {}
    try:
        with open(p, 'r', encoding='utf-8') as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return {}
        out = {}
        for key, value in list(data.items())[:MAX_KEYS]:
            if key in VALID:
                out[str(key)] = _clean_value(value)
        return out
    except (OSError, ValueError, TypeError):
        return {}


def save(patch, path=None):
    """Merge a bounded, redacted patch and persist atomically via safe_io."""
    if not isinstance(patch, dict):
        return False
    data = load(path)
    for key, value in list(patch.items())[:MAX_KEYS]:
        if key in VALID:
            data[str(key)] = _clean_value(value)
    try:
        text = json.dumps(data, ensure_ascii=False, indent=2)
        if len(text.encode('utf-8')) > MAX_BYTES:
            return False
        return bool(safe_io.atomic_write(_path(path), text))
    except (OSError, TypeError, ValueError):
        return False


def was_clean_shutdown(path=None):
    return bool(load(path).get('shutdown_clean'))


def mark_shutdown(clean=True, path=None):
    return save({'shutdown_clean': bool(clean)}, path)


def recovery_hint(path=None):
    data = load(path)
    if data.get('shutdown_clean'):
        return ''
    channel = str(data.get('last_channel') or '')
    return f'Senaste kanal: {channel}' if channel else ''

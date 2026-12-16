"""Local session snapshot for GaGGo 420 IPTV Pro (V4).

Stores only UI/navigation state on this machine — never credentials or streams.
Atomic writes, bounded size, corrupt-file tolerant.
"""
import json
import os
import tempfile
from datetime import datetime

import safe_io

SESSION_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'session.json')
MAX_BYTES = 256 * 1024

DEFAULTS = {
    'version': 4,
    'saved_at': '',
    'tab': '',
    'channel_url': '',
    'channel_fp': '',
    'channel_name': '',
    'volume': 80,
    'speed': '1×',
    'aspect': 'Fit',
    'eq_preset': 'Flat',
    'ambient_open': False,
    'discover_kind': 'All',
    'discover_sort': 'Trending',
    'discover_query': '',
    'discover_saved_only': False,
    'palette': '',
    'cinema_mode': False,
    'split_mode': False,
}


def _path():
    return SESSION_FILE


def _clean(value):
    """V16: one redaction boundary for every string that can reach disk."""
    return safe_io.redact(value) if isinstance(value, str) else value


def load():
    """Return a merged session dict; never raises."""
    result = dict(DEFAULTS)
    try:
        path = _path()
        if not os.path.isfile(path) or os.path.getsize(path) > MAX_BYTES:
            return result
        with open(path, 'r', encoding='utf-8') as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            for key in DEFAULTS:
                if key in data:
                    result[key] = _clean(data[key])
    except (OSError, ValueError, TypeError):
        pass
    return result


def save(state):
    """Persist a session dict atomically; returns True on success."""
    payload = dict(DEFAULTS)
    if isinstance(state, dict):
        for key in DEFAULTS:
            if key in state:
                payload[key] = _clean(state[key])
    payload['version'] = 4
    payload['saved_at'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    path = _path()
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(prefix='session_', suffix='.tmp',
                                   dir=os.path.dirname(path))
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        tmp = None
        return True
    except (OSError, TypeError, ValueError):
        return False
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def clear():
    try:
        if os.path.exists(_path()):
            os.unlink(_path())
        return True
    except OSError:
        return False

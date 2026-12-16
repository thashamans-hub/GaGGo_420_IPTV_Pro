"""Local merged timeline ("Time Travel") for APEX PRO (V20).

Combines watch history, scheduled recordings, undo steps and activity-log rows
into one descending, redacted list.  Reads only local SQLite with short
read-only connections; there is no network, socket or subprocess use.

Every label/detail passes through ``safe_io.redact()`` (the single redaction
boundary).  Malformed rows are skipped, never raised.
"""
import math
import os
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path

import safe_io

EVENT_KINDS = ('history', 'undo', 'activity', 'recording', 'remote', 'guide')

_DB_TIMEOUT = 5.0
_MAX_CAP = 5000
_TIME_FORMATS = (
    '%Y-%m-%d %H:%M',
    '%Y-%m-%d %H:%M:%S',
    '%Y-%m-%d',
    '%Y-%m-%dT%H:%M:%S',
)
_KIND_MAP = {
    'record': 'recording', 'recording': 'recording',
    'remote': 'remote', 'epg': 'guide', 'guide': 'guide',
    'play': 'history', 'history': 'history', 'undo': 'undo',
    'activity': 'activity',
}
_EPOCH = re.compile(r'^-?\d+(?:\.\d+)?$')
_WS = re.compile(r'\s+')


def _text(value, limit=500):
    """Collapse to one plain-text line after the mandatory redaction."""
    text = safe_io.redact(value if value is not None else '')
    text = _WS.sub(' ', text).strip()
    return text[:max(1, int(limit))]


def _finite(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _parse_ts(value):
    """Epoch seconds, or a local timestamp parsed with strptime; None if bad."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        try:
            return value.timestamp()
        except (ValueError, OverflowError, OSError):
            return None
    if isinstance(value, (int, float)):
        number = _finite(value)
        if number is None or abs(number) < 1e-3 or abs(number) >= 1e12:
            return None
        return number
    text = str(value).strip()
    if not text:
        return None
    if _EPOCH.match(text):
        number = _finite(text)
        if number is None or abs(number) < 1e-3 or abs(number) >= 1e12:
            return None
        return number
    for fmt in _TIME_FORMATS:
        for candidate in (text, text[:19]):
            if not candidate:
                continue
            try:
                stamp = datetime.strptime(candidate, fmt)
            except (ValueError, TypeError):
                continue
            try:
                return stamp.timestamp()
            except (ValueError, OverflowError, OSError):
                return None
    return None


def _as_int(value, default=-1):
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _readonly(db_path):
    """Open an existing DB read-only with a short timeout, or return None."""
    try:
        path = os.path.abspath(os.fspath(db_path))
    except (TypeError, ValueError, OSError):
        return None
    if not os.path.isfile(path):
        return None
    try:
        uri = Path(path).as_uri() + '?mode=ro'
        return sqlite3.connect(uri, uri=True, timeout=_DB_TIMEOUT)
    except (sqlite3.Error, ValueError, OSError):
        return None


def _rows(conn, table, sql, args):
    try:
        names = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
    except sqlite3.Error:
        return []
    if table not in names:
        return []
    try:
        return conn.execute(sql, args).fetchall()
    except sqlite3.Error:
        return []


def _replay(name, url, group_name):
    """Build a redacted replay descriptor; None when there is no URL."""
    raw = str(url if url is not None else '').strip()
    if not raw:
        return None
    return {'name': _text(name, 200), 'url': _text(raw, 2000),
            'group_name': _text(group_name, 120), 'resume_ms': 0}


def _item(ts, kind, label, detail='', undo_index=-1, replay=None):
    """Create one validated, redacted timeline entry (or None)."""
    parsed = _parse_ts(ts)
    if parsed is None:
        return None
    kind = str(kind or '')
    if kind not in EVENT_KINDS:
        return None
    label = _text(label, 200)
    if not label:
        return None
    descriptor = replay if isinstance(replay, dict) else None
    return {
        'ts': parsed,
        'kind': kind,
        'label': label,
        'detail': _text(detail, 500),
        'undo_index': _as_int(undo_index, -1),
        'replay': descriptor,
    }


def _iterable(value):
    if value is None:
        return ()
    if isinstance(value, (str, bytes, dict)):
        return (value,)
    try:
        return list(value)
    except (TypeError, ValueError):
        return ()


def _first(mapping, keys):
    for key in keys:
        if key in mapping and mapping[key] not in (None, ''):
            return mapping[key]
    return ''


def _undo_items(undo_entries):
    items = []
    for position, entry in enumerate(_iterable(undo_entries), 1):
        ts, label, detail, index, replay = None, '', '', -1, None
        if isinstance(entry, dict):
            ts = _first(entry, ('ts', 'timestamp', 'time', 'watched_at'))
            label = _first(entry, ('label', 'message', 'name', 'title', 'text'))
            detail = _first(entry, ('detail', 'info'))
            index = _as_int(_first(entry, ('undo_index', 'index', 'step')), position)
            replay = entry.get('replay')
        elif isinstance(entry, (tuple, list)):
            parts = list(entry)
            if parts:
                first = parts[0]
                if isinstance(first, str):
                    label = first
                elif (isinstance(first, int) and not isinstance(first, bool)
                      and 0 < first < 1000000):
                    index = first
                    label = parts[1] if len(parts) > 1 else ''
                else:
                    parsed = _parse_ts(first)
                    if parsed is not None:
                        ts = parsed
                    else:
                        index = _as_int(first, position)
                    label = parts[1] if len(parts) > 1 else ''
            if len(parts) > 2:
                detail = parts[2]
            if len(parts) > 3 and isinstance(parts[3], dict):
                replay = parts[3]
        else:
            label = entry
        if ts is None:
            ts = time.time()
        item = _item(ts, 'undo', label, detail, index, replay)
        if item:
            items.append(item)
    return items


def _activity_items(activity_entries):
    items = []
    for entry in _iterable(activity_entries):
        ts, kind, message, detail = None, 'activity', '', ''
        if isinstance(entry, dict):
            ts = _first(entry, ('ts', 'timestamp', 'time'))
            kind = _first(entry, ('kind', 'type')) or 'activity'
            message = _first(entry, ('message', 'label', 'text', 'title'))
            detail = _first(entry, ('detail', 'info'))
        elif isinstance(entry, (tuple, list)):
            parts = list(entry)
            if parts:
                ts = parts[0]
            if len(parts) > 1:
                kind = parts[1] or 'activity'
            if len(parts) > 2:
                message = parts[2]
            if len(parts) > 3:
                detail = parts[3]
        else:
            ts, message = time.time(), entry
        mapped = str(kind or 'activity').strip().lower()
        mapped = _KIND_MAP.get(mapped, 'activity')
        if ts is None:
            ts = time.time()
        item = _item(ts, mapped, message, detail)
        if item:
            items.append(item)
    return items


def events(db_path='iptv.db', undo_entries=None, activity_entries=None, limit=400):
    """Return the merged, descending timeline. Never raises on bad input."""
    try:
        cap = max(1, min(_MAX_CAP, int(limit)))
    except (TypeError, ValueError, OverflowError):
        cap = 400
    items = []

    conn = _readonly(db_path)
    if conn is not None:
        try:
            history = _rows(
                conn, 'watch_history',
                'SELECT title, url, group_name, watched_at FROM watch_history '
                'ORDER BY id DESC LIMIT ?', (cap,))
            for row in history:
                try:
                    title, url, group, watched = (list(row) + [None] * 4)[:4]
                except (TypeError, ValueError):
                    continue
                label = _text(title, 160) or 'Okänd'
                group_name = _text(group, 80)
                item = _item(
                    watched, 'history', label, group_name or 'Historik',
                    replay=_replay(label, url, group_name))
                if item:
                    items.append(item)

            scheduled = _rows(
                conn, 'scheduled_recordings',
                'SELECT title, channel_name, start_ts, status FROM scheduled_recordings '
                'ORDER BY id DESC LIMIT ?', (cap,))
            for row in scheduled:
                try:
                    title, channel, start_ts, status = (list(row) + [None] * 4)[:4]
                except (TypeError, ValueError):
                    continue
                channel_name = _text(channel, 120)
                label = _text(title, 160) or channel_name or 'Inspelning'
                state = _text(status, 32) or 'pending'
                detail = f'{channel_name or "Kanal?"} · {state}'
                item = _item(start_ts, 'recording', label, detail)
                if item:
                    items.append(item)
        finally:
            try:
                conn.close()
            except sqlite3.Error:
                pass

    items.extend(_undo_items(undo_entries))
    items.extend(_activity_items(activity_entries))
    items.sort(key=lambda row: row['ts'], reverse=True)
    return items[:cap]


def summarize(items):
    """Counts per kind plus newest/oldest timestamps (0.0 when empty)."""
    counts = {kind: 0 for kind in EVENT_KINDS}
    stamps = []
    total = 0
    for item in _iterable(items):
        if not isinstance(item, dict):
            continue
        total += 1
        kind = item.get('kind')
        if kind in counts:
            counts[kind] += 1
        parsed = _parse_ts(item.get('ts'))
        if parsed is not None:
            stamps.append(parsed)
    newest = max(stamps) if stamps else 0.0
    oldest = min(stamps) if stamps else 0.0
    result = dict(counts)
    result.update({'counts': counts, 'total': total,
                   'newest': newest, 'oldest': oldest,
                   'newest_ts': newest, 'oldest_ts': oldest})
    return result


def replay_payload(item):
    """GUI-ready playback dict, or {} when the item has no replayable URL."""
    if not isinstance(item, dict):
        return {}
    descriptor = item.get('replay')
    if not isinstance(descriptor, dict):
        return {}
    url = _text(descriptor.get('url'), 2000)
    if not url:
        return {}
    resume = _as_int(descriptor.get('resume_ms', 0), 0)
    return {
        'name': _text(descriptor.get('name') or item.get('label'), 200),
        'url': url,
        'group_name': _text(descriptor.get('group_name'), 120),
        'resume_ms': max(0, resume),
    }

"""APEX Incident Forensics — redacted local timeline (V25).

Design contract:

* **Local only.** The caller supplies already loaded activity rows and the last
  lines of the local crash log. No network, DB, file access, Qt or new deps.
* **Never writes.** This module explains what happened; it never appends to a
  log, clears a file, changes state or contacts anything.
* **Redacted before truncate.** Every dynamic field goes through
  ``safe_io.redact()`` first, and URL-like labels become one-way fingerprints.
* **Truthful.** A log line without a timestamp is marked as such. Counts are
  counts of supplied lines, never a claim about the whole log history.
"""
import hashlib
import time

import safe_io

MAX_EVENTS = 60
MAX_LINES = 120
MAX_SHOW = 14
MAX_GROUPS = 8
MAX_TEXT = 140
_TOKENS = (
    ('audio.apply', 'audio'),
    ('audio.device', 'audio'),
    ('audio.read', 'audio'),
    ('audio.', 'audio'),
    ('shutdown', 'shutdown'),
    ('incomplete', 'shutdown'),
    ('OFULLSTÄNDIG', 'shutdown'),
    ('libvlc', 'player'),
    ('record', 'recording'),
    ('REC', 'recording'),
    ('Traceback', 'error'),
    ('Exception', 'error'),
    ('timeout', 'timeout'),
    ('Arbetare', 'worker'),
)
_ORDER = {'fail': 0, 'warn': 1, 'info': 2, 'ok': 3}


def _text(value, limit=MAX_TEXT):
    return safe_io.redact(str(value if value is not None else '')).strip()[:limit]


def fingerprint(value):
    """Stable one-way identity; the original URL is never retained."""
    return hashlib.sha256(
        str(value or '').strip().casefold().encode('utf-8')).hexdigest()[:16]


def _safe_label(value, limit=MAX_TEXT):
    text = str(value if value is not None else '')
    lowered = text.casefold()
    if ('://' in text or '@' in text or 'pass=' in lowered
            or 'pin=' in lowered or 'token=' in lowered):
        return 'fp:' + fingerprint(text)
    return _text(text, limit)


def _stamp(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if number != number or number in (float('inf'), float('-inf')):
        return None
    return number if 0.0 <= number <= 4102444800.0 else None


def _category(line):
    text = str(line or '')
    for token, group in _TOKENS:
        if token.casefold() in text.casefold():
            return group
    return 'other'


def _event_row(item):
    if isinstance(item, dict):
        stamp = _stamp(item.get('ts', item.get('timestamp')))
        kind = _text(item.get('kind'), 40) or 'händelse'
        message = _safe_label(item.get('message'), MAX_TEXT)
        detail = _safe_label(item.get('detail'), MAX_TEXT)
    elif isinstance(item, (tuple, list)) and len(item) >= 3:
        stamp = _stamp(item[0])
        kind = _text(item[1], 40) or 'händelse'
        message = _safe_label(item[2], MAX_TEXT)
        detail = _safe_label(item[3] if len(item) > 3 else '', MAX_TEXT)
    else:
        return None
    if not message and not detail:
        return None
    return {'ts': stamp, 'kind': kind, 'message': message,
            'detail': detail, 'category': _category(kind + ' ' + message
                                                    + ' ' + detail)}


def _line_row(line, now):
    text = _safe_label(line, MAX_TEXT)
    if not text:
        return None
    category = _category(text)
    # Crash-log lines carry no timestamp. Reporting them as "now" would be a
    # lie; the caller's clock is used only as an upper bound for ordering.
    return {'ts': None, 'kind': category, 'message': text, 'detail': '',
            'category': category, 'unstamped': True, 'upper': float(now)}


def build(events=None, log_lines=None, now=None):
    """Return a bounded, redacted incident audit. Nothing is written."""
    try:
        stamp = float(now)
    except (TypeError, ValueError, OverflowError):
        stamp = float(time.time())
    rows = []
    for item in list(events or ())[:MAX_EVENTS]:
        row = _event_row(item)
        if row is not None:
            rows.append(row)
    for line in list(log_lines or ())[-MAX_LINES:]:
        row = _line_row(line, stamp)
        if row is not None:
            rows.append(row)
    groups = {}
    for row in rows:
        key = row['category']
        group = groups.setdefault(key, {'category': key, 'count': 0,
                                        'last': None, 'sample': row['message']})
        group['count'] += 1
        if row['ts'] is not None and (group['last'] is None or row['ts'] > group['last']):
            group['last'] = row['ts']
    ordered = sorted(groups.values(),
                     key=lambda g: (-g['count'], g['category']))[:MAX_GROUPS]
    rows.sort(key=lambda r: (r['ts'] is None, -(r['ts'] or 0),
                             r['category'], r['message']))
    total_events = len(list(events or ()))
    total_lines = len(list(log_lines or ()))
    caveats = []
    if total_events > MAX_EVENTS:
        caveats.append('Aktivitet läses kapad till %d rader.' % MAX_EVENTS)
    if total_lines > MAX_LINES:
        caveats.append('Loggen läses kapad till de sista %d raderna.' % MAX_LINES)
    if any(row.get('unstamped') for row in rows):
        caveats.append('Loggrader saknar tidsstämpel — ordningen är inte tid.')
    return {'now': stamp, 'rows': rows[:MAX_SHOW], 'total_rows': len(rows),
            'groups': ordered, 'total_groups': len(groups),
            'coverage': {'events': total_events, 'log_lines': total_lines},
            'caveat': _text(' '.join(caveats), 240)}


def summarize(report):
    report = report if isinstance(report, dict) else {}
    rows = report.get('rows')
    rows = rows if isinstance(rows, list) else []
    groups = report.get('groups')
    groups = groups if isinstance(groups, list) else []
    top = groups[0] if groups and isinstance(groups[0], dict) else {}
    return {'total': int(report.get('total_rows') or 0),
            'groups': len(groups),
            'top': _text(top.get('category'), 40) or None,
            'top_count': int(top.get('count') or 0),
            'log_only': sum(1 for row in rows if isinstance(row, dict)
                            and row.get('ts') is None),
            'honest': True}


def format_report(report):
    report = report if isinstance(report, dict) else {}
    rows = report.get('rows')
    rows = rows if isinstance(rows, list) else []
    groups = report.get('groups')
    groups = groups if isinstance(groups, list) else []
    cov = report.get('coverage') if isinstance(report.get('coverage'), dict) else {}
    info = summarize(report)
    lines = ['🔎 APEX INCIDENT FORENSICS — redacterad lokal tidslinje, inget skrivs',
             'Genererad: ' + time.strftime('%Y-%m-%d %H:%M:%S'),
             'Källor: %d aktivitetsrader · %d loggrader · %d händelser · %d grupper' % (
                 int(cov.get('events') or 0), int(cov.get('log_lines') or 0),
                 info['total'], info['groups'])]
    if groups:
        lines.append('Återkommande: ' + ', '.join(
            '%s×%d' % (_text(g.get('category'), 24), int(g.get('count') or 0))
            for g in groups if isinstance(g, dict)))
    for row in rows:
        if not isinstance(row, dict):
            continue
        when = (time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(row['ts']))
                if row.get('ts') is not None else 'tid saknas')
        lines.append('%s · %s · %s%s' % (
            when, _text(row.get('kind'), 30),
            _text(row.get('message'), MAX_TEXT),
            (' | ' + _text(row.get('detail'), MAX_TEXT))
            if row.get('detail') else ''))
    if not rows:
        lines.append(empty_state())
    if report.get('caveat'):
        lines.append('Kapning: ' + _text(report.get('caveat'), 240))
    lines.append('Read-only: loggen varken rensas eller skrivs om.')
    return safe_io.redact('\n'.join(lines))


def empty_state():
    return 'Inga lokala händelser i denna vy — inget incidentmönster kan påstås.'


__all__ = ['fingerprint', 'build', 'summarize', 'format_report', 'empty_state']

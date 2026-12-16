"""APEX Schedule Lab — non-mutating recording what-if preview (V23).

Design contract:

* **Dry run only.** The caller supplies already loaded EPG candidates and
  schedules. Nothing is inserted, updated, deleted or uploaded.
* **Same overlap rule as the scheduler.** ``start < other_stop and
  other_start < stop`` for active rows. A malformed window fails closed as
  ``unknown`` instead of claiming that a slot is free.
* **Never publishes a stream URL.** Channels, titles and genres are redacted
  through ``safe_io.redact()``; identity is a one-way SHA-256 fingerprint.
* **Deterministic and bounded.** Equal input gives equal order; output is
  capped so a 25 000-row EPG table can never flood the dialog.
"""
import hashlib
import time
from datetime import datetime

import safe_io

MAX_CANDIDATES = 80
MAX_ROWS = 12
MAX_TEXT = 120
MAX_PAIRS = 6
MAX_SLOTS = 5
GRACE_SECONDS = 300
MIN_SLOT_SECONDS = 600
ACTIVE = ('pending', 'recording')
_MAX_TS = 4102444800.0


def _stamp(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        text = str(value or '').strip()
        if not text:
            return None
        try:
            number = datetime.fromisoformat(
                text.replace('Z', '+00:00')).timestamp()
        except (TypeError, ValueError, OverflowError, OSError):
            return None
    if number != number or number in (float('inf'), float('-inf')):
        return None
    return number if 0.0 <= number <= _MAX_TS else None


def _text(value, limit=MAX_TEXT):
    return safe_io.redact(str(value if value is not None else '')).strip()[:limit]


def _safe_channel(value):
    """EPG channel keys may be URLs; never echo even a redacted host."""
    text = str(value if value is not None else '')
    if '://' in text or '@' in text:
        digest = hashlib.sha256(
            text.strip().casefold().encode('utf-8')).hexdigest()[:12]
        return 'fp:' + digest
    return _text(text, 80)


def _shown(stamp):
    value = _stamp(stamp)
    if not value:
        return 'okänt'
    try:
        return datetime.fromtimestamp(value).strftime('%Y-%m-%d %H:%M')
    except (OSError, OverflowError, ValueError):
        return 'okänt'


def _window(row):
    if isinstance(row, dict):
        return _stamp(row.get('start_ts', row.get('start'))), _stamp(
            row.get('stop_ts', row.get('stop')))
    if isinstance(row, (tuple, list)) and len(row) >= 2:
        return _stamp(row[0]), _stamp(row[1])
    return None, None


def overlaps(a, b):
    """True when two windows overlap; missing bounds fail closed."""
    a_start, a_stop = _window(a)
    b_start, b_stop = _window(b)
    if None in (a_start, a_stop, b_start, b_stop):
        return True
    return a_start < b_stop and b_start < a_stop


def _candidate(row):
    if isinstance(row, dict):
        channel = row.get('channel_key', row.get('channel', row.get('name')))
        title = row.get('title')
        genre = row.get('genre')
        start, stop = _stamp(row.get('start_ts', row.get('start'))), _stamp(
            row.get('stop_ts', row.get('stop')))
    elif isinstance(row, (tuple, list)) and len(row) >= 3:
        channel = row[0]
        start, stop = _stamp(row[1]), _stamp(row[2])
        title = row[3] if len(row) > 3 else ''
        genre = row[4] if len(row) > 4 else ''
    else:
        return None
    return {'channel': _safe_channel(channel), 'title': _text(title, 100),
            'genre': _text(genre, 40), 'start': start, 'stop': stop}


def _scheduled(row):
    if isinstance(row, dict):
        ident = row.get('id', 0)
        channel = row.get('channel_name', row.get('channel'))
        title = row.get('title')
        start, stop = _stamp(row.get('start_ts', row.get('start'))), _stamp(
            row.get('stop_ts', row.get('stop')))
        status = str(row.get('status') or '').strip().lower()
    elif isinstance(row, (tuple, list)) and len(row) >= 6:
        ident, channel, title = row[0], row[1], row[2]
        start, stop = _stamp(row[3]), _stamp(row[4])
        status = str(row[5] or '').strip().lower()
    else:
        return None
    return {'id': ident, 'channel': _safe_channel(channel),
            'title': _text(title, 100), 'start': start, 'stop': stop,
            'status': status}


def _rule(row):
    if isinstance(row, dict):
        if row.get('enabled') is False:
            return None
        channel = row.get('channel')
        keyword = row.get('keyword')
        genre = row.get('genre')
    elif isinstance(row, (tuple, list)) and len(row) >= 7:
        if not row[4]:
            return None
        channel, keyword, genre = row[1], row[2], row[6]
    else:
        return None
    return {'channel': _text(channel, 80).casefold(),
            'keyword': _text(keyword, 80).casefold(),
            'genre': _text(genre, 40).casefold()}


def _fingerprint(channel, title, start):
    material = '|'.join((str(channel).casefold(), str(title).casefold(),
                         str(int(_stamp(start) or 0))))
    return hashlib.sha256(material.encode('utf-8')).hexdigest()[:16]


def _matches_rule(candidate, rules):
    channel = candidate['channel'].casefold()
    title = candidate['title'].casefold()
    genre = candidate['genre'].casefold()
    for rule in rules:
        if rule['channel'] and rule['channel'] not in channel:
            continue
        if rule['keyword'] and rule['keyword'] not in title:
            continue
        if rule['genre'] and rule['genre'] not in genre:
            continue
        return True
    return False


def conflict_pairs(scheduled=None):
    """Bounded pairs of overlapping active schedules; labels are redacted."""
    active = []
    for row in (scheduled or ())[:200]:
        item = _scheduled(row)
        if item and item['status'] in ACTIVE and None not in (
                item['start'], item['stop']):
            active.append(item)
    pairs = []
    for index, a in enumerate(active):
        for b in active[index + 1:]:
            if overlaps(a, b):
                pairs.append({'a': a['title'] or a['channel'],
                              'b': b['title'] or b['channel'],
                              'start': _shown(min(a['start'], b['start']))})
                if len(pairs) >= MAX_PAIRS:
                    return pairs
    return pairs


def safe_slots(scheduled=None, now=None, horizon_hours=24, limit=MAX_SLOTS):
    """Free windows inside the horizon, or an explicit empty list."""
    stamp = _stamp(now)
    if stamp is None:
        stamp = float(time.time())
    try:
        hours = int(horizon_hours)
    except (TypeError, ValueError, OverflowError):
        hours = 24
    hours = max(1, min(168, hours))
    end = stamp + hours * 3600.0
    busy = []
    for row in (scheduled or ())[:200]:
        item = _scheduled(row)
        if not item or item['status'] not in ACTIVE:
            continue
        if None in (item['start'], item['stop']):
            continue
        start = max(stamp, item['start'])
        stop = min(end, item['stop'])
        if stop > start:
            busy.append((start, stop))
    busy.sort()
    merged = []
    for start, stop in busy:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], stop))
        else:
            merged.append((start, stop))
    slots = []
    cursor = stamp
    for start, stop in merged:
        if start - cursor >= MIN_SLOT_SECONDS:
            slots.append((cursor, start))
        cursor = max(cursor, stop)
    if end - cursor >= MIN_SLOT_SECONDS:
        slots.append((cursor, end))
    return [{'start': a, 'stop': b,
             'start_text': _shown(a), 'stop_text': _shown(b),
             'minutes': int((b - a) / 60.0)}
            for a, b in slots[:max(1, min(limit, MAX_SLOTS))]]


def preview(candidates=None, scheduled=None, rules=None, now=None,
            horizon_hours=24, limit=MAX_ROWS):
    """Return a bounded dry-run preview. No caller data is mutated."""
    stamp = _stamp(now)
    if stamp is None:
        stamp = float(time.time())
    try:
        hours = int(horizon_hours)
    except (TypeError, ValueError, OverflowError):
        hours = 24
    hours = max(1, min(168, hours))
    end = stamp + hours * 3600.0

    active = []
    for row in (scheduled or ())[:200]:
        item = _scheduled(row)
        if item and item['status'] in ACTIVE and None not in (
                item['start'], item['stop']):
            active.append(item)
    rules = [rule for rule in (_rule(row) for row in (rules or ())[:100])
             if rule]

    rows = []
    examined = 0
    skipped = 0
    for raw in (candidates or ())[:MAX_CANDIDATES]:
        candidate = _candidate(raw)
        if candidate is None:
            skipped += 1
            continue
        examined += 1
        if None in (candidate['start'], candidate['stop']):
            rows.append({'channel': candidate['channel'],
                         'title': candidate['title'],
                         'genre': candidate['genre'],
                         'start': candidate['start'], 'stop': candidate['stop'],
                         'start_text': 'okänt', 'stop_text': 'okänt',
                         'verdict': 'unknown', 'reason': 'Tiden saknas eller är corrupt.',
                         'fp': _fingerprint(candidate['channel'],
                                            candidate['title'], 0)})
            continue
        if candidate['start'] < stamp or candidate['start'] > end:
            skipped += 1
            continue

        duplicate = next((other for other in active
                          if other['channel'].casefold() ==
                          candidate['channel'].casefold()
                          and other['title'].casefold() ==
                          candidate['title'].casefold()
                          and abs(other['start'] - candidate['start'])
                          <= GRACE_SECONDS), None)
        if duplicate is not None:
            verdict, reason = 'duplicate', 'Samma program finns redan i schemat.'
        else:
            clash = next((other for other in active
                          if overlaps(candidate, other)), None)
            if clash is not None:
                verdict, reason = 'conflict', ('Överlappar ' +
                                               (clash['title'] or
                                                clash['channel'] or 'okänt'))
            elif _matches_rule(candidate, rules):
                verdict, reason = 'rule', 'Matchar en aktiv auto-regel (ännu inte schemalagd).'
            else:
                verdict, reason = 'safe', 'Ledig tid — ingen känd krock.'
        rows.append({
            'channel': candidate['channel'], 'title': candidate['title'],
            'genre': candidate['genre'], 'start': candidate['start'],
            'stop': candidate['stop'], 'start_text': _shown(candidate['start']),
            'stop_text': _shown(candidate['stop']),
            'verdict': verdict, 'reason': _text(reason),
            'fp': _fingerprint(candidate['channel'], candidate['title'],
                               candidate['start'])})

    rows.sort(key=lambda r: (r['start'] is None, r['start'] or 0.0,
                             r['channel'], r['title']))
    rows = rows[:max(1, min(limit, MAX_ROWS))]
    return {'now': stamp, 'horizon_hours': hours, 'rows': rows,
            'pairs': conflict_pairs(scheduled),
            'slots': safe_slots(scheduled, stamp, hours),
            'examined': examined, 'skipped': skipped}


def summarize(report):
    report = report if isinstance(report, dict) else {}
    rows = report.get('rows') if isinstance(report.get('rows'), list) else []
    verdicts = {}
    for row in rows:
        if isinstance(row, dict):
            key = str(row.get('verdict') or 'unknown')
            verdicts[key] = verdicts.get(key, 0) + 1
    pairs = report.get('pairs') if isinstance(report.get('pairs'), list) else []
    slots = report.get('slots') if isinstance(report.get('slots'), list) else []
    return {'total': len(rows), 'verdicts': verdicts,
            'conflicts': len(pairs), 'safe_slots': len(slots)}


def format_report(report):
    """Read-only text; the preview never writes to the recording schedule."""
    report = report if isinstance(report, dict) else {}
    rows = report.get('rows') if isinstance(report.get('rows'), list) else []
    info = summarize(report)
    lines = ['🧪 APEX SCHEDULE LAB — torrkörning, inget skrivs',
             'Genererad: ' + time.strftime('%Y-%m-%d %H:%M:%S'),
             'Horizont: %d h · undersökta: %d · visade: %d' % (
                 int(report.get('horizon_hours') or 24),
                 int(report.get('examined') or 0), info['total']),
             'Krockar i schemat: %d · lediga luckor: %d' % (
                 info['conflicts'], info['safe_slots'])]
    for row in rows:
        if not isinstance(row, dict):
            continue
        lines.append('%s  %s · %s–%s  [%s]  %s · fp:%s' % (
            row.get('verdict', 'unknown'), _text(row.get('title'), 60),
            _text(row.get('start_text'), 16), _text(row.get('stop_text'), 16),
            _text(row.get('channel'), 40), _text(row.get('reason'), 70),
            _text(row.get('fp'), 16)))
    if not rows:
        lines.append(empty_state())
    pairs = report.get('pairs') if isinstance(report.get('pairs'), list) else []
    if pairs:
        lines.append('Befintliga krockar: ' + '; '.join(
            '%s ↔ %s (%s)' % (_text(p.get('a'), 40), _text(p.get('b'), 40),
                              _text(p.get('start'), 16))
            for p in pairs if isinstance(p, dict)))
    slots = report.get('slots') if isinstance(report.get('slots'), list) else []
    if slots:
        lines.append('Lediga luckor: ' + '; '.join(
            '%s–%s (%d min)' % (_text(s.get('start_text'), 16),
                                _text(s.get('stop_text'), 16),
                                int(s.get('minutes') or 0))
            for s in slots if isinstance(s, dict)))
    return safe_io.redact('\n'.join(lines))


def empty_state():
    return 'Inga EPG-kandidater i denna horizonsvy — torrkörningen är tom, inte blockerad.'


__all__ = ['ACTIVE', 'overlaps', 'conflict_pairs', 'safe_slots',
           'preview', 'summarize', 'format_report', 'empty_state']

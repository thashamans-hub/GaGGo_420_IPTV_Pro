"""APEX EPG Spectrum — non-mutating genre/rule coverage (V24).

Design contract:

* **Dry run only.** The caller supplies already loaded EPG, rule and schedule
  rows. Nothing is inserted, deleted or recorded.
* **No raw identity.** Channel keys may be URLs, so every channel becomes a
  one-way fingerprint. URL-like genres/titles are fingerprinted too.
* **Truthful coverage.** Unmatched genres and unplanned programs are reported
  explicitly; an empty rule table is not "full coverage" and an empty EPG is
  not "healthy".
* **Bounded and deterministic.** Equal input and ``now`` give equal output.
"""
import hashlib
import time
from collections import Counter
from datetime import datetime

import safe_io

MAX_PROGRAMS = 500
MAX_RULES = 100
MAX_SCHEDULED = 200
MAX_GENRES = 8
MAX_HOURS = 8
MAX_TEXT = 100
GRACE_SECONDS = 300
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


def _number(value, default=0.0):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if number != number or number in (float('inf'), float('-inf')):
        return default
    return number


def _text(value, limit=MAX_TEXT):
    return safe_io.redact(str(value if value is not None else '')).strip()[:limit]


def fingerprint(value):
    return hashlib.sha256(
        str(value or '').strip().casefold().encode('utf-8')).hexdigest()[:16]


def _safe_channel(value):
    text = str(value if value is not None else '')
    if '://' in text or '@' in text:
        return 'fp:' + fingerprint(text)
    return _text(text, 80)


def _safe_label(value, limit=MAX_TEXT):
    text = str(value if value is not None else '')
    if '://' in text or '@' in text:
        return 'fp:' + fingerprint(text)
    return _text(text, limit)


def _program(row):
    if isinstance(row, dict):
        channel = row.get('channel_key', row.get('channel'))
        title = row.get('title')
        genre = row.get('genre')
        start, stop = _stamp(row.get('start_ts', row.get('start'))), _stamp(
            row.get('stop_ts', row.get('stop')))
    elif isinstance(row, (tuple, list)) and len(row) >= 3:
        channel, start, stop = row[0], _stamp(row[1]), _stamp(row[2])
        title = row[3] if len(row) > 3 else ''
        genre = row[4] if len(row) > 4 else ''
    else:
        return None
    return {'channel': _safe_channel(channel), 'title': _safe_label(title),
            'genre': _safe_label(genre, 40) or 'okänt',
            'start': start, 'stop': stop}


def _rule(row):
    if isinstance(row, dict):
        if row.get('enabled') is False:
            return None
        channel, keyword, genre = row.get('channel'), row.get('keyword'), row.get('genre')
    elif isinstance(row, (tuple, list)) and len(row) >= 7:
        if not row[4]:
            return None
        channel, keyword, genre = row[1], row[2], row[6]
    else:
        return None
    raw = str(channel if channel is not None else '')
    fp_channel = ('fp:' + fingerprint(raw)) if (
        '://' in raw or '@' in raw) else ''
    return {'channel': _safe_label(channel, 80).casefold(),
            'fp_channel': fp_channel,
            'keyword': _safe_label(keyword, 80).casefold(),
            'genre': _safe_label(genre, 40).casefold()}


def _scheduled(row):
    if isinstance(row, dict):
        channel = row.get('channel_name', row.get('channel'))
        title = row.get('title')
        start, stop = _stamp(row.get('start_ts', row.get('start'))), _stamp(
            row.get('stop_ts', row.get('stop')))
        status = str(row.get('status') or '').strip().lower()
    elif isinstance(row, (tuple, list)) and len(row) >= 6:
        channel, title = row[1], row[2]
        start, stop = _stamp(row[3]), _stamp(row[4])
        status = str(row[5] or '').strip().lower()
    else:
        return None
    return {'channel': _safe_channel(channel), 'title': _safe_label(title),
            'start': start, 'stop': stop, 'status': status}


def matches_rule(program, rules):
    channel = str(program.get('channel') or '').casefold()
    title = str(program.get('title') or '').casefold()
    genre = str(program.get('genre') or '').casefold()
    for rule in rules:
        if rule['channel'] and rule['channel'] not in channel and \
                rule.get('fp_channel') != channel:
            continue
        if rule['keyword'] and rule['keyword'] not in title:
            continue
        if rule['genre'] and rule['genre'] not in genre:
            continue
        return True
    return False


def is_planned(program, scheduled):
    channel = str(program.get('channel') or '').casefold()
    title = str(program.get('title') or '').casefold()
    start = program.get('start')
    for item in scheduled:
        if item['status'] not in ACTIVE:
            continue
        if item['channel'].casefold() != channel or item['title'].casefold() != title:
            continue
        if start is not None and item['start'] is not None and \
                abs(item['start'] - start) <= GRACE_SECONDS:
            return True
    return False


def build(programs=None, rules=None, scheduled=None, now=None,
          horizon_hours=24):
    """Return a bounded, redacted EPG coverage report. No writes occur."""
    stamp = _stamp(now)
    if stamp is None:
        stamp = float(time.time())
    try:
        hours = int(horizon_hours)
    except (TypeError, ValueError, OverflowError):
        hours = 24
    hours = max(1, min(168, hours))
    end = stamp + hours * 3600.0

    rules = [rule for rule in (
        _rule(row) for row in (rules or ())[:MAX_RULES]) if rule]
    planned = [item for item in (
        _scheduled(row) for row in (scheduled or ())[:MAX_SCHEDULED]) if item]

    genres = {}
    hours_count = Counter()
    examined = 0
    invalid = 0
    skipped = 0
    for raw in (programs or ())[:MAX_PROGRAMS]:
        item = _program(raw)
        if item is None:
            continue
        examined += 1
        if None in (item['start'], item['stop']):
            invalid += 1
            continue
        if item['start'] < stamp or item['start'] > end:
            skipped += 1
            continue
        bucket = genres.setdefault(item['genre'], {
            'genre': item['genre'], 'programs': 0, 'minutes': 0,
            'rule_covered': 0, 'planned': 0, 'channels': set()})
        bucket['programs'] += 1
        bucket['minutes'] += int(min(max(item['stop'] - item['start'], 0.0),
                                     24 * 3600.0) / 60.0)
        bucket['channels'].add(item['channel'])
        try:
            hours_count[str(datetime.fromtimestamp(item['start']).hour)] += 1
        except (OSError, OverflowError, ValueError):
            hours_count['okänt'] += 1
        if matches_rule(item, rules):
            bucket['rule_covered'] += 1
        if is_planned(item, planned):
            bucket['planned'] += 1

    top = []
    for bucket in sorted(genres.values(), key=lambda b: (-b['programs'], b['genre'])):
        top.append({'genre': bucket['genre'], 'programs': bucket['programs'],
                    'minutes': bucket['minutes'],
                    'rule_covered': bucket['rule_covered'],
                    'planned': bucket['planned'],
                    'channels': len(bucket['channels'])})
    top = top[:MAX_GENRES]
    hour_rows = [{'hour': hour, 'programs': count} for hour, count in
                 sorted(hours_count.items(),
                        key=lambda kv: (-kv[1],
                                        int(kv[0]) if kv[0].isdigit() else 99))[:MAX_HOURS]]
    gaps = [b['genre'] for b in sorted(genres.values(),
                                      key=lambda b: (-b['programs'], b['genre']))
            if b['rule_covered'] == 0 and b['planned'] == 0][:MAX_GENRES]

    coverage = {
        'examined': examined, 'invalid': invalid, 'skipped': skipped,
        'in_window': sum(b['programs'] for b in genres.values()),
        'genres': len(genres), 'rules': len(rules),
        'rule_covered': sum(b['rule_covered'] for b in genres.values()),
        'planned': sum(b['planned'] for b in genres.values()),
        'unplanned': sum(b['programs'] - b['planned'] for b in genres.values()),
        'gaps': len(gaps),
    }
    caveat = []
    if len(programs or ()) >= MAX_PROGRAMS:
        caveat.append('EPG läses kapad till %d program.' % MAX_PROGRAMS)
    if invalid:
        caveat.append('%d program har ogiltig tid och räknas som okänt.' % invalid)
    return {'now': stamp, 'horizon_hours': hours, 'coverage': coverage,
            'genres': top, 'hours': hour_rows, 'gaps': gaps,
            'caveat': ' '.join(caveat)}


def summarize(report):
    report = report if isinstance(report, dict) else {}
    cov = report.get('coverage') if isinstance(report.get('coverage'), dict) else {}
    genres = report.get('genres') if isinstance(report.get('genres'), list) else []
    top = genres[0] if genres and isinstance(genres[0], dict) else {}
    return {'programs': int(cov.get('in_window') or 0),
            'genres': int(cov.get('genres') or 0),
            'rule_covered': int(cov.get('rule_covered') or 0),
            'planned': int(cov.get('planned') or 0),
            'unplanned': int(cov.get('unplanned') or 0),
            'gaps': int(cov.get('gaps') or 0),
            'top_genre': _text(top.get('genre'), 40) or None,
            'honest': True}


def format_report(report):
    report = report if isinstance(report, dict) else {}
    cov = report.get('coverage') if isinstance(report.get('coverage'), dict) else {}
    genres = report.get('genres') if isinstance(report.get('genres'), list) else []
    hours = report.get('hours') if isinstance(report.get('hours'), list) else []
    gaps = report.get('gaps') if isinstance(report.get('gaps'), list) else []
    lines = ['🌈 APEX EPG SPECTRUM — lokal täckning, inget skrivs',
             'Genererad: ' + time.strftime('%Y-%m-%d %H:%M:%S'),
             'Horizont: %d h · program i fönster %d · genrer %d · lästa %d' % (
                 int(report.get('horizon_hours') or 24),
                 int(cov.get('in_window') or 0), int(cov.get('genres') or 0),
                 int(cov.get('examined') or 0)),
             'Regler: %d · regelträffar %d · redan schemalagda %d · oplanerade %d' % (
                 int(cov.get('rules') or 0), int(cov.get('rule_covered') or 0),
                 int(cov.get('planned') or 0), int(cov.get('unplanned') or 0))]
    for row in genres:
        if not isinstance(row, dict):
            continue
        lines.append('%s · %d program · %d min · regler %d · schemalagt %d · kanaler %d' % (
            _text(row.get('genre'), 40), int(row.get('programs') or 0),
            int(row.get('minutes') or 0), int(row.get('rule_covered') or 0),
            int(row.get('planned') or 0), int(row.get('channels') or 0)))
    if not genres:
        lines.append(empty_state())
    if hours:
        lines.append('Timmars toppar: ' + ', '.join(
            '%s:00 (%d)' % (_text(h.get('hour'), 2), int(h.get('programs') or 0))
            for h in hours if isinstance(h, dict)))
    if gaps:
        lines.append('Oplanerade genrer: ' + ', '.join(
            _text(g, 40) for g in gaps))
    if report.get('caveat'):
        lines.append('Kapning: ' + _text(report.get('caveat'), 200))
    return safe_io.redact('\n'.join(lines))


def empty_state():
    return 'Inga EPG-program i denna horizont — täckningen är okänd, inte full.'


__all__ = ['fingerprint', 'matches_rule', 'is_planned', 'build',
           'summarize', 'format_report', 'empty_state']

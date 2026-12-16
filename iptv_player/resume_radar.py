"""APEX Resume Radar — honest local resume audit (V24).

Design contract:

* **Local only.** The caller supplies already loaded position and history rows.
  No network, no database, no file access, no Qt and no new dependency.
* **Never replays.** This module ranks saved progress; playback stays in the
  existing ``_play_with_resume()`` path and is never invoked here.
* **Identity is one-way.** A URL becomes a SHA-256 fingerprint before it can
  enter a result. URL-like titles are fingerprinted too, so no host can leak.
* **Truthful.** Missing/invalid duration, stale timestamps and orphaned entries
  stay explicit. Equal input and ``now`` give equal output.
"""
import hashlib
import time
from datetime import datetime

import safe_io

MAX_POSITIONS = 200
MAX_HISTORY = 500
MAX_SHOW = 8
MAX_TEXT = 100
STALE_DAYS = 30
COMPLETE_PCT = 95.0
MIN_PCT = 1.0
_MAX_TS = 4102444800.0
_STATUS_ORDER = {'invalid': 0, 'orphan': 1, 'stale': 2, 'complete': 3,
                 'ready': 4, 'early': 5}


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


def fingerprint(url):
    """Stable one-way identity; the URL itself is never retained."""
    return hashlib.sha256(
        str(url or '').strip().casefold().encode('utf-8')).hexdigest()[:16]


def _safe_title(value):
    text = str(value if value is not None else '')
    if '://' in text or '@' in text:
        return 'fp:' + fingerprint(text)
    return _text(text)


def _history_url(row):
    """History rows are (title, url, group, watched_at); positions use url first."""
    if isinstance(row, dict):
        return row.get('url', row.get('url_key'))
    if isinstance(row, (tuple, list)) and len(row) >= 2:
        return row[1]
    return None


def _position(row):
    if isinstance(row, dict):
        url = row.get('url_key', row.get('url'))
        title = row.get('title')
        pos = row.get('position_ms')
        dur = row.get('duration_ms')
        updated = row.get('updated_at', row.get('ts'))
    elif isinstance(row, (tuple, list)) and len(row) >= 2:
        url, title = row[0], row[1]
        pos = row[2] if len(row) > 2 else 0
        dur = row[3] if len(row) > 3 else 0
        updated = row[4] if len(row) > 4 else ''
    else:
        return None
    return {'fp': fingerprint(url), 'title': _safe_title(title),
            'pos': _number(pos), 'dur': _number(dur),
            'updated': _stamp(updated)}


def build(positions=None, history=None, now=None, stale_days=STALE_DAYS):
    """Return a bounded, redacted resume audit. Nothing is played or written."""
    stamp = _stamp(now)
    if stamp is None:
        stamp = float(time.time())
    try:
        days = int(stale_days)
    except (TypeError, ValueError, OverflowError):
        days = STALE_DAYS
    days = max(1, min(3650, days))
    fresh_cut = stamp - days * 86400.0

    known = set()
    for row in (history or ())[:MAX_HISTORY]:
        fp = fingerprint(_history_url(row))
        if fp:
            known.add(fp)

    by_fp = {}
    examined = 0
    invalid = 0
    for raw in (positions or ())[:MAX_POSITIONS]:
        item = _position(raw)
        if item is None:
            continue
        examined += 1
        pos, dur = item['pos'], item['dur']
        pct = None
        status = 'invalid'
        reason = 'Sparad position saknar giltig längd eller är omöjlig.'
        if dur > 0.0 and 0.0 <= pos <= dur:
            pct = round(100.0 * pos / dur, 1)
            invalid_row = False
            if item['fp'] not in known:
                status, reason = 'orphan', 'Ingen lokal visningshistorik för denna fingerprint.'
            elif item['updated'] is not None and item['updated'] < fresh_cut:
                status, reason = 'stale', 'Positionen är äldre än färskt fönster.'
            elif pct >= COMPLETE_PCT:
                status, reason = 'complete', 'Nästan eller helt avslutad.'
            elif pct >= MIN_PCT:
                status, reason = 'ready', 'Återupptagbar position med känd historik.'
            else:
                status, reason = 'early', 'Positionen är för kort för att vara meningsfull.'
        else:
            invalid_row = True
            invalid += 1
        existing = by_fp.get(item['fp'])
        recency = item['updated'] if item['updated'] is not None else -1.0
        old_recency = (existing['updated'] if existing and
                       existing['updated'] is not None else -1.0)
        if existing is None or recency >= old_recency:
            by_fp[item['fp']] = {
                'fp': item['fp'], 'title': item['title'], 'position_ms': int(pos),
                'duration_ms': int(dur), 'updated': item['updated'],
                'age_days': (round((stamp - item['updated']) / 86400.0, 1)
                             if item['updated'] is not None else None),
                'progress_pct': pct, 'status': status, 'reason': _text(reason),
                'invalid': invalid_row}

    rows = sorted(by_fp.values(), key=lambda r: (
        _STATUS_ORDER.get(r['status'], 9),
        -(r['progress_pct'] if r['progress_pct'] is not None else -1),
        -(r['updated'] if r['updated'] is not None else -1),
        r['fp']))
    coverage = {'positions': examined, 'unique': len(rows),
                'invalid': invalid, 'history_matched': sum(
                    1 for r in rows if r['fp'] in known)}
    for key in ('orphan', 'stale', 'complete', 'ready', 'early'):
        coverage[key] = sum(1 for r in rows if r['status'] == key)
    caveat = []
    if len(positions or ()) >= MAX_POSITIONS:
        caveat.append('Positioner läses kapade till %d rader.' % MAX_POSITIONS)
    if len(history or ()) >= MAX_HISTORY:
        caveat.append('Historiken läses kapad till %d rader.' % MAX_HISTORY)
    return {'now': stamp, 'stale_days': days,
            'rows': rows[:MAX_SHOW], 'total_rows': len(rows),
            'coverage': coverage, 'caveat': ' '.join(caveat)}


def summarize(report):
    report = report if isinstance(report, dict) else {}
    cov = report.get('coverage') if isinstance(report.get('coverage'), dict) else {}
    rows = report.get('rows') if isinstance(report.get('rows'), list) else []
    top = rows[0] if rows and isinstance(rows[0], dict) else {}
    return {'total': int(cov.get('unique') or 0),
            'ready': int(cov.get('ready') or 0),
            'stale': int(cov.get('stale') or 0),
            'orphan': int(cov.get('orphan') or 0),
            'invalid': int(cov.get('invalid') or 0),
            'top': _text(top.get('title'), 60) or None,
            'honest': True}


def format_report(report):
    report = report if isinstance(report, dict) else {}
    cov = report.get('coverage') if isinstance(report.get('coverage'), dict) else {}
    rows = report.get('rows') if isinstance(report.get('rows'), list) else []
    lines = ['🎯 APEX RESUME RADAR — lokal, redacterad, spelar inget',
             'Genererad: ' + time.strftime('%Y-%m-%d %H:%M:%S'),
             'Fönster: %d dagar · positioner %d · unika %d · visade %d' % (
                 int(report.get('stale_days') or 0),
                 int(cov.get('positions') or 0), int(cov.get('unique') or 0),
                 len(rows)),
             'Redo %d · gamla %d · orphana %d · ogiltiga %d · avslutade %d' % (
                 int(cov.get('ready') or 0), int(cov.get('stale') or 0),
                 int(cov.get('orphan') or 0), int(cov.get('invalid') or 0),
                 int(cov.get('complete') or 0))]
    for row in rows:
        if not isinstance(row, dict):
            continue
        pct = row.get('progress_pct')
        age = row.get('age_days')
        lines.append('%s  %s · %s%% · %s dagar · fp:%s · %s' % (
            _text(row.get('status'), 12), _text(row.get('title'), 60),
            (str(pct) if pct is not None else 'okänt'),
            (str(age) if age is not None else 'okänt'),
            _text(row.get('fp'), 16), _text(row.get('reason'), 70)))
    if not rows:
        lines.append(empty_state())
    if report.get('caveat'):
        lines.append('Kapning: ' + _text(report.get('caveat'), 200))
    return safe_io.redact('\n'.join(lines))


def empty_state():
    return 'Inga sparade positioner i denna vy — ingen resume kan lovas.'


__all__ = ['fingerprint', 'build', 'summarize', 'format_report', 'empty_state']

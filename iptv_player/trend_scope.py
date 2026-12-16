"""APEX Trend Scope — honest local period deltas (V23).

Design contract:

* **Local only.** The caller supplies already loaded activity, history, health
  and flow rows. No network, no database, no file access, no Qt, no dependency.
* **Never invents a trend.** ``stream_health`` stores cumulative counters, not
  a time series; this module reports coverage and staleness instead of
  manufacturing curves. A bucket with no rows stays ``None``/"okänt".
* **One redaction boundary.** Every label passes ``safe_io.redact()``. No URL,
  host or credential is ever part of the result.
* **Deterministic.** Equal input and ``now`` give equal output; ties break on
  the label itself.
"""
import time
from collections import Counter
from datetime import datetime

import safe_io

MAX_ACTIVITY = 2000
MAX_HISTORY = 500
MAX_HEALTH = 500
MAX_LABEL = 120
MAX_GROUPS = 6
MAX_HOURS = 6
KINDS = ('warn', 'error', 'info', 'ok', 'play', 'record', 'remote',
         'epg', 'catalog', 'system', 'backup', 'macro')
FLOW_KEYS = ('zaps', 'searches', 'commands', 'guide', 'health', 'fixes')
_MAX_TS = 4102444800.0


def _stamp(value):
    """A sane local epoch timestamp, or ``None``; never raises."""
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


def _text(value, limit=MAX_LABEL):
    return safe_io.redact(str(value if value is not None else '')).strip()[:limit]


def _activity(row):
    if isinstance(row, dict):
        stamp = _stamp(row.get('ts', row.get('time')))
        kind = str(row.get('kind') or '').strip().lower()
        message = row.get('message')
    elif isinstance(row, (tuple, list)) and len(row) >= 2:
        stamp = _stamp(row[0])
        kind = str(row[1] or '').strip().lower()
        message = row[2] if len(row) > 2 else ''
    else:
        return None
    if stamp is None or not kind:
        return None
    return {'ts': stamp, 'kind': _text(kind, 30).lower(),
            'message': _text(message)}


def _history(row):
    if isinstance(row, dict):
        stamp = _stamp(row.get('watched_at', row.get('ts')))
        title = row.get('title', row.get('name'))
        group = row.get('group_name')
    elif isinstance(row, (tuple, list)) and len(row) >= 3:
        stamp = _stamp(row[3] if len(row) > 3 else '')
        title, group = row[0], row[2]
    else:
        return None
    return {'ts': stamp, 'title': _text(title, 80),
            'group': _text(group, 60) or '(okänt)'}


def _health(row):
    if isinstance(row, dict):
        ok = _number(row.get('ok_count', row.get('ok')))
        fail = _number(row.get('fail_count', row.get('fail')))
        last_ok = _stamp(row.get('last_ok'))
        last_ms = _number(row.get('last_ms'), -1.0)
    elif isinstance(row, (tuple, list)) and len(row) >= 3:
        ok, fail = _number(row[1]), _number(row[2])
        last_ms = _number(row[3], -1.0) if len(row) > 3 else -1.0
        last_ok = _stamp(row[4] if len(row) > 4 else '')
    else:
        return None
    return {'ok': ok, 'fail': fail, 'last_ok': last_ok, 'last_ms': last_ms}


def _delta(current, previous):
    """Numeric delta, or ``None`` when neither period has any evidence."""
    if not current and not previous:
        return None
    return current - previous


def _bucket(rows, extractor, start, end, cap):
    counts = Counter()
    examined = 0
    unknown = 0
    for row in (rows or ())[:cap]:
        item = extractor(row)
        if item is None:
            continue
        examined += 1
        if item['ts'] is None:
            unknown += 1
            continue
        if start <= item['ts'] < end:
            counts['rows'] += 1
            if extractor is _activity:
                counts['kinds:' + item['kind']] += 1
                if item['kind'] in ('warn', 'error'):
                    counts[item['kind']] += 1
            else:
                counts['views'] += 1
                counts['hours:' + str(datetime.fromtimestamp(
                    item['ts']).hour)] += 1
                counts['group:' + item['group']] += 1
    return counts, examined, unknown


def _counts(counts):
    return {
        'activity': int(counts.get('rows', 0)),
        'views': int(counts.get('views', 0)),
        'warn': int(counts.get('warn', 0)),
        'error': int(counts.get('error', 0)),
        'kinds': {k.split(':', 1)[1]: int(v) for k, v in sorted(counts.items())
                  if k.startswith('kind:')},
        'groups': {k.split(':', 1)[1]: int(v) for k, v in sorted(counts.items())
                   if k.startswith('group:')},
        'hours': {k.split(':', 1)[1]: int(v) for k, v in sorted(counts.items())
                  if k.startswith('hours:')},
    }


def build(activity_rows=None, history_rows=None, health_rows=None,
          flow=None, now=None, days=7):
    """Return a bounded, redacted current-vs-previous report."""
    try:
        period = int(days)
    except (TypeError, ValueError, OverflowError):
        period = 7
    period = max(1, min(90, period))
    stamp = _stamp(now)
    if stamp is None:
        stamp = float(time.time())
    span = period * 86400.0
    current_start, previous_start = stamp - span, stamp - 2 * span

    activity = activity_rows or ()
    history = history_rows or ()
    health = health_rows or ()
    cur_a, seen_a, unknown_a = _bucket(
        activity, _activity, current_start, stamp, MAX_ACTIVITY)
    prev_a, _, _ = _bucket(
        activity, _activity, previous_start, current_start, MAX_ACTIVITY)
    cur_h, seen_h, unknown_h = _bucket(
        history, _history, current_start, stamp, MAX_HISTORY)
    prev_h, _, _ = _bucket(
        history, _history, previous_start, current_start, MAX_HISTORY)

    current, previous = _counts(cur_a), _counts(prev_a)
    current['views'] = int(cur_h.get('views', 0))
    current['groups'] = {k.split(':', 1)[1]: int(v)
                         for k, v in cur_h.items() if k.startswith('group:')}
    current['hours'] = {k.split(':', 1)[1]: int(v)
                        for k, v in cur_h.items() if k.startswith('hours:')}
    previous['views'] = int(prev_h.get('views', 0))

    delta = {
        'activity': _delta(current['activity'], previous['activity']),
        'views': _delta(current['views'], previous['views']),
        'warn': _delta(current['warn'], previous['warn']),
        'error': _delta(current['error'], previous['error']),
    }

    groups = sorted(current['groups'].items(), key=lambda kv: (-kv[1], kv[0]))
    hours = sorted(current['hours'].items(),
                   key=lambda kv: (-kv[1], int(kv[0]) if kv[0].isdigit() else 99))
    groups = [{'name': name, 'views': count} for name, count in groups[:MAX_GROUPS]]
    hours = [{'hour': hour, 'views': count} for hour, count in hours[:MAX_HOURS]]

    fresh_cut = stamp - span
    tested = fresh = stale = unknown = 0
    for row in health[:MAX_HEALTH]:
        item = _health(row)
        if item is None:
            continue
        if item['ok'] <= 0 and item['fail'] <= 0:
            continue
        tested += 1
        if item['last_ok'] is None:
            unknown += 1
        elif item['last_ok'] >= fresh_cut:
            fresh += 1
        else:
            stale += 1

    flow_data = flow if isinstance(flow, dict) else {}
    flow_counts = flow_data.get('counts')
    flow_rates = flow_data.get('rates')
    flow_counts = flow_counts if isinstance(flow_counts, dict) else {}
    flow_rates = flow_rates if isinstance(flow_rates, dict) else {}
    rates = {}
    for key in FLOW_KEYS:
        if key in flow_counts or key in flow_rates:
            rates[key] = {'count': int(_number(flow_counts.get(key))),
                          'rate': round(_number(flow_rates.get(key)), 3)}

    caveat = []
    if len(activity) >= MAX_ACTIVITY:
        caveat.append('Aktivitetsloggen läses kapad till %d rader.' % MAX_ACTIVITY)
    if len(history) >= MAX_HISTORY:
        caveat.append('Historiken läses kapad till %d vyer.' % MAX_HISTORY)
    if unknown_a or unknown_h:
        caveat.append('Rader utan giltig tid räknas som okänt, inte som noll.')

    return {
        'days': period, 'now': stamp,
        'current': current, 'previous': previous, 'delta': delta,
        'groups': groups, 'hours': hours,
        'coverage': {'tested': tested, 'fresh': fresh, 'stale': stale,
                     'unknown': unknown},
        'flow': rates, 'caveat': ' '.join(caveat),
        'examined': {'activity': seen_a, 'history': seen_h},
        'unknown': {'activity': unknown_a, 'history': unknown_h},
    }


def summarize(report):
    """Short headline view; ``None`` means there is no evidence."""
    report = report if isinstance(report, dict) else {}
    delta = report.get('delta') if isinstance(report.get('delta'), dict) else {}
    coverage = report.get('coverage') if isinstance(report.get('coverage'), dict) else {}
    groups = report.get('groups') if isinstance(report.get('groups'), list) else []
    top = groups[0] if groups and isinstance(groups[0], dict) else {}
    return {
        'warn_delta': delta.get('warn'),
        'views_delta': delta.get('views'),
        'tested': int(_number(coverage.get('tested'))),
        'stale': int(_number(coverage.get('stale'))),
        'top_group': _text(top.get('name'), 60) or None,
        'honest': True,
    }


def _signed(value):
    if value is None:
        return 'okänt'
    return ('+' if value > 0 else '') + str(int(value))


def format_report(report):
    """Read-only, redacted text; never contains a URL, host or credential."""
    report = report if isinstance(report, dict) else {}
    cur = report.get('current') if isinstance(report.get('current'), dict) else {}
    prev = report.get('previous') if isinstance(report.get('previous'), dict) else {}
    delta = report.get('delta') if isinstance(report.get('delta'), dict) else {}
    cov = report.get('coverage') if isinstance(report.get('coverage'), dict) else {}
    lines = ['📈 APEX TREND SCOPE — lokal, redacterad',
             'Genererad: ' + time.strftime('%Y-%m-%d %H:%M:%S'),
             'Period: %d dagar nu mot föregående %d dagar' % (
                 int(_number(report.get('days'), 7)),
                 int(_number(report.get('days'), 7))),
             'Aktivitet: %d nu / %d förr (Δ %s)' % (
                 int(_number(cur.get('activity'))),
                 int(_number(prev.get('activity'))),
                 _signed(delta.get('activity'))),
             'Varningar: %d nu / %d förr (Δ %s) · fel: %d / %d (Δ %s)' % (
                 int(_number(cur.get('warn'))), int(_number(prev.get('warn'))),
                 _signed(delta.get('warn')),
                 int(_number(cur.get('error'))), int(_number(prev.get('error'))),
                 _signed(delta.get('error'))),
             'Visningar: %d nu / %d förr (Δ %s)' % (
                 int(_number(cur.get('views'))), int(_number(prev.get('views'))),
                 _signed(delta.get('views')))]
    groups = report.get('groups') if isinstance(report.get('groups'), list) else []
    lines.append('Grupper: ' + (', '.join(
        '%s (%d)' % (_text(g.get('name'), 60), int(_number(g.get('views'))))
        for g in groups if isinstance(g, dict)) or 'okänt'))
    hours = report.get('hours') if isinstance(report.get('hours'), list) else []
    lines.append('Timmars toppar: ' + (', '.join(
        '%s:00 (%d)' % (_text(h.get('hour'), 2), int(_number(h.get('views'))))
        for h in hours if isinstance(h, dict)) or 'okänt'))
    lines.append('Hälsotäckning: testade %d · färska %d · gamla %d · okända %d' % (
        int(_number(cov.get('tested'))), int(_number(cov.get('fresh'))),
        int(_number(cov.get('stale'))), int(_number(cov.get('unknown')))))
    flow = report.get('flow') if isinstance(report.get('flow'), dict) else {}
    lines.append('Flöde: ' + (', '.join(
        '%s %d/%s/s' % (k, int(_number(v.get('count'))),
                        _number(v.get('rate')))
        for k, v in sorted(flow.items()) if isinstance(v, dict)) or 'okänt'))
    if report.get('caveat'):
        lines.append('Kapning: ' + _text(report.get('caveat'), 200))
    if (not int(_number(cur.get('activity'))) and
            not int(_number(prev.get('activity'))) and
            not int(_number(cur.get('views'))) and
            not int(_number(prev.get('views')))):
        lines.append(empty_state())
    return safe_io.redact('\n'.join(lines))


def empty_state():
    return 'Ingen lokal aktivitet eller historik i dessa perioder — okänt är inte friskt.'


__all__ = ['KINDS', 'build', 'summarize', 'format_report', 'empty_state']

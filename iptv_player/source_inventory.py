"""APEX Source Inventory — fingerprint-only local playlist rollup (V23).

Design contract:

* **Read-only.** The caller supplies already loaded rows. No database, no file
  access, no network, no Qt and no new dependency.
* **No URL, no host.** ``safe_io.redact()`` deliberately keeps host text in a
  redacted URL, so this module stores only one-way SHA-256 fingerprints and
  never returns a raw or merely redacted URL.
* **Truthful.** Missing backups, missing health and missing scan timestamps
  stay "unknown" counters; zero rows means an empty inventory, not a healthy
  playlist.
* **Bounded and deterministic.** Only the top groups and sources are shown;
  equal input gives equal order.
"""
import hashlib
import time
from datetime import datetime

import safe_io

MAX_GROUPS = 12
MAX_SOURCES = 6
MAX_TEXT = 120
SCAN_FRESH_DAYS = 7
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


def fingerprint(url):
    """Stable one-way identity; the URL itself is never retained."""
    return hashlib.sha256(
        str(url or '').strip().casefold().encode('utf-8')).hexdigest()[:16]


def _backup_count(value):
    if isinstance(value, (list, tuple, set)):
        return len(value)
    text = str(value or '').strip()
    if not text or text in ('[]', 'null', 'None'):
        return 0
    if ',' in text:
        return len([part for part in text.split(',') if part.strip()])
    return 1


def _channel(row):
    if isinstance(row, dict):
        name = row.get('name', row.get('title'))
        url = row.get('url')
        group = row.get('group_name')
        favorite = row.get('is_favorite')
        backups = row.get('backup_urls')
    elif isinstance(row, (tuple, list)) and len(row) >= 2:
        name = row[0]
        url = row[1]
        group = row[2] if len(row) > 2 else ''
        favorite = row[3] if len(row) > 3 else 0
        backups = row[4] if len(row) > 4 else ''
    else:
        return None
    return {'name': _text(name, 80), 'group': _text(group, 60) or '(okänt)',
            'fp': fingerprint(url), 'favorite': bool(favorite),
            'backups': _backup_count(backups)}


def _source(row):
    if isinstance(row, dict):
        ident, name, kind, enabled = (row.get('id'), row.get('name'),
                                      row.get('type'), row.get('enabled'))
    elif isinstance(row, (tuple, list)) and len(row) >= 3:
        ident, name, kind = row[0], row[1], row[2]
        enabled = row[3] if len(row) > 3 else True
    else:
        return None
    return {'id': _text(ident, 60) or '0',
            'name': _text(name, 80) or '(okänt)',
            'type': _text(kind, 40) or 'okänt', 'enabled': bool(enabled)}


def _counters():
    return {'channels': 0, 'favorites': 0, 'backups': 0, 'blocked': 0,
            'tested': 0, 'failing': 0, 'stale': 0, 'scanned': 0}


def rollup(channels=None, dead_urls=(), health_rows=(), scanned=(),
           media_sources=(), now=None):
    """Aggregate by group and one-way fingerprint; no raw URL survives."""
    stamp = _stamp(now)
    if stamp is None:
        stamp = float(time.time())
    fresh_cut = stamp - SCAN_FRESH_DAYS * 86400.0

    blocked = {fingerprint(url) for url in (dead_urls or ())}
    health = {}
    for row in (health_rows or ())[:5000]:
        if isinstance(row, dict):
            url = row.get('url')
            ok, fail = row.get('ok_count', row.get('ok')), row.get(
                'fail_count', row.get('fail'))
            last_ok = _stamp(row.get('last_ok'))
        elif isinstance(row, (tuple, list)) and len(row) >= 3:
            url, ok, fail = row[0], row[1], row[2]
            last_ok = _stamp(row[4]) if len(row) > 4 else None
        else:
            continue
        def count(value):
            try:
                number = float(value)
            except (TypeError, ValueError, OverflowError):
                return 0
            return int(number) if 0.0 <= number < 1e12 else 0

        health[fingerprint(url)] = {
            'ok': count(ok), 'fail': count(fail), 'last_ok': last_ok}
    scans = {}
    for row in (scanned or ())[:5000]:
        if isinstance(row, dict):
            url, when = row.get('url'), _stamp(row.get('scanned_at'))
        elif isinstance(row, (tuple, list)) and len(row) >= 2:
            url, when = row[0], _stamp(row[1])
        else:
            continue
        if url is None:
            continue
        fp = fingerprint(url)
        if when is not None and (fp not in scans or when > scans[fp]):
            scans[fp] = when

    groups = {}
    totals = _counters()
    fingerprints = set()
    examined = 0
    for raw in (channels or ()):
        item = _channel(raw)
        if item is None:
            continue
        examined += 1
        bucket = groups.setdefault(item['group'], _counters())
        fingerprints.add(item['fp'])
        for target in (bucket, totals):
            target['channels'] += 1
            target['favorites'] += 1 if item['favorite'] else 0
            target['backups'] += 1 if item['backups'] > 0 else 0
        state = health.get(item['fp'])
        if state is not None:
            for target in (bucket, totals):
                target['tested'] += 1
                target['failing'] += 1 if state['fail'] > 0 else 0
                target['stale'] += 1 if (
                    state['last_ok'] is not None and
                    state['last_ok'] < fresh_cut) else 0
        if item['fp'] in blocked:
            bucket['blocked'] += 1
            totals['blocked'] += 1
        if item['fp'] in scans and scans[item['fp']] >= fresh_cut:
            bucket['scanned'] += 1
            totals['scanned'] += 1

    top = [dict(name=name, **values) for name, values in
           sorted(groups.items(), key=lambda kv: (-kv[1]['channels'], kv[0]))[:MAX_GROUPS]]
    sources = [item for item in (_source(row) for row in (media_sources or ())[:200])
               if item]
    sources.sort(key=lambda s: (not s['enabled'], s['id'], s['name']))
    sources = sources[:MAX_SOURCES]

    channel_total = totals['channels']
    coverage = {
        'channels': channel_total,
        'groups': len(groups),
        'fingerprints': len(fingerprints),
        'backup_pct': round(100.0 * totals['backups'] / channel_total, 1)
        if channel_total else None,
        'blocked_pct': round(100.0 * totals['blocked'] / channel_total, 1)
        if channel_total else None,
        'tested': totals['tested'],
        'scanned': totals['scanned'],
        'media_sources': len(media_sources or ()),
    }
    return {'generated': time.strftime('%Y-%m-%d %H:%M:%S'),
            'totals': totals, 'coverage': coverage,
            'groups': top, 'sources': sources, 'examined': examined}


def summarize(report):
    report = report if isinstance(report, dict) else {}
    cov = report.get('coverage') if isinstance(report.get('coverage'), dict) else {}
    totals = report.get('totals') if isinstance(report.get('totals'), dict) else {}
    groups = report.get('groups') if isinstance(report.get('groups'), list) else []
    top = groups[0] if groups and isinstance(groups[0], dict) else {}
    return {
        'channels': int(cov.get('channels') or 0),
        'groups': int(cov.get('groups') or 0),
        'backed_up': int(totals.get('backups') or 0),
        'blocked': int(totals.get('blocked') or 0),
        'failing': int(totals.get('failing') or 0),
        'top_group': _text(top.get('name'), 60) or None,
        'honest': True,
    }


def format_report(report):
    """Read-only text. Only redacted names and fingerprints can appear here."""
    report = report if isinstance(report, dict) else {}
    totals = report.get('totals') if isinstance(report.get('totals'), dict) else {}
    cov = report.get('coverage') if isinstance(report.get('coverage'), dict) else {}
    lines = ['🗂 APEX SOURCE INVENTORY — lokal, fingerprint-only',
             'Genererad: ' + _text(report.get('generated'), 20),
             'Kanaler: %d · grupper: %d · unika fingerprints: %d · lästa rader: %d' % (
                 int(cov.get('channels') or 0), int(cov.get('groups') or 0),
                 int(cov.get('fingerprints') or 0), int(report.get('examined') or 0)),
             'Favoriter: %d · med backup: %d · blockerade: %d' % (
                 int(totals.get('favorites') or 0),
                 int(totals.get('backups') or 0),
                 int(totals.get('blocked') or 0)),
             'Testade: %d · failande: %d · gamla mätningar: %d · färska skanningar: %d' % (
                 int(totals.get('tested') or 0), int(totals.get('failing') or 0),
                 int(totals.get('stale') or 0), int(totals.get('scanned') or 0)),
             'Backup-täckning: %s · blockeringsgrad: %s' % (
                 ('%s%%' % cov['backup_pct']) if cov.get('backup_pct') is not None else 'okänt',
                 ('%s%%' % cov['blocked_pct']) if cov.get('blocked_pct') is not None else 'okänt')]
    groups = report.get('groups') if isinstance(report.get('groups'), list) else []
    for group in groups:
        if not isinstance(group, dict):
            continue
        lines.append('%s · kanaler %d · favoriter %d · backup %d · blockerade %d · '
                     'failande %d' % (
                         _text(group.get('name'), 60),
                         int(group.get('channels') or 0),
                         int(group.get('favorites') or 0),
                         int(group.get('backups') or 0),
                         int(group.get('blocked') or 0),
                         int(group.get('failing') or 0)))
    if not groups:
        lines.append(empty_state())
    sources = report.get('sources') if isinstance(report.get('sources'), list) else []
    if sources:
        lines.append('Lokala mediakällor: ' + ', '.join(
            '%s (%s, %s)' % (_text(s.get('name'), 40), _text(s.get('type'), 20),
                             'aktiv' if s.get('enabled') else 'pausad')
            for s in sources if isinstance(s, dict)))
    return safe_io.redact('\n'.join(lines))


def empty_state():
    return 'Ingen lokal spellista ännu — inventeringen är tom, inte frisk.'


__all__ = ['fingerprint', 'rollup', 'summarize', 'format_report', 'empty_state']

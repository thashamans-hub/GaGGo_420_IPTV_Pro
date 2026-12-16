"""Playlist Lens — lokala, redacterade playlist-snapshots och diffar (V14).

Designmål:

* **Inga nätverksanrop** och inga nya beroenden — allt läser lokal indata.
* **Inga råa URL:er på disk.** Endast en kort SHA256-fingeravtryck lagras.
* **En enda redaction-boundary** — all dynamisk text går via ``safe_io.redact()``.
* Begänsad storage: max 2 MiB per snapshot-fil och max 200 000 kanaler.

Snapshot-identiteten är en hash av normaliserat (namn, grupp). Matchning sker
i två steg: först på URL-fingeravtrycket (identifierar omdöpt/omgrupperad
kanal), sedan på identiteten (identifierar ändrad URL). Resultatet är en
läsbar diff med added/removed/renamed/moved/changed.
"""
import hashlib
import json
import os
import time

from safe_io import atomic_write, redact

VERSION = 1
MAX_IMPORT_BYTES = 2 * 1024 * 1024
MAX_ITEMS = 200000
MAX_LABEL = 120
MAX_NAME = 200
MAX_GROUP = 120


def _clean(value, limit):
    return redact(str(value if value is not None else ''))[:limit]


def _norm(value):
    return ' '.join(str(value or '').casefold().split())


def fingerprint(url):
    """Return a short, stable SHA256 fingerprint of a URL (never the URL)."""
    raw = str(url or '')
    if not raw:
        return ''
    return hashlib.sha256(raw.encode('utf-8', 'replace')).hexdigest()[:16]


def identity(name, group):
    """Stable identity from normalised name + group."""
    raw = _norm(name) + '|' + _norm(group)
    return hashlib.sha256(raw.encode('utf-8', 'replace')).hexdigest()[:16]


def _coerce(row):
    if isinstance(row, dict):
        name = row.get('name') or row.get('title') or ''
        url = row.get('url') or ''
        group = row.get('group') or row.get('group_name') or ''
    elif isinstance(row, (tuple, list)):
        name = row[0] if len(row) > 0 else ''
        url = row[1] if len(row) > 1 else ''
        group = row[2] if len(row) > 2 else ''
    else:
        return None
    if not str(name or '').strip() and not str(url or '').strip():
        return None
    return _clean(name, MAX_NAME), str(url or ''), _clean(group, MAX_GROUP)


def snapshot(channels, label=''):
    """Build a bounded snapshot. ``channels`` = (name, url, group) rows or dicts."""
    items, seen = [], set()
    for row in (channels or []):
        parsed = _coerce(row)
        if not parsed:
            continue
        name, url, group = parsed
        ident = identity(name, group)
        if ident in seen:
            continue
        seen.add(ident)
        items.append({'id': ident, 'name': name, 'group': group,
                      'fp': fingerprint(url)})
        if len(items) >= MAX_ITEMS:
            break
    items.sort(key=lambda item: item['id'])
    return {'v': VERSION, 'ts': int(time.time()),
            'label': _clean(label, MAX_LABEL), 'count': len(items),
            'items': items}


def validate(data):
    """Return a normalised snapshot dict, or ``None`` for bad input."""
    if not isinstance(data, dict) or data.get('v') != VERSION:
        return None
    items = data.get('items')
    if not isinstance(items, list) or len(items) > MAX_ITEMS:
        return None
    clean, seen = [], set()
    for row in items:
        if not isinstance(row, dict):
            continue
        ident = str(row.get('id') or '')[:64]
        if not ident or ident in seen:
            continue
        seen.add(ident)
        clean.append({'id': ident, 'name': _clean(row.get('name'), MAX_NAME),
                      'group': _clean(row.get('group'), MAX_GROUP),
                      'fp': str(row.get('fp') or '')[:16]})
    try:
        ts = int(data.get('ts') or 0)
    except (TypeError, ValueError):
        ts = 0
    return {'v': VERSION, 'ts': ts, 'label': _clean(data.get('label'), MAX_LABEL),
            'count': len(clean), 'items': clean}


def save(data, path):
    snap = validate(data)
    if snap is None:
        return False
    return bool(atomic_write(path, json.dumps(snap, ensure_ascii=False, indent=2)))


def load(path):
    try:
        if not os.path.isfile(path) or os.path.getsize(path) > MAX_IMPORT_BYTES:
            return None
        with open(path, 'r', encoding='utf-8') as fh:
            data = json.load(fh)
    except (OSError, ValueError, TypeError):
        return None
    return validate(data)


def diff(old, new):
    """Compare two snapshots; returns a bounded, redacted report or ``None``."""
    before, after = validate(old), validate(new)
    if before is None or after is None:
        return None
    oi = {item['id']: item for item in before['items']}
    ni = {item['id']: item for item in after['items']}
    used_old, used_new = set(), set()
    renamed, moved, changed = [], [], []

    # Pass 1 — same URL fingerprint: detects rename / group move.
    by_fp = {}
    for key, item in oi.items():
        if item['fp']:
            by_fp.setdefault(item['fp'], []).append(key)
    for key, item in ni.items():
        if not item['fp'] or item['fp'] not in by_fp:
            continue
        for old_key in by_fp[item['fp']]:
            if old_key in used_old:
                continue
            prev = oi[old_key]
            used_old.add(old_key)
            used_new.add(key)
            if _norm(prev['name']) != _norm(item['name']):
                renamed.append((prev, item))
            elif _norm(prev['group']) != _norm(item['group']):
                moved.append((prev, item))
            break

    # Pass 2 — same identity: detects a changed URL for the same channel.
    for key, item in ni.items():
        if key in used_new or key not in oi:
            continue
        prev = oi[key]
        used_old.add(key)
        used_new.add(key)
        if prev.get('fp') != item.get('fp'):
            changed.append((prev, item))

    added = [ni[key] for key in sorted(ni) if key not in used_new]
    removed = [oi[key] for key in sorted(oi) if key not in used_old]
    counts = {'added': len(added), 'removed': len(removed),
              'renamed': len(renamed), 'moved': len(moved),
              'changed': len(changed)}
    return {'old_ts': before['ts'], 'new_ts': after['ts'],
            'old_label': before['label'], 'new_label': after['label'],
            'old_count': before['count'], 'new_count': after['count'],
            'counts': counts, 'added': added, 'removed': removed,
            'renamed': renamed, 'moved': moved, 'changed': changed}


def compare_files(old_path, new_path):
    old, new = load(old_path), load(new_path)
    return diff(old, new) if old is not None and new is not None else None


def _stamp(ts):
    try:
        return time.strftime('%Y-%m-%d %H:%M', time.localtime(int(ts)))
    except (ValueError, TypeError, OSError):
        return '—'


def to_text(report):
    """Human-readable, fully redacted report."""
    if not report:
        return ''
    lines = ['🦎 PLAYLIST LENS — lokal diff (inga URL:er lagras)',
             f"Före : {_stamp(report['old_ts'])} — {redact(report['old_label'])}"
             f" ({report['old_count']} kanaler)",
             f"Efter: {_stamp(report['new_ts'])} — {redact(report['new_label'])}"
             f" ({report['new_count']} kanaler)", '']
    cs = report['counts']
    lines.append('SAMMANFATTNING: ' + ', '.join(
        f'{key}={value}' for key, value in cs.items()))
    lines.append('')
    groups = (
        ('TILLAGDA', report['added'], lambda i: i),
        ('BORTTAGNA', report['removed'], lambda i: i),
        ('OMDÖPTA', report['renamed'], lambda p: p[1]),
        ('FLYTTADE', report['moved'], lambda p: p[1]),
        ('ÄNDRADE URL', report['changed'], lambda p: p[1]),
    )
    for title, rows, pick in groups:
        if not rows:
            continue
        lines.append(f'{title} ({len(rows)}):')
        for row in rows[:100]:
            item = pick(row)
            lines.append(f"  • {redact(item.get('name', ''))} "
                         f"[{redact(item.get('group', ''))}] {item.get('id', '')}")
        if len(rows) > 100:
            lines.append(f'  … +{len(rows) - 100} till')
        lines.append('')
    return '\n'.join(lines)


def _cell(value):
    text = redact(value)
    if text[:1] in ('=', '+', '-', '@'):
        text = "'" + text
    return '"' + text.replace('"', '""') + '"'


def to_csv(report):
    """Export rows as CSV with formula-injection guard and redaction."""
    if not report:
        return ''
    rows = [['typ', 'id', 'namn', 'grupp', 'foere', 'efter']]
    for item in report['added']:
        rows.append(['added', item['id'], item['name'], item['group'], '', ''])
    for item in report['removed']:
        rows.append(['removed', item['id'], item['name'], item['group'], '', ''])
    for kind in ('renamed', 'moved', 'changed'):
        for prev, item in report[kind]:
            old = prev['name'] if kind == 'renamed' else (
                prev['group'] if kind == 'moved' else prev['fp'])
            new = item['name'] if kind == 'renamed' else (
                item['group'] if kind == 'moved' else item['fp'])
            rows.append([kind, item['id'], item['name'], item['group'], old, new])
    return '\r\n'.join(','.join(_cell(value) for value in row) for row in rows) + '\r\n'

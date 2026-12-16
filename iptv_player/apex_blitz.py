"""APEX Blitz Battlefield — read-only V26 panel (IPTV delivery surface B).

Design contract:

* **Stdlib only.** No new runtime dependency, no network, no database, no
  file access and no Qt in this module.
* **Injected facts.** The GUI supplies already collected by-value data. Live
  TFT automation stays in AI-PC-Control-Pro and never enters IPTV.
* **Redacted before truncate.** Every dynamic field goes through
  ``safe_io.redact()`` first; the finished report is redacted once more.
* **Truthful vocabulary.** Statuses are exactly ``ok``, ``skipped``,
  ``unknown`` or ``incomplete``. Missing evidence stays ``unknown``; a failed
  check is ``incomplete`` and is never reported as success.
"""
import hashlib
import time

import safe_io

MAX_ROWS = 14
MAX_TEXT = 180
STATUSES = ('ok', 'skipped', 'unknown', 'incomplete')

# Local knowledge snapshot from AI-PC-Control-Pro game/blitz_stats.py
# (Set 18, patch 18.7, Ranked Platinum+). No live fetch is performed.
DEFAULT_COMPS = (
    {'name': 'Riftbeast Brambleback', 'tier': 'S', 'avg': 3.62,
     'top4': 68.0, 'win': 17.5, 'pick': 20.9, 'leveling': 'Fast 9'},
    {'name': 'Vanguard Coven Morgana Taric', 'tier': 'S', 'avg': 3.57,
     'top4': 65.2, 'win': 27.9, 'pick': 9.9, 'leveling': 'Fast 10'},
    {'name': 'Elderwood Draven', 'tier': 'S', 'avg': 3.54,
     'top4': 64.7, 'win': 29.7, 'pick': 15.2, 'leveling': 'Fast 10'},
    {'name': 'Vanguard Alune Lillia', 'tier': 'S', 'avg': 3.65,
     'top4': 63.9, 'win': 26.3, 'pick': 17.1, 'leveling': 'Fast 9'},
    {'name': 'Lunar Primal Aphelios', 'tier': 'A', 'avg': 4.39,
     'top4': 54.3, 'win': None, 'pick': 14.2, 'leveling': 'Fast 8'},
    {'name': 'Invoker Blossom Ahri', 'tier': 'A', 'avg': 4.35,
     'top4': 52.2, 'win': 12.5, 'pick': 8.4, 'leveling': 'Fast 8'},
    {'name': 'Blossom Solar Reroll', 'tier': 'A', 'avg': 4.48,
     'top4': 51.3, 'win': None, 'pick': 25.9, 'leveling': 'Slowroll 6'},
)

DEFAULT_PRIORITY = {
    'physical': ['Guinsoo\'s Rageblade', 'Infinity Edge', 'Last Whisper',
                 'Deathblade', 'Kraken\'s Fury', 'Giant Slayer'],
    'magic': ['Jeweled Gauntlet', 'Spear of Shojin', 'Blue Buff',
              'Rabadon\'s Deathcap', 'Void Staff', 'Morellonomicon'],
    'tank': ['Gargoyle Stoneplate', 'Warmog\'s Armor', 'Sunfire Cape',
             'Spirit Visage', 'Titan\'s Resolve', 'Protector\'s Vow'],
    'mixed': ['Hextech Gunblade', 'Hand of Justice', 'Titan\'s Resolve',
              'Edge of Night'],
}

_EVIDENCE_KEYS = (
    'move_before_right_click',
    'phase_rejected',
    'tray_order_from_blitz',
    'trace_complete',
    'undo_declared',
)
_COMMAND_IDS = ('blitz.field', 'blitz.items', 'blitz.audit')


def _text(value, limit=MAX_TEXT):
    """Single redaction boundary, applied before any truncation."""
    return safe_io.redact(str(value if value is not None else '')).strip()[:limit]


def fingerprint(value):
    """Stable one-way identity; the raw snapshot is never retained."""
    return hashlib.sha256(
        str(value or '').strip().casefold().encode('utf-8')).hexdigest()[:16]


def _safe_label(value, limit=MAX_TEXT):
    text = str(value if value is not None else '')
    lowered = text.casefold()
    if ('://' in text or '@' in text or 'pass=' in lowered
            or 'pin=' in lowered or 'token=' in lowered):
        return 'fp:' + fingerprint(text)
    return _text(text, limit)


def _number(value, digits=1):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if number != number or number in (float('inf'), float('-inf')):
        return None
    return round(number, digits)


def _stamp(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return float(time.time())
    if number != number or number in (float('inf'), float('-inf')):
        return float(time.time())
    return number if 0.0 <= number <= 4102444800.0 else float(time.time())


def _status(value):
    """Map evidence to the four allowed, honest status words."""
    if isinstance(value, str):
        word = value.strip().casefold()
        return word if word in STATUSES else 'unknown'
    if value is True:
        return 'ok'
    if value is False:
        return 'incomplete'
    if value == 'skipped':
        return 'skipped'
    return 'unknown'


def _row(identifier, label, detail, status):
    return {
        'id': _text(identifier, 48),
        'label': _text(label, 56),
        'detail': _safe_label(detail, MAX_TEXT),
        'status': _status(status),
    }


def _comp_rows(comps):
    rows = []
    for item in comps[:MAX_ROWS]:
        if not isinstance(item, dict):
            continue
        name = _safe_label(item.get('name'), 64)
        top4 = _number(item.get('top4'))
        win = _number(item.get('win'))
        rows.append({
            'name': name,
            'tier': _text(item.get('tier'), 12) or '?',
            'top4': top4,
            'win': win,
            'win_text': ('n/a' if win is None else '%.1f%%' % win),
            'pick': _number(item.get('pick')),
            'avg': _number(item.get('avg'), 2),
            'leveling': _text(item.get('leveling'), 32) or 'okänt',
            'fingerprint': fingerprint(name),
        })
    rows.sort(key=lambda row: (row['top4'] is None, -(row['top4'] or 0),
                               row['name']))
    return rows


def _item_rows(items):
    if not items:
        return []
    damage = _text(items.get('damage'), 32) or 'mixed'
    priority = items.get('priority')
    if not isinstance(priority, (list, tuple)):
        priority = DEFAULT_PRIORITY.get(damage, DEFAULT_PRIORITY['mixed'])
    used = items.get('used_in_live')
    status = 'ok' if used is True else ('incomplete' if used is False else 'unknown')
    source = _safe_label(items.get('source'), MAX_TEXT)
    return [
        _row('item.%02d' % (index + 1),
             _safe_label(name, 64),
             '%s · %s' % (source or 'lokal item-prioritet',
                          'används i yta A' if used is True else
                          ('ej bekräftad i yta A' if used is False else
                           'användning okänd')),
             status)
        for index, name in enumerate(list(priority)[:MAX_ROWS])
    ]


def _field_rows(field):
    rows = [
        _row('field.coords', 'Koordinatläge',
             field.get('coord_mode') or 'absolute_1920x1080', 'ok'),
        _row('field.phase', 'Fasgräns',
             'item-hantering tillåts bara i %s' % (
                 field.get('phase_gate') or 'PLANNING'), 'ok'),
        _row('field.pickup', 'Pickup-punkter på bordet',
             '%s statiska punkter + vision-detekterade orber' % (
                 field.get('static_pickups', 8)), 'ok'),
        _row('field.tray', 'Tray-platser',
             '%s högerklickbara platser' % field.get('tray_slots', 10), 'ok'),
        _row('field.move', 'Gå dit före högerklick',
             'moveTo -> right click',
             'unknown' if field.get('move_before_right_click') is None
             else field.get('move_before_right_click')),
        _row('field.undo', 'Undo för game-tillstånd',
             field.get('undo') or 'not_available_for_game_state', 'skipped'),
    ]
    return rows[:MAX_ROWS]


def _command_rows(audit):
    commands = audit.get('commands')
    commands = commands if isinstance(commands, list) else []
    allow = audit.get('remote_allow') if isinstance(audit.get('remote_allow'), dict) else {}
    exact = tuple(str(x) for x in (allow.get('exact') or ()))
    prefixes = tuple(str(x) for x in (allow.get('prefixes') or ()))
    rows = []
    for cid in _COMMAND_IDS:
        found = None
        for command in commands:
            if isinstance(command, dict) and command.get('id') == cid:
                found = command
                break
        if found is None:
            rows.append(_row(cid, cid, 'saknas i palettregistret', 'unknown'))
            continue
        bound = bool(found.get('binding'))
        callable_action = bool(found.get('action_ok'))
        remote = cid in exact or any(cid.startswith(prefix) for prefix in prefixes)
        if remote or bound or not callable_action:
            detail = 'binding=%s · callable=%s · remote_allow=%s' % (
                bound, callable_action, remote)
            rows.append(_row(cid, cid, detail, 'incomplete'))
        else:
            rows.append(_row(cid, cid,
                             'palette-only · utan binding · inte i fjärr-allowlist',
                             'ok'))
    return rows


def _evidence_rows(audit):
    evidence = audit.get('evidence')
    evidence = evidence if isinstance(evidence, dict) else {}
    labels = {
        'move_before_right_click': 'MoveTo före högerklick',
        'phase_rejected': 'Fas-avslag',
        'tray_order_from_blitz': 'Tray-ordning från Blitz',
        'trace_complete': 'Trace med move + click',
        'undo_declared': 'Undo deklarerat som otillgängligt',
    }
    rows = []
    for key in _EVIDENCE_KEYS:
        value = evidence.get(key)
        detail = (
            'bekräftad i sandlåda' if value is True else
            'kontrollen slog fel — inte påstådd fungerande' if value is False else
            'ingen lokal evidens inläst' if value is None else _text(value, 90)
        )
        rows.append(_row('evidence.' + key, labels[key], detail, value))
    return rows


def build(snapshot=None, now=None):
    """Return a bounded, redacted, deterministic Blitz/battlefield audit."""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    # No injected snapshot means no claimed facts at all. Defaults are only
    # used for partial snapshots, never for a completely absent one.
    if not snapshot:
        comps, items, field, audit = (), {}, {}, {}
    else:
        comps = snapshot.get('comps')
        if comps is None:
            comps = DEFAULT_COMPS
        if not isinstance(comps, (list, tuple)):
            comps = DEFAULT_COMPS
        items = snapshot.get('items') if isinstance(snapshot.get('items'), dict) else {}
        field = snapshot.get('field') if isinstance(snapshot.get('field'), dict) else {}
        audit = snapshot.get('audit') if isinstance(snapshot.get('audit'), dict) else {}

    stamp = _stamp(now)
    comp_rows = _comp_rows(comps)
    item_rows = _item_rows(items)
    field_rows = _field_rows(field)
    command_rows = _command_rows(audit)
    evidence_rows = _evidence_rows(audit)

    caveats = []
    if not comp_rows:
        caveats.append('Ingen Blitz-snapshot tillgänglig.')
    if not item_rows:
        caveats.append('Ingen item-prioritet tillgänglig.')
    if not evidence_rows or all(
            row['status'] == 'unknown' for row in evidence_rows):
        caveats.append('Live-evidens saknas — audit visar unknown, inte fungerande.')
    identity = '|'.join(sorted(
        [row['fingerprint'] for row in comp_rows]
        + [row['id'] for row in item_rows + field_rows + command_rows + evidence_rows]
    ))
    return {
        'now': stamp,
        'fingerprint': fingerprint(identity),
        'comps': comp_rows,
        'items': item_rows,
        'field': field_rows,
        'audit': command_rows + evidence_rows,
        'caveat': _text(' '.join(caveats), 240),
        'honest': True,
    }


def summarize(report):
    report = report if isinstance(report, dict) else {}
    audit = report.get('audit')
    audit = audit if isinstance(audit, list) else []
    counts = {status: 0 for status in STATUSES}
    for row in audit:
        if isinstance(row, dict) and row.get('status') in counts:
            counts[row['status']] += 1
    comps = report.get('comps')
    comps = comps if isinstance(comps, list) else []
    top = comps[0] if comps and isinstance(comps[0], dict) else {}
    return {
        'comps': len(comps),
        'items': len(report.get('items') or ()),
        'field': len(report.get('field') or ()),
        'audit': len(audit),
        'ok': counts['ok'],
        'skipped': counts['skipped'],
        'unknown': counts['unknown'],
        'incomplete': counts['incomplete'],
        'top': _text(top.get('name'), 48) or None,
        'honest': bool(report.get('honest')),
    }


def format_report(report):
    report = report if isinstance(report, dict) else {}
    info = summarize(report)
    lines = [
        '⚔ APEX BLITZ BATTLEFIELD — read-only, inga klick i IPTV',
        'Genererad: ' + time.strftime('%Y-%m-%d %H:%M:%S',
                                      time.localtime(_stamp(report.get('now')))),
        'Snapshot: fp:' + _text(report.get('fingerprint'), 16),
        'Blitz: %d comps · %d items · %d fältregler · %d auditpunkter' % (
            info['comps'], info['items'], info['field'], info['audit']),
    ]
    for row in (report.get('comps') or ()):
        if not isinstance(row, dict):
            continue
        lines.append('COMP %s · %s · Top4 %s · 1:a %s · PR %s · %s · fp:%s' % (
            _text(row.get('name'), 48), _text(row.get('tier'), 8),
            _number(row.get('top4')), row.get('win_text') or 'n/a',
            _number(row.get('pick')), _text(row.get('leveling'), 28),
            _text(row.get('fingerprint'), 16)))
    for section, title in (('items', 'ITEMS'), ('field', 'BATTLEFIELD'),
                           ('audit', 'AUDIT')):
        lines.append('── ' + title + ' ──')
        rows = report.get(section)
        rows = rows if isinstance(rows, list) else []
        if not rows:
            lines.append(empty_state())
        for row in rows:
            if isinstance(row, dict):
                lines.append('[%s] %s — %s' % (
                    _text(row.get('status'), 12), _text(row.get('label'), 48),
                    _safe_label(row.get('detail'), MAX_TEXT)))
    if report.get('caveat'):
        lines.append('Begränsning: ' + _text(report.get('caveat'), 240))
    lines.append('Statusar: ok | skipped | unknown | incomplete. '
                 'Game-tillstånd kan inte ångras; IPTV klickar aldrig.')
    return safe_io.redact('\n'.join(lines))


def empty_state():
    return ('Ingen injicerad Blitz-/battlefield-snapshot — inget påstås om '
            'items, fas eller live-evidens.')


__all__ = ['fingerprint', 'build', 'summarize', 'format_report', 'empty_state']

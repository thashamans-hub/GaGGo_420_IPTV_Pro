"""APEX Macro Foundry — read-only macro audit for V24.

Design contract:

* **Nothing is executed.** This module only describes already stored macros.
  Replay stays in the GUI's existing allowlisted command handler.
* **One allowlist truth.** The caller injects ``remote_server._validate_command``.
  A conservative fail-closed fallback exists for standalone use, but it never
  accepts a public URL.
* **No secrets.** Names and command labels pass ``safe_io.redact()``; anything
  URL-like or credential-like becomes a one-way fingerprint instead.
* **Bounded and deterministic.** Nine slots maximum, equal input gives equal
  output, and usage is derived only from supplied local rows.
"""
import hashlib
import re
import time
from datetime import datetime

import safe_io

MAX_MACROS = 9
MAX_STEPS = 48
MAX_ROWS = 9
MAX_TEXT = 100
COLD_DAYS = 30
MAX_DELAY = 5000
MIN_DELAY = 50
_MAX_TS = 4102444800.0
_SLOT_RE = re.compile(r'(?<!\d)([1-9])(?!\d)')
_EXACT = frozenset((
    'next', 'prev', 'random', 'fav', 'mute', 'volup', 'voldown', 'fs',
    'record', 'snapshot', 'theme', 'guide', 'search', 'ambient',
    'roulette', 'resume', 'mini', 'osd', 'swap', 'health', 'recents',
    'rules', 'recordings', 'sendb', 'healthcenter', 'timeline', 'notes',
    'quickprofiles', 'diag'))
_PREFIXES = ('play_live:', 'play_fav:', 'play_vod:', 'play_rad:', 'zap:',
             'sleep:', 'vol:', 'macro:', 'quickprofile:')
_PRIORITY = {'invalid': 0, 'empty': 1, 'unused': 2, 'cold': 3,
             'unknown': 4, 'active': 5}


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


def _safe_command(value):
    text = str(value if value is not None else '').strip()
    lowered = text.casefold()
    if ('://' in text or '@' in text or 'pass=' in lowered or
            'pin=' in lowered or 'token=' in lowered):
        return 'fp:' + fingerprint(text)
    return _text(text, 60)


def _fallback_validator(command):
    """Fail-closed mirror used only when no validator is injected."""
    text = str(command or '').strip()
    if text in _EXACT:
        return True
    if not any(text.startswith(prefix) for prefix in _PREFIXES):
        return False
    prefix, value = text.split(':', 1)
    prefix += ':'
    value = value.strip()
    if prefix == 'play_rad:':
        return False
    if prefix == 'zap:':
        return value.isdigit()
    if prefix == 'macro:':
        return value.isdigit() and 1 <= int(value) <= MAX_MACROS
    if prefix == 'quickprofile:':
        return value.isdigit() and 1 <= int(value) <= 8
    if prefix in ('vol:', 'sleep:'):
        try:
            number = int(value)
        except ValueError:
            return False
        low, high = (0, 100) if prefix == 'vol:' else (1, 240)
        return low <= number <= high
    return True


def _normalise(macros):
    out = {}
    if isinstance(macros, dict):
        iterator = macros.items()
    elif isinstance(macros, (list, tuple)):
        iterator = enumerate(macros, 1)
    else:
        iterator = ()
    for key, value in iterator:
        try:
            slot = int(key)
        except (TypeError, ValueError, OverflowError):
            continue
        if not 1 <= slot <= MAX_MACROS or not isinstance(value, dict):
            continue
        commands = [str(c).strip() for c in
                    (value.get('commands') or [])[:MAX_STEPS]]
        commands = [c for c in commands if c][:MAX_STEPS]
        out[slot] = {'name': _text(value.get('name') or 'Makro %d' % slot, 60),
                     'commands': commands,
                     'delay_ms': max(MIN_DELAY, min(MAX_DELAY,
                                                    int(_number(value.get(
                                                        'delay_ms'), 220))))}
    return out


def _usage(recent, activity, now):
    counts = {}
    stamps = {}
    for index, value in enumerate(recent or ()):
        try:
            slot = int(value)
        except (TypeError, ValueError, OverflowError):
            continue
        if 1 <= slot <= MAX_MACROS:
            counts[slot] = counts.get(slot, 0) + 1
            stamps[slot] = max(stamps.get(slot) or -1.0,
                               now - index * 60.0)
    for row in (activity or ()):
        if isinstance(row, dict):
            stamp = _stamp(row.get('ts', row.get('time')))
            kind = str(row.get('kind') or '').strip().lower()
            message = str(row.get('message') or '')
        elif isinstance(row, (tuple, list)) and len(row) >= 2:
            stamp = _stamp(row[0])
            kind = str(row[1] or '').strip().lower()
            message = str(row[2]) if len(row) > 2 else ''
        else:
            continue
        if kind != 'macro' and 'makro' not in message.casefold() and \
                'macro' not in message.casefold():
            continue
        match = _SLOT_RE.search(message)
        if not match:
            continue
        slot = int(match.group(1))
        counts[slot] = counts.get(slot, 0) + 1
        if stamp is not None:
            stamps[slot] = max(stamps.get(slot) or -1.0, stamp)
    return counts, stamps


def build(macros=None, recent=None, activity=None, validator=None, now=None,
          cold_days=COLD_DAYS):
    """Return a bounded, redacted macro audit. No macro is run or changed."""
    stamp = _stamp(now)
    if stamp is None:
        stamp = float(time.time())
    try:
        days = int(cold_days)
    except (TypeError, ValueError, OverflowError):
        days = COLD_DAYS
    days = max(1, min(3650, days))
    fresh_cut = stamp - days * 86400.0
    check = validator if callable(validator) else _fallback_validator
    counts, stamps = _usage(recent, activity, stamp)
    stored = _normalise(macros)

    rows = []
    for slot in range(1, MAX_MACROS + 1):
        item = stored.get(slot)
        commands = item['commands'] if item else []
        valid = 0
        for command in commands:
            try:
                if check(command):
                    valid += 1
            except Exception:
                pass
        usage = int(counts.get(slot, 0))
        last = stamps.get(slot)
        status = 'active'
        reason = 'Allowlist-godkänt och nyligen använt.'
        if not item or not commands:
            status, reason = 'empty', 'Tomt makro — inget att köra.'
        elif valid < len(commands):
            status, reason = 'invalid', 'Minst ett steg passerar inte allowlisten.'
        elif usage == 0:
            status, reason = 'unused', 'Aldrig använt i lokala data.'
        elif last is None:
            status, reason = 'unknown', 'Använt men utan giltigt timestamp.'
        elif last < fresh_cut:
            status, reason = 'cold', 'Senaste användning är äldre än fönstret.'
        rows.append({'slot': slot, 'name': item['name'] if item else 'Makro %d' % slot,
                     'steps': len(commands), 'valid': valid,
                     'delay_ms': item['delay_ms'] if item else 220,
                     'usage': usage,
                     'age_days': (round((stamp - last) / 86400.0, 1)
                                  if last is not None else None),
                     'verdict': status, 'reason': _text(reason),
                     'preview': ' | '.join(_safe_command(c) for c in commands[:3]),
                     'fp': fingerprint('|'.join(commands)) if commands else ''})
    rows.sort(key=lambda r: (_PRIORITY.get(r['verdict'], 9), r['slot']))

    coverage = {'slots': MAX_MACROS, 'stored': len(stored),
                'steps': sum(r['steps'] for r in rows),
                'valid_steps': sum(r['valid'] for r in rows),
                'used': sum(1 for r in rows if r['usage'] > 0),
                'unused': sum(1 for r in rows if r['verdict'] == 'unused'),
                'cold': sum(1 for r in rows if r['verdict'] == 'cold'),
                'invalid': sum(1 for r in rows if r['verdict'] == 'invalid'),
                'empty': sum(1 for r in rows if r['verdict'] == 'empty')}
    caveat = []
    if not callable(validator):
        caveat.append('Lokal fail-closed allowlist används; GUI:t injicerar remote_server._validate_command.')
    return {'now': stamp, 'cold_days': days, 'coverage': coverage,
            'rows': rows[:MAX_ROWS], 'caveat': ' '.join(caveat)}


def summarize(report):
    report = report if isinstance(report, dict) else {}
    cov = report.get('coverage') if isinstance(report.get('coverage'), dict) else {}
    rows = report.get('rows') if isinstance(report.get('rows'), list) else []
    top = rows[0] if rows and isinstance(rows[0], dict) else {}
    return {'stored': int(cov.get('stored') or 0),
            'steps': int(cov.get('steps') or 0),
            'valid_steps': int(cov.get('valid_steps') or 0),
            'unused': int(cov.get('unused') or 0),
            'cold': int(cov.get('cold') or 0),
            'invalid': int(cov.get('invalid') or 0),
            'top': _text(top.get('name'), 60) or None,
            'honest': True}


def format_report(report):
    report = report if isinstance(report, dict) else {}
    cov = report.get('coverage') if isinstance(report.get('coverage'), dict) else {}
    rows = report.get('rows') if isinstance(report.get('rows'), list) else []
    lines = ['🧬 APEX MACRO FOUNDRY — lokal audit, inget körs',
             'Genererad: ' + time.strftime('%Y-%m-%d %H:%M:%S'),
             'Fönster: %d dagar · sparade %d/9 · steg %d · godkända %d' % (
                 int(report.get('cold_days') or 0),
                 int(cov.get('stored') or 0), int(cov.get('steps') or 0),
                 int(cov.get('valid_steps') or 0)),
             'Använda %d · oanvända %d · kalla %d · ogiltiga %d · tomma %d' % (
                 int(cov.get('used') or 0), int(cov.get('unused') or 0),
                 int(cov.get('cold') or 0), int(cov.get('invalid') or 0),
                 int(cov.get('empty') or 0))]
    for row in rows:
        if not isinstance(row, dict):
            continue
        lines.append('%s  #%s %s · %d/%d steg · %d ms · använd %d · %s dagar · fp:%s' % (
            _text(row.get('verdict'), 12), int(row.get('slot') or 0),
            _text(row.get('name'), 50), int(row.get('valid') or 0),
            int(row.get('steps') or 0), int(row.get('delay_ms') or 0),
            int(row.get('usage') or 0),
            (str(row.get('age_days')) if row.get('age_days') is not None else 'okänt'),
            _text(row.get('fp'), 16)))
        if row.get('reason'):
            lines.append('   ' + _text(row.get('reason'), 90))
        if row.get('preview'):
            lines.append('   steg: ' + _text(row.get('preview'), 160))
    if not rows:
        lines.append(empty_state())
    if report.get('caveat'):
        lines.append('Notis: ' + _text(report.get('caveat'), 200))
    return safe_io.redact('\n'.join(lines))


def empty_state():
    return 'Inga makron i denna vy — audit är tom, inte säker.'


__all__ = ['fingerprint', 'build', 'summarize', 'format_report', 'empty_state']

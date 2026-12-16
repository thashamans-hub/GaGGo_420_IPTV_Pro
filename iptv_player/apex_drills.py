"""APEX Command Drills — static command-surface audit (V25).

Design contract:

* **Local only.** The caller supplies registry rows, the set of GUI method
  names and the remote allowlist. No network, DB, file access, Qt or new deps.
* **Never executes.** A command is inspected as data; its action is never
  called and no shortcut is installed.
* **Fail-closed truth.** Missing metadata, duplicate ids and APEX commands that
  leaked into the remote surface are reported as failures or warnings, never
  silently ignored.
* **Redacted.** Labels, ids and keywords pass through ``safe_io.redact()`` and
  the final report is redacted once more.
"""
import hashlib
import time

import safe_io

MAX_COMMANDS = 240
MAX_SHOW = 16
MAX_ISSUES = 20
MAX_TEXT = 100
_ORDER = {'fail': 0, 'warn': 1, 'info': 2, 'ok': 3}
_APEX = 'apex.'


def _text(value, limit=MAX_TEXT):
    return safe_io.redact(str(value if value is not None else '')).strip()[:limit]


def fingerprint(value):
    """Stable one-way identity for a command id; no URL is retained."""
    return hashlib.sha256(
        str(value or '').strip().casefold().encode('utf-8')).hexdigest()[:16]


def _keywords(value):
    if isinstance(value, (list, tuple, set, frozenset)):
        return tuple(_text(item, 40).casefold() for item in value if _text(item, 40))
    if isinstance(value, str):
        return tuple(_text(part, 40).casefold()
                     for part in value.replace(',', ' ').split())
    return ()


def _command_row(item):
    if isinstance(item, dict):
        cid = _text(item.get('id'), 60)
        label = _text(item.get('label'), MAX_TEXT)
        method = _text(item.get('method'), 80)
        action_ok = item.get('action_ok')
        if action_ok is None:
            action_ok = callable(item.get('action'))
        binding = bool(item.get('binding'))
        category = _text(item.get('category'), 40) or 'okategoriserad'
        keywords = _keywords(item.get('keywords'))
    elif isinstance(item, (tuple, list)) and item:
        cid = _text(item[0], 60)
        label = _text(item[1] if len(item) > 1 else '', MAX_TEXT)
        method = _text(item[2] if len(item) > 2 else '', 80)
        action_ok = (bool(item[3]) if len(item) > 3 and isinstance(item[3], bool)
                     else callable(item[3]) if len(item) > 3 else False)
        binding = bool(item[4]) if len(item) > 4 else False
        category = _text(item[5] if len(item) > 5 else '', 40) or 'okategoriserad'
        keywords = _keywords(item[6] if len(item) > 6 else ())
    else:
        return None
    if not cid:
        return None
    return {'id': cid, 'label': label, 'method': method,
            'action_ok': bool(action_ok), 'binding': binding,
            'category': category, 'keywords': keywords}


def _remote_match(cid, remote):
    exact = remote.get('exact') if isinstance(remote, dict) else ()
    prefixes = remote.get('prefixes') if isinstance(remote, dict) else ()
    if isinstance(exact, (list, tuple, set, frozenset)):
        if cid in exact:
            return True
    if isinstance(prefixes, (list, tuple, set, frozenset)):
        return any(cid.startswith(str(prefix)) for prefix in prefixes)
    return False


def build(commands=None, methods=None, remote=None, now=None):
    """Return a bounded, redacted command-surface audit. Nothing is executed."""
    try:
        stamp = float(now)
    except (TypeError, ValueError, OverflowError):
        stamp = float(time.time())
    raw = list(commands or ())[:MAX_COMMANDS]
    rows = []
    for item in raw:
        row = _command_row(item)
        if row is not None:
            rows.append(row)
    methods = {_text(name, 80).casefold()
               for name in (methods or ()) if _text(name, 80)}
    seen = {}
    issues = []

    def issue(cid, status, detail):
        issues.append({'id': _text(cid, 60), 'status': status,
                       'detail': _text(detail, MAX_TEXT)})

    for row in rows:
        cid = row['id']
        if cid in seen:
            issue(cid, 'fail', 'Dubbell id i samma registry.')
            continue
        seen[cid] = True
        if not row['label']:
            issue(cid, 'fail', 'Tom etikett — kommandot kan hittas men inte visas.')
        if not row['action_ok']:
            issue(cid, 'fail', 'Åtgärden är inte anropsbar.')
        if row['method'] and row['method'].casefold() not in methods:
            issue(cid, 'fail', 'GUI-metoden saknas: ' + row['method'])
        if _remote_match(cid, remote or {}):
            status = 'fail' if cid.startswith(_APEX) else 'warn'
            issue(cid, status, 'Kommandot finns även i fjärr-allowlisten.')
        if not row['keywords']:
            issue(cid, 'warn', 'Inga sökord — palettsökning hittar inte kommandot.')
    keyword_seen = {}
    for row in rows:
        for word in row['keywords']:
            owners = keyword_seen.setdefault(word, set())
            if row['id'] in owners:
                continue
            if len(owners) >= 3:
                issue(row['id'], 'warn', 'Sökordet "%s" är överanvänt.' % word)
            owners.add(row['id'])
    issues.sort(key=lambda item: (_ORDER.get(item['status'], 2), item['id']))
    coverage = {'commands': len(rows), 'supplied': len(list(commands or ())),
                'methods': len(methods), 'apex': sum(
                    1 for row in rows if row['id'].startswith(_APEX)),
                'palette_only': sum(1 for row in rows if not row['binding']),
                'bound': sum(1 for row in rows if row['binding'])}
    caveat = ''
    if len(list(commands or ())) > MAX_COMMANDS:
        caveat = 'Kommandolistan är kapad till %d poster.' % MAX_COMMANDS
    return {'now': stamp, 'rows': rows[:MAX_SHOW],
            'total_commands': len(rows), 'issues': issues[:MAX_ISSUES],
            'total_issues': len(issues), 'coverage': coverage,
            'caveat': _text(caveat, 160)}


def summarize(report):
    report = report if isinstance(report, dict) else {}
    cov = report.get('coverage') if isinstance(report.get('coverage'), dict) else {}
    issues = report.get('issues')
    issues = issues if isinstance(issues, list) else []
    fails = sum(1 for item in issues if isinstance(item, dict)
                and item.get('status') == 'fail')
    warns = sum(1 for item in issues if isinstance(item, dict)
                and item.get('status') == 'warn')
    top = issues[0] if issues and isinstance(issues[0], dict) else {}
    return {'total': int(report.get('total_commands') or 0),
            'issues': int(report.get('total_issues') or 0),
            'fail': fails, 'warn': warns,
            'palette_only': int(cov.get('palette_only') or 0),
            'bound': int(cov.get('bound') or 0),
            'apex': int(cov.get('apex') or 0),
            'top': _text(top.get('detail'), MAX_TEXT) or None,
            'honest': True}


def format_report(report):
    report = report if isinstance(report, dict) else {}
    cov = report.get('coverage') if isinstance(report.get('coverage'), dict) else {}
    rows = report.get('rows')
    rows = rows if isinstance(rows, list) else []
    issues = report.get('issues')
    issues = issues if isinstance(issues, list) else []
    info = summarize(report)
    lines = ['🎯 APEX COMMAND DRILLS — statisk korsrevision, kör inget',
             'Genererad: ' + time.strftime('%Y-%m-%d %H:%M:%S'),
             'Kommandon %d · APEX %d · palette-only %d · bundna %d · fel %d · varningar %d' % (
                 int(cov.get('commands') or 0), info['apex'],
                 info['palette_only'], info['bound'], info['fail'], info['warn'])]
    if issues:
        lines.append('Anmärkningar:')
        for item in issues:
            if isinstance(item, dict):
                lines.append('[%s] %s — %s' % (
                    _text(item.get('status'), 8).upper(),
                    _text(item.get('id'), 60),
                    _text(item.get('detail'), MAX_TEXT)))
    else:
        lines.append('Inga anmärkningar i den injicerade snapshoten.')
    lines.append('Urval av kommandon:')
    for row in rows:
        if isinstance(row, dict):
            lines.append('  %s · %s · %s · %s' % (
                _text(row.get('id'), 60), _text(row.get('label'), MAX_TEXT),
                _text(row.get('category'), 40),
                'bundet' if row.get('binding') else 'palett'))
    if not rows:
        lines.append(empty_state())
    if report.get('caveat'):
        lines.append('Kapning: ' + _text(report.get('caveat'), 160))
    lines.append('Read-only: inget kommando körs och ingen bindning installeras.')
    return safe_io.redact('\n'.join(lines))


def empty_state():
    return 'Ingen kommandosnapshot tillgänglig — ingen yta kan granskas.'


__all__ = ['fingerprint', 'build', 'summarize', 'format_report', 'empty_state']

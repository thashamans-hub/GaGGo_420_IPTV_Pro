"""APEX Sentinel Pulse — honest local readiness preflight (V25).

Design contract:

* **Local only.** The caller supplies an already collected snapshot. No
  network, no database, no file access, no Qt and no new dependency.
* **Never changes anything.** Pulse explains the current audio/shutdown/
  consent state; it never mutes, plays, records, writes or restarts anything.
* **Truthful.** An unknown field stays unknown. A retry that is still armed is
  reported as armed, not as "sound works". Equal input and ``now`` give equal
  output.
* **Redacted.** Every text field passes through ``safe_io.redact()`` before it
  can enter a result, and the finished report is redacted once more.
"""
import hashlib
import time

import safe_io

MAX_DECKS = 4
MAX_CHECKS = 20
MAX_TEXT = 120
MAX_EVENTS = 40
_STATUS_ORDER = {'fail': 0, 'warn': 1, 'info': 2, 'ok': 3}


def _text(value, limit=MAX_TEXT):
    return safe_io.redact(str(value if value is not None else '')).strip()[:limit]


def fingerprint(value):
    """Stable one-way identity; a stream URL is never retained."""
    return hashlib.sha256(
        str(value or '').strip().casefold().encode('utf-8')).hexdigest()[:16]


def _flag(value, default=False):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value == value:
        return bool(value)
    text = str(value or '').strip().casefold()
    if text in ('true', 'yes', '1', 'on'):
        return True
    if text in ('false', 'no', '0', 'off', ''):
        return False
    return default


def _number(value, default=-1):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if number != number or number in (float('inf'), float('-inf')):
        return default
    return number


def _add(checks, cid, label, status, detail):
    checks.append({'id': _text(cid, 40), 'label': _text(label, 80),
                   'status': status if status in _STATUS_ORDER else 'info',
                   'detail': _text(detail, MAX_EVENTS * 3)})


def _deck_rows(snapshot, checks):
    decks = snapshot.get('decks')
    decks = decks if isinstance(decks, list) else []
    active = 0
    audible = 0
    details = []
    for item in decks[:MAX_DECKS]:
        if not isinstance(item, dict):
            continue
        name = _text(item.get('name') or item.get('id') or 'deck', 40) or 'deck'
        is_active = _flag(item.get('active'))
        playing = _flag(item.get('playing'))
        muted = _flag(item.get('mute_intent'))
        attempts = int(max(0, _number(item.get('attempts'), 0)))
        armed = _flag(item.get('timer_active'))
        volume = _number(item.get('volume'), -1)
        actual = _number(item.get('volume_actual'), -1)
        track = int(_number(item.get('track'), -1))
        ids = item.get('track_ids')
        ids = ids if isinstance(ids, (list, tuple)) else []
        if is_active:
            active += 1
            if not muted:
                audible += 1
            if not playing:
                _add(checks, 'audio.playing', '%s spelar inte' % name, 'warn',
                     'Aktiv deck har ingen bekräftad uppspelning.')
            if attempts >= 20:
                _add(checks, 'audio.retry', '%s retry uttömd' % name, 'fail',
                     '20 försök gjordes utan bekräftad ljudutgång.')
            elif armed:
                _add(checks, 'audio.retry', '%s retry armed' % name, 'info',
                     'Försök %d/20 väntar på libvlc-händelse.' % attempts)
            if volume >= 0 and actual >= 0 and abs(volume - actual) > 3:
                _add(checks, 'audio.volume', '%s volym avviker' % name, 'warn',
                     'Bad %s men libvlc läste %s.' % (int(volume), int(actual)))
            if isinstance(item.get('mute_actual'), (int, float)):
                want = 1 if muted else 0
                got = int(_number(item.get('mute_actual'), -1))
                if got >= 0 and got != want:
                    _add(checks, 'audio.mute', '%s mute avviker' % name, 'warn',
                         'Ville ha %d men libvlc läste %d.' % (want, got))
            if track < 0 and not ids:
                _add(checks, 'audio.track', '%s saknar ljudspår' % name, 'warn',
                     'Inget giltigt ljudspår är valt ännu.')
            if _flag(item.get('manual_track')):
                _add(checks, 'audio.manual', '%s manuellt spår' % name, 'info',
                     'Användarens spårval overrideas aldrig.')
            details.append('%s: vol %s/%s, mute %s, spår %s, försök %d' % (
                name, int(volume) if volume >= 0 else '?',
                int(actual) if actual >= 0 else '?',
                'ja' if muted else 'nej', track if track >= 0 else '?',
                attempts))
    if audible == 1:
        _add(checks, 'audio.deck', 'Exakt en hörbar deck', 'ok',
             ' '.join(details) or 'Ingen deck rapporterade detaljer.')
    elif audible == 0 and active:
        _add(checks, 'audio.deck', 'Ingen hörbar deck', 'fail',
             'Aktiv deck är mute:ad. ' + ' '.join(details))
    elif audible > 1:
        _add(checks, 'audio.deck', 'Flera hörbara decks', 'fail',
             '%d decks är omuterade samtidigt.' % audible)
    else:
        _add(checks, 'audio.deck', 'Ingen aktiv deck', 'info',
             'Inget objekt spelas just nu — tystnad är väntat.')
    return {'active': active, 'audible': audible, 'shown': len(details)}


def _shutdown_checks(snapshot, checks):
    vault = snapshot.get('vault')
    vault = vault if isinstance(vault, dict) else {}
    phase = _text(vault.get('shutdown_phase'), 40) or 'okänt'
    clean = vault.get('shutdown_clean')
    clean = clean if isinstance(clean, bool) else None
    if clean is True and phase.casefold() == 'clean':
        _add(checks, 'shutdown.state', 'Senaste avslut rent', 'ok',
             'shutdown_clean=True och phase=clean.')
    elif phase.casefold() in ('closing', 'incomplete', 'failed'):
        _add(checks, 'shutdown.state', 'Avslut markerat ofullständigt', 'warn',
             'phase=%s, clean=%s. Historiskt värde skrivs inte om.' % (
                 phase, 'ja' if clean else 'nej'))
    elif clean is False:
        _add(checks, 'shutdown.state', 'Avslut markerat ej rent', 'warn',
             'phase=%s, clean=false.' % phase)
    else:
        _add(checks, 'shutdown.state', 'Avslutstatus okänd', 'info',
             'Ingen giltig shutdown-data i lokal state.')
    budget = _number(snapshot.get('shutdown_budget'), -1)
    if budget >= 0:
        status = 'ok' if budget <= 2.5 else 'warn'
        _add(checks, 'shutdown.budget', 'Avslutsbudget', status,
             'Budget %.2f s mot maximalt 2,50 s.' % budget)
    if _flag(snapshot.get('shutting_down')):
        _add(checks, 'shutdown.phase', 'Stängning pågår', 'info',
             'Nya inspelningar blockeras under stängning.')
    return {'phase': phase, 'clean': clean}


def _other_checks(snapshot, checks):
    remote = snapshot.get('remote')
    remote = remote if isinstance(remote, dict) else {}
    if 'listening' in remote:
        listening = _flag(remote.get('listening'))
        bind = _text(remote.get('bind'), 60) or 'okänt'
        lan = _flag(remote.get('lan'))
        status = 'warn' if lan else 'info'
        _add(checks, 'remote.bind', 'Fjärrlyssnare', status,
             'listening=%s, bind=%s, LAN=%s. Tom PIN = no-auth.' % (
                 'ja' if listening else 'nej', bind, 'ja' if lan else 'nej'))
    db = snapshot.get('db')
    db = db if isinstance(db, dict) else {}
    if 'locked' in db:
        locked = _flag(db.get('locked'))
        _add(checks, 'db.lock', 'Databasåtkomst',
             'warn' if locked else 'ok',
             'Lås hålls av annan tråd.' if locked
             else 'Inget konkurrerande lås rapporterat.')
    consent = snapshot.get('consent')
    consent = consent if isinstance(consent, dict) else {}
    rules = int(max(0, _number(consent.get('active_rules'), 0)))
    granted = _flag(consent.get('consent_granted'))
    if rules:
        _add(checks, 'consent.rules', 'Inspelningsregler',
             'info' if granted else 'ok',
             '%d aktiva regler, samtycke %s. Utan tryck sker ingen REC.' % (
                 rules, 'givet' if granted else 'ej givet'))
    if _flag(consent.get('recording_active')):
        _add(checks, 'consent.recording', 'Inspelning pågår', 'info',
             'Manuell eller uttryckligen armerad inspelning.')


def build(snapshot=None, now=None):
    """Return a bounded, redacted readiness report. Nothing is changed."""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    try:
        stamp = float(now)
    except (TypeError, ValueError, OverflowError):
        stamp = float(time.time())
    checks = []
    audio = _deck_rows(snapshot, checks)
    shutdown = _shutdown_checks(snapshot, checks)
    _other_checks(snapshot, checks)
    checks.sort(key=lambda row: (_STATUS_ORDER.get(row['status'], 2),
                                 row['id'], row['label']))
    if len(snapshot.get('decks') or ()) > MAX_DECKS:
        caveat = 'Deck listan är kapad till %d poster.' % MAX_DECKS
    else:
        caveat = ''
    return {'now': stamp, 'checks': checks[:MAX_CHECKS],
            'total_checks': len(checks), 'audio': audio,
            'shutdown': shutdown, 'caveat': _text(caveat, 200)}


def summarize(report):
    report = report if isinstance(report, dict) else {}
    checks = report.get('checks')
    checks = checks if isinstance(checks, list) else []
    counts = {key: 0 for key in _STATUS_ORDER}
    for row in checks:
        if isinstance(row, dict) and row.get('status') in counts:
            counts[row['status']] += 1
    total = sum(counts.values())
    worst = next((row for row in checks
                  if isinstance(row, dict) and row.get('status') in ('fail', 'warn')),
                 None)
    score = None if not total else max(
        0, 100 - 22 * counts['fail'] - 8 * counts['warn'])
    return {'total': total, 'fail': counts['fail'], 'warn': counts['warn'],
            'info': counts['info'], 'ok': counts['ok'], 'score': score,
            'ready': total > 0 and counts['fail'] == 0,
            'top': _text(worst.get('label') if worst else '', 80) or None,
            'honest': True}


def format_report(report):
    report = report if isinstance(report, dict) else {}
    checks = report.get('checks')
    checks = checks if isinstance(checks, list) else []
    info = summarize(report)
    audio = report.get('audio') if isinstance(report.get('audio'), dict) else {}
    lines = ['💚 APEX SENTINEL PULSE — lokal preflight, ändrar ingenting',
             'Genererad: ' + time.strftime('%Y-%m-%d %H:%M:%S'),
             'Status: %s · fail %d · varning %d · info %d · ok %d · poäng %s' % (
                 'redo' if info['ready'] else 'uppmärksamhet',
                 info['fail'], info['warn'], info['info'], info['ok'],
                 str(info['score']) if info['score'] is not None else 'okänt'),
             'Ljud: %d aktiva / %d hörbara deck · visade %d' % (
                 int(audio.get('active') or 0), int(audio.get('audible') or 0),
                 int(audio.get('shown') or 0))]
    for row in checks:
        if not isinstance(row, dict):
            continue
        lines.append('[%s] %s — %s' % (
            _text(row.get('status'), 8).upper(),
            _text(row.get('label'), 80), _text(row.get('detail'), 300)))
    if not checks:
        lines.append(empty_state())
    if report.get('caveat'):
        lines.append('Kapning: ' + _text(report.get('caveat'), 200))
    lines.append('Read-only: ingen volym, mute, inspelning eller avslutning påverkas.')
    return safe_io.redact('\n'.join(lines))


def empty_state():
    return 'Ingen lokal status tillgänglig — pulse kan inte lova redhet.'


__all__ = ['fingerprint', 'build', 'summarize', 'format_report', 'empty_state']

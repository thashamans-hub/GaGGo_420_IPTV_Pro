"""APEX Channel Doctor — explainable local channel diagnosis (V22).

Design contract:

* **Local only.** It inspects only descriptors and counters the caller already
  holds. No network, no database writes, no file writes, no new dependency.
* **Never publishes a stream URL.** Messages name a scheme or a symptom, never
  the URL. Duplicate detection uses a one-way SHA-256 fingerprint.
* **One redaction boundary.** Every returned label/message goes through
  ``safe_io.redact()`` exactly like the rest of APEX PRO.
* **Truthful.** Missing counters stay ``unknown``; an absent EPG match is an
  informational note, never a fake failure.
"""
import hashlib

import safe_io

SCHEMES = ('http://', 'https://', 'udp://', 'rtmp://', 'rtmps://', 'file://')
MAX_TEXT = 180
MAX_EXAMPLES = 8

_SEVERITY_RANK = {'info': 0, 'warning': 1, 'critical': 2}
_PENALTY = {'info': 2, 'warning': 18, 'critical': 38}


def _text(value, limit=MAX_TEXT):
    return safe_io.redact(str(value if value is not None else '')).strip()[:limit]


def fingerprint(url):
    """One-way identity for duplicate detection; the URL itself is never kept."""
    return hashlib.sha256(
        str(url or '').strip().casefold().encode('utf-8')).hexdigest()


def _number(value, default=None):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _issue(code, severity, message, penalty=None):
    return {'code': str(code or '?'), 'severity': str(severity or 'info'),
            'message': _text(message),
            'penalty': int(penalty if penalty is not None
                           else _PENALTY.get(str(severity or 'info'), 0))}


def diagnose(channel, health=None, freeze=None, scope=None, epg=None):
    """Return a bounded, redacted diagnosis for one channel descriptor.

    ``health`` is an optional ``stream_health`` row, ``freeze`` a
    ``freeze_guard.decide()`` result, ``scope`` a ``signal_scope.summary()`` and
    ``epg`` a now/next string or ``False``. Every argument is optional; nothing
    is inferred from a missing counter.
    """
    channel = channel if isinstance(channel, dict) else {}
    name = _text(channel.get('name') or channel.get('title'), 80) or '(okänt namn)'
    group = _text(channel.get('group_name'), 60)
    raw_url = str(channel.get('url') or '')
    scheme = next((s[:-3] for s in SCHEMES
                   if raw_url.casefold().startswith(s)), '')
    issues = []
    advice = []

    if name.startswith('(okänt'):
        issues.append(_issue('name', 'warning', 'Kanalen saknar ett lokalt namn.'))

    if not scheme:
        issues.append(_issue('scheme', 'critical',
                             'Okänd URL-typ; endast http/https/udp/rtmp/rtmps/file stöds.'))
        advice.append('Kontrollera kanalens post i den lokala spellistan.')
    elif '@' in raw_url.split('?', 1)[0]:
        issues.append(_issue('credentials', 'warning',
                             'URL:en bär inloggning; öppna Inställningar för att granska.'))
        advice.append('Lagra aldrig användarnamn/lösenord i en delad spellista.')

    health = health if isinstance(health, dict) else {}
    failures = _number(health.get('fail_count'), 0.0) or 0.0
    if bool(health.get('blacklisted')):
        issues.append(_issue('blacklist', 'critical',
                             'Strömmen är svartlistad efter upprepade fel.'))
        advice.append('Testa en backup-URL eller ta bort posten med Ångra tillgängligt.')
    if failures >= 6:
        issues.append(_issue('failures', 'critical',
                             '%d registrerade fel — hög risk för avbrott.' % int(failures)))
    elif failures >= 3:
        issues.append(_issue('failures', 'warning',
                             '%d registrerade fel den senaste tiden.' % int(failures)))

    freeze = freeze if isinstance(freeze, dict) else {}
    decision = _text(freeze.get('action') or freeze.get('decision'), 40).casefold()
    if decision in ('failover', 'stalled', 'freeze'):
        issues.append(_issue('freeze', 'warning',
                             'Freeze Guard ser upprepade stillaståenden; failover är berättigad.'))
    elif decision and decision not in ('wait', 'ok', 'healthy', 'unknown', 'none'):
        issues.append(_issue('freeze', 'info', 'Freeze Guard rapporterar: ' + decision, 0))

    scope = scope if isinstance(scope, dict) else {}
    loss = _number(scope.get('drop_ratio', scope.get('loss_rate')))
    if loss is not None and loss >= 0:
        if loss > 0.20:
            issues.append(_issue('loss', 'critical',
                                 'Tappade ramar: %.1f%%.' % (loss * 100)))
        elif loss > 0.05:
            issues.append(_issue('loss', 'warning',
                                 'Tappade ramar: %.1f%%.' % (loss * 100)))
    kbps = _number(scope.get('bitrate_kbps'))
    bitrate = _number(scope.get('bitrate_mbps'))
    if kbps is not None:
        bitrate = kbps / 1000.0
    if bitrate is not None and 0 <= bitrate < 0.5:
        issues.append(_issue('bitrate', 'info',
                             'Mycket låg bitrate (%.2f Mbit/s).' % bitrate, 0))
    quality = _text(scope.get('quality'), 40).casefold()
    if not quality or quality == 'unknown':
        issues.append(_issue('scope', 'info',
                             'Ingen VLC-statistik ännu — okänt är inte friskt.', 0))

    epg_text = _text(epg, 120)
    if not epg_text:
        issues.append(_issue('epg', 'info', 'Ingen lokal EPG-träff för kanalen.', 0))

    # V22: an empty dict is not evidence. Calling "no counters" good 100/100
    # was a lie; only real local values may establish a healthy verdict.
    freeze_evidence = (str(freeze.get('state') or '').casefold() == 'healthy'
                       and _number(freeze.get('confidence'), 0.0) > 0.0)
    scope_evidence = (loss is not None or bitrate is not None
                      or bool(quality and quality != 'unknown'))
    health_evidence = bool(health) and any(
        key in health for key in ('fail_count', 'blacklisted', 'success_count'))
    evidence = health_evidence or freeze_evidence or scope_evidence or bool(epg_text)
    worst = max((_SEVERITY_RANK.get(i['severity'], 0) for i in issues), default=0)
    if worst == 2:
        verdict = 'critical'
    elif worst == 1:
        verdict = 'warning'
    elif evidence:
        verdict = 'good'
    else:
        verdict = 'unknown'
    score = 100 - sum(i['penalty'] for i in issues)
    score = max(0, min(100, int(score)))
    if verdict == 'unknown':
        score = 50

    return {
        'name': name,
        'group': group,
        'scheme': scheme or 'unknown',
        'score': score,
        'verdict': verdict,
        'issues': issues,
        'advice': [_text(a) for a in advice],
        'signals': {
            'health': bool(health), 'freeze': bool(freeze),
            'scope': bool(scope), 'epg': bool(epg_text),
        },
    }


def _sort_key(row):
    verdict = {'unknown': 3, 'good': 2, 'warning': 1, 'critical': 0}
    return (verdict.get(row.get('verdict'), 4), int(row.get('score') or 0),
            str(row.get('name') or '').casefold())


def triage(channels, limit=MAX_EXAMPLES):
    """Diagnose and rank the worst channels first; mark duplicate URLs."""
    size = max(0, min(int(limit or 0), 64))
    rows = []
    seen = {}
    for channel in channels or ():
        if len(rows) >= size:
            break
        if not isinstance(channel, dict):
            continue
        result = diagnose(channel, health=channel.get('health'),
                          freeze=channel.get('freeze'),
                          scope=channel.get('scope'), epg=channel.get('epg'))
        fp = fingerprint(channel.get('url'))
        if fp in seen:
            result['issues'].append(_issue(
                'duplicate', 'warning',
                'Samma URL finns redan under ett annat lokalt namn.'))
            seen[fp]['issues'].append(_issue(
                'duplicate', 'warning',
                'Samma URL finns redan under ett annat lokalt namn.'))
            for target in (seen[fp], result):
                target['score'] = max(0, target['score'] - _PENALTY['warning'])
                target['verdict'] = 'warning'
        else:
            seen[fp] = result
        rows.append(result)
    rows.sort(key=_sort_key)
    return rows[:size]


def summarize(results):
    counts = {}
    total_score = 0
    for row in results or ():
        if not isinstance(row, dict):
            continue
        verdict = str(row.get('verdict') or 'unknown')
        counts[verdict] = counts.get(verdict, 0) + 1
        total_score += int(_number(row.get('score'), 0.0))
    rows = [r for r in (results or ()) if isinstance(r, dict)]
    return {'total': len(rows), 'verdicts': counts,
            'average': int(total_score / len(rows)) if rows else 0,
            'worst': str(rows[0].get('name') or '?') if rows else ''}


def format_report(result):
    """One readable, fully redacted card for a single diagnosis."""
    result = result if isinstance(result, dict) else {}
    lines = ['🩺 %s · %d/100 · %s' % (
        result.get('name') or '(okänt namn)',
        int(result.get('score') or 0),
        _text(result.get('verdict'), 20).upper())]
    for issue in result.get('issues') or ():
        if isinstance(issue, dict):
            lines.append('  • [%s] %s' % (
                _text(issue.get('severity'), 16),
                _text(issue.get('message'))))
    for tip in result.get('advice') or ():
        lines.append('  → ' + _text(tip))
    if not result.get('issues'):
        lines.append('  • Inga lokala varningar — inga nätverkskontroller gjorda.')
    return safe_io.redact('\n'.join(lines))


def empty_state():
    return 'Inga kanaler att diagnostisera — lägg först in en lokal spellista.'


__all__ = ['SCHEMES', 'MAX_EXAMPLES', 'fingerprint', 'diagnose', 'triage',
           'summarize', 'format_report', 'empty_state']

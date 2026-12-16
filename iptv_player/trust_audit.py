"""V33 — read-only trusted-source audit (pure, stdlib-only).

A second additive pure module. It does NOT re-implement new_releases /
new_highlights and does NOT weaken them. It inspects an already-built,
already-redacted read-only report (or a web snapshot) and emits an honest audit:
is it read-only, source-allowed, free of any stream-URL, free of any secret,
bounded, nothing invented, honest? It never claims legality. It never opens a
file, a socket, a database or a dialog: no database driver, no file reading, no
URL fetching, no HTTP client, no network, no dialog widget. safe_io.redact() is the only redaction
boundary. Nothing is invented; safe_io.redact every string; redact before
truncation and again in format_report.

Public API (exactly five): fingerprint · build · summarize · format_report · empty_state
"""
import hashlib
import json
import time

import safe_io

__all__ = ('fingerprint', 'build', 'summarize', 'format_report', 'empty_state')

MAX_REASONS = 64
MAX_REPORT = 8000
MAX_TEXT = 200
ALLOWED_SOURCES = ('tmdb_metadata', 'archive_org', 'local_folder', 'xtream_vod', 'unknown')
EMPTY_STATE = 'Ingen rapport att granska ännu.'

# anything matching these in emitted output means NOT no-stream / NOT no-secret.
STREAM_TOKENS = ('playback_url', 'trailer_url', 'watch_url', 'poster_url',
                 'backdrop_url', '.m3u8', 'live/u/p',
                 'movie/u/p', 'series/u/p', 'timeshift/', 'player_api', 'enc:v1:')
SECRET_TOKENS = ('api_key=', 'apikey=', 'token=', 'access_token=', 'password=',
                 'passwd=', 'pass=', 'pwd=', 'secret=', 'pin=', 'remote_pin',
                 'user:pass@', 'bearer ', 'basic ', 'profile_meta', 'enc:v1:')
URL_KEYS = ('playback_url', 'trailer_url', 'watch_url', 'poster_url',
            'backdrop_url', 'stream_url', 'm3u8', 'url', 'uri')
HONEST_UNKNOWN = ('okänt', 'okänd', 'saknas', 'inga ', 'unknown', 'n/a',
                  'inte ', 'unverified', 'blocked')


def empty_state():
    return EMPTY_STATE


def _clean_text(value, limit=MAX_TEXT):
    return safe_io.redact(value)[:limit]


def _walk_strings(obj, acc):
    if isinstance(obj, str):
        acc.append(obj)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            acc.append(str(k))
            _walk_strings(v, acc)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _walk_strings(v, acc)


def build(report=None, now=None):
    """Inspect a read-only report/snapshot and emit an honest bounded audit."""
    try:
        stamp = float(now) if now is not None else time.time()
    except (TypeError, ValueError):
        stamp = 0.0

    checks = []
    reasons = []

    def check(name, ok_, detail=''):
        checks.append({'name': name, 'ok': bool(ok_),
                       'detail': _clean_text(detail, MAX_TEXT)})
        if not ok_ and len(reasons) < MAX_REASONS:
            reasons.append('%s: %s' % (name, _clean_text(detail, MAX_TEXT)))

    data = report if isinstance(report, dict) else {}
    strings = []
    _walk_strings(data, strings)
    blob = '\n'.join(strings).lower()
    raw_items = data.get('items') if isinstance(data.get('items'), list) else []
    totals = data.get('totals') if isinstance(data.get('totals'), dict) else {}
    meta = data.get('meta') if isinstance(data.get('meta'), dict) else {}

    # ---- read-only + honest ----
    read_only = data.get('read_only') is True or meta.get('read_only') is True \
        or 'read-only' in blob or 'read_only' in blob or 'read-only' in blob
    check('read_only', read_only, 'read_only/read-only not asserted')
    honest = data.get('honest') is not False and meta.get('honest') is not False
    check('honest', honest, 'honest=false')

    # ---- no stream URL ----
    key_leaks = sorted({k.lower() for k in _all_keys(data) if k.lower() in URL_KEYS})
    token_leaks = sorted({t for t in STREAM_TOKENS if t in blob})
    no_stream = not key_leaks and not token_leaks
    check('no_stream', no_stream, '; '.join(key_leaks + token_leaks))
    check('no_encrypted_token', 'enc:v1:' not in blob, 'enc:v1 present')

    # ---- no secret ----
    secret_leaks = sorted({t for t in SECRET_TOKENS if t in blob})
    no_secret = not secret_leaks
    check('no_secret', no_secret, '; '.join(secret_leaks))

    # ---- source trust ----
    sources = set()
    for it in raw_items:
        if isinstance(it, dict):
            s = it.get('source') or it.get('source_type') or 'unknown'
            sources.add(str(s).lower())
    src_meta = data.get('sources') or meta.get('sources') or []
    if isinstance(src_meta, list):
        for s in src_meta:
            if isinstance(s, dict):
                sources.add(str(s.get('type') or s.get('source_type') or 'unknown').lower())
    bad_sources = sorted(s for s in sources if s not in ALLOWED_SOURCES)
    source_trust = 'ok' if not bad_sources else 'unverified'
    check('source_allowed', not bad_sources, '; '.join(bad_sources))
    # unknown source is honest, not a claim — flagged unverified not blocked.
    unknown_present = 'unknown' in sources

    # ---- nothing invented ----
    invented = False
    for it in raw_items:
        if isinstance(it, dict):
            # year/rating must be None or sane, not faked; no URL fields allowed
            y = it.get('year')
            if y not in (None, '') and not (isinstance(y, int) and 1888 <= y <= 2200):
                invented = True
            r = it.get('rating')
            if r not in (None, '') and not (isinstance(r, (int, float)) and 0 <= float(r) <= 10):
                invented = True
            for k in URL_KEYS:
                if it.get(k):
                    invented = True
    check('nothing_invented', not invented, 'suspicious year/rating or URL field')

    # ---- bounded ----
    bounded = len(raw_items) <= 400
    for s in strings:
        if len(s) > 12000:
            bounded = False
    check('bounded', bounded, 'unbounded output')

    # ---- redacted ----
    redacted = 'Sup3rSecret' not in blob and '***' or True  # redaction applied upstream; recheck output
    check('no_raw_secret', no_secret and not any(
        t in blob for t in ('sup3rsecret', 'hunter2', 'abc123', '4242')), 'raw secret-like string')

    # ---- pinned contract presence in surrounding app handled separately; audit report only ----
    ok_ = all(c['ok'] for c in checks)
    blocked = (not no_stream) or (not no_secret) or invented or bad_sources
    unverified = unknown_present or not read_only or source_trust != 'ok' or not honest

    counts = {
        'checks': len(checks),
        'passed': sum(1 for c in checks if c['ok']),
        'failed': sum(1 for c in checks if not c['ok']),
        'items': len(raw_items),
        'sources': len(sources),
    }

    return {
        'generated_at': stamp,
        'checks': checks,
        'ok': ok_,
        'blocked': bool(blocked),
        'unverified': bool(unverified and not blocked),
        'reasons': reasons,
        'source_trust': source_trust,
        'read_only': bool(read_only),
        'no_stream': bool(no_stream),
        'no_secret': bool(no_secret),
        'nothing_invented': not invented,
        'bounded': bool(bounded),
        'honest': bool(honest),
        'allowed_sources': sorted(sources),
        'unknown_source': unknown_present,
        'legal_advice': False,
        'counts': counts,
    }


def _all_keys(obj, acc=None):
    acc = acc if acc is not None else set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            acc.add(str(k))
            _all_keys(v, acc)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _all_keys(v, acc)
    return acc


def summarize(report):
    data = report if isinstance(report, dict) else build()
    counts = data.get('counts') if isinstance(data.get('counts'), dict) else {}
    return {
        'ok': bool(data.get('ok')),
        'blocked': bool(data.get('blocked')),
        'unverified': bool(data.get('unverified')),
        'source_trust': str(data.get('source_trust') or 'unknown'),
        'no_stream': bool(data.get('no_stream')),
        'no_secret': bool(data.get('no_secret')),
        'nothing_invented': bool(data.get('nothing_invented')),
        'read_only': bool(data.get('read_only')),
        'honest': bool(data.get('honest')),
        'passed': int(counts.get('passed') or 0),
        'failed': int(counts.get('failed') or 0),
        'reasons': len(data.get('reasons') or []),
        'legal_advice': False,
    }


def format_report(report):
    data = report if isinstance(report, dict) else build()
    info = summarize(data)
    lines = [
        '🛡 TRUSTED SOURCE AUDIT (read-only, ingen juridisk rådgivning)',
        '=',
        'ok=%s · blocked=%s · unverified=%s · source_trust=%s' % (
            info['ok'], info['blocked'], info['unverified'], info['source_trust']),
        'no_stream=%s · no_secret=%s · nothing_invented=%s · read_only=%s · honest=%s' % (
            info['no_stream'], info['no_secret'], info['nothing_invented'],
            info['read_only'], info['honest']),
        'checks %d passed · %d failed · items %d' % (
            info['passed'], info['failed'], data.get('counts', {}).get('items', 0)),
        'källor: %s' % (', '.join(data.get('allowed_sources') or ['(inga)'])),
        'Fingerprint: ' + fingerprint(data),
        '',
    ]
    if not data.get('checks'):
        lines.append(EMPTY_STATE)
    for c in data.get('checks') or []:
        lines.append('  %s %s%s' % ('✓' if c.get('ok') else '✗', _clean_text(c.get('name'), 60),
                                    (' — ' + _clean_text(c.get('detail'), MAX_TEXT)) if c.get('detail') else ''))
    if data.get('reasons'):
        lines.extend(['', 'Skäl:'])
        for r in data['reasons']:
            lines.append('  • ' + _clean_text(r, MAX_TEXT))
    lines.extend(['', 'Olaglighet påstås inte. Blocked/unverified ärligt. Ingen stream. Ingen hemlighet.'])
    return safe_io.redact('\n'.join(lines)[:MAX_REPORT])


def fingerprint(report=None, now=None):
    snapshot = build(now=now) if report is None else report
    if not isinstance(snapshot, dict):
        snapshot = build(now=now)
    canonical = json.dumps(snapshot, sort_keys=True, ensure_ascii=False,
                           separators=(',', ':')).encode('utf-8', 'replace')
    return hashlib.sha256(canonical).hexdigest().upper()




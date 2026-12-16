"""APEX Zap Compass — local, explainable channel suggestions (V21).

Design contract:

* **Local only.** Reads rows the caller already loaded from ``watch_history``
  plus the in-memory channel list and an optional EPG lookup. No network, no
  file writes, no new dependency.
* **Never invents.** A suggestion must be backed by at least one real viewed
  item. With no history the result is an explicit empty list.
* **One redaction boundary.** Every returned label/descriptor passes through
  ``safe_io.redact()``; scores and timestamps carry no secrets.
* **Deterministic.** Equal input gives equal order; ties break on a casefolded
  name, so tests and UI never flicker.
"""
import math
import time
from datetime import datetime

import safe_io

HALFLIFE_HOURS = 6.0
MAX_LIMIT = 12
_EPG_BONUS = 0.25
_FREQUENCY_BONUS = 0.15
_MAX_FREQUENCY_BONUS = 0.75


def parse_ts(value):
    """Return a local epoch timestamp for DB text, epoch or ``None``.

    V22: an absurd stored value is rejected, not handed to datetime. A corrupt
    history row must never crash the suggestion dialog.
    """
    def sane(stamp):
        try:
            number = float(stamp)
        except (TypeError, ValueError, OverflowError):
            return None
        return number if 0.0 <= number <= 4102444800.0 else None

    if isinstance(value, (int, float)):
        return sane(value)
    text = str(value or '').strip()
    if not text:
        return None
    sane_epoch = sane(text)
    if sane_epoch is not None:
        return sane_epoch
    try:
        return sane(datetime.fromisoformat(text.replace('Z', '+00:00')).timestamp())
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _shown_ts(value):
    """Human timestamp for a stored value, or an explicit 'unknown'."""
    stamp = parse_ts(value)
    # A zero/None "last" means no known view time; do not present 1970 as fact.
    if not stamp:
        return 'okänt'
    try:
        return datetime.fromtimestamp(stamp).strftime('%Y-%m-%d %H:%M')
    except (OSError, OverflowError, ValueError):
        return 'okänt'


def identity(item):
    """Stable key for one history row or channel descriptor."""
    if not isinstance(item, dict):
        return ''
    url = str(item.get('url') or '').strip().lower()
    if url:
        return 'url:' + url.split('?', 1)[0]
    name = str(item.get('title') or item.get('name') or '').strip().casefold()
    group = str(item.get('group_name') or '').strip().casefold()
    return '|'.join(part for part in (name, group) if part)


def history_weights(rows, now=None):
    """Aggregate real views into ``{key: weight row}`` with recency decay.

    ``rows`` may be sqlite tuples ``(title, url, group_name, watched_at)`` or
    dicts. Malformed rows are skipped instead of guessing a value.
    """
    stamp = float(now if now is not None else time.time())
    weights = {}
    for row in rows or ():
        if isinstance(row, dict):
            item = row
        elif isinstance(row, (tuple, list)) and len(row) >= 3:
            item = {'title': row[0], 'url': row[1], 'group_name': row[2],
                    'watched_at': row[3] if len(row) > 3 else ''}
        else:
            continue
        key = identity(item)
        if not key:
            continue
        when = parse_ts(item.get('watched_at') or item.get('ts'))
        age_hours = max(0.0, (stamp - when) / 3600.0) if when else 24.0 * 30
        decay = 0.5 ** (age_hours / HALFLIFE_HOURS)
        entry = weights.setdefault(key, {
            'key': key, 'score': 0.0, 'hits': 0,
            'last': 0.0, 'name': '', 'url': '', 'group_name': '',
            # P18: display URL is redacted; the original stays private and
            # in-memory so credentialed Xtream URLs remain playable.
            '_raw_url': '',
        })
        entry['score'] += decay
        entry['hits'] += 1
        entry['last'] = max(entry['last'], when or 0.0)
        entry['name'] = str(item.get('title') or item.get('name') or entry['name'])
        entry['url'] = str(item.get('url') or entry['url'])
        entry['_raw_url'] = str(item.get('url') or entry['_raw_url'])
        entry['group_name'] = str(item.get('group_name') or entry['group_name'])
    for entry in weights.values():
        entry['score'] += min(_MAX_FREQUENCY_BONUS,
                              _FREQUENCY_BONUS * math.sqrt(entry['hits']))
        raw = entry.pop('_raw_url', '')
        entry['name'] = safe_io.redact(entry['name'])[:160]
        entry['group_name'] = safe_io.redact(entry['group_name'])[:80]
        entry['url'] = safe_io.redact(entry['url'])[:400]
        entry['_play_url'] = raw if raw and raw != entry['url'] else entry['url']
    return weights


def suggest(history_rows, channels=None, epg_rows=None, limit=6, now=None):
    """Return up to ``limit`` explained, redacted suggestions.

    ``epg_rows`` is an optional ``{channel_name: now_next_text}`` mapping from
    ``epg_resolver.batched()``; it can only *boost* a channel that already has
    a real view behind it.
    """
    size = max(0, min(int(limit or 0), MAX_LIMIT))
    if not size:
        return []
    weights = history_weights(history_rows, now=now)
    if not weights:
        return []
    epg = epg_rows if isinstance(epg_rows, dict) else {}
    seen = set()
    candidates = []
    for channel in channels or ():
        if not isinstance(channel, dict):
            continue
        key = identity(channel)
        entry = weights.get(key)
        if not entry or key in seen:
            continue
        seen.add(key)
        name = str(channel.get('name') or entry['name'] or '').strip()
        if not name:
            continue
        score = float(entry['score'])
        reason = '%d visningar · senast %s' % (
            entry['hits'], _shown_ts(entry.get('last')))
        kind = 'history'
        now_next = str(epg.get(name) or '').strip()
        if now_next:
            score += _EPG_BONUS
            kind = 'history+epg'
            reason += ' · nu: ' + now_next[:90]
        candidates.append({
            'name': safe_io.redact(name)[:160],
            'url': safe_io.redact(str(channel.get('url') or entry['url']))[:400],
            'group_name': safe_io.redact(
                str(channel.get('group_name') or entry['group_name']))[:80],
            'backup_urls': [safe_io.redact(str(u))[:400]
                            for u in (channel.get('backup_urls') or [])[:4]],
            # P18: private, never rendered/exported; playback only.
            '_play_url': str(channel.get('url') or entry.get('_play_url')
                             or entry['url']),
            'score': round(score, 4),
            'kind': kind,
            'reason': safe_io.redact(reason)[:240],
        })
    # Channels can disappear from a playlist; history alone is still useful if
    # it carries a direct URL the player can open.
    if len(candidates) < size:
        for entry in sorted(weights.values(), key=lambda row: -row['score']):
            if entry['key'] in seen or not entry['url']:
                continue
            if len(candidates) >= size:
                break
            seen.add(entry['key'])
            candidates.append({
                'name': entry['name'] or 'Återuppta',
                'url': entry['url'],
                'group_name': entry['group_name'],
                'backup_urls': [],
                '_play_url': entry.get('_play_url') or entry['url'],
                'score': round(float(entry['score']), 4),
                'kind': 'history',
                'reason': '%d visningar · kanalen finns inte i listan' % entry['hits'],
            })
    candidates.sort(key=lambda row: (-row['score'], row['name'].casefold()))
    return candidates[:size]


def summarize(items):
    """Small, truthful summary for the dialog footer."""
    rows = [row for row in (items or []) if isinstance(row, dict)]
    counts = {}
    for row in rows:
        kind = row.get('kind', '?')
        counts[kind] = counts.get(kind, 0) + 1
    return {'total': len(rows), 'kinds': counts,
            'top': rows[0]['name'] if rows else ''}


def payload(item):
    """Convert one suggestion into a plain playback descriptor."""
    if not isinstance(item, dict) or not str(item.get('url') or '').strip():
        return {}
    # P18: the redacted ``url`` is for display only. The private key is used
    # exclusively here and is never rendered, logged or exported.
    play_url = str(item.get('_play_url') or item.get('url') or '')
    return {
        'name': str(item.get('name') or ''),
        'url': play_url,
        'group_name': str(item.get('group_name') or ''),
        'backup_urls': list(item.get('backup_urls') or []),
    }


def empty_state():
    """The honest message when no local history exists."""
    return 'Ingen lokal historik ännu — kompassen föreslår inget på gissning.'


__all__ = ['HALFLIFE_HOURS', 'MAX_LIMIT', 'parse_ts', 'identity',
           'history_weights', 'suggest', 'summarize', 'payload', 'empty_state']

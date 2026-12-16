"""V17 — samlad, lokal now/next-resolver för GaGGo 420 IPTV Pro.

V16 hade fem separata anrop till ``epg.get_now_next()`` (OSD, statusrad,
fjärr-/state-cache, programkort och sökresultat). Varje anrop skannade XMLTV-
indexet på nytt, och ``_update_remote_state_cache`` hade dessutom en egen
wall-clock-throttling med tre separata attribut.

Den här modulen samlar allt i en enda kortlivad TTL-cache via
:mod:`local_cache`:

* samma kanal ger högst en XMLTV-sökning per TTL-fönster, oavsett anropare;
* ``invalidate()`` kallas direkt efter en EPG-synk så guiden aldrig blir gammal;
* all utdata passerar ``safe_io.redact()`` — samma enda redactionsgräns som
  resten av appen;
* inga nätverksanrop, inga filer, inga nya beroenden.

Modulen är GUI-fri och kan testas utan Qt.
"""
import local_cache
import safe_io

VERSION = 1
TTL = 12.0
MAX_NAME = 160
PREFIX = 'v17:nownext:'


def _key(channel):
    name = safe_io.redact(str(channel or '')).strip()[:MAX_NAME]
    return name, PREFIX + name.casefold()


def _call(manager, name):
    try:
        return safe_io.redact(str(manager.get_now_next(name) or '')).strip()
    except Exception:
        # V21: an XMLTV/DB failure is not a now/next value. ``None`` keeps it
        # out of the cache so the next paint can try again immediately.
        return None


def now_next(manager, channel='', ttl=TTL):
    """Return the cached now/next text for ``channel`` (always a string)."""
    name, key = _key(channel)
    if not name or manager is None:
        return ''
    return str(local_cache.get(key, ttl, lambda: _call(manager, name)) or '')


def batched(manager, channels=(), ttl=TTL):
    """Resolve many channels in one pass; returns ``{name: text}``.

    Only channels that are actually requested are looked up; repeated names
    share the same cache entry. Useful for OSD lists and exports.
    """
    out = {}
    seen = set()
    for channel in channels or ():
        name, _key_value = _key(channel)
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        out[name] = now_next(manager, name, ttl)
    return out


def invalidate(channel=None):
    """Drop one channel's entry, or every now/next entry after an EPG sync."""
    if channel is None:
        return local_cache.invalidate(PREFIX)
    _name, key = _key(channel)
    return local_cache.invalidate(key) if key else 0


__all__ = ['VERSION', 'TTL', 'now_next', 'batched', 'invalidate']

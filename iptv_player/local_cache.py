"""Liten, lokal TTL-cache för GaGGo 420 IPTV Pro (V16).

Designkontrakt:

* Endast minne och standardbiblioteket — inga nätverksanrop, inga filer, inga
  nya beroenden.
* Alla värden kopieras ytligt vid inläsning och utläsning, så en anropare kan
  aldrig mutera ett cacheat värde för någon annan.
* ``get()`` anropar aldrig factory:n oftare än en gång per TTL-fönster per nyckel.
  Ett undantag i factory:n caches inte.
* ``invalidate()`` kan rensa allt eller ett nyckelprefix. ``stats()`` används av
  Health Center för redacterad, lokal diagnostik.
* V20: varje nyckel har en generation. En factory som pågick när invalidate()
  höjde generationen får returnera sitt färska värde till anroparen men får inte
  skriva tillbaka det i cachen.
"""
import copy
import threading
import time

MAX_ITEMS = 256
DEFAULT_TTL = 1.0

_LOCK = threading.RLock()
_ENTRIES = {}
_INFLIGHT = {}
_GENERATIONS = {}
_HITS = 0
_MISSES = 0


def _copy(value):
    """Defensive copy for dict/list payloads; immutable scalars pass through."""
    try:
        return copy.deepcopy(value)
    except Exception:
        return value


def get(key, ttl=DEFAULT_TTL, factory=None):
    """Return ``factory()`` cached for ``ttl`` seconds under ``key``.

    V19: exactly one thread computes a missing key per TTL window. Other
    threads wait for that result instead of repeating the same XMLTV scan,
    and the TTL starts *after* the work is finished, not before it.
    """
    global _HITS, _MISSES
    key = str(key or '')
    if not key or factory is None:
        return factory() if callable(factory) else None
    ttl = max(0.0, float(ttl))
    generation = 0
    while True:
        with _LOCK:
            entry = _ENTRIES.get(key)
            if entry is not None and time.monotonic() - entry[0] < ttl:
                _HITS += 1
                return _copy(entry[1])
            inflight = _INFLIGHT.get(key)
            owner = inflight is None
            if owner:
                inflight = threading.Event()
                _INFLIGHT[key] = inflight
                _MISSES += 1
                # V20: capture the generation before the (possibly slow)
                # factory runs. invalidate() can move it while we work.
                generation = _GENERATIONS.get(key, 0)
        if not owner:
            # V20: even KeyboardInterrupt/SystemExit now set the event, so a
            # waiter can never be left blocked after an aborted factory.
            inflight.wait()
            continue
        success = False
        value = None
        try:
            value = factory()
            success = True
        finally:
            with _LOCK:
                if (success and value is not None
                        and _GENERATIONS.get(key, generation) == generation):
                    # V21: a failed lookup (None) is never cached as a fact;
                    # V20: a stale generation is never committed.
                    if len(_ENTRIES) >= MAX_ITEMS and key not in _ENTRIES:
                        oldest = min(_ENTRIES, key=lambda item: _ENTRIES[item][0])
                        _ENTRIES.pop(oldest, None)
                    _ENTRIES[key] = (time.monotonic(), _copy(value))
                _INFLIGHT.pop(key, None)
                if key not in _ENTRIES and key not in _INFLIGHT:
                    # V21: generations are bounded, just like entries.
                    _GENERATIONS.pop(key, None)
                inflight.set()
        return _copy(value)


def put(key, value, ttl=DEFAULT_TTL):
    """Store an already-computed value; useful after a mutation invalidates."""
    key = str(key or '')
    if not key:
        return False
    with _LOCK:
        if len(_ENTRIES) >= MAX_ITEMS and key not in _ENTRIES:
            oldest = min(_ENTRIES, key=lambda item: _ENTRIES[item][0])
            _ENTRIES.pop(oldest, None)
        _ENTRIES[key] = (time.monotonic(), _copy(value))
        # B17: an explicit write invalidates any older in-flight factory so it
        # cannot commit a stale result over this fresh value.
        _GENERATIONS[key] = _GENERATIONS.get(key, 0) + 1
    return True


def invalidate(prefix=None):
    """Drop one exact key, or every key starting with ``prefix``."""
    global _ENTRIES
    with _LOCK:
        if prefix is None:
            count = len(_ENTRIES)
            for key in set(_ENTRIES) | set(_INFLIGHT) | set(_GENERATIONS):
                if key in _INFLIGHT:
                    _GENERATIONS[key] = _GENERATIONS.get(key, 0) + 1
                else:
                    _GENERATIONS.pop(key, None)
            _ENTRIES = {}
            return count
        text = str(prefix)
        candidates = set(_ENTRIES) | set(_INFLIGHT) | set(_GENERATIONS)
        keys = [key for key in candidates if key == text or key.startswith(text)]
        count = 0
        for key in keys:
            if key in _ENTRIES:
                _ENTRIES.pop(key, None)
                count += 1
            if key in _INFLIGHT:
                _GENERATIONS[key] = _GENERATIONS.get(key, 0) + 1
            else:
                _GENERATIONS.pop(key, None)
        return count


def stats():
    """Return bounded, non-secret cache counters."""
    with _LOCK:
        return {
            'entries': len(_ENTRIES),
            'hits': int(_HITS),
            'misses': int(_MISSES),
            'max_items': int(MAX_ITEMS),
        }

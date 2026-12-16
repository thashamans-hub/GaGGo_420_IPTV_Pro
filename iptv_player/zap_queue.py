"""APEX Zap Queue — local, undoable "up next" list (V22).

Design contract:

* **In memory only.** No database schema, no file writes, no network, no new
  dependency. The GUI owns the queue and pushes undo closures around every
  destructive edit.
* **Playable payloads only.** An item must have a name and a locally valid URL
  scheme. A one-way fingerprint prevents silent duplicates.
* **One redaction boundary.** All labels, reasons and URLs pass through
  ``safe_io.redact()``; ``payload()`` returns the same shape as
  ``zap_compass.payload()`` so playback uses the guarded resume path.
"""
import hashlib
from collections import OrderedDict

import safe_io

MAX_ITEMS = 50
_PRIVATE_MEMORY = 200
SCHEMES = ('http://', 'https://', 'udp://', 'rtmp://', 'rtmps://', 'file://')
_FIELDS = ('name', 'url', 'group_name', 'source', 'reason')


def _text(value, limit=160):
    return safe_io.redact(str(value if value is not None else '')).strip()[:limit]


def fingerprint(url):
    return hashlib.sha256(
        str(url or '').strip().casefold().encode('utf-8')).hexdigest()


def valid_url(url):
    lower = str(url or '').strip().casefold()
    return any(lower.startswith(scheme) for scheme in SCHEMES)


def _safe_fp(value):
    text = str(value or '').strip().lower()
    if len(text) == 64 and all(c in '0123456789abcdef' for c in text):
        return text
    return ''


def private_url(item):
    """Playable original URL, kept out of every public descriptor."""
    if not isinstance(item, dict):
        return ''
    raw = str(item.get('_play_url') or item.get('url') or '').strip()
    return raw if valid_url(raw) else ''


def sanitize(item, source='manual'):
    """Return a bounded redacted descriptor, or ``{}`` when not playable.

    The private credentialed URL is deliberately NOT part of the returned row.
    It lives only in :class:`ZapQueue._private`, keyed by the one-way fingerprint.
    """
    if not isinstance(item, dict):
        return {}
    url = str(item.get('url') or '').strip()
    if not valid_url(url):
        return {}
    name = _text(item.get('name') or item.get('title'), 120)
    if not name:
        return {}
    # A restored row already carries the fingerprint of the ORIGINAL URL; keep
    # it so the private lookup survives undo/redo and dedupe stays one-way.
    fp = _safe_fp(item.get('fp')) or fingerprint(url)
    return {
        'name': name,
        'url': safe_io.redact(url)[:400],
        'group_name': _text(item.get('group_name'), 80),
        'source': _text(item.get('source') or source, 40) or 'manual',
        'reason': _text(item.get('reason'), 200),
        'fp': fp,
    }


class ZapQueue(object):
    """Small bounded queue with explicit, undo-friendly mutations.

    Public rows never contain the playable credentialed URL. It is held in a
    bounded, in-memory-only LRU keyed by the one-way fingerprint, so undo/redo
    can restore a playable item without ever exposing the secret.
    """

    def __init__(self, max_items=MAX_ITEMS):
        self.max_items = max(1, int(max_items))
        self._items = []
        self._private = OrderedDict()

    def _remember(self, fp, url):
        if not fp or not url:
            return
        self._private.pop(fp, None)
        self._private[fp] = url
        # V22: never evict a fingerprint that is still in the queue. Removed
        # entries are the only safe candidates; active ones must stay playable
        # even after hundreds of add/remove undo cycles.
        while len(self._private) > _PRIVATE_MEMORY:
            active = {row.get('fp') for row in self._items}
            victim = next((key for key in self._private if key not in active), None)
            if victim is None:
                break
            self._private.pop(victim, None)

    def snapshot(self):
        return [dict(row) for row in self._items]

    def entries(self):
        return self.snapshot()

    def add(self, item, source='manual'):
        row = sanitize(item, source=source)
        if not row or len(self._items) >= self.max_items:
            return False
        if any(existing.get('fp') == row['fp'] for existing in self._items):
            return False
        self._remember(row['fp'], private_url(item) or row['url'])
        self._items.append(row)
        return True

    def extend(self, items, source='compass'):
        added = 0
        for item in items or ():
            if self.add(item, source=source):
                added += 1
        return added

    def remove(self, index):
        try:
            index = int(index)
        except (TypeError, ValueError):
            return None
        if index < 0 or index >= len(self._items):
            return None
        return self._items.pop(index)

    def move(self, index, delta):
        try:
            index, delta = int(index), int(delta)
        except (TypeError, ValueError):
            return False
        target = index + (1 if delta > 0 else -1 if delta < 0 else 0)
        if target < 0 or index < 0 or target >= len(self._items):
            return False
        self._items[index], self._items[target] = (
            self._items[target], self._items[index])
        return True

    def clear(self):
        previous = self.snapshot()
        self._items = []
        return previous

    def restore(self, items):
        if not isinstance(items, list):
            return False
        clean = []
        seen = set()
        for item in items[:self.max_items]:
            row = sanitize(item, source=item.get('source') if isinstance(item, dict)
                           else 'manual')
            if not row or row['fp'] in seen:
                continue
            seen.add(row['fp'])
            play = (private_url(item) or self._private.get(row['fp'])
                    or row['url'])
            self._remember(row['fp'], play)
            clean.append(row)
        self._items = clean
        return True

    def payload(self, index):
        try:
            row = self._items[int(index)]
        except (TypeError, ValueError, IndexError):
            return {}
        return {
            'name': row.get('name') or '',
            'url': self._private.get(row.get('fp')) or row.get('url') or '',
            'group_name': row.get('group_name') or '',
            'backup_urls': [],
        }

    def remaining(self):
        return len(self._items)

    def summary(self):
        sources = {}
        for row in self._items:
            key = str(row.get('source') or '?')
            sources[key] = sources.get(key, 0) + 1
        return {'total': len(self._items), 'sources': sources,
                'next': self._items[0]['name'] if self._items else ''}


def empty_state():
    return 'Kön är tom — lägg till lokala förslag från kompassen eller en favorit.'


__all__ = ['MAX_ITEMS', 'SCHEMES', 'fingerprint', 'valid_url', 'sanitize',
           'ZapQueue', 'empty_state']

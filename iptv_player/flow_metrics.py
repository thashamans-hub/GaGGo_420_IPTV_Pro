"""V18 — lokala, gränssnittslösa flödesmätare för GaGGo 420 IPTV Pro.

Ett litet minnesburet instrument som gör appen "medveten om sitt eget flow":

* ``zaps``     — kanalbyten;
* ``searches`` — sökningar (palett/global sökning);
* ``commands`` — körda kommandon;
* ``guide``    — renderade guidelistor;
* ``health``   — körda hälsokontroller;
* ``fixes``    — körda föreslagna åtgärder.

Designkontrakt:

* Endast standardbiblioteket och ``safe_io.redact()``. Inga filer, inga
  nätverksanrop, ingen telemetri — allt försvinner när appen stängs.
* Trådsäkert och hårt boundat: okända nycklar och orimliga belopp ignoreras.
* ``reset()`` returnerar en defensiv kopia så GUI:n kan pusha en riktig undo
  som återställer mätarna med ``restore()``. V18: kopian bär även den
  monotoniska startpunkten, så en ångrad nollställning inte ljuger om
  hastigheten per minut.
* ``report()`` är redacterad, ren text som kan visas eller exporteras.
"""
import threading
import time
from collections import OrderedDict

import safe_io

VERSION = 1
KEYS = ('zaps', 'searches', 'commands', 'guide', 'health', 'fixes')
MAX_AMOUNT = 100
MAX_COUNT = 10 ** 9
_LABELS = {
    'zaps': 'kanalbyten',
    'searches': 'sökningar',
    'commands': 'kommandon',
    'guide': 'guilderenderingar',
    'health': 'hälsokontroller',
    'fixes': 'åtgärder',
}


class Metrics:
    """Bounded counters with a monotonic start time."""

    def __init__(self):
        self._lock = threading.RLock()
        self._counts = OrderedDict((key, 0) for key in KEYS)
        self._started = time.monotonic()

    def note(self, key, amount=1):
        """Increment one known counter. Returns the new value, or ``-1``."""
        key = str(key or '')
        if key not in _LABELS:
            return -1
        try:
            amount = int(amount)
        except (TypeError, ValueError):
            return -1
        if amount < 1 or amount > MAX_AMOUNT:
            return -1
        with self._lock:
            value = min(MAX_COUNT, int(self._counts.get(key, 0)) + amount)
            self._counts[key] = value
            return value

    def snapshot(self):
        """Defensive copy with bounded rates per minute."""
        with self._lock:
            started = self._started
            uptime = max(1.0, time.monotonic() - started)
            counts = dict(self._counts)
        minutes = uptime / 60.0
        rates = {key: round(counts[key] / minutes, 1) for key in KEYS}
        return {'v': VERSION, 'counts': counts, 'rates': rates,
                'uptime_s': int(uptime), 'started': started}

    def reset(self):
        """Zero all counters and return the previous snapshot for undo."""
        with self._lock:
            previous = self.snapshot()
            for key in KEYS:
                self._counts[key] = 0
            self._started = time.monotonic()
        return previous

    def restore(self, snapshot):
        """Restore a snapshot produced by :meth:`reset`. Never raises."""
        if not isinstance(snapshot, dict) or snapshot.get('v') != VERSION:
            return False
        counts = snapshot.get('counts')
        if not isinstance(counts, dict):
            return False
        clean = {}
        for key in KEYS:
            try:
                value = int(counts.get(key, 0))
            except (TypeError, ValueError):
                return False
            if value < 0 or value > MAX_COUNT:
                return False
            clean[key] = value
        started = snapshot.get('started')
        now = time.monotonic()
        try:
            started = float(started)
        except (TypeError, ValueError):
            started = 0.0
        if not (0 < started <= now):
            # Older V17 snapshots only carried the rounded uptime.
            try:
                uptime = float(snapshot.get('uptime_s', 0))
            except (TypeError, ValueError):
                uptime = 0.0
            started = now - min(max(1.0, uptime), now) if uptime > 0 else now
        with self._lock:
            self._counts = OrderedDict((key, clean[key]) for key in KEYS)
            self._started = started
        return True

    def report(self, title='⚡ FLOW — GaGGo 420 (V19)'):
        """Redacted plain text — safe for a dialog or TXT export."""
        data = self.snapshot()
        lines = [safe_io.redact(title),
                 'Lokalt minne · ingen telemetri · nollställs vid stängning', '']
        for key in KEYS:
            lines.append('  %-18s %8d st    %6.1f/min'
                         % (_LABELS[key], data['counts'][key], data['rates'][key]))
        lines.extend(('', 'Aktiv tid: %d s' % data['uptime_s']))
        return '\n'.join(lines)


DEFAULT = Metrics()


def note(key, amount=1):
    return DEFAULT.note(key, amount)


def snapshot():
    return DEFAULT.snapshot()


def reset():
    return DEFAULT.reset()


def restore(snapshot_data):
    return DEFAULT.restore(snapshot_data)


def report(title='⚡ FLOW — GaGGo 420 (V19)'):
    return DEFAULT.report(title)


__all__ = ['VERSION', 'KEYS', 'Metrics', 'DEFAULT', 'note', 'snapshot',
           'reset', 'restore', 'report']

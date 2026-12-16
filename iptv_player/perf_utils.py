"""Lightweight, always-on local performance helpers for GaGGo 420 IPTV Pro (V15).

* ``mark()`` always records a phase boundary into a bounded in-memory ring
  buffer (the most recent 240 marks). ``GAGGO_PROFILE=1`` is only a *verbose*
  flag reported by ``enabled()``; it never gates collection.
* ``snapshot()``, ``report()``, ``stats()`` and ``slowest()`` expose that ring
  buffer for the local performance view; ``timed()`` marks on block exit and
  ``reset()`` clears the buffer (handy in tests).
* ``Debouncer`` collapses bursts of UI events into one callback.
* ``TimedCache`` is a tiny thread-safe TTL cache for expensive local lookups.

Everything stays in this process: no telemetry, no network, no new dependencies,
and nothing ever leaves the machine.
"""
import collections
import os
import threading
import time

from PyQt5.QtCore import QObject, QTimer

import safe_io

_ENABLED = os.environ.get('GAGGO_PROFILE', '').strip().lower() not in (
    '', '0', 'false', 'no', 'off')
_START = time.perf_counter()
_LOCK = threading.RLock()
_MARKS = collections.deque(maxlen=240)


def _label(value):
    """V16: safe_io.redact() is the only boundary, including inside marks."""
    return safe_io.redact(str(value if value is not None else ''))


def enabled():
    """True when verbose profiling output was requested via GAGGO_PROFILE.

    Collection itself is always on; this only controls presentation.
    """
    return _ENABLED


def mark(label):
    """Record a phase boundary. Always on: one ``perf_counter`` call."""
    with _LOCK:
        _MARKS.append((round((time.perf_counter() - _START) * 1000, 1), _label(label)))


def snapshot():
    """Return a list copy of the ring buffer (oldest first)."""
    with _LOCK:
        return [(float(elapsed), _label(label)) for elapsed, label in _MARKS]


def report(limit=40):
    """Human-readable startup timeline, newest entries last."""
    with _LOCK:
        rows = list(_MARKS)[-max(1, int(limit)):]
    if not rows:
        return ['⏱ Profilering avstängd — starta med GAGGO_PROFILE=1 för tider.']
    lines, previous = [], 0.0
    for elapsed, label in rows:
        lines.append(f'{elapsed:8.1f} ms  (+{elapsed - previous:7.1f} ms)  {_label(label)}')
        previous = elapsed
    return lines


def stats():
    """Summary of the local marks; all values are safe for 0 or 1 marks."""
    with _LOCK:
        rows = list(_MARKS)
    if not rows:
        return {
            'count': 0,
            'first_ms': 0.0,
            'last_ms': 0.0,
            'span_ms': 0.0,
            'avg_delta_ms': 0.0,
            'max_delta_ms': 0.0,
            'verbose': _ENABLED,
        }
    deltas = [round(b[0] - a[0], 1) for a, b in zip(rows, rows[1:])]
    first, last = round(rows[0][0], 1), round(rows[-1][0], 1)
    return {
        'count': len(rows),
        'first_ms': first,
        'last_ms': last,
        'span_ms': round(last - first, 1),
        'avg_delta_ms': round(sum(deltas) / len(deltas), 1) if deltas else 0.0,
        'max_delta_ms': max(deltas) if deltas else 0.0,
        'verbose': _ENABLED,
    }


def slowest(limit=8):
    """Top gaps as ``(delta_ms, label, elapsed_ms)``, descending, first mark skipped."""
    with _LOCK:
        rows = list(_MARKS)
    gaps = [
        (round(b[0] - a[0], 1), _label(b[1]), round(b[0], 1))
        for a, b in zip(rows, rows[1:])
    ]
    gaps.sort(key=lambda item: item[0], reverse=True)
    return gaps[:max(0, int(limit))]


def reset():
    """Clear the local ring buffer (useful between tests)."""
    with _LOCK:
        _MARKS.clear()


class timed:
    """Context manager marking on exit; never interferes with a raise."""

    __slots__ = ('_label',)

    def __init__(self, label):
        self._label = label

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        mark(self._label)
        return False


class Debouncer(QObject):
    """Fire ``callback`` once, ``delay`` ms after the last ``call()``."""

    def __init__(self, parent=None, delay=160, callback=None):
        super().__init__(parent)
        self.delay = max(0, int(delay))
        self._callback = callback
        self._args = ()
        self._kwargs = {}
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fire)

    def call(self, *args, **kwargs):
        self._args, self._kwargs = args, kwargs
        self._timer.start(self.delay)

    def cancel(self):
        self._timer.stop()

    def _fire(self):
        if self._callback is None:
            return
        try:
            self._callback(*self._args, **self._kwargs)
        finally:
            self._args, self._kwargs = (), {}


class TimedCache:
    """Small TTL cache. ``invalidate()`` is safe to call from any thread."""

    def __init__(self, ttl=30.0):
        self.ttl = float(ttl)
        self._data = {}
        self._lock = threading.RLock()

    def get(self, key, producer):
        now = time.monotonic()
        with self._lock:
            hit = self._data.get(key)
            if hit is not None and now - hit[0] < self.ttl:
                return hit[1]
        value = producer()
        with self._lock:
            self._data[key] = (now, value)
            if len(self._data) > 512:
                cutoff = now - self.ttl
                self._data = {k: v for k, v in self._data.items() if v[0] >= cutoff}
        return value

    def invalidate(self, key=None):
        with self._lock:
            if key is None:
                self._data.clear()
            else:
                self._data.pop(key, None)

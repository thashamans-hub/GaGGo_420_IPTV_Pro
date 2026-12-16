"""APEX Freeze Guard — adaptive, evidence-based stall decisions (V21).

The old watchdog used one fixed delay for every stream. This module learns a
per-stream rhythm from *locally observed* VLC clock samples and only recommends
a failover when the evidence is strong enough. Missing data is `unknown`, never
`healthy`: a gap must not be reported as proof that a stream is fine.

No network, no file access, no dependencies, no GUI imports.
"""
import math
import statistics
import time
from collections import deque

MIN_THRESHOLD = 2.0
MAX_THRESHOLD = 20.0
FALLBACK_THRESHOLD = 8.0
MIN_SAMPLES = 3
CONSECUTIVE_STALLS = 2
WINDOW = 96


def _float(value, default=0.0):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def sample(monotonic_ts=None, position_ms=None):
    """One observed clock reading. ``position_ms`` may be ``None``."""
    return {
        'ts': float(monotonic_ts if monotonic_ts is not None else time.monotonic()),
        'position_ms': (None if position_ms is None else
                        max(0.0, _float(position_ms))),
    }


class ClockWindow:
    """Bounded window of local clock samples with honest coverage tracking."""

    def __init__(self, size=WINDOW):
        self._rows = deque(maxlen=max(MIN_SAMPLES, min(int(size), 512)))

    def push(self, monotonic_ts=None, position_ms=None):
        row = sample(monotonic_ts, position_ms)
        self._rows.append(row)
        return row

    def rows(self):
        return list(self._rows)

    def coverage(self):
        """Number of usable adjacent steps (position never goes backwards)."""
        steps = []
        previous = None
        for row in self._rows:
            current = row['position_ms']
            if current is None:
                previous = None
                continue
            if previous is not None and current >= previous[1]:
                steps.append((row['ts'] - previous[0], current - previous[1]))
            previous = (row['ts'], current)
        return steps

    def clear(self):
        self._rows.clear()
        return True


def threshold(steps, fallback=FALLBACK_THRESHOLD):
    """Adaptive stall limit in seconds from ``(dt, dposition)`` steps.

    A stream that advances 1 s of media every 1 s gets a tight limit; a slow
    live stream that advances in 4 s jumps gets a relaxed one. Fewer than
    ``MIN_SAMPLES`` usable steps means "no evidence" and returns ``fallback``.
    """
    usable = [(max(0.0, _float(dt)), max(0.0, _float(dpos)))
              for dt, dpos in (steps or ()) if _float(dt) > 0.0 and _float(dpos) > 0.0]
    if len(usable) < MIN_SAMPLES:
        return _float(fallback, FALLBACK_THRESHOLD)
    ratios = sorted(dpos / 1000.0 / dt for dt, dpos in usable)
    median = statistics.median(ratios)
    spread = statistics.pstdev(ratios) if len(ratios) > 1 else 0.0
    # A slow stream needs a ceiling above its own median gap, with headroom for
    # legitimate jitter. Clamped so one freak sample can never disable guard.
    value = (1.0 / max(0.05, median)) * (2.5 + 3.0 * spread)
    return round(max(MIN_THRESHOLD, min(MAX_THRESHOLD, value)), 3)


def decide(window, now=None, fallback=FALLBACK_THRESHOLD):
    """Return a truthful decision: ``none``, ``retry`` or ``failover``.

    ``failover`` requires an established rhythm plus repeated stalls; a single
    gap on an unknown stream only suggests ``retry`` and never claims a freeze.
    """
    if not isinstance(window, ClockWindow):
        return {'action': 'none', 'state': 'unknown', 'threshold': fallback,
                'reason': 'Ingen lokal klockdata', 'confidence': 0.0}
    steps = window.coverage()
    limit = threshold(steps, fallback)
    rows = window.rows()
    stamp = float(now if now is not None else time.monotonic())
    if not rows or rows[-1]['position_ms'] is None:
        return {'action': 'none', 'state': 'unknown', 'threshold': limit,
                'reason': 'Positionen är inte känd', 'confidence': 0.0}

    # V22: measure stagnation from the last sample that actually advanced, not
    # from the last timer tick. A 4.5 s health poll can otherwise report
    # "healthy" forever even when the position has not moved for minutes.
    progress_index, streak, known = -1, 0, None
    for index, row in enumerate(rows):
        position = row['position_ms']
        if position is None:
            continue
        if known is None or position > known:
            known = position
            progress_index = index
            streak = 0
        else:
            streak += 1
    if known is None:
        return {'action': 'none', 'state': 'unknown', 'threshold': limit,
                'reason': 'Positionen är inte känd', 'confidence': 0.0}
    anchor = rows[progress_index]['ts'] if progress_index >= 0 else rows[0]['ts']
    idle = max(0.0, stamp - anchor)
    if len(steps) < MIN_SAMPLES:
        return {'action': 'retry' if idle > limit * 2 else 'none',
                'state': 'unknown', 'threshold': limit,
                'reason': 'För få prover för ett säkert beslut (%d/%d)'
                          % (len(steps), MIN_SAMPLES),
                'confidence': 0.0}
    stalled_now = idle > limit
    state = 'stalled' if stalled_now else 'healthy'
    action = 'none'
    if stalled_now and streak >= CONSECUTIVE_STALLS:
        action = 'failover'
    elif stalled_now:
        action = 'retry'
    confidence = round(min(1.0, len(steps) / 12.0), 3)
    return {
        'action': action, 'state': state, 'threshold': limit,
        'reason': ('%s i %.1fs (gräns %.1fs, %d prover, %d stillastående)'
                   % ('Stillastående' if stalled_now else 'Framåt',
                      idle, limit, len(steps), streak)),
        'confidence': confidence,
    }


def summarize(window):
    """Compact status text; never claims health without samples."""
    if not isinstance(window, ClockWindow) or not window.rows():
        return 'Freeze Guard: okänd (ingen data)'
    decision = decide(window)
    return ('Freeze Guard: %s · gräns %.1fs · %d prover · %s'
            % (decision['state'], decision['threshold'],
               len(window.coverage()), decision['reason']))


__all__ = ['MIN_THRESHOLD', 'MAX_THRESHOLD', 'FALLBACK_THRESHOLD',
           'MIN_SAMPLES', 'CONSECUTIVE_STALLS', 'sample', 'ClockWindow',
           'threshold', 'decide', 'summarize']

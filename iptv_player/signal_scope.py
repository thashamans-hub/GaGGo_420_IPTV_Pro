"""APEX Signal Scope — honest local VLC statistics HUD (V21).

Callers feed it whatever VLC exposes through python-vlc; this module never
touches the network, never opens a file and never invents a number. When VLC
does not publish a metric the field is ``None`` and quality is ``unknown``.

Everything is redacted through ``safe_io.redact()`` before it reaches UI text.
"""
import math
import time
from collections import deque

WINDOW = 96
SPARK_WIDTH = 24
_GOOD_DROP = 0.02
_WARN_DROP = 0.08
_MIN_BITRATE_KBPS = 50.0


def _number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _attr(stats, *names):
    if isinstance(stats, dict):
        for name in names:
            if name in stats:
                return _number(stats[name])
        return None
    for name in names:
        if hasattr(stats, name):
            return _number(getattr(stats, name))
    return None


def grade(drop_ratio, bitrate_kbps):
    """Quality from real counters. Missing counters stay ``unknown``."""
    if drop_ratio is None or drop_ratio < 0.0:
        return 'unknown'
    if drop_ratio > _WARN_DROP:
        return 'bad'
    if bitrate_kbps is not None and bitrate_kbps > 0 and bitrate_kbps < _MIN_BITRATE_KBPS:
        return 'warn'
    if drop_ratio > _GOOD_DROP:
        return 'warn'
    return 'good'


def sample(stats, now=None):
    """Normalize one VLC statistics snapshot into a redaction-safe dict."""
    decoded = _attr(stats, 'decoded_frames', 'decoded_video_frames')
    lost = _attr(stats, 'lost_frames', 'lost_pictures', 'displayed_late_frames')
    displayed = _attr(stats, 'displayed_frames', 'displayed_pictures')
    bitrate = _attr(stats, 'input_bitrate', 'input_bitrate_kbps')
    demux = _attr(stats, 'demux_bitrate', 'demux_bitrate_kbps')
    if bitrate is not None and bitrate > 100000:
        bitrate /= 1000.0  # libvlc reports bits/s; dict callers may pass kb/s.
    if demux is not None and demux > 100000:
        demux /= 1000.0
    drop = None
    if decoded is not None and lost is not None and (decoded + lost) > 0:
        drop = round(max(0.0, min(1.0, lost / float(decoded + lost))), 5)
    total = None
    if decoded is not None and lost is not None:
        total = decoded + lost
    return {
        'ts': float(now if now is not None else time.monotonic()),
        'decoded_frames': decoded,
        'lost_frames': lost,
        'displayed_frames': displayed,
        'bitrate_kbps': None if bitrate is None else round(bitrate, 1),
        'demux_kbps': None if demux is None else round(demux, 1),
        'drop_ratio': drop,
        'frames_total': total,
        'quality': grade(drop, bitrate),
    }


class ScopeWindow:
    """Bounded ring of normalized samples with sparkline rendering."""

    def __init__(self, size=WINDOW):
        self._rows = deque(maxlen=max(4, min(int(size), 512)))

    def push(self, stats, now=None):
        row = sample(stats, now=now)
        self._rows.append(row)
        return row

    def rows(self):
        return list(self._rows)

    def clear(self):
        self._rows.clear()
        return True

    def series(self, key):
        return [row[key] for row in self._rows
                if isinstance(row.get(key), (int, float))]

    def latest(self):
        return self._rows[-1] if self._rows else sample(None)

    def summary(self):
        """One short, honest line for the status bar."""
        latest = self.latest()
        if latest['drop_ratio'] is None:
            return ('📡 Signal Scope: okänd — VLC publicerar inga räknare')
        return ('📡 Signal Scope: %s · %s kb/s · %s%% tappade · %d prover'
                % (latest['quality'],
                   '?' if latest['bitrate_kbps'] is None
                   else '%.0f' % latest['bitrate_kbps'],
                   '?' if latest['drop_ratio'] is None
                   else '%.1f' % (latest['drop_ratio'] * 100.0),
                   len(self._rows)))


def sparkline(values, width=SPARK_WIDTH):
    """Unicode sparkline; ``—`` means there is no data at all."""
    clean = [float(value) for value in (values or [])
             if isinstance(value, (int, float)) and math.isfinite(float(value))]
    if not clean:
        return '—' * max(1, min(int(width), 64))
    size = max(4, min(int(width), 64))
    if len(clean) > size:
        step = len(clean) / float(size)
        clean = [clean[min(len(clean) - 1, int(index * step))]
                 for index in range(size)]
    low, high = min(clean), max(clean)
    blocks = '▁▂▃▄▅▆▇█'
    if high - low < 1e-9:
        drawn = blocks[3] * len(clean)
    else:
        drawn = ''.join(blocks[min(7, int((value - low) / (high - low) * 7))]
                        for value in clean)
    # Fixed width keeps the HUD from jumping while history fills up.
    return '—' * (size - len(clean)) + drawn


def payload(row):
    """Redacted payload for exports/toasts; no raw object leaks."""
    if not isinstance(row, dict):
        return {}
    return {
        'quality': str(row.get('quality') or 'unknown'),
        'bitrate_kbps': row.get('bitrate_kbps'),
        'drop_ratio': row.get('drop_ratio'),
        'decoded_frames': row.get('decoded_frames'),
        'lost_frames': row.get('lost_frames'),
    }


__all__ = ['WINDOW', 'SPARK_WIDTH', 'grade', 'sample', 'ScopeWindow',
           'sparkline', 'payload']

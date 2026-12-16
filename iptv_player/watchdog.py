"""Stalled-stream detector for GaGGo 420 IPTV Pro (V7).

VLC can report ``Playing`` forever while a stream silently freezes.  This
module only samples numbers the player already exposes; the GUI decides what
to do when a stall is confirmed.  Detection is deliberately conservative so a
slow start or a live stream without a clock is not misclassified.
"""
import time

# libvlc.State values (kept as ints so this module needs no vlc import).
OPENING = 1
BUFFERING = 2
PLAYING = 3
PAUSED = 4


class StallDetector:
    def __init__(self, window=15.0, min_progress_ms=700):
        self.window = max(3.0, float(window))
        self.min_progress_ms = max(100, int(min_progress_ms))
        self.url = ''
        self.last_ts = 0.0
        self.last_time = None
        self.fired = False

    def reset(self, url=''):
        self.url = str(url or '')
        self.last_ts = time.monotonic()
        self.last_time = None
        self.fired = False

    def update(self, url, state, time_ms, length_ms=0, playing=True, now=None):
        """Return True once per stall episode; False otherwise."""
        url = str(url or '')
        if url != self.url:
            self.reset(url)
            return False
        now = float(now if now is not None else time.monotonic())
        current = int(time_ms or 0)
        if self.last_time is None:
            self.last_time = current
            self.last_ts = now
            return False

        if current > self.last_time + self.min_progress_ms:
            self.last_time = current
            self.last_ts = now
            self.fired = False
            return False

        stuck = now - self.last_ts
        state = int(state or 0)
        try:
            length_ms = int(length_ms or 0)
        except (TypeError, ValueError):
            length_ms = 0
        buffering = state in (OPENING, BUFFERING) and stuck >= self.window
        frozen_clock = (state == PLAYING and length_ms > 0 and current > 0
                        and stuck >= self.window)
        no_clock_live = (state == PLAYING and length_ms <= 0 and current <= 0
                         and stuck >= self.window * 2)
        stalled = bool(playing) and (buffering or frozen_clock or no_clock_live)
        if stalled and not self.fired:
            self.fired = True
            return True
        return False

"""Headless focus-mode state machine for APEX PRO (V20).

Pure logic: no Qt import, no widgets, no I/O beyond ``time.monotonic()``.
The GUI drives it with ``activity()`` on real user input and asks
``should_hide()`` from its timer.  ``status_text()`` produces a short,
redacted-safe chip for the overlay without ever exposing credentials.

Everything is idempotent: repeated queries never change state, and repeated
activity calls simply move the idle anchor forward.
"""
import math
import re
import threading
import time

import safe_io

DEFAULT_IDLE = 8.0
MIN_IDLE = 3.0
MAX_IDLE = 120.0

_WS = re.compile(r'\s+')
_DECK_LIMIT = 24


def _clamp_idle(value):
    """Coerce a caller value into MIN_IDLE..MAX_IDLE, never raising."""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        number = DEFAULT_IDLE
    if not math.isfinite(number):
        number = DEFAULT_IDLE
    return max(MIN_IDLE, min(MAX_IDLE, number))


def _safe_now(value):
    """Accept an injected monotonic clock for tests; fall back safely."""
    if value is None:
        return time.monotonic()
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return time.monotonic()
    if not math.isfinite(number):
        return time.monotonic()
    return number


def _duration(seconds):
    """Human-readable countdown: '12m', '1h 5m', etc. Never empty for >0."""
    try:
        left = float(seconds)
    except (TypeError, ValueError, OverflowError):
        return ''
    if not math.isfinite(left) or left <= 0:
        return ''
    left = int(math.ceil(left))
    hours, remainder = divmod(left, 3600)
    minutes = (remainder + 59) // 60
    if hours and minutes:
        return f'{hours}h {minutes}m'
    if hours:
        return f'{hours}h'
    return f'{max(1, minutes)}m'


class FocusState:
    """Automatic focus mode driven by an idle timer.

    ``enabled`` starts False.  Enabling (or toggling on) resets the idle
    anchor so the overlay does not hide immediately.
    """

    def __init__(self, idle_seconds=DEFAULT_IDLE):
        self._idle = _clamp_idle(idle_seconds)
        self._last = time.monotonic()
        self._enabled = False
        self._lock = threading.RLock()

    @property
    def idle_seconds(self):
        return self._idle

    @property
    def enabled(self):
        with self._lock:
            return self._enabled

    def activity(self, now=None):
        """Reset the idle timer. Safe to call on every mouse/key event."""
        with self._lock:
            self._last = _safe_now(now)
        return True

    def should_hide(self, now=None):
        """True only when enabled and idle for at least ``idle_seconds``."""
        with self._lock:
            if not self._enabled:
                return False
            return (_safe_now(now) - self._last) >= self._idle

    def set_enabled(self, enabled):
        """Enable/disable focus mode; enabling also refreshes the anchor."""
        wanted = bool(enabled)
        with self._lock:
            self._enabled = wanted
            if wanted:
                self._last = time.monotonic()
        return wanted

    def toggle(self):
        """Flip the mode and return the new enabled state."""
        with self._lock:
            return self.set_enabled(not self._enabled)

    def status_text(self, recording=False, sleep_left=0, deck=''):
        """Return a short chip string, e.g. '⏺ Inspelning · ⏱ 12m · A/B'.

        All free text goes through ``safe_io.redact()`` and is collapsed to a
        single plain-text line; no HTML, URLs with credentials or newlines.
        """
        parts = []
        if recording:
            parts.append('⏺ Inspelning')
        countdown = _duration(sleep_left)
        if countdown:
            parts.append(f'⏱ {countdown}')
        if deck not in (None, ''):
            clean = safe_io.redact(deck)
            clean = _WS.sub(' ', clean).strip().replace('·', '/')[:_DECK_LIMIT]
            if clean:
                parts.append(clean)
        return ' · '.join(parts)

"""Global crash guard for GaGGo 420 IPTV Pro.

Catches unhandled Python exceptions, writes a bounded local crash log and
 asks the GUI (via a queued Qt call) to show a toast.  Nothing is sent anywhere.
"""
import os
import sys
import threading
import traceback
from datetime import datetime

LOG_NAME = 'crash_log.txt'
MAX_LINES = 2000
_notifier = None
_original_hook = None
_installed = False
_WRITE_LOCK = threading.RLock()

# B18: no identity fallback — logging without the one redaction boundary is
# never acceptable. Import failure is a hard failure, not a silent leak.
import safe_io


def _redact(value):
    return safe_io.redact(value)


def log_path(base_dir=None):
    base = base_dir or os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, LOG_NAME)


def set_notifier(callback):
    """Register a ``callback(message)`` invoked on the Qt event loop."""
    global _notifier
    _notifier = callback


def _write(text):
    """Append one bounded, redacted event atomically. Returns truthfully."""
    path = log_path()
    with _WRITE_LOCK:
        try:
            try:
                with open(path, 'r', encoding='utf-8', errors='ignore') as fh:
                    old = fh.readlines()
            except OSError:
                old = []
            payload = ''.join(old[-MAX_LINES:]) + _redact(text)
            if safe_io is not None:
                return bool(safe_io.atomic_write(path, payload))
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write(payload)
            return True
        except (OSError, TypeError, ValueError):
            return False


def log_event(message, detail=''):
    """Write a redacted event; True only when the log really changed."""
    stamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    return _write(f'\n[{stamp}] {message}\n{detail}\n')


def _notify_safe(message):
    if _notifier is None:
        return
    try:
        from PyQt5.QtCore import QTimer
        # Queued so the call always lands on the GUI thread.
        QTimer.singleShot(0, lambda: _notifier(message))
    except Exception:
        try:
            _notifier(message)
        except Exception:
            pass


def _hook(exc_type, exc_value, exc_tb):
    stamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    body = ''.join(traceback.format_exception(exc_type, exc_value, exc_tb))
    logged = _write(f'\n===== {stamp} =====\n{body}')
    prefix = '🐞 Oväntat fel loggades' if logged else '🐞 Oväntat fel (kunde inte loggas)'
    _notify_safe(f'{prefix}: {exc_type.__name__}: {_redact(exc_value)}')
    if _original_hook is not None:
        try:
            _original_hook(exc_type, exc_value, exc_tb)
        except Exception:
            pass


def install():
    """Install the hook once. Safe to call repeatedly."""
    global _installed, _original_hook
    if _installed:
        return
    _original_hook = sys.excepthook
    sys.excepthook = _hook
    _installed = True
    log_event('GaGGo 420 Pro startade', 'Global exception guard aktiv')


def recent(limit=60):
    """Return the redacted tail of the crash log for the health panel."""
    with _WRITE_LOCK:
        try:
            with open(log_path(), 'r', encoding='utf-8', errors='ignore') as fh:
                tail = ''.join(fh.readlines()[-max(0, int(limit)):])
        except OSError:
            return ''
    return _redact(tail)

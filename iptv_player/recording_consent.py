"""Explicit-consent gate for every non-interactive recording (V24).

A new process always starts with zero armed schedules and with automatic rules
disabled. Nothing here is restored from disk: a schedule or rule left by an
earlier run can never start VLC recording without a fresh, explicit press in
the current session.

Manual REC buttons and shortcuts call ``player.toggle_record()`` directly and
are deliberately NOT gated. This module only decides whether a *scheduler
tick*, an *auto-record rule* or a *stored macro step* may start recording.

Stdlib only. No network calls, no new dependencies, no credentials.
"""
import sqlite3
import threading

_LOCK = threading.RLock()
_ARMED = set()           # schedule ids created by an explicit press this process
_RULES_ALLOWED = False   # process-local opt-in, never persisted


def reset_session(db_path='iptv.db'):
    """Forget all consent and disarm every schedule from a previous run.

    Call once during GUI construction, before any timer can fire. Rows are kept
    for history/undo but retired with an explicit, truthful status so they can
    never be picked up by ``recording_scheduler.due_starts()``.

    Returns True only when the disarm write succeeded; the in-process gate is
    closed either way.
    """
    global _RULES_ALLOWED
    with _LOCK:
        _ARMED.clear()
        _RULES_ALLOWED = False
    return disarm_legacy(db_path)


def disarm_legacy(db_path='iptv.db'):
    """Retire pending/recording rows left behind by an earlier process."""
    conn = None
    try:
        conn = sqlite3.connect(str(db_path), timeout=30.0)
        conn.execute(
            "UPDATE scheduled_recordings "
            "SET status = 'skipped_manual_required' "
            "WHERE status IN ('pending', 'recording')")
        conn.commit()
        return True
    except sqlite3.Error:
        return False
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def add_armed(channel, title, start, stop, db_path='iptv.db', **kwargs):
    """The only scheduler entry point for a user-initiated schedule.

    Wraps ``recording_scheduler.add`` and arms the new id in memory. Returns
    the id, or 0 when the schedule could not be created.
    """
    import recording_scheduler
    rid = recording_scheduler.add(channel, title, start, stop, db_path=db_path,
                                  **kwargs)
    if rid:
        arm_schedule(rid)
    return rid


def arm_schedule(rid):
    try:
        with _LOCK:
            _ARMED.add(int(rid))
        return True
    except (TypeError, ValueError):
        return False


def disarm_schedule(rid):
    try:
        with _LOCK:
            _ARMED.discard(int(rid))
        return True
    except (TypeError, ValueError):
        return False


def may_start_schedule(rid):
    """True only for an id armed by an explicit press in this process."""
    try:
        with _LOCK:
            return int(rid) in _ARMED
    except (TypeError, ValueError):
        return False


def rules_enabled():
    with _LOCK:
        return bool(_RULES_ALLOWED)


def set_rules_enabled(enabled=True):
    global _RULES_ALLOWED
    with _LOCK:
        _RULES_ALLOWED = bool(enabled)
    return _RULES_ALLOWED


def macro_step_allowed(command):
    """A stored macro may not silently press REC in a fresh session."""
    if str(command or '').strip() != 'record':
        return True
    with _LOCK:
        return bool(_RULES_ALLOWED)

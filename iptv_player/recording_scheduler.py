"""EPG-based recording scheduler for GaGGo 420 IPTV Pro (V4).

Schedules a future EPG programme: at start time it tunes the channel and starts
recording; at stop time it stops the recording.  All state is local in iptv.db.
"""
import sqlite3
import threading
import time
from datetime import datetime

import safe_io

DB_PATH = 'iptv.db'
# V20: DB errors must be observable instead of masquerading as "nothing due".
last_error = ''
_TERMINAL_STATUSES = ('done', 'stale', 'cancelled', 'missed',
                      'skipped_conflict', 'interrupted', 'failed', 'missing',
                      'skipped_manual_required')
# V12: the countdown queries this module once per second. Running CREATE TABLE
# + COMMIT on a fresh connection every tick needlessly contends with EPG and
# scan writers, so remember which databases are already initialized.
_INITIALIZED = set()
_INIT_LOCK = threading.RLock()

CREATE_SQL = """
CREATE TABLE IF NOT EXISTS scheduled_recordings (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_name  TEXT NOT NULL,
    title         TEXT NOT NULL,
    start_ts      REAL NOT NULL,
    stop_ts       REAL NOT NULL,
    status        TEXT DEFAULT 'pending',
    created_at    TEXT
)
"""


def init_table(db_path=DB_PATH):
    path = str(db_path)
    with _INIT_LOCK:
        if path in _INITIALIZED:
            return
    conn = sqlite3.connect(db_path, timeout=30.0)
    try:
        conn.execute(CREATE_SQL)
        conn.commit()
    finally:
        conn.close()
    with _INIT_LOCK:
        _INITIALIZED.add(path)


def last_db_error():
    """V20: redacted text of the last swallowed SQLite error, or ``''``.

    V21: the value survives later successful polls. A failed ``due_starts()``
    followed by a healthy ``due_stops()`` must still be visible to the user.
    """
    return last_error


def clear_db_error():
    """Explicitly acknowledge a DB error after a fully successful tick."""
    global last_error
    last_error = ''
    return True


def add(channel_name, title, start_ts, stop_ts, db_path=DB_PATH,
        enforce_conflict=True):
    """Schedule a programme. Returns the new id, or 0 on failure.

    V19: the duplicate check and the INSERT share one IMMEDIATE transaction,
    closing the race between the GUI thread, remote thread and auto-record
    worker.
    V20: with ``enforce_conflict`` (the default) the overlap check happens in
    that same transaction. Callers that still manage the single-VLC rule
    themselves can pass ``enforce_conflict=False``.
    """
    if not channel_name or not title or stop_ts <= start_ts:
        return 0
    conn = None
    try:
        init_table(db_path)
        conn = sqlite3.connect(db_path, timeout=30.0)
        conn.execute('BEGIN IMMEDIATE')
        duplicate = conn.execute(
            'SELECT 1 FROM scheduled_recordings '
            "WHERE status IN ('pending','recording') AND channel_name = ? "
            'AND title = ? AND ABS(start_ts - ?) <= 300 AND ABS(stop_ts - ?) <= 300 '
            'LIMIT 1',
            (str(channel_name), str(title), float(start_ts), float(stop_ts)),
        ).fetchone()
        if duplicate:
            conn.rollback()
            return 0
        if enforce_conflict:
            overlap = conn.execute(
                'SELECT 1 FROM scheduled_recordings '
                "WHERE status IN ('pending','recording') "
                'AND start_ts < ? AND stop_ts > ? LIMIT 1',
                (float(stop_ts), float(start_ts)),
            ).fetchone()
            if overlap:
                conn.rollback()
                return 0
        cur = conn.execute(
            'INSERT INTO scheduled_recordings '
            '(channel_name, title, start_ts, stop_ts, status, created_at) '
            'VALUES (?, ?, ?, ?, ?, ?)',
            (str(channel_name), str(title), float(start_ts), float(stop_ts),
             'pending', datetime.now().strftime('%Y-%m-%d %H:%M:%S')),
        )
        conn.commit()
        return int(cur.lastrowid or 0)
    except sqlite3.Error:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        return 0
    finally:
        if conn is not None:
            conn.close()


def exists(channel_name, title, start_ts, db_path=DB_PATH, stop_ts=None):
    """True when this programme is already *actively* scheduled.

    V12 C1: terminal rows (``done``/``stale``/``cancelled``) must never block a
    re-schedule, and an EPG time shift of more than 60 s used to create a
    duplicate.  We now compare both ends of the window with a 5-minute grace.
    """
    conn = None
    try:
        init_table(db_path)
        conn = sqlite3.connect(db_path, timeout=30.0)
        start = float(start_ts)
        sql = ('SELECT 1 FROM scheduled_recordings '
               "WHERE status IN ('pending','recording') "
               'AND channel_name = ? AND title = ? AND ABS(start_ts - ?) <= 300')
        params = [str(channel_name), str(title), start]
        if stop_ts is not None:
            sql += ' AND ABS(stop_ts - ?) <= 300'
            params.append(float(stop_ts))
        row = conn.execute(sql + ' LIMIT 1', params).fetchone()
        return bool(row)
    except (sqlite3.Error, ValueError, TypeError):
        # V19: "cannot check" is not "safe to schedule again".
        return True
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def get(rec_id, db_path=DB_PATH):
    """Return one schedule row, or None. Used for active-recording guards."""
    conn = None
    try:
        init_table(db_path)
        conn = sqlite3.connect(db_path, timeout=30.0)
        return conn.execute(
            'SELECT id, channel_name, title, start_ts, stop_ts, status '
            'FROM scheduled_recordings WHERE id = ? LIMIT 1', (int(rec_id),)
        ).fetchone()
    except (sqlite3.Error, TypeError, ValueError):
        return None
    finally:
        if conn is not None:
            conn.close()


def claim(rec_id, db_path=DB_PATH):
    """Atomically move a pending schedule to ``recording`` (V19).

    Returns False when another claimant got there first or the DB failed.
    """
    conn = None
    try:
        init_table(db_path)
        conn = sqlite3.connect(db_path, timeout=30.0)
        cur = conn.execute(
            "UPDATE scheduled_recordings SET status = 'recording' "
            "WHERE id = ? AND status = 'pending'", (int(rec_id),))
        ok = bool(cur.rowcount)
        conn.commit()
        return ok
    except (sqlite3.Error, TypeError, ValueError):
        return False
    finally:
        if conn is not None:
            conn.close()


def next_upcoming(limit=1, db_path=DB_PATH):
    """Next pending/recording rows ordered by start time.

    V20: filter and order in SQL instead of dragging 500 unrelated rows into
    Python on every countdown tick.
    """
    conn = None
    try:
        init_table(db_path)
        conn = sqlite3.connect(db_path, timeout=30.0)
        now = datetime.now().timestamp()
        return conn.execute(
            'SELECT id, channel_name, title, start_ts, stop_ts, status '
            'FROM scheduled_recordings '
            "WHERE status IN ('pending','recording') AND start_ts > ? "
            'ORDER BY start_ts LIMIT ?', (now, max(0, int(limit)))
        ).fetchall()
    except sqlite3.Error as exc:
        global last_error
        last_error = safe_io.redact(str(exc))[:500]
        return []
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def prune(db_path=DB_PATH, keep=500, days=30):
    """V20: prune terminal rows older than ``days``, keeping ``keep`` recent.

    Returns the number of deleted rows. ``keep`` counts all rows, so a busy
    schedule is never trimmed below its most recent entries.
    """
    global last_error
    try:
        keep = max(0, int(keep))
        days = max(0.0, float(days))
    except (TypeError, ValueError):
        return 0
    conn = None
    try:
        init_table(db_path)
        conn = sqlite3.connect(db_path, timeout=30.0)
        total = int(conn.execute(
            'SELECT COUNT(*) FROM scheduled_recordings').fetchone()[0] or 0)
        allowance = max(0, total - keep)
        if not allowance:
            return 0
        marks = ','.join('?' for _ in _TERMINAL_STATUSES)
        cutoff = time.time() - days * 86400.0
        cur = conn.execute(
            'DELETE FROM scheduled_recordings WHERE id IN ('
            'SELECT id FROM scheduled_recordings '
            f'WHERE status IN ({marks}) AND stop_ts < ? '
            'AND id NOT IN (SELECT id FROM scheduled_recordings '
            'ORDER BY start_ts DESC LIMIT ?) '
            'ORDER BY start_ts DESC LIMIT ?)',
            (*_TERMINAL_STATUSES, cutoff, keep, allowance))
        removed = max(0, int(cur.rowcount or 0))
        conn.commit()
        return removed
    except sqlite3.Error as exc:
        last_error = safe_io.redact(str(exc))[:500]
        if conn is not None:
            try:
                conn.rollback()
            except sqlite3.Error:
                pass
        return 0
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def mark_stale(db_path=DB_PATH, active_id=0):
    """Retire schedules whose window has fully passed.

    V12 C2: a ``recording`` row left behind by a crash used to stay active
    forever in ``has_conflict()``/``conflicts()``.  It is now retired too,
    unless ``active_id`` identifies the recording this process still owns.
    V20: a pending programme whose window has passed was *missed*, not merely
    stale; old terminal rows are pruned afterwards.
    """
    global last_error
    conn = None
    try:
        init_table(db_path)
        conn = sqlite3.connect(db_path, timeout=30.0)
        now = datetime.now().timestamp()
        cur = conn.execute(
            "UPDATE scheduled_recordings SET status = 'missed' "
            "WHERE status = 'pending' AND stop_ts < ?", (now,))
        changed = int(cur.rowcount or 0)
        cur = conn.execute(
            "UPDATE scheduled_recordings SET status = 'stale' "
            "WHERE status = 'recording' AND stop_ts < ? - 300 AND id != ?",
            (now, int(active_id or 0)))
        changed += int(cur.rowcount or 0)
        conn.commit()
        conn.close()
        conn = None
        prune(db_path)
        return changed
    except sqlite3.Error as exc:
        last_error = safe_io.redact(str(exc))[:500]
        return 0
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def list_all(db_path=DB_PATH, limit=100):
    init_table(db_path)
    conn = sqlite3.connect(db_path, timeout=30.0)
    try:
        return conn.execute(
            'SELECT id, channel_name, title, start_ts, stop_ts, status '
            'FROM scheduled_recordings ORDER BY start_ts ASC LIMIT ?', (limit,)
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def remove(rec_id, db_path=DB_PATH):
    """Delete one schedule. True only when a row was really removed (V19)."""
    conn = None
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        cur = conn.execute('DELETE FROM scheduled_recordings WHERE id = ?', (rec_id,))
        conn.commit()
        return int(cur.rowcount or 0) >= 1
    except sqlite3.Error:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        return False
    finally:
        if conn is not None:
            conn.close()


def set_status(rec_id, status, db_path=DB_PATH):
    """Update a schedule's status. Returns True on success (V10: never silent)."""
    # V22: connect() and init_table() are inside the guarded block. A bad DB
    # path used to raise straight into the GUI scheduler tick.
    conn = None
    try:
        init_table(db_path)
        conn = sqlite3.connect(db_path, timeout=30.0)
        cur = conn.execute('UPDATE scheduled_recordings SET status = ? WHERE id = ?',
                           (str(status), rec_id))
        conn.commit()
        ok = bool(cur.rowcount)
    except sqlite3.Error as exc:
        ok = False
        try:
            import activity_log
            activity_log.log('warn', f'Kunde inte uppdatera inspelningsstatus: {exc}')
        except Exception:
            pass
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass
    return ok


def has_conflict(start_ts, stop_ts, ignore_id=0, db_path=DB_PATH):
    """True when another active schedule overlaps the given time window.

    V19: on a database error the answer is "yes, possibly" — never "no",
    because callers use a False here to start a second VLC recording.
    """
    conn = None
    try:
        init_table(db_path)
        conn = sqlite3.connect(db_path, timeout=30.0)
        row = conn.execute(
            'SELECT COUNT(*) FROM scheduled_recordings '
            "WHERE status IN ('pending','recording') AND id != ? "
            'AND start_ts < ? AND stop_ts > ?',
            (int(ignore_id or 0), float(stop_ts), float(start_ts)),
        ).fetchone()
        return bool(row and row[0])
    except (sqlite3.Error, TypeError, ValueError):
        return True
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def conflicts(db_path=DB_PATH):
    """Return (row_a, row_b) pairs of overlapping active schedules."""
    active = [r for r in list_all(db_path, limit=500)
              if r[5] in ('pending', 'recording')]
    pairs = []
    for index, a in enumerate(active):
        for b in active[index + 1:]:
            if a[3] < b[4] and b[3] < a[4]:
                pairs.append((a, b))
    return pairs


def due_starts(now=None, db_path=DB_PATH):
    """Pending programmes whose start time has arrived (within 2 min grace)."""
    # V21: never clear last_error here — GUI polls starts and stops in sequence
    # and a later success must not erase an earlier real failure.
    global last_error
    now = float(now or time.time())
    # V21: a failed connect() is a DB failure too. It must keep the old empty
    # return shape, record the redacted error and never raise into the GUI tick.
    conn = None
    try:
        init_table(db_path)
        conn = sqlite3.connect(db_path, timeout=30.0)
        return conn.execute(
            'SELECT id, channel_name, title, start_ts, stop_ts '
            'FROM scheduled_recordings '
            "WHERE status = 'pending' AND start_ts <= ? AND stop_ts > ? "
            'ORDER BY start_ts ASC', (now, now),
        ).fetchall()
    except sqlite3.Error as exc:
        # V20: still return [] for compatibility, but never pretend the DB
        # said "nothing due" when it actually failed.
        last_error = safe_io.redact(str(exc))[:500]
        return []
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def due_stops(now=None, db_path=DB_PATH):
    """Recording programmes whose end time has arrived."""
    # V21: never clear last_error here — GUI polls starts and stops in sequence
    # and a later success must not erase an earlier real failure.
    global last_error
    now = float(now or time.time())
    conn = None
    try:
        init_table(db_path)
        conn = sqlite3.connect(db_path, timeout=30.0)
        return conn.execute(
            'SELECT id, channel_name, title, start_ts, stop_ts '
            'FROM scheduled_recordings '
            "WHERE status = 'recording' AND stop_ts <= ?", (now,)
        ).fetchall()
    except sqlite3.Error as exc:
        # V20: keep the old return shape, expose the real failure.
        last_error = safe_io.redact(str(exc))[:500]
        return []
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass

"""Timed pre-record reminders for GaGGo 420 IPTV Pro (V6).

Local only: a small table remembers which scheduled recording already got a
reminder, so a restart never spams the same toast twice.
"""
import sqlite3
import time

DB_PATH = 'iptv.db'
SCHEMA = """
CREATE TABLE IF NOT EXISTS recording_reminders (
    recording_id INTEGER PRIMARY KEY,
    notified_at  REAL NOT NULL
)
"""


def init_table(db_path=DB_PATH):
    conn = sqlite3.connect(db_path, timeout=30.0)
    try:
        conn.execute(SCHEMA)
        conn.commit()
    finally:
        conn.close()


def due(rows, now=None, window_seconds=600, db_path=DB_PATH):
    """Return pending schedules starting soon that have not been reminded."""
    init_table(db_path)
    now = float(now if now is not None else time.time())
    window = max(0.0, float(window_seconds or 0))
    result = []
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        known = {int(r[0]) for r in conn.execute(
            'SELECT recording_id FROM recording_reminders WHERE notified_at > ?',
            (now - 86400.0,))}
        for row in (rows or []):
            try:
                rid = int(row[0])
                start = float(row[3])
                status = str(row[5] or 'pending')
            except (TypeError, ValueError, IndexError):
                continue
            if status != 'pending' or rid in known:
                continue
            if now < start <= now + window:
                result.append({
                    'id': rid, 'channel': row[1], 'title': row[2],
                    'start': start, 'stop': row[4],
                    'seconds': int(max(0, start - now)),
                })
        conn.close()
    except (sqlite3.Error, TypeError):
        pass
    return result


def mark(record_id, db_path=DB_PATH):
    init_table(db_path)
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        conn.execute(
            'INSERT OR REPLACE INTO recording_reminders (recording_id, notified_at) '
            'VALUES (?, ?)', (int(record_id), float(time.time())))
        conn.commit()
        conn.close()
    except (sqlite3.Error, ValueError, TypeError):
        pass


def clear_old(db_path=DB_PATH):
    init_table(db_path)
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        conn.execute('DELETE FROM recording_reminders WHERE notified_at < ?',
                     (time.time() - 7 * 86400.0,))
        conn.commit()
        conn.close()
    except sqlite3.Error:
        pass

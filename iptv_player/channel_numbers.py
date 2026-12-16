"""Persisted custom channel numbers for GaGGo 420 IPTV Pro (V7).

Numbers are keyed by the channel's display name (case-insensitive) so they
survive playlist rescans that replace IDs and URLs.  Nothing here writes to
the channels table itself.
"""
import sqlite3
import threading

DB_PATH = 'iptv.db'
# V9: avoid re-running DDL and a full table read on every keystroke/filter.
_CACHE = {}
_INITIALIZED = set()
_CACHE_LOCK = threading.RLock()
SCHEMA = """
CREATE TABLE IF NOT EXISTS channel_numbers (
    name   TEXT PRIMARY KEY COLLATE NOCASE,
    number INTEGER NOT NULL
)
"""


def init_table(db_path=DB_PATH):
    path = str(db_path)
    with _CACHE_LOCK:
        if path in _INITIALIZED:
            return
    conn = sqlite3.connect(db_path, timeout=30.0)
    try:
        conn.execute(SCHEMA)
        conn.execute('CREATE INDEX IF NOT EXISTS idx_channel_numbers_number '
                     'ON channel_numbers(number)')
        conn.commit()
    finally:
        conn.close()
    with _CACHE_LOCK:
        _INITIALIZED.add(path)


def all_numbers(db_path=DB_PATH):
    """Cached snapshot. Writers invalidate it so numbers stay correct."""
    path = str(db_path)
    with _CACHE_LOCK:
        cached = _CACHE.get(path)
        if cached is not None:
            return dict(cached)
    init_table(db_path)
    conn = None
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        rows = conn.execute('SELECT name, number FROM channel_numbers '
                            'ORDER BY number, name').fetchall()
        result = {str(name): int(number) for name, number in rows}
    except sqlite3.Error:
        result = {}
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass
    with _CACHE_LOCK:
        _CACHE[path] = dict(result)
    return result


def invalidate(db_path=DB_PATH):
    with _CACHE_LOCK:
        _CACHE.pop(str(db_path), None)


def get_number(name, db_path=DB_PATH):
    init_table(db_path)
    conn = None
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        row = conn.execute('SELECT number FROM channel_numbers WHERE name = ?',
                           (str(name or ''),)).fetchone()
        return int(row[0]) if row else None
    except sqlite3.Error:
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def set_number(name, number, db_path=DB_PATH):
    name = str(name or '').strip()
    if not name:
        return False
    try:
        number = int(number)
    except (TypeError, ValueError):
        return False
    if not 1 <= number <= 9999:
        return False
    init_table(db_path)
    conn = None
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        # V20: an explicit transaction is required — a global commit() patch
        # must not be able to turn DELETE + INSERT into two standalone writes
        # that leave a channel without its number after a failed insert.
        conn.execute('BEGIN IMMEDIATE')
        # Keep numbers unique: free the slot from any other channel first.
        conn.execute('DELETE FROM channel_numbers WHERE number = ? AND lower(name) <> lower(?)',
                     (number, name))
        conn.execute('INSERT INTO channel_numbers (name, number) VALUES (?, ?) '
                     'ON CONFLICT(name) DO UPDATE SET number = excluded.number',
                     (name, number))
        conn.execute('COMMIT')
        invalidate(db_path)
        return True
    except sqlite3.Error:
        if conn is not None:
            try:
                conn.execute('ROLLBACK')
            except sqlite3.Error:
                pass
        return False
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def clear_number(name, db_path=DB_PATH):
    init_table(db_path)
    conn = None
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        conn.execute('DELETE FROM channel_numbers WHERE name = ?', (str(name or ''),))
        conn.commit()
        invalidate(db_path)
        return True
    except sqlite3.Error:
        return False
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def name_for_number(number, db_path=DB_PATH):
    try:
        number = int(number)
    except (TypeError, ValueError):
        return None
    init_table(db_path)
    conn = None
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        row = conn.execute('SELECT name FROM channel_numbers WHERE number = ?',
                           (number,)).fetchone()
        return str(row[0]) if row else None
    except sqlite3.Error:
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def restore_numbers(snapshot, db_path=DB_PATH) -> bool:
    """Atomically replace all numbers with a snapshot from ``all_numbers``.

    A malformed snapshot is rejected outright — silently skipping a bad row
    during undo could wipe a number the user expects to get back. All rows are
    written in one transaction, so an undo never leaves a half-restored table.
    An empty dict is valid (it restores an emptied table).
    """
    if not isinstance(snapshot, dict):
        return False
    clean = {}
    for name, number in snapshot.items():
        name = str(name or '').strip()
        if not name:
            return False
        try:
            number = int(number)
        except (TypeError, ValueError):
            return False
        if not 1 <= number <= 9999:
            return False
        clean[name.lower()] = (name, number)
    rows = list(clean.values())
    conn = None
    try:
        init_table(db_path)
        conn = sqlite3.connect(db_path, timeout=30.0)
        conn.execute('DELETE FROM channel_numbers')
        conn.executemany(
            'INSERT INTO channel_numbers (name, number) VALUES (?, ?)', rows)
        conn.commit()
    except sqlite3.Error:
        if conn is not None:
            conn.rollback()
        return False
    finally:
        if conn is not None:
            conn.close()
    invalidate(db_path)
    return True

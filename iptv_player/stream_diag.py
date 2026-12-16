"""Readable diagnostics over the local stream_health table (V8).

This is a pure read/aggregate helper; it never blacklists or deletes a stream
without an explicit call from the UI.
"""
import sqlite3
import time

import safe_io

DB_PATH = 'iptv.db'
STALE_DAYS = 30


def _rows(db_path=DB_PATH):
    conn = sqlite3.connect(db_path, timeout=30.0)
    try:
        return conn.execute(
            'SELECT url, ok_count, fail_count, last_ms, last_ok, last_error '
            'FROM stream_health').fetchall()
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def detail(url, db_path=DB_PATH):
    for row in _rows(db_path):
        if row[0] == url:
            return row
    return None


def label(url, row=None, db_path=DB_PATH):
    """Short human-readable health badge (also usable as a tooltip)."""
    row = row or detail(url, db_path)
    if not row:
        return '⬜ Ej testad'
    _u, ok, fail, last_ms, last_ok, error = row
    ok, fail, last_ms = int(ok or 0), int(fail or 0), int(last_ms or 0)
    total = ok + fail
    rate = (100 * ok / total) if total else 0
    age = ''
    if last_ok:
        days = max(0, int((time.time() - float(last_ok)) / 86400))
        age = f' · {days} dagar sedan' if days else ' · idag'
    mark = '🟢' if rate >= 80 else ('🟡' if rate >= 40 else '🔴')
    text = f'{mark} {rate:.0f}% ({ok}✅/{fail}❌) · {last_ms} ms{age}'
    if error:
        # B19/G17: a stored error is an output, never raw text in a badge.
        text += ' · ' + safe_io.redact(str(error))[:60]
    return safe_io.redact(text)


def summary(db_path=DB_PATH):
    rows = _rows(db_path)
    total = len(rows)
    good = sum(1 for r in rows if int(r[1] or 0) > int(r[2] or 0))
    bad = sum(1 for r in rows if int(r[2] or 0) > int(r[1] or 0))
    latencies = [float(r[3] or 0) for r in rows if float(r[3] or 0) > 0]
    return {
        'total': total,
        'good': good,
        'bad': bad,
        'unknown': total - good - bad,
        'avg_ms': int(sum(latencies) / len(latencies)) if latencies else 0,
    }


def worst(limit=40, db_path=DB_PATH):
    """Most unreliable URLs first (by failures, then success rate)."""
    rows = _rows(db_path)
    rows.sort(key=lambda r: (-(int(r[2] or 0)),
                              int(r[1] or 0) / max(1, int(r[1] or 0) + int(r[2] or 0))))
    return rows[:max(0, int(limit))]


def recent(limit=40, db_path=DB_PATH):
    rows = _rows(db_path)
    rows.sort(key=lambda r: float(r[4] or 0), reverse=True)
    return rows[:max(0, int(limit))]


def prune(db_path=DB_PATH, days=STALE_DAYS):
    """Drop health rows never successful for longer than ``days``."""
    cutoff = time.time() - max(1, int(days)) * 86400
    conn = sqlite3.connect(db_path, timeout=30.0)
    try:
        cur = conn.execute(
            'DELETE FROM stream_health WHERE last_ok < ? OR (last_ok = 0 AND last_ms < ?)',
            (cutoff, cutoff))
        conn.commit()
        return max(0, cur.rowcount)
    except sqlite3.Error:
        return 0
    finally:
        conn.close()

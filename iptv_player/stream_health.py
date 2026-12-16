"""Per-URL stream reliability and latency memory (V5).

Local only.  Feeds smart failover: the fastest historically-good URL is tried
first, while failures are remembered without blacklisting prematurely.
"""
import sqlite3
import time

import safe_io

DB_PATH = 'iptv.db'

SCHEMA = """
CREATE TABLE IF NOT EXISTS stream_health (
    url        TEXT PRIMARY KEY,
    ok_count   INTEGER DEFAULT 0,
    fail_count INTEGER DEFAULT 0,
    last_ms    REAL DEFAULT 0,
    last_ok    REAL DEFAULT 0,
    last_error TEXT DEFAULT ''
)
"""


def init_table(db_path=DB_PATH):
    conn = sqlite3.connect(db_path, timeout=30.0)
    try:
        conn.execute(SCHEMA)
        conn.commit()
    finally:
        conn.close()


def record(url, ok=True, latency_ms=0, error='', db_path=DB_PATH):
    if not url:
        return
    init_table(db_path)
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        ok_col = 'ok_count' if ok else 'fail_count'
        conn.execute(
            f'INSERT INTO stream_health (url, {ok_col}, last_ms, last_ok, last_error) '
            'VALUES (?, 1, ?, ?, ?) '
            f'ON CONFLICT(url) DO UPDATE SET {ok_col} = {ok_col} + 1, '
            'last_ms = excluded.last_ms, '
            'last_ok = CASE WHEN excluded.last_ok > 0 THEN excluded.last_ok '
            'ELSE stream_health.last_ok END, '
            'last_error = excluded.last_error',
            (str(url), float(latency_ms or 0),
             float(time.time()) if ok else 0.0, safe_io.redact(str(error or ''))[:200]),
        )
        conn.commit()
        conn.close()
    except sqlite3.Error:
        pass


def stats(url, db_path=DB_PATH):
    init_table(db_path)
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        row = conn.execute(
            'SELECT ok_count, fail_count, last_ms, last_ok, last_error '
            'FROM stream_health WHERE url = ?', (str(url),)
        ).fetchone()
        conn.close()
        if not row:
            return None
        return {'ok': int(row[0] or 0), 'fail': int(row[1] or 0),
                'last_ms': float(row[2] or 0), 'last_ok': float(row[3] or 0),
                'error': str(row[4] or '')}
    except sqlite3.Error:
        return None


def score(url, db_path=DB_PATH):
    """Higher is better: reliability first, then speed, then recency."""
    s = stats(url, db_path)
    if not s:
        return 0.0
    total = s['ok'] + s['fail']
    if total == 0:
        return 0.0
    reliability = s['ok'] / total
    speed = 0.0
    if s['last_ms'] > 0:
        speed = max(0.0, 1.0 - min(1.0, s['last_ms'] / 8000.0))
    recency = 0.0
    if s['last_ok'] > 0:
        age = time.time() - s['last_ok']
        recency = max(0.0, 1.0 - min(1.0, age / (7 * 86400.0)))
    return reliability * 2.0 + speed * 0.6 + recency * 0.4


def rank(urls, db_path=DB_PATH):
    """Return unique URLs ordered by learned quality (best first)."""
    unique = []
    seen = set()
    for url in (urls or []):
        if url and url not in seen:
            seen.add(url)
            unique.append(url)
    return sorted(unique, key=lambda u: (-score(u, db_path), str(u)))


def describe(url, db_path=DB_PATH):
    """Short human-readable tooltip string."""
    s = stats(url, db_path)
    if not s:
        return 'Ingen mätdata ännu'
    parts = [f'✅ {s["ok"]}', f'❌ {s["fail"]}']
    if s['last_ms']:
        parts.append(f'{int(s["last_ms"])} ms')
    if s['error']:
        parts.append(s['error'][:40])
    return '  •  '.join(parts)

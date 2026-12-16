"""Persistent local activity timeline for GaGGo 420 IPTV Pro (V9).

Toasts vanish; this does not.  Playback, recordings, remote commands, catalog
actions, backups and errors all land in one small SQLite table that can be
filtered, searched, exported and pruned.  Nothing is uploaded anywhere.
"""
import os
import re
import sqlite3
import time
from datetime import datetime

DB_PATH = 'iptv.db'
SCHEMA = """
CREATE TABLE IF NOT EXISTS activity (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    ts      REAL NOT NULL,
    kind    TEXT NOT NULL,
    message TEXT NOT NULL,
    detail  TEXT DEFAULT ''
)
"""
KINDS = ('info', 'ok', 'warn', 'error', 'play', 'record', 'remote', 'epg',
         'catalog', 'system', 'backup', 'macro')

# B18: redaction is mandatory. A local fallback regex is a second, weaker
# boundary that misses Bearer/pin:/Xtream forms; fail closed instead.
import safe_io


def _redact(text):
    """One redaction boundary for storage, display and export (V10)."""
    return safe_io.redact(text)


def init_table(db_path=DB_PATH):
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        conn.execute(SCHEMA)
        conn.execute('CREATE INDEX IF NOT EXISTS idx_activity_ts ON activity(ts DESC)')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_activity_kind ON activity(kind, ts DESC)')
        conn.commit()
        conn.close()
    except sqlite3.Error:
        pass


def log(kind, message, detail='', db_path=DB_PATH):
    kind = str(kind or 'info')[:24]
    if kind not in KINDS:
        kind = 'info'
    # V22: redact BEFORE truncating. Cutting a credentialed URL in half removes
    # the '@' boundary redact() needs, which used to persist a partial password
    # in the activity table and in every export of it.
    message = _redact(str(message or ''))[:500]
    detail = _redact(str(detail or ''))[:1000]
    if not message:
        return False
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        conn.execute(SCHEMA)
        conn.execute('INSERT INTO activity (ts, kind, message, detail) VALUES (?, ?, ?, ?)',
                     (time.time(), kind, message, detail))
        conn.commit()
        conn.close()
        return True
    except sqlite3.Error:
        return False


def recent(limit=200, kind='', query='', db_path=DB_PATH, days=0):
    sql = 'SELECT ts, kind, message, detail FROM activity WHERE 1=1'
    args = []
    if days and int(days) > 0:
        sql += ' AND ts >= ?'
        args.append(time.time() - int(days) * 86400)
    if kind and str(kind) != 'Alla':
        sql += ' AND kind = ?'
        args.append(str(kind))
    if query:
        sql += ' AND (lower(message) LIKE ? OR lower(detail) LIKE ?)'
        term = f'%{str(query).strip().lower()}%'
        args.extend([term, term])
    sql += ' ORDER BY ts DESC LIMIT ?'
    args.append(max(1, min(2000, int(limit))))
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        conn.execute(SCHEMA)
        rows = conn.execute(sql, args).fetchall()
        conn.close()
        # V10: old rows written before V10 may still contain raw URLs.
        return [(float(r[0]), str(r[1]), _redact(r[2]), _redact(r[3] or '')) for r in rows]
    except sqlite3.Error:
        return []


def prune(days=30, keep=2000, db_path=DB_PATH):
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        conn.execute(SCHEMA)
        cutoff = time.time() - max(1, int(days)) * 86400
        conn.execute('DELETE FROM activity WHERE ts < ?', (cutoff,))
        conn.execute('DELETE FROM activity WHERE id NOT IN '
                     '(SELECT id FROM activity ORDER BY ts DESC LIMIT ?)', (max(100, int(keep)),))
        conn.commit()
        conn.close()
        return True
    except sqlite3.Error:
        return False


def clear(db_path=DB_PATH):
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        conn.execute(SCHEMA)
        conn.execute('DELETE FROM activity')
        conn.commit()
        conn.close()
        return True
    except sqlite3.Error:
        return False


def export_txt(path, limit=1000, kind='', query='', db_path=DB_PATH):
    """Write a human-readable, redacted report. Returns the path or ''."""
    rows = recent(limit=limit, kind=kind, query=query, db_path=db_path)
    lines = ['GaGGo 420 IPTV Pro — Aktivitetslogg',
             f'Exporterad: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}',
             f'Antal poster: {len(rows)}', '']
    for ts, kind_, message, detail in rows:
        stamp = datetime.fromtimestamp(ts).strftime('%Y-%m-%d %H:%M:%S')
        line = f'[{stamp}] {kind_.upper():8} {message}'
        if detail:
            line += f'  ·  {_redact(detail)}'
        lines.append(_redact(line))
    try:
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(lines) + '\n')
        return path
    except OSError:
        return ''

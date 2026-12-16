"""Persisted channel -> XMLTV mapping for GaGGo 420 IPTV Pro (V9/V10).

The active EPG matcher guesses keys from display names on every call.  This
module stores an explicit, user-editable override plus the ``tvg-id`` parsed
from the user's own M3U files.  It never invents or downloads stream URLs and
contains no credentials.

V10: schema creation happens once per database instead of on every read, and
every connection is closed on both success and failure (the old code leaked a
connection whenever SQLite raised — the 2-second remote-state poll could then
accumulate locks and handles indefinitely).
"""
import json
import os
import re
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime

DB_PATH = 'iptv.db'
SCHEMA = """
CREATE TABLE IF NOT EXISTS channel_epg_map (
    channel_name TEXT PRIMARY KEY COLLATE NOCASE,
    epg_key      TEXT NOT NULL,
    source       TEXT DEFAULT 'manual',
    updated_at   REAL DEFAULT 0,
    normalized_name TEXT DEFAULT ''
)
"""
CREATE_INDEX = ('CREATE INDEX IF NOT EXISTS idx_epg_map_norm '
                'ON channel_epg_map(normalized_name)')
_INITIALIZED = set()
_INIT_LOCK = threading.RLock()


def _connect(db_path=DB_PATH):
    conn = sqlite3.connect(db_path, timeout=30.0)
    marker = os.path.abspath(os.fspath(db_path))
    with _INIT_LOCK:
        if marker not in _INITIALIZED:
            try:
                conn.execute(SCHEMA)
                # V12 D2: idempotent migration. Older databases have no
                # normalized_name column, so 'TV 4' could not find a mapping
                # created for 'TV4'/'tv-4'.
                cols = {row[1] for row in conn.execute(
                    'PRAGMA table_info(channel_epg_map)')}
                if 'normalized_name' not in cols:
                    conn.execute(
                        "ALTER TABLE channel_epg_map ADD COLUMN normalized_name "
                        "TEXT DEFAULT ''")
                conn.execute(CREATE_INDEX)
                rows = conn.execute(
                    'SELECT channel_name FROM channel_epg_map '
                    "WHERE normalized_name IS NULL OR normalized_name = ''").fetchall()
                for (name,) in rows:
                    conn.execute('UPDATE channel_epg_map SET normalized_name = ? '
                                 'WHERE channel_name = ?', (_norm(name), name))
                conn.commit()
                _INITIALIZED.add(marker)
            except sqlite3.Error:
                conn.close()
                raise
    return conn


def init_table(db_path=DB_PATH):
    try:
        with closing(_connect(db_path)):
            pass
        return True
    except sqlite3.Error:
        return False


def _norm(text):
    return ''.join(c for c in str(text or '').lower() if c.isalnum())


def lookup(channel_name, db_path=DB_PATH):
    """Return the explicit XMLTV key for a channel, or ``''``."""
    name = str(channel_name or '').strip()
    if not name:
        return ''
    try:
        with closing(_connect(db_path)) as conn:
            row = conn.execute(
                'SELECT epg_key FROM channel_epg_map WHERE channel_name = ?',
                (name,)).fetchone()
            if not row:
                # V12 D2: tolerate punctuation/spacing differences between an
                # XMLTV label and the user's playlist name.
                row = conn.execute(
                    'SELECT epg_key FROM channel_epg_map WHERE normalized_name = ? '
                    'LIMIT 1', (_norm(name),)).fetchone()
        return str(row[0]) if row and row[0] else ''
    except sqlite3.Error:
        return ''


def set_mapping(channel_name, epg_key, source='manual', db_path=DB_PATH):
    name, key = str(channel_name or '').strip(), str(epg_key or '').strip().lower()
    if not name or not key:
        return False
    try:
        with closing(_connect(db_path)) as conn:
            conn.execute(
                'INSERT INTO channel_epg_map '
                '(channel_name, epg_key, source, updated_at, normalized_name) '
                'VALUES (?, ?, ?, ?, ?) ON CONFLICT(channel_name) DO UPDATE SET '
                'epg_key = excluded.epg_key, source = excluded.source, '
                'updated_at = excluded.updated_at, '
                'normalized_name = excluded.normalized_name',
                (name, key, str(source or 'manual'), time.time(), _norm(name)))
            conn.commit()
        return True
    except sqlite3.Error:
        return False


def remove_mapping(channel_name, db_path=DB_PATH):
    try:
        with closing(_connect(db_path)) as conn:
            conn.execute('DELETE FROM channel_epg_map WHERE channel_name = ?',
                         (str(channel_name or ''),))
            conn.commit()
        return True
    except sqlite3.Error:
        return False


def all_mappings(db_path=DB_PATH):
    try:
        with closing(_connect(db_path)) as conn:
            rows = conn.execute(
                'SELECT channel_name, epg_key, source FROM channel_epg_map '
                'ORDER BY channel_name').fetchall()
        return [(str(r[0]), str(r[1]), str(r[2] or '')) for r in rows]
    except sqlite3.Error:
        return []


def detailed_mappings(db_path=DB_PATH):
    """All overrides with provenance and timestamp (V11 inventory/export)."""
    try:
        with closing(_connect(db_path)) as conn:
            rows = conn.execute(
                'SELECT channel_name, epg_key, source, updated_at '
                'FROM channel_epg_map ORDER BY channel_name').fetchall()
        return [(str(r[0]), str(r[1]), str(r[2] or ''), float(r[3] or 0))
                for r in rows]
    except sqlite3.Error:
        return []


def export_csv(path, db_path=DB_PATH):
    """Write a UTF-8 CSV inventory. Never contains credentials or URLs."""
    try:
        import csv
        with open(path, 'w', encoding='utf-8-sig', newline='') as fh:
            writer = csv.writer(fh)
            writer.writerow(['channel_name', 'epg_key', 'source', 'updated_at'])
            for row in detailed_mappings(db_path):
                writer.writerow([row[0], row[1], row[2],
                                 datetime.fromtimestamp(row[3]).isoformat()
                                 if row[3] else ''])
        return True
    except (OSError, ValueError):
        return False


def export_json(path, db_path=DB_PATH):
    try:
        payload = [{'channel_name': n, 'epg_key': k, 'source': s,
                    'updated_at': t} for n, k, s, t in detailed_mappings(db_path)]
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        return True
    except (OSError, ValueError):
        return False


def candidates(channel_name, limit=12, db_path=DB_PATH):
    """Rank local XMLTV ids/display names against a playlist channel name."""
    key = _norm(channel_name)
    if not key:
        return []
    scored = []
    try:
        with closing(sqlite3.connect(db_path, timeout=30.0)) as conn:
            for cid, raw in conn.execute(
                    'SELECT channel_id, display_names FROM epg_channels'):
                cid = str(cid or '').strip().lower()
                if not cid:
                    continue
                try:
                    names = json.loads(raw or '[]')
                except (ValueError, TypeError):
                    names = []
                best = 0.0
                for candidate in [cid] + [str(n) for n in names[:8]]:
                    n = _norm(candidate)
                    if not n:
                        continue
                    if n == key:
                        best = 1.0
                        break
                    if len(n) >= 6 and len(key) >= 6 and (n.startswith(key) or key.startswith(n)):
                        best = max(best, min(len(n), len(key)) / max(len(n), len(key)))
                    elif n in key or key in n:
                        best = max(best, 0.6)
                if best >= 0.5:
                    label = str(names[0]) if names else cid
                    scored.append((best, cid, label))
    except sqlite3.Error:
        return []
    scored.sort(key=lambda row: (-row[0], row[1]))
    return [(cid, label, round(score, 2)) for score, cid, label in scored[:max(1, int(limit))]]


def import_from_playlist(db_path=DB_PATH):
    """Seed overrides from M3U ``tvg-id`` when the XMLTV id exists locally.

    Returns the number of new mappings.  Existing manual overrides are kept.
    """
    try:
        with closing(sqlite3.connect(db_path, timeout=30.0)) as conn:
            ids = {str(r[0]).strip().lower() for r in conn.execute(
                'SELECT channel_id FROM epg_channels') if r[0]}
            rows = conn.execute(
                "SELECT name, tvg_id FROM channels "
                "WHERE tvg_id <> '' AND tvg_id IS NOT NULL").fetchall()
            # V12 D4: only hand-written overrides are sacred. A stale
            # tvg-id-derived mapping must follow the channel's current id.
            existing = {str(r[0]).lower(): (str(r[1] or 'manual'), str(r[2] or ''))
                        for r in conn.execute(
                            'SELECT channel_name, source, epg_key FROM channel_epg_map')}
    except sqlite3.Error:
        return 0
    added = 0
    for name, tvg_id in rows:
        key = str(tvg_id or '').strip().lower()
        if key not in ids:
            continue
        cname = str(name or '').strip()
        source, old_key = existing.get(cname.lower(), ('', ''))
        if source == 'manual':
            continue
        if source == 'tvg-id' and old_key == key:
            continue
        if set_mapping(cname, key, source='tvg-id', db_path=db_path):
            added += 1
    return added

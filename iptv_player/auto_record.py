"""Auto-record rules for GaGGo 420 IPTV Pro (V6).

Rules live in the local database and match the already-imported, authorised
XMLTV guide.  No crawler, no stream discovery, no credentials.
"""
import json
import sqlite3
import time
from datetime import datetime

import recording_scheduler
import recording_consent

DB_PATH = 'iptv.db'
SCHEMA = """
CREATE TABLE IF NOT EXISTS auto_record_rules (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    channel    TEXT DEFAULT '',
    keyword    TEXT DEFAULT '',
    days       TEXT DEFAULT '[]',
    enabled    INTEGER DEFAULT 1,
    created_at REAL DEFAULT 0,
    genre      TEXT DEFAULT ''
)
"""


def init_table(db_path=DB_PATH):
    conn = sqlite3.connect(db_path, timeout=30.0)
    try:
        conn.execute(SCHEMA)
        # V7: idempotent migration for rule tables created before genres existed.
        columns = {row[1] for row in conn.execute('PRAGMA table_info(auto_record_rules)')}
        if 'genre' not in columns:
            conn.execute("ALTER TABLE auto_record_rules ADD COLUMN genre TEXT DEFAULT ''")
        conn.commit()
    finally:
        conn.close()


def add_rule(channel='', keyword='', days=None, enabled=True, genre='',
             db_path=DB_PATH):
    init_table(db_path)
    if (not str(channel or '').strip() and not str(keyword or '').strip()
            and not str(genre or '').strip()):
        return None
    # V12 C7: Python weekdays are 0-6. Values such as 7 or -1 were stored but
    # could never match, so they silently disabled an otherwise useful rule.
    try:
        clean_days = sorted({int(d) for d in (days or []) if 0 <= int(d) <= 6})
    except (TypeError, ValueError):
        clean_days = []
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        cur = conn.execute(
            'INSERT INTO auto_record_rules '
            '(channel, keyword, days, enabled, created_at, genre) '
            'VALUES (?, ?, ?, ?, ?, ?)',
            (str(channel or '').strip(), str(keyword or '').strip(),
             json.dumps(clean_days),
             1 if enabled else 0, time.time(), str(genre or '').strip()))
        conn.commit()
        rid = cur.lastrowid
        conn.close()
        return rid
    except (sqlite3.Error, ValueError, TypeError):
        return None


def list_rules(db_path=DB_PATH):
    init_table(db_path)
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        rows = conn.execute(
            'SELECT id, channel, keyword, days, enabled, genre '
            'FROM auto_record_rules ORDER BY id ASC').fetchall()
        conn.close()
        out = []
        for rid, channel, keyword, days, enabled, genre in rows:
            try:
                parsed = json.loads(days or '[]')
            except ValueError:
                parsed = []
            out.append({'id': rid, 'channel': channel, 'keyword': keyword,
                        'days': parsed, 'enabled': bool(enabled), 'genre': genre or ''})
        return out
    except sqlite3.Error:
        return []


def rule_snapshot(rule_id, db_path=DB_PATH) -> dict | None:
    """Return a full, undo-ready copy of one rule, or None if unavailable."""
    try:
        rid = int(rule_id)
    except (TypeError, ValueError):
        return None
    conn = None
    try:
        init_table(db_path)
        conn = sqlite3.connect(db_path, timeout=30.0)
        row = conn.execute(
            'SELECT id, channel, keyword, days, enabled, created_at, genre '
            'FROM auto_record_rules WHERE id = ?', (rid,)).fetchone()
    except sqlite3.Error:
        return None
    finally:
        if conn is not None:
            conn.close()
    if not row:
        return None
    try:
        days = json.loads(row[3] or '[]')
        if not isinstance(days, list):
            return None
        created_at = float(row[5] or 0.0)
    except (TypeError, ValueError):
        return None
    return {'id': int(row[0]), 'channel': row[1] or '', 'keyword': row[2] or '',
            'days': days, 'enabled': bool(row[4]), 'created_at': created_at,
            'genre': row[6] or ''}


def restore_rule(snapshot, db_path=DB_PATH) -> bool:
    """Insert (or fully replace) a rule with its exact original id and time."""
    if not isinstance(snapshot, dict):
        return False
    try:
        rid = int(snapshot.get('id'))
        if rid <= 0:
            return False
        created_at = float(snapshot.get('created_at', 0.0) or 0.0)
    except (TypeError, ValueError):
        return False
    raw_days = snapshot.get('days') or []
    if isinstance(raw_days, str):
        try:
            raw_days = json.loads(raw_days)
        except ValueError:
            raw_days = []
    try:
        clean_days = sorted({min(6, max(0, int(d))) for d in raw_days})
    except (TypeError, ValueError):
        clean_days = []
    values = (rid, str(snapshot.get('channel') or '').strip(),
              str(snapshot.get('keyword') or '').strip(),
              json.dumps(clean_days), 1 if snapshot.get('enabled') else 0,
              created_at, str(snapshot.get('genre') or '').strip())
    conn = None
    try:
        init_table(db_path)
        conn = sqlite3.connect(db_path, timeout=30.0)
        conn.execute(
            'INSERT INTO auto_record_rules '
            '(id, channel, keyword, days, enabled, created_at, genre) '
            'VALUES (?, ?, ?, ?, ?, ?, ?) '
            'ON CONFLICT(id) DO UPDATE SET channel=excluded.channel, '
            'keyword=excluded.keyword, days=excluded.days, '
            'enabled=excluded.enabled, created_at=excluded.created_at, '
            'genre=excluded.genre', values)
        conn.commit()
    except sqlite3.Error:
        if conn is not None:
            conn.rollback()
        return False
    finally:
        if conn is not None:
            conn.close()
    return True


def remove_rule(rule_id, db_path=DB_PATH):
    """Delete a rule and return its full snapshot (None on failure/missing)."""
    snapshot = rule_snapshot(rule_id, db_path)
    if snapshot is None:
        return None
    conn = None
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        cur = conn.execute('DELETE FROM auto_record_rules WHERE id = ?',
                           (snapshot['id'],))
        if cur.rowcount != 1:
            return None
        conn.commit()
        return snapshot
    except (sqlite3.Error, ValueError, TypeError):
        if conn is not None:
            conn.rollback()
        return None
    finally:
        if conn is not None:
            conn.close()


def set_enabled(rule_id, enabled, db_path=DB_PATH):
    """Return (True, previous_enabled) on a verified update, else (False, None)."""
    snapshot = rule_snapshot(rule_id, db_path)
    if snapshot is None:
        return (False, None)
    previous = bool(snapshot['enabled'])
    conn = None
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        cur = conn.execute('UPDATE auto_record_rules SET enabled = ? WHERE id = ?',
                           (1 if enabled else 0, snapshot['id']))
        if cur.rowcount != 1:
            return (False, None)
        conn.commit()
        return (True, previous)
    except (sqlite3.Error, ValueError, TypeError):
        if conn is not None:
            conn.rollback()
        return (False, None)
    finally:
        if conn is not None:
            conn.close()


def _matches(rule, channel, title, start_ts, genre=''):
    ch = str(rule.get('channel') or '').strip().lower()
    kw = str(rule.get('keyword') or '').strip().lower()
    wanted_genre = str(rule.get('genre') or '').strip().lower()
    if ch and ch not in str(channel or '').lower():
        return False
    if kw and kw not in str(title or '').lower():
        return False
    if wanted_genre and wanted_genre not in str(genre or '').lower():
        return False
    days = rule.get('days') or []
    if days:
        try:
            valid_days = {int(d) for d in days if 0 <= int(d) <= 6}
            if valid_days and datetime.fromtimestamp(float(start_ts)).weekday() not in valid_days:
                return False
        except (ValueError, OSError, OverflowError):
            return False
    return True


def evaluate(now=None, horizon_hours=48, db_path=DB_PATH, limit=400,
             channel_resolver=None):
    """Schedule future guide entries that match active rules. Returns count.

    ``channel_resolver(label, key)`` may map an EPG display name to the exact
    channel name used by the local playlist, so the scheduler can find it.
    """
    init_table(db_path)
    # V24: automatic rules are opt-in per session. Persisted enabled rules
    # must never schedule anything on startup without a fresh explicit press.
    if not recording_consent.rules_enabled():
        return 0
    try:
        from epg_manager import EPGManager
    except Exception:
        return 0
    rules = [r for r in list_rules(db_path) if r.get('enabled')]
    if not rules:
        return 0
    now = float(now if now is not None else time.time())
    end = now + max(1, int(horizon_hours)) * 3600.0
    epg = EPGManager(db_path)
    added = 0
    try:
        for rule in rules:
            keyword = str(rule.get('keyword') or '').strip()
            genre = str(rule.get('genre') or '').strip()
            channel_filter = str(rule.get('channel') or '').strip()
            if keyword:
                programs = epg.search_programs_with_genre(
                    keyword, now, end, limit=limit, genre=genre)
            elif channel_filter:
                # V22: this helper returns (start, stop, title, genre) for ONE
                # channel, unlike the five-field all-channel searches. Normalise
                # it here so a channel-only rule actually schedules something.
                programs = [
                    (channel_filter, row[0], row[1], row[2],
                     row[3] if len(row) > 3 else '')
                    for row in epg.list_programs_with_genre(
                        channel_filter, now, end, limit=limit, genre=genre)
                    if len(row) >= 3
                ]
            elif genre:
                programs = epg.programs_by_genre(genre, now, end, limit=limit)
            else:
                programs = []
            for entry in programs:
                key, start, stop, title = entry[:4]
                genre_value = entry[4] if len(entry) > 4 else ''
                channel = epg.channel_label(key)
                if channel_resolver is not None:
                    try:
                        channel = channel_resolver(channel, key) or channel
                    except Exception:
                        pass
                if not _matches(rule, channel, title, start, genre_value):
                    continue
                if recording_scheduler.exists(channel, title, start, db_path, stop):
                    continue
                # V12 C3: a rule must never create an overlapping recording.
                if recording_scheduler.has_conflict(start, stop, db_path=db_path):
                    continue
                if recording_scheduler.add(channel, title, start, stop, db_path):
                    added += 1
    except (sqlite3.Error, ValueError, TypeError):
        pass
    return added

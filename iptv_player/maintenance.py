"""Health scoring, auto-maintenance and portable profile bundles (V4).

Everything is local; no cloud, no credentials, no network.
"""
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import time
import zipfile
from contextlib import closing
from datetime import datetime

try:
    import safe_io
except Exception:  # pragma: no cover - standalone script use
    safe_io = None

DB_PATH = 'iptv.db'
BACKUP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'backups')
KEEP_BACKUPS = 5


# ---------- health ----------
def health_score(db_path=DB_PATH):
    """Return (score 0-100, list of (label, detail, points_lost))."""
    issues = []
    score = 100
    if not os.path.isfile(db_path):
        return 0, [('Databas saknas', str(db_path), 100)]
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        result = conn.execute('PRAGMA quick_check').fetchone()
        if str(result[0]).lower() != 'ok':
            issues.append(('Integritet', str(result[0]), 40))
            score -= 40
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        channels = 0
        favourites = 0
        dead = 0
        duplicates = 0
        if 'channels' in tables:
            channels = conn.execute('SELECT COUNT(*) FROM channels').fetchone()[0] or 0
            favourites = conn.execute(
                'SELECT COUNT(*) FROM channels WHERE is_favorite = 1').fetchone()[0] or 0
            duplicates = conn.execute(
                'SELECT COUNT(*) FROM (SELECT lower(name) n, lower(url) u, COUNT(*) c '
                'FROM channels GROUP BY n, u HAVING c > 1)').fetchone()[0] or 0
        if 'dead_urls' in tables:
            dead = conn.execute('SELECT COUNT(*) FROM dead_urls').fetchone()[0] or 0
        conn.close()
    except sqlite3.Error as exc:
        return 0, [('DB-fel', str(exc), 100)]

    if channels and dead > channels * 0.25:
        loss = 20
        issues.append(('Många döda URL:er', f'{dead} / {channels}', loss))
        score -= loss
    if duplicates:
        loss = min(20, 5 * duplicates)
        issues.append(('Dubletter', f'{duplicates} grupper', loss))
        score -= loss
    if channels and favourites == 0:
        issues.append(('Inga favoriter', 'Ctrl+0 för att favoritmarkera', 5))
        score -= 5
    return max(0, score), issues


def vacuum(db_path=DB_PATH):
    """Reclaim space. Returns True on success."""
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        conn.isolation_level = None
        conn.execute('VACUUM')
        conn.close()
        return True
    except sqlite3.Error:
        return False


# ---------- backup rotation ----------
def rotate_backups(backup_dir=BACKUP_DIR, keep=KEEP_BACKUPS):
    """Delete oldest gaggo420_backup_*.zip files beyond ``keep``."""
    removed = []
    try:
        names = [os.path.join(backup_dir, n) for n in os.listdir(backup_dir)
                 if n.startswith('gaggo420_backup_') and n.lower().endswith('.zip')]
        names.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        for path in names[max(0, int(keep)):]:
            try:
                os.unlink(path)
                removed.append(os.path.basename(path))
            except OSError:
                pass
    except OSError:
        pass
    return removed


# ---------- portable profile bundle ----------
PROFILE_FILES = {
    'session.json': 'session.json',
    'alerts.json': 'alerts.json',
    # V9: media_catalog.json holds the user's TMDB API key. It is a credential
    # and must never be written into a shareable profile bundle. Watchlist and
    # other portable catalog data are exported from the DB instead (below).
}

# V20: bundles without profile_meta.json are accepted only when they still
# contain a member produced by a known legacy exporter.
_LEGACY_PROFILE_MEMBERS = (
    'favorites.json', 'history.json', 'session.json', 'alerts.json',
    'v7_state.json', 'v9_state.json', 'v12_state.json',
)

# V10: fields that may carry playback credentials (Xtream user:pass@ URLs,
# tokens in query strings). They are portable UI state, not portable secrets.
_SENSITIVE_KEYS = {'channel_url', 'last_url', 'url', 'username', 'password',
                  'api_key', 'tmdb_api_key', 'token', 'remote_pin', 'pin'}


def _clean_json(node):
    """Recursively remove credential-bearing fields from a parsed document."""
    hard_secrets = {'password', 'api_key', 'tmdb_api_key', 'token',
                    'remote_pin', 'pin', 'username'}
    if isinstance(node, dict):
        result = {}
        for key, value in node.items():
            if str(key).lower() in hard_secrets:
                result[key] = '***'
            elif str(key).lower() in _SENSITIVE_KEYS:
                result[key] = safe_io.redact(value) if safe_io else '***'
            else:
                result[key] = _clean_json(value)
        return result
    if isinstance(node, list):
        return [_clean_json(v) for v in node]
    if isinstance(node, str) and safe_io:
        return safe_io.redact(node)
    return node


def _sanitize_json_text(text):
    """V12: one sanitizer for BOTH export and import.

    Returns sanitized JSON text, or ``None`` when the input is not valid JSON.
    Callers must fail closed on ``None`` — a bundle must never be able to smuggle
    a plaintext PIN/Xtream URL into the local app state.
    """
    try:
        data = json.loads(text)
    except (ValueError, TypeError, UnicodeDecodeError):
        return None
    return json.dumps(_clean_json(data), ensure_ascii=False, indent=2)


def _sanitized_json_file(path):
    """Read a small JSON file with all credential-bearing fields removed."""
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            text = fh.read()
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return _sanitize_json_text(text)


def export_profile(out_path, db_path=DB_PATH):
    """Export favourites + watchlist + local settings into one ZIP.

    Never includes credentials (Xtream passwords stay in the DB and are not
    written into the bundle).
    """
    import session_manager
    import alerts
    written = []
    try:
        with zipfile.ZipFile(out_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            # Portable data: favourites + recent history (no credentials).
            with closing(sqlite3.connect(db_path, timeout=30.0)) as conn:
                favs = conn.execute(
                    'SELECT name, url, group_name FROM channels WHERE is_favorite = 1'
                ).fetchall()
                hist = conn.execute(
                    'SELECT title, url, group_name FROM watch_history ORDER BY id DESC LIMIT 100'
                ).fetchall()
            # V13 P0: a "credential-free" bundle must really be credential-free.
            # V10 only redacted the ``url`` field; a crafted channel *name* or
            # group can also carry user:pass@host or a token query parameter.
            # Run the whole document through the one sanitizer instead.
            redact = safe_io.redact if safe_io else (lambda s: str(s))
            def _bundle_json(rows):
                text = json.dumps(rows, ensure_ascii=False, indent=2)
                return _sanitize_json_text(text) or json.dumps([], ensure_ascii=False)
            # V21: a one-way fingerprint lets import restore a real, playable
            # URL from the local DB without ever exporting that URL.
            def _fp(value):
                return hashlib.sha256(str(value or '').encode('utf-8')).hexdigest()
            zf.writestr('favorites.json', _bundle_json(
                [{'name': n, 'url': redact(u), 'group_name': g, 'fp': _fp(u)}
                 for n, u, g in favs]))
            zf.writestr('history.json', _bundle_json(
                [{'title': t, 'url': redact(u), 'group_name': g, 'fp': _fp(u)}
                 for t, u, g in hist]))
            written.append('favorites.json')
            written.append('history.json')
            # Optional local JSON files.
            base = os.path.dirname(os.path.abspath(__file__))
            for name in PROFILE_FILES:
                path = os.path.join(base, name)
                if os.path.isfile(path) and os.path.getsize(path) < 2 * 1024 * 1024:
                    # V10: never ship the raw playback URL — Xtream links can
                    # contain user:pass@host or a password query parameter.
                    safe = _sanitized_json_file(path)
                    # V11: fail closed. The previous fallback wrote the raw
                    # file (possibly containing Xtream URLs/PIN) into a bundle
                    # that is explicitly documented as credential-free.
                    if safe is not None:
                        zf.writestr(name, safe)
                        written.append(name)
                    else:
                        try:
                            import activity_log
                            activity_log.log('warn', f'Profilpaket: {name} utelämnad '
                                                     '(kunde inte saneras)')
                        except Exception:
                            pass
            # V7: portable automation + identity data. No credentials, no
            # Xtream details, no QSettings secrets (e.g. remote PIN) exported.
            v7 = {'rules': [], 'numbers': [], 'macros': {}}
            try:
                with closing(sqlite3.connect(db_path, timeout=30.0)) as conn:
                    try:
                        v7['rules'] = [dict(zip(
                            ('channel', 'keyword', 'days', 'enabled', 'genre'), row))
                            for row in conn.execute(
                                'SELECT channel, keyword, days, enabled, genre '
                                'FROM auto_record_rules')]
                    except sqlite3.Error:
                        pass
                    try:
                        v7['numbers'] = [{'name': n, 'number': num} for n, num in
                                         conn.execute('SELECT name, number FROM channel_numbers')]
                    except sqlite3.Error:
                        pass
            except sqlite3.Error:
                pass
            macro_path = os.path.join(base, 'macros.json')
            if os.path.isfile(macro_path) and os.path.getsize(macro_path) < 512 * 1024:
                try:
                    with open(macro_path, 'r', encoding='utf-8') as fh:
                        v7['macros'] = json.load(fh)
                except (OSError, ValueError):
                    v7['macros'] = {}
            zf.writestr('v7_state.json', json.dumps(
                v7, ensure_ascii=False, indent=2))
            written.append('v7_state.json')
            # V9: portable user data that used to be lost on a profile move.
            # media_sources (Xtream credentials), media_catalog.json (TMDB key)
            # and QSettings (remote PIN) are deliberately NOT included.
            v9 = {}
            try:
                with closing(sqlite3.connect(db_path, timeout=30.0)) as conn:
                    for key, sql in (
                            ('saved', 'SELECT uid, title, kind, saved_at FROM media_saved'),
                            ('positions', 'SELECT url_key, title, position_ms, duration_ms, '
                                          'updated_at FROM playback_positions'),
                            ('schedules', 'SELECT channel_name, title, start_ts, stop_ts, '
                                          'status, created_at FROM scheduled_recordings'),
                            ('epg_map', 'SELECT channel_name, epg_key, source FROM channel_epg_map')):
                        try:
                            v9[key] = [list(row) for row in conn.execute(sql)]
                        except sqlite3.Error:
                            v9[key] = []
            except sqlite3.Error:
                v9 = {}
            # V13 P0: ``url_key`` is the raw playback URL (Xtream credentials
            # live in its path). A shareable bundle must never contain it.
            # Replace it with a one-way SHA-256 fingerprint; import skips
            # fingerprints because a hash cannot be played or resumed.
            positions = []
            for row in (v9.get('positions') or []):
                if not isinstance(row, (list, tuple)) or not row:
                    continue
                item = list(row[:5])
                item[0] = hashlib.sha256(str(item[0]).encode('utf-8')).hexdigest()
                if len(item) > 1:
                    item[1] = redact(item[1])
                positions.append(item)
            v9['positions'] = positions
            v9_text = _sanitize_json_text(json.dumps(v9, ensure_ascii=False))
            zf.writestr('v9_state.json', v9_text or
                        json.dumps({'positions': []}, ensure_ascii=False))
            written.append('v9_state.json')
            # V12: portable Smart Collections. Definitions are validated and
            # contain no URL field at all; the whole document still goes
            # through the one redaction/sanitization boundary.
            v12 = {'collections': []}
            try:
                import smart_collections
                for col in smart_collections.load(db_path):
                    definition = smart_collections.normalize_definition(
                        col.get('definition'))
                    if col.get('name') and definition:
                        v12['collections'].append({
                            'name': col['name'], 'definition': definition})
            except Exception:
                pass
            v12_text = _sanitize_json_text(json.dumps(v12, ensure_ascii=False))
            zf.writestr('v12_state.json', v12_text or
                        json.dumps({'collections': []}, ensure_ascii=False))
            written.append('v12_state.json')
            zf.writestr('profile_meta.json', json.dumps({
                'version': 5,  # kept for V5–V7 importer compatibility
                'format': 6,   # V9 additions; V10 hardens the contents in place
                'exported_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'note': 'GaGGo 420 profile v6 — favourites, history, rules, macros, '
                        'channel numbers, watchlist, positions, schedules, EPG map. '
                        'No credentials or API keys. V10: all URLs are redacted.',
            }, ensure_ascii=False, indent=2))
        return written
    except (OSError, sqlite3.Error, zipfile.BadZipFile, ValueError):
        return []


def snapshot_profile_state(db_path=DB_PATH):
    """V13: capture local rows/files before a profile import (for undo)."""
    base = os.path.dirname(os.path.abspath(__file__))
    snap = {'tables': {}, 'files': {}}
    specs = (
        ('favorites', "SELECT name, url FROM channels WHERE is_favorite = 1"),
        ('playback_positions', 'SELECT url_key, title, position_ms, duration_ms, '
                               'updated_at FROM playback_positions'),
        ('channel_epg_map', 'SELECT channel_name, epg_key, source FROM channel_epg_map'),
        ('scheduled_recordings', 'SELECT channel_name, title, start_ts, stop_ts, '
                                 'status, created_at FROM scheduled_recordings'),
    )
    conn = None
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        for name, sql in specs:
            try:
                snap['tables'][name] = [list(r) for r in conn.execute(sql)]
            except sqlite3.Error:
                snap['tables'][name] = []
    except sqlite3.Error:
        pass
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    for name in ('session.json', 'alerts.json', 'macros.json'):
        path = os.path.join(base, name)
        try:
            with open(path, 'rb') as fh:
                snap['files'][name] = fh.read()
        except OSError:
            snap['files'][name] = None
    return snap


def restore_profile_snapshot(snapshot, db_path=DB_PATH):
    """Restore a snapshot taken by :func:`snapshot_profile_state`."""
    if not isinstance(snapshot, dict):
        return False
    base = os.path.dirname(os.path.abspath(__file__))

    # V20: stage and validate EVERY JSON payload before touching the DB or any
    # original file. A malformed bundle can no longer leave half a restore.
    staged = []
    for name, data in (snapshot.get('files') or {}).items():
        if not re.fullmatch(r'[a-z_]+\.json', str(name)):
            continue
        target = os.path.join(base, str(name))
        if data is None:
            staged.append([target, None, None])
            continue
        try:
            if isinstance(data, (bytes, bytearray)):
                payload = bytes(data)
                text = payload.decode('utf-8')
            else:
                payload = str(data)
                text = payload
            json.loads(text)
        except (UnicodeDecodeError, ValueError, TypeError):
            return False
        staged.append([target, payload, None])

    conn = None
    temps = []
    replaced = []
    originals = {}

    def _undo_files():
        for target in reversed(replaced):
            try:
                original = originals.get(target)
                if original is None:
                    if os.path.exists(target):
                        os.remove(target)
                else:
                    with open(target, 'wb') as fh:
                        fh.write(original)
            except OSError:
                pass

    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        conn.execute('BEGIN IMMEDIATE')
        tables = snapshot.get('tables') or {}
        favs = tables.get('favorites') or []
        db_ok = True
        try:
            conn.execute('UPDATE channels SET is_favorite = 0')
            for name, url in favs:
                conn.execute(
                    'UPDATE channels SET is_favorite = 1 '
                    'WHERE lower(name) = lower(?) OR url = ?', (name, url))
        except sqlite3.Error:
            # V19: a partial restore is not a successful restore.
            db_ok = False
        for table, sql in (
                ('playback_positions', 'INSERT INTO playback_positions '
                 '(url_key, title, position_ms, duration_ms, updated_at) '
                 'VALUES (?,?,?,?,?)'),
                ('channel_epg_map', 'INSERT INTO channel_epg_map '
                 '(channel_name, epg_key, source) VALUES (?,?,?)'),
                ('scheduled_recordings', 'INSERT INTO scheduled_recordings '
                 '(channel_name, title, start_ts, stop_ts, status, created_at) '
                 'VALUES (?,?,?,?,?,?)')):
            if not db_ok:
                break
            try:
                conn.execute(f'DELETE FROM {table}')
                rows = tables.get(table) or []
                if rows:
                    conn.executemany(sql, [tuple(r) for r in rows])
            except sqlite3.Error:
                # V19: never report a full snapshot restore after a failed table.
                db_ok = False
        if not db_ok:
            conn.rollback()
            return False

        # V20: write into sibling temp paths first. atomic_write() reports
        # failure as '', so check it before any original is replaced.
        for item in staged:
            target, payload, _tmp = item
            if payload is None:
                continue
            fd, tmp = tempfile.mkstemp(
                prefix='.gaggo_restore_', suffix='.json',
                dir=os.path.dirname(target) or base)
            os.close(fd)
            temps.append(tmp)
            if safe_io:
                written = safe_io.atomic_write(tmp, payload, binary=True)
            else:
                try:
                    mode = 'wb' if isinstance(payload, (bytes, bytearray)) else 'w'
                    kwargs = {} if mode == 'wb' else {'encoding': 'utf-8'}
                    with open(tmp, mode, **kwargs) as fh:
                        fh.write(payload)
                    written = tmp
                except (OSError, TypeError, ValueError):
                    written = ''
            if not written:
                conn.rollback()
                return False
            item[2] = tmp

        # Remember originals so a later failure can undo every replacement.
        for target, _payload, _tmp in staged:
            try:
                with open(target, 'rb') as fh:
                    originals[target] = fh.read()
            except OSError:
                originals[target] = None

        for target, payload, tmp in staged:
            try:
                if payload is None:
                    if os.path.exists(target):
                        os.remove(target)
                else:
                    os.replace(tmp, target)
            except OSError:
                _undo_files()
                conn.rollback()
                return False
            replaced.append(target)

        # V20: the database is committed LAST, after every file landed.
        conn.commit()
        return True
    except sqlite3.Error:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        _undo_files()
        return False
    finally:
        for tmp in temps:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def import_profile(in_path, db_path=DB_PATH):
    """Merge favourites/history from a profile bundle. Returns counts."""
    counts = {'favorites': 0, 'history': 0, 'files': 0, 'errors': 0}
    conn = None
    deferred_collections = []
    v7 = {}
    try:
        # V10: defence in depth against hostile/broken bundles.
        if safe_io and not safe_io.safe_member_names(in_path):
            return counts
        with zipfile.ZipFile(in_path, 'r') as zf:
            names = set(zf.namelist())
            if any(info.file_size > 32 * 1024 * 1024 for info in zf.infolist()):
                return counts
            # V20: refuse unknown/future bundle formats before a single row is
            # imported. Format 6 is current; 1..5 are accepted legacy bundles.
            if 'profile_meta.json' in names:
                try:
                    meta = json.loads(zf.read('profile_meta.json').decode('utf-8'))
                except (ValueError, UnicodeDecodeError, OSError):
                    counts['errors'] += 1
                    return counts
                fmt = meta.get('format') if isinstance(meta, dict) else None
                if isinstance(fmt, bool) or not isinstance(fmt, int) or not (1 <= fmt <= 6):
                    counts['errors'] += 1
                    return counts
            elif not any(name in names for name in _LEGACY_PROFILE_MEMBERS):
                counts['errors'] += 1
                return counts
            def _read_member(member):
                if member not in names:
                    return []
                try:
                    return json.loads(zf.read(member).decode('utf-8')) or []
                except (ValueError, UnicodeDecodeError, OSError):
                    counts['errors'] += 1
                    return []
            favs = _read_member('favorites.json')
            hist = _read_member('history.json')
            conn = sqlite3.connect(db_path, timeout=30.0)
            # V13 P1: one explicit transaction for ALL database writes. Nested
            # writers (collections/macros/state files) are deferred until after
            # COMMIT, so a lock cannot leave a half-imported profile behind.
            conn.execute('BEGIN IMMEDIATE')
            # V21: exported URLs are redacted and therefore NOT playable. An
            # import must resolve the one-way fingerprint back to the real URL
            # already present locally; otherwise it falls back to the name and
            # never invents a URL. Counts come from the actual row changes.
            def _fp(value):
                return hashlib.sha256(str(value or '').encode('utf-8')).hexdigest()
            fingerprints = {}
            for table in ('channels', 'watch_history'):
                try:
                    for (raw,) in conn.execute(
                            'SELECT DISTINCT url FROM %s WHERE url IS NOT NULL' % table):
                        if raw:
                            fingerprints.setdefault(_fp(raw), str(raw))
                except sqlite3.Error:
                    pass
            counts['skipped_urls'] = 0
            for fav in (favs or []):
                if not isinstance(fav, dict) or not fav.get('url'):
                    continue
                raw = fingerprints.get(str(fav.get('fp') or ''), '')
                name = str(fav.get('name', ''))
                cur = conn.execute(
                    'UPDATE channels SET is_favorite = 1 WHERE lower(name) = lower(?) '
                    'OR (? <> "" AND url = ?)', (name, raw, raw))
                counts['favorites'] += max(0, int(cur.rowcount or 0))
            for h in (hist or []):
                if not isinstance(h, dict) or not h.get('url'):
                    continue
                # V12/V21: history rows stay redacted at rest — they are a
                # journal, not a playback source. The fingerprint is only used
                # by favourites, which must resolve to a real local URL.
                url = safe_io.redact(str(h['url'])) if safe_io else str(h['url'])
                if '***' in url:
                    counts['skipped_urls'] += 1
                # V9: watch_history has no UNIQUE constraint, so INSERT OR
                # IGNORE duplicated rows on every re-import. Check first.
                exists = conn.execute(
                    'SELECT 1 FROM watch_history WHERE url = ? AND title = ? LIMIT 1',
                    (url, str(h.get('title', '')))).fetchone()
                if exists:
                    continue
                cur = conn.execute(
                    'INSERT INTO watch_history '
                    '(title, url, group_name, watched_at) VALUES (?, ?, ?, ?)',
                    (str(h.get('title', '')), url,
                     str(h.get('group_name', 'Importerat')),
                     datetime.now().strftime('%Y-%m-%d %H:%M')))
                counts['history'] += 1 if cur.rowcount else 0
            # V7: merge automation + identity data independently so one bad
            # member can never break favourites/history. Old bundles have none.
            if 'v7_state.json' in names:
                try:
                    v7 = json.loads(zf.read('v7_state.json').decode('utf-8')) or {}
                except (ValueError, UnicodeDecodeError):
                    v7 = {}
                for rule in (v7.get('rules') or []):
                    if not isinstance(rule, dict):
                        continue
                    try:
                        channel = str(rule.get('channel', ''))
                        keyword = str(rule.get('keyword', ''))
                        genre = str(rule.get('genre', ''))
                        # V13 P1: one malformed rule used to raise ValueError
                        # outside the handler and abort the *entire* import,
                        # while the GUI still reported all counts as success.
                        raw_days = rule.get('days', '[]')
                        days = json.loads(raw_days) if isinstance(raw_days, str) else raw_days
                        if not isinstance(days, (list, tuple)):
                            days = []
                        days = json.dumps([int(d) for d in days
                                           if isinstance(d, int) and not isinstance(d, bool)
                                           and 0 <= d <= 6])
                        raw_enabled = str(rule.get('enabled', 1)).strip().lower()
                        enabled = 0 if raw_enabled in ('0', 'false', 'no', 'off', '') else 1
                        created = float(rule.get('created_at', 0) or 0)
                        if not (0 <= created <= time.time() + 86400):
                            created = time.time()
                        if conn.execute(
                                'SELECT 1 FROM auto_record_rules '
                                'WHERE channel = ? AND keyword = ? AND genre = ? LIMIT 1',
                                (channel, keyword, genre)).fetchone():
                            continue
                        conn.execute(
                            'INSERT INTO auto_record_rules '
                            '(channel, keyword, days, enabled, created_at, genre) '
                            'VALUES (?, ?, ?, ?, ?, ?)',
                            (channel, keyword, days, enabled, created, genre))
                        counts['rules'] = counts.get('rules', 0) + 1
                    except (sqlite3.Error, TypeError, ValueError, OverflowError):
                        counts['errors'] += 1
                        continue
                for number in (v7.get('numbers') or []):
                    if not isinstance(number, dict) or not number.get('name'):
                        continue
                    try:
                        conn.execute(
                            'INSERT INTO channel_numbers (name, number) VALUES (?, ?) '
                            'ON CONFLICT(name) DO UPDATE SET number = excluded.number',
                            (str(number['name']), int(number['number'])))
                        counts['numbers'] = counts.get('numbers', 0) + 1
                    except (sqlite3.Error, TypeError, ValueError):
                        continue
            # V9: restore portable catalog/playback state. Never restore
            # media_sources or any credential-bearing file from a bundle.
            if 'v9_state.json' in names:
                try:
                    raw = zf.read('v9_state.json')
                    # V13 P0: a foreign bundle could put raw Xtream URLs into
                    # url_key. Sanitize the whole document before it reaches
                    # the local database, exactly like every other member.
                    safe = (_sanitize_json_text(raw.decode('utf-8'))
                            if len(raw) < 2 * 1024 * 1024 else None)
                    v9 = json.loads(safe) if safe else {}
                except (ValueError, UnicodeDecodeError):
                    v9 = {}
                epg_cols = set()
                try:
                    epg_cols = {r[1] for r in conn.execute(
                        'PRAGMA table_info(channel_epg_map)')}
                except sqlite3.Error:
                    pass
                for key in ('saved', 'positions', 'schedules', 'epg_map'):
                    for row in (v9.get(key) or []):
                        if not isinstance(row, (list, tuple)):
                            continue
                        try:
                            if key == 'saved':
                                conn.execute('INSERT OR IGNORE INTO media_saved '
                                             '(uid, title, kind, saved_at) VALUES (?,?,?,?)',
                                             tuple(row[:4]))
                            elif key == 'positions':
                                ukey = str(row[0] or '') if row else ''
                                # V13: SHA-256 fingerprints exported by V13
                                # cannot be resumed — skip them instead of
                                # filling the table with unusable placeholders.
                                if re.fullmatch(r'[0-9a-f]{64}', ukey):
                                    continue
                                if conn.execute(
                                        'SELECT 1 FROM playback_positions WHERE url_key = ? '
                                        'LIMIT 1', (ukey,)).fetchone():
                                    continue  # keep the local resume position
                                conn.execute('INSERT INTO playback_positions '
                                             '(url_key, title, position_ms, duration_ms, updated_at) '
                                             'VALUES (?,?,?,?,?)', tuple(row[:5]))
                            elif key == 'schedules':
                                # V10: V9 deduped everything except schedules.
                                # Re-importing duplicated every recording and
                                # made the scheduler fire twice.
                                if len(row) < 3:
                                    continue
                                start = float(row[2])
                                stop = float(row[3]) if len(row) > 3 else start + 3600
                                if not (start < stop):
                                    raise ValueError('bad interval')
                                if conn.execute(
                                        'SELECT 1 FROM scheduled_recordings '
                                        'WHERE channel_name = ? AND title = ? '
                                        'AND ABS(start_ts - ?) < 60 LIMIT 1',
                                        (row[0], row[1], start)).fetchone():
                                    continue
                                conn.execute('INSERT INTO scheduled_recordings '
                                             '(channel_name, title, start_ts, stop_ts, status, created_at) '
                                             'VALUES (?,?,?,?,?,?)',
                                             (row[0], row[1], start, stop,
                                              str(row[4]) if len(row) > 4 else 'pending',
                                              float(row[5]) if len(row) > 5 else time.time()))
                            elif key == 'epg_map':
                                if len(row) < 2:
                                    continue
                                cname = str(row[0] or '')
                                existing = conn.execute(
                                    'SELECT source FROM channel_epg_map WHERE channel_name = ? '
                                    'LIMIT 1', (cname,)).fetchone()
                                # V13: never overwrite a hand-written mapping
                                # or a locally learned one with bundle data.
                                if existing:
                                    continue
                                source = str(row[2]) if len(row) > 2 else 'import'
                                if 'normalized_name' in epg_cols:
                                    norm = re.sub(r'[^a-z0-9]', '', cname.lower())
                                    conn.execute(
                                        'INSERT INTO channel_epg_map '
                                        '(channel_name, normalized_name, epg_key, source) '
                                        'VALUES (?,?,?,?)', (cname, norm, str(row[1]), source))
                                else:
                                    conn.execute('INSERT INTO channel_epg_map '
                                                 '(channel_name, epg_key, source) VALUES (?,?,?)',
                                                 (cname, str(row[1]), source))
                            counts[key] = counts.get(key, 0) + 1
                        except (sqlite3.Error, TypeError, ValueError, OverflowError):
                            counts['errors'] += 1
                            continue
                try:
                    import epg_manager
                    epg_manager.invalidate_resolve_cache()
                except Exception:
                    pass
            # V12: restore rule-based collections through the same validated
            # writer the GUI uses. Malformed definitions are skipped, never
            # coerced into "match everything".
            if 'v12_state.json' in names:
                try:
                    raw = zf.read('v12_state.json')
                    safe = _sanitize_json_text(raw.decode('utf-8')) if len(raw) < 2 * 1024 * 1024 else None
                    data = json.loads(safe) if safe else {}
                    import smart_collections
                    for item in (data.get('collections') or [])[:smart_collections.MAX_RULES]:
                        if not isinstance(item, dict):
                            continue
                        name = str(item.get('name') or '').strip()[:smart_collections.MAX_VALUE]
                        definition = smart_collections.normalize_definition(item.get('definition'))
                        if name and definition:
                            # Deferred: smart_collections.save() opens its own
                            # connection and must not run inside our transaction.
                            deferred_collections.append((name, definition))
                except Exception:
                    counts['errors'] += 1
            conn.commit()
            conn.close()
            conn = None
            for name, definition in deferred_collections:
                try:
                    import smart_collections
                    if smart_collections.save(name, definition, db_path):
                        counts['collections'] = counts.get('collections', 0) + 1
                    else:
                        counts['errors'] += 1
                except Exception:
                    counts['errors'] += 1
            if 'v7_state.json' in names:
                try:
                    v7 = v7 if 'v7' in locals() else {}
                    macros_data = _clean_json(v7.get('macros') or {})
                    if isinstance(macros_data, dict) and macros_data:
                        import macros
                        if macros.save(macros_data):
                            counts['macros'] = len(macros_data)
                except Exception:
                    pass
            # V12: restore small JSON state files ONLY after sanitizing them.
            # The V10/V11 exporter already strips credentials, but importing a
            # foreign bundle used to write its raw bytes straight into the app
            # directory — reintroducing plaintext PINs and Xtream URLs.
            base = os.path.dirname(os.path.abspath(__file__))
            for name in ('session.json', 'alerts.json'):
                if name not in names:
                    continue
                try:
                    data = zf.read(name)
                    if len(data) >= 2 * 1024 * 1024:
                        continue
                    safe = _sanitize_json_text(data.decode('utf-8'))
                    if safe is None:
                        # Fail closed, exactly like the exporter. Never let a
                        # malformed bundle replace a working state file.
                        try:
                            import activity_log
                            activity_log.log('warn', f'Profilimport: {name} utelämnad '
                                                     '(kunde inte saneras)')
                        except Exception:
                            pass
                        continue
                    target = os.path.join(base, name)
                    if safe_io and safe_io.atomic_write(target, safe):
                        counts['files'] += 1
                    elif not safe_io:
                        with open(target, 'w', encoding='utf-8') as fh:
                            fh.write(safe)
                        counts['files'] += 1
                except (OSError, UnicodeDecodeError):
                    pass
        return counts
    except (OSError, sqlite3.Error, zipfile.BadZipFile, ValueError,
            KeyError, TypeError, OverflowError):
        counts['errors'] += 1
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        return counts
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

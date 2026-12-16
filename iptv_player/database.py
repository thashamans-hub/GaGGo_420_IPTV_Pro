import os, sqlite3, json, re, threading
from contextlib import contextmanager

_db_instances = {}
_db_lock = threading.RLock()
# V13: once close() has been called for a path, get_database() must not
# silently resurrect it from a late worker thread.
_closed_paths = set()

# V10: observable, one-shot schema migrations.  Without a version marker a
# failed ALTER was swallowed and every later channel write silently rolled back
# an entire scan because add_channel() still selected the missing column.
SCHEMA_VERSION = 1

def _resolve_db_path(db_path=None):
    return os.path.realpath(os.path.abspath(db_path or 'iptv.db'))

def get_database(db_path=None):
    path = _resolve_db_path(db_path)
    with _db_lock:
        if path in _closed_paths:
            raise RuntimeError('Databasen är redan stängd — använd reopen() '
                               'för en kontrollerad omstart.')
        inst = _db_instances.get(path)
        if inst is None or inst.conn is None:
            inst = ChannelDatabase(db_path or 'iptv.db')
            _db_instances[path] = inst
        return inst

class ChannelDatabase:
    def __init__(self, db_path='iptv.db'):
        self.db_path = db_path
        self._closed = False
        self._lock = threading.RLock()
        # V11: a batch owns one transaction for its whole lifetime. The old
        # instance-wide counter released its lock before `yield`, so another
        # thread's _commit() could publish a half-imported M3U.
        self._tx_lock = threading.RLock()
        self._local = threading.local()
        self.conn = sqlite3.connect(self.db_path, timeout=30.0, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute('PRAGMA journal_mode=WAL')
        self.conn.execute('PRAGMA synchronous=NORMAL')
        self.conn.execute('''CREATE TABLE IF NOT EXISTS dead_urls (url TEXT PRIMARY KEY)''')
        self.conn.execute('''CREATE TABLE IF NOT EXISTS channels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL COLLATE NOCASE,
            url TEXT NOT NULL,
            group_name TEXT DEFAULT 'General',
            tvg_logo TEXT DEFAULT '',
            tvg_id TEXT DEFAULT '',
            is_favorite INTEGER DEFAULT 0,
            backup_urls TEXT DEFAULT '[]'
        )''')
        self.conn.execute('CREATE INDEX IF NOT EXISTS idx_channels_favorite_name ON channels(is_favorite, name)')
        self.conn.execute('CREATE INDEX IF NOT EXISTS idx_channels_url ON channels(url)')
        self._migrate()
        self._commit()
        self._init_movie_tv_tables()

    def _migrate(self):
        """Run versioned migrations once; fail loudly instead of corrupting scans."""
        version = int(self.conn.execute('PRAGMA user_version').fetchone()[0] or 0)
        if version >= SCHEMA_VERSION:
            return
        # v1: XMLTV id storage (V9).  Safe to re-check even on a legacy DB.
        if 'tvg_id' not in {row[1] for row in self.conn.execute('PRAGMA table_info(channels)')}:
            try:
                self.conn.execute("ALTER TABLE channels ADD COLUMN tvg_id TEXT DEFAULT ''")
            except sqlite3.Error as exc:
                # Never continue with a half-migrated schema: add_channel()
                # would raise inside batch() and roll back every scanned row.
                raise sqlite3.DatabaseError(f'Kunde inte migrera channels.tvg_id: {exc}') from exc
        self.conn.execute(f'PRAGMA user_version = {SCHEMA_VERSION}')

    def _clean_name(self, name):
        cleaned = re.sub(r'\s*[\(\[][^\)\]]*[\)\]]', '', (name or '')).strip()
        return cleaned if len(cleaned) >= 2 else (name or '').strip()

    def _row_to_dict(self, row):
        raw = dict(row)
        try: backups = json.loads(raw.get('backup_urls') or '[]')
        except Exception: backups = []
        grp = raw.get('group_name') or 'General'
        return {'id': raw.get('id'), 'name': raw.get('name', 'Unknown'), 'url': raw.get('url', ''),
                'group_name': grp, 'group': grp, 'tvg_logo': raw.get('tvg_logo') or '',
                'tvg_id': raw.get('tvg_id') or '',
                'is_favorite': bool(raw.get('is_favorite', 0)), 'backup_urls': backups[:5]}

    def ensure_open(self):
        """V13: fail loudly instead of reopening a DB during shutdown."""
        if self._closed or self.conn is None:
            raise RuntimeError('Databasen är stängd (V13 Safe State Guardian).')
        return self.conn

    @property
    def _batch_depth(self):
        """V11: compatibility view of the current thread's batch depth."""
        return self._depth()

    def _depth(self):
        return int(getattr(self._local, 'batch_depth', 0) or 0)

    def _set_depth(self, value):
        self._local.batch_depth = value

    def _commit(self):
        """Commit only outside an explicit batch, avoiding per-row fsyncs.

        V19: report the real commit outcome. Callers such as ``set_favorite``
        must never announce a saved preference when SQLite refused it.
        """
        with self._tx_lock:
            if self._depth() == 0:
                try:
                    self.conn.commit()
                except sqlite3.Error:
                    return False
            return True

    @contextmanager
    def batch(self):
        """Group many channel writes into one atomic, thread-owned transaction."""
        self.ensure_open()
        # V11: hold the transaction lock across the whole context so no other
        # thread can commit or open a competing batch while rows are written.
        with self._tx_lock:
            first = self._depth() == 0
            if first:
                self.conn.execute('BEGIN')
            self._set_depth(self._depth() + 1)
            try:
                yield self
            except Exception:
                self._set_depth(self._depth() - 1)
                if self._depth() == 0:
                    self.conn.execute('ROLLBACK')
                raise
            else:
                self._set_depth(self._depth() - 1)
                if self._depth() == 0:
                    self.conn.execute('COMMIT')

    def is_blacklisted(self, url):
        if not url:
            return False
        self.ensure_open()
        with self._lock:
            row = self.conn.execute('SELECT 1 FROM dead_urls WHERE url = ?', (url,)).fetchone()
        return bool(row)

    def _dead_urls(self):
        """All currently blacklisted URLs; call while holding self._lock."""
        try:
            return {row[0] for row in self.conn.execute('SELECT url FROM dead_urls')}
        except sqlite3.Error:
            return set()

    def blacklist_url(self, url):
        if url:
            self.ensure_open()
            with self._lock:
                self.conn.execute('INSERT OR IGNORE INTO dead_urls (url) VALUES (?)', (url,))
                self._commit()

    def add_channel(self, name, url, group_name='General', tvg_logo='', tvg_id=''):
        clean = self._clean_name(name)
        url = (url or '').strip()
        tvg_id = str(tvg_id or '').strip()
        if not clean or not url or len(clean) < 2: return False
        self.ensure_open()
        with self._lock:
            if self.is_blacklisted(url): return False
            cur = self.conn.cursor()
            cur.execute('SELECT id, url, group_name, tvg_logo, tvg_id, backup_urls FROM channels WHERE name = ? COLLATE NOCASE', (clean,))
            row = cur.fetchone()
            if row:
                ex = dict(row)
                primary = ex.get('url', '')
                try: backups = json.loads(ex.get('backup_urls') or '[]')
                except Exception: backups = []
                updates = {}
                if url != primary and url not in backups:
                    updates['backup_urls'] = json.dumps((backups + [url])[-5:])
                if group_name and group_name != 'General' and group_name != ex.get('group_name'):
                    updates['group_name'] = group_name
                if tvg_logo and tvg_logo != ex.get('tvg_logo'):
                    updates['tvg_logo'] = tvg_logo
                if tvg_id and tvg_id != (ex.get('tvg_id') or ''):
                    updates['tvg_id'] = tvg_id
                if updates:
                    assignments = ', '.join(f'{col} = ?' for col in updates)
                    cur.execute(f'UPDATE channels SET {assignments} WHERE id = ?', (*updates.values(), ex['id']))
                    self._commit()
                return True
            cur.execute('INSERT INTO channels (name, url, group_name, tvg_logo, tvg_id, is_favorite, backup_urls) VALUES (?, ?, ?, ?, ?, 0, ?)',
                        (clean, url, group_name or 'General', tvg_logo or '', tvg_id, '[]'))
            self._commit()
            return True

    def get_all_channels(self):
        self.ensure_open()
        with self._lock:
            rows = self.conn.execute('SELECT * FROM channels ORDER BY is_favorite DESC, name ASC').fetchall()
            return [self._row_to_dict(r) for r in rows]

    def promote_backup_url(self, cid, working_url):
        self.ensure_open()
        with self._lock:
            row = self.conn.execute('SELECT url, backup_urls FROM channels WHERE id = ?', (cid,)).fetchone()
            if not row: return
            dead = self._dead_urls()
            if working_url in dead: return
            d = dict(row); old = d.get('url', '')
            try: backups = json.loads(d.get('backup_urls') or '[]')
            except Exception: backups = []
            backups = [u for u in backups if u and u != working_url and u not in dead]
            if old and old != working_url and old not in backups and old not in dead:
                backups.append(old)
            self.conn.execute('UPDATE channels SET url = ?, backup_urls = ? WHERE id = ?', (working_url, json.dumps(backups[-5:]), cid))
            self._commit()

    def clean_dead_url(self, cid, dead_url):
        self.ensure_open()
        with self._lock:
            row = self.conn.execute('SELECT url, backup_urls FROM channels WHERE id = ?', (cid,)).fetchone()
            if not row: return
            d = dict(row); primary = d.get('url', '')
            dead = self._dead_urls()
            try: backups = json.loads(d.get('backup_urls') or '[]')
            except Exception: backups = []
            backups = [u for u in backups if u and u != dead_url and u not in dead]
            if primary == dead_url:
                primary = backups.pop(0) if backups else ''
            self.conn.execute('UPDATE channels SET url = ?, backup_urls = ? WHERE id = ?', (primary, json.dumps(backups[:5]), cid))
            self._commit()

    def set_favorite(self, cid, fav):
        """V19: return True only when the favourite was really committed."""
        self.ensure_open()
        with self._lock:
            try:
                self.conn.execute('UPDATE channels SET is_favorite = ? WHERE id = ?',
                                  (1 if fav else 0, cid))
            except sqlite3.Error:
                return False
            return bool(self._commit())

    def delete_channel(self, cid):
        """V11: remove one local channel row. Never touches stream sources."""
        self.ensure_open()
        try:
            with self._lock:
                cur = self.conn.execute('DELETE FROM channels WHERE id = ?', (cid,))
                # B21: a no-op delete or a failed commit is not a successful
                # deletion; callers must not push undo or claim success.
                deleted = int(getattr(cur, 'rowcount', 0) or 0) >= 1
                committed = bool(self._commit()) if deleted else False
            return deleted and committed
        except sqlite3.Error:
            return False

    def restore_channel(self, row):
        """V16: exact inverse of a channel delete, including id and backups.

        A plain ``add_channel`` cannot undo a delete: it reassigns the id, drops
        favorites/backups and refuses a URL that the delete just blacklisted.
        This method restores the captured row byte-for-byte and removes only
        that URL from ``dead_urls``.
        """
        if not isinstance(row, dict):
            return False
        try:
            cid = int(row.get('id') or 0)
        except (TypeError, ValueError):
            return False
        name = str(row.get('name') or '').strip()
        url = str(row.get('url') or '').strip()
        if cid <= 0 or len(name) < 2 or not url:
            return False
        backups = row.get('backup_urls')
        backups = backups if isinstance(backups, (list, tuple)) else []
        backups = [str(item or '').strip() for item in backups[:5]
                   if str(item or '').strip()][:5]
        self.ensure_open()
        try:
            with self._lock:
                self.conn.execute('DELETE FROM dead_urls WHERE url = ?', (url,))
                self.conn.execute(
                    'INSERT OR REPLACE INTO channels '
                    '(id, name, url, group_name, tvg_logo, tvg_id, is_favorite, backup_urls) '
                    'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                    (cid, name, url, str(row.get('group_name') or 'General'),
                     str(row.get('tvg_logo') or ''), str(row.get('tvg_id') or ''),
                     1 if row.get('is_favorite') else 0,
                     json.dumps(backups, ensure_ascii=False)))
                self._commit()
            return True
        except sqlite3.Error:
            return False

    def close(self, timeout=0.3):
        """V24: bounded close. A surviving worker must not freeze the exit.

        Returns True only when the connection was really closed; False when the
        lock could not be acquired in time, so Lifecycle Guardian can report an
        incomplete shutdown instead of blocking forever on a 60 s busy timeout.
        """
        if not self._lock.acquire(timeout=max(0.0, float(timeout))):
            return False
        try:
            if self.conn:
                self.conn.close()
                self.conn = None
            self._closed = True
        finally:
            self._lock.release()
        path = _resolve_db_path(self.db_path)
        with _db_lock:
            _closed_paths.add(path)
            if _db_instances.get(path) is self:
                del _db_instances[path]
        return True

    def reopen(self):
        """V13: explicit, controlled restart after a close (no silent workers)."""
        path = _resolve_db_path(self.db_path)
        with _db_lock:
            _closed_paths.discard(path)
        with self._lock:
            self.conn = sqlite3.connect(self.db_path, timeout=30.0,
                                        check_same_thread=False)
            self.conn.row_factory = sqlite3.Row
            self.conn.execute('PRAGMA journal_mode=WAL')
            self.conn.execute('PRAGMA synchronous=NORMAL')
            self._closed = False
        with _db_lock:
            _db_instances[path] = self
        return self

    def _init_movie_tv_tables(self):
        """Initiera tabeller för Movie Stream och TV Show streams"""
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        try:
            conn.execute('CREATE TABLE IF NOT EXISTS movie_streams (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, url TEXT, category TEXT DEFAULT "Online Stream", UNIQUE(title, url))')
            conn.execute('CREATE TABLE IF NOT EXISTS tv_streams (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, url TEXT, category TEXT DEFAULT "Online Stream", UNIQUE(title, url))')
            conn.commit()
        finally:
            conn.close()

    def add_movie_stream(self, title, url):
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        try:
            conn.execute('INSERT OR IGNORE INTO movie_streams (title, url) VALUES (?, ?)', (title, url))
            conn.commit()
            return True
        except Exception:
            return False
        finally:
            conn.close()

    def add_tv_stream(self, title, url):
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        try:
            conn.execute('INSERT OR IGNORE INTO tv_streams (title, url) VALUES (?, ?)', (title, url))
            conn.commit()
            return True
        except Exception:
            return False
        finally:
            conn.close()

    def get_movie_streams(self):
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        try:
            rows = conn.execute('SELECT title, url FROM movie_streams ORDER BY id DESC LIMIT 500').fetchall()
        finally:
            conn.close()
        return [{'name': r[0], 'url': r[1], 'group_name': 'Movie Streams', 'backup_urls': [], 'is_favorite': False} for r in rows]

    def get_tv_streams(self):
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        try:
            rows = conn.execute('SELECT title, url FROM tv_streams ORDER BY id DESC LIMIT 500').fetchall()
        finally:
            conn.close()
        return [{'name': r[0], 'url': r[1], 'group_name': 'TV Show Streams', 'backup_urls': [], 'is_favorite': False} for r in rows]

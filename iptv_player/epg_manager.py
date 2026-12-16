import gzip, io, json, ssl, sqlite3, threading, zlib, xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.request import urlopen, Request

# Verified TLS context for EPG sources (do not replace with an unverified one).
EPG_SSL_CONTEXT = ssl.create_default_context()

# Hard memory ceilings. Full-XMLTV gzip feeds can expand to many gigabytes;
# the app only imports a bounded window, so never hold the whole feed in RAM.
MAX_COMPRESSED_BYTES = 32 * 1024 * 1024
MAX_XML_BYTES = 192 * 1024 * 1024
MAX_CHANNELS = 10000
MAX_PROGRAMS = 15000
# V10: a feed that yields fewer rows than this is treated as truncated/broken.
# Never let a partial parse replace a healthy guide or trigger stale cleanup.
MIN_EPG_CHANNELS = 5
MIN_EPG_ROWS = 20

# V9: resolving keys used to scan all ~10k XMLTV channels on every call —
# including the remote-state timer twice per second.  Cache the bounded result
# and drop it after a sync or an explicit mapping change.
_RESOLVE_CACHE = {}
_RESOLVE_TTL = 45.0
_RESOLVE_LOCK = threading.RLock()


def invalidate_resolve_cache():
    with _RESOLVE_LOCK:
        _RESOLVE_CACHE.clear()


def _fetch_limited(url, ctx):
    """Download at most MAX_COMPRESSED_BYTES, in small chunks."""
    req = Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    chunks, total = [], 0
    with urlopen(req, timeout=15, context=ctx) as resp:
        while total < MAX_COMPRESSED_BYTES:
            piece = resp.read(65536)
            if not piece:
                break
            chunks.append(piece)
            total += len(piece)
    return b''.join(chunks)


def _inflate_limited(raw):
    """Decompress incrementally with a hard output ceiling (no zip bombs)."""
    if not raw.startswith(b'\x1f\x8b'):
        return raw[:MAX_XML_BYTES]
    # V12: use zlib directly instead of gzip.GzipFile. When a stream is cut
    # mid-file, GzipFile raises EOFError while reading the *trailer* and throws
    # away the XML it already decoded; zlib keeps the partial output, which is
    # exactly what our bounded-import design wants.
    parts, total = [], 0
    try:
        dec = zlib.decompressobj(16 + zlib.MAX_WBITS)
        data = raw
        while data and total < MAX_XML_BYTES:
            piece = dec.decompress(data, 1 << 20)
            if piece:
                parts.append(piece)
                total += len(piece)
            data = dec.unconsumed_tail
            if not piece and not data:
                break
        if total < MAX_XML_BYTES:
            try:
                tail = dec.flush()
            except zlib.error:
                tail = b''
            if tail:
                parts.append(tail[:MAX_XML_BYTES - total])
        return b''.join(parts)
    except zlib.error:
        pass
    # Last-resort path for exotic streams; still bounded and never raises.
    parts, total = [], 0
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as gz:
            while total < MAX_XML_BYTES:
                try:
                    piece = gz.read(1 << 20)
                except (EOFError, OSError):
                    break
                if not piece:
                    break
                parts.append(piece)
                total += len(piece)
    except (EOFError, OSError):
        pass
    return b''.join(parts)


def _parse_limited(xml_bytes, now_ts, parse_ts):
    """Stream the XML and keep only the bounded rows the GUI actually uses.

    V10 returns a status string as the third value:

    ``full``    a clean, plausible parse — safe to also prune stale rows.
    ``bounded`` the byte ceiling cut a huge feed mid-document, but the sample
                hit our bounds, so it is safe to import (as V9 did) while
                *keeping* every old row.
    ``''``      unusable fragment — never committed.

    The distinction matters: the default public XMLTV feed expands to several
    GB, so rejecting every bounded sample would freeze the guide forever.
    """
    channels, rows = [], []
    parse_error = False
    capped = False
    try:
        for _event, elem in ET.iterparse(io.BytesIO(xml_bytes), events=('end',)):
            # V11: release every element, including those skipped once a cap
            # was reached. Otherwise a huge feed kept growing the tree in RAM.
            try:
                tag = elem.tag.split('}')[-1] if isinstance(elem.tag, str) else ''
                if tag == 'channel' and len(channels) < MAX_CHANNELS:
                    cid = (elem.attrib.get('id') or '').strip().lower()
                    names = [(n.text or '').strip()
                             for n in elem.findall('display-name') if n.text]
                    if cid and names:
                        channels.append((cid, json.dumps(names[:8])))
                elif tag == 'programme' and len(rows) < MAX_PROGRAMS:
                    ch_id = (elem.attrib.get('channel') or '').strip().lower()
                    st = parse_ts(elem.attrib.get('start', ''))
                    sp = parse_ts(elem.attrib.get('stop', ''))
                    t_el = elem.find('title')
                    title = (t_el.text or '').strip() if t_el is not None else ''
                    if ch_id and title and st > 0 and sp > st and sp > now_ts:
                        # V7: XMLTV categories for genre filters and auto-record.
                        cats = []
                        for c_el in elem.findall('category'):
                            value = (c_el.text or '').strip()
                            if value and value not in cats:
                                cats.append(value)
                            if len(cats) >= 3:
                                break
                        rows.append((ch_id, st, sp, title, '|'.join(cats)))
            finally:
                # Only release complete top-level records. Clearing inner tags
                # (display-name/title/category) would erase their text before
                # the parent record is read and silently empty the EPG.
                if tag in ('channel', 'programme'):
                    elem.clear()
        # iterparse raises on truncated XML; reaching here means it was whole.
        pass
    except (ET.ParseError, ValueError, TypeError):
        parse_error = True
    plausible = (len(channels) >= MIN_EPG_CHANNELS and len(rows) >= MIN_EPG_ROWS)
    if not channels or not rows:
        return channels, rows, ''
    # V12 A1: a *complete* feed that happens to hit our row/channel ceiling is
    # still only a sample. Treating it as 'full' let the global stale cleanup
    # delete programmes for channels we never saw in this import.
    capped = (len(channels) >= MAX_CHANNELS or len(rows) >= MAX_PROGRAMS)
    if capped:
        return channels, rows, 'bounded'
    # V22: a syntactically complete small guide is a valid full import. A
    # truncated but plausible guide is still usable, but only as a bounded
    # sample so it can never prune rows from channels it did not finish reading.
    if parse_error:
        return channels, rows, 'bounded' if plausible else ''
    return channels, rows, 'full'

class EPGManager:
    def __init__(self, db_path='iptv.db'):
        self.db_path = db_path
        self._ctx = EPG_SSL_CONTEXT
        self._sync_lock = threading.Lock()
        # V21: truthful sync outcome for the GUI status label.
        self._sync_ok = False
        self._sync_result = 'idle'
        # V13: cooperative cancellation for the background EPG worker.
        self._sync_cancel = threading.Event()
        conn = sqlite3.connect(self.db_path)
        try:
            # Keep the original 4-column schema untouched: legacy code/tools
            # still do `INSERT INTO epg_programs VALUES (?,?,?,?)`. V7 genres
            # live in their own table joined on (channel_key, start_ts).
            conn.execute('CREATE TABLE IF NOT EXISTS epg_programs (channel_key TEXT, start_ts REAL, stop_ts REAL, title TEXT, PRIMARY KEY (channel_key, start_ts))')
            conn.execute('CREATE TABLE IF NOT EXISTS epg_channels (channel_id TEXT PRIMARY KEY, display_names TEXT)')
            conn.execute('CREATE TABLE IF NOT EXISTS epg_genres (channel_key TEXT, start_ts REAL, genre TEXT, PRIMARY KEY (channel_key, start_ts))')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_epg_programs_stop ON epg_programs(stop_ts)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_epg_programs_key_stop ON epg_programs(channel_key, stop_ts)')
            # Undo the short-lived 5-column variant from V7 development: keep
            # the historical 4-column contract so any legacy INSERT works.
            columns = {row[1] for row in conn.execute('PRAGMA table_info(epg_programs)')}
            if 'genre' in columns:
                # V10: the old DROP → RENAME pair auto-committed between steps.
                # A crash in between left NO epg_programs table at all. Do the
                # whole rebuild inside one transaction and verify the copy.
                conn.execute('BEGIN IMMEDIATE')
                try:
                    conn.execute('DROP TABLE IF EXISTS epg_programs_v7fix')
                    conn.execute('CREATE TABLE epg_programs_v7fix '
                                 '(channel_key TEXT, start_ts REAL, stop_ts REAL, title TEXT, '
                                 'PRIMARY KEY (channel_key, start_ts))')
                    conn.execute('INSERT OR REPLACE INTO epg_programs_v7fix '
                                 '(channel_key, start_ts, stop_ts, title) '
                                 'SELECT channel_key, start_ts, stop_ts, title FROM epg_programs')
                    old_count = conn.execute('SELECT COUNT(*) FROM epg_programs').fetchone()[0]
                    new_count = conn.execute('SELECT COUNT(*) FROM epg_programs_v7fix').fetchone()[0]
                    if new_count != old_count:
                        raise sqlite3.DatabaseError(
                            f'EPG migration copy mismatch: {new_count}/{old_count}')
                    conn.execute('DROP TABLE epg_programs')
                    conn.execute('ALTER TABLE epg_programs_v7fix RENAME TO epg_programs')
                    conn.execute('CREATE INDEX IF NOT EXISTS idx_epg_programs_stop ON epg_programs(stop_ts)')
                    conn.execute('CREATE INDEX IF NOT EXISTS idx_epg_programs_key_stop ON epg_programs(channel_key, stop_ts)')
                    conn.execute('COMMIT')
                except Exception:
                    try:
                        conn.execute('ROLLBACK')
                    except sqlite3.Error:
                        pass
                    raise
            conn.commit()
        finally:
            conn.close()

    def _parse_ts(self, s):
        text = (s or '').strip()
        if not text:
            return 0.0
        try:
            # XMLTV timestamps may carry a timezone offset, e.g. "20240101120000 +0100".
            for fmt in ('%Y%m%d%H%M%S %z', '%Y%m%d%H%M%S%z'):
                try:
                    parsed = datetime.strptime(text, fmt)
                    # %z can match an empty offset, producing a naive datetime;
                    # fall through to the local-time rule below.
                    if parsed.tzinfo is not None:
                        return parsed.timestamp()
                except ValueError:
                    continue
            naive = datetime.strptime(text.split(' ', 1)[0], '%Y%m%d%H%M%S')
            # V19: XMLTV timestamps without an offset are LOCAL wall time by
            # specification. Treating them as UTC shifted every guide entry,
            # reminder and scheduled recording by the local UTC offset.
            return naive.astimezone().timestamp()
        except Exception:
            return 0.0

    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.execute('PRAGMA busy_timeout=30000')
        return conn

    @staticmethod
    def _log_sync(kind, message):
        try:
            import activity_log
            activity_log.log(kind, message)
        except Exception:
            pass

    def cancel_sync(self):
        """V13: ask the background EPG worker to stop before any more writes."""
        try:
            self._sync_cancel.set()
        except Exception:
            pass

    def _sync_stopped(self):
        return bool(getattr(self, '_sync_cancel', None) and self._sync_cancel.is_set())

    def sync_epg_async(self):
        if not self._sync_lock.acquire(blocking=False):
            return
        self._sync_cancel.clear()
        # V21: publish the real outcome so the GUI never leaves "Hämtar…"
        # hanging or reports a silent failure as a successful sync.
        self._sync_ok = False
        self._sync_result = 'pending'
        saved_any = [False]
        # V22: initialise every outcome flag before any work can raise. The
        # old late assignment caused UnboundLocalError in finally, which left
        # _sync_lock held forever and made every later sync silently no-op.
        cleanup_ok = True
        bounded_seen = [False]

        def worker():
            try:
                # Public XMLTV guides — override in Settings or with EPG_SOURCES
                # (comma-separated).  Settings (QSettings) win over the env var.
                import os
                from PyQt5.QtCore import QSettings
                configured = str(QSettings('GaGGo', 'IPTVPro').value('epg_sources', '') or '').strip()
                if not configured:
                    configured = os.environ.get('EPG_SOURCES', '').strip()
                sources = tuple(s.strip() for s in configured.split(',') if s.strip()) or (
                    'https://epgshare01.online/epgshare01/epg_ripper_ALL_SOURCES1.xml.gz',
                )
                now_ts = datetime.now(timezone.utc).timestamp()
                full_source_keys = set()
                for url in sources:
                    # V13: cancellation wins over I/O and every write below.
                    if self._sync_stopped():
                        break
                    conn = None
                    try:
                        raw = _fetch_limited(url, self._ctx)
                        if self._sync_stopped():
                            break
                        if not raw:
                            continue
                        xml_bytes = _inflate_limited(raw)
                        channels, rows, status = _parse_limited(
                            xml_bytes, now_ts, self._parse_ts)
                        if not status or not rows:
                            # V10: small broken fragment — keep the old guide.
                            self._log_sync('warn', 'EPG-hämtning ofullständig · sparade inget')
                            continue
                        if status == 'bounded':
                            bounded_seen[0] = True
                        # Short write transactions avoid blocking the GUI's own DB use.
                        if self._sync_stopped():
                            break
                        conn = self._connect()
                        if self._sync_stopped():
                            break
                        if channels:
                            conn.executemany(
                                'INSERT OR REPLACE INTO epg_channels VALUES (?, ?)',
                                channels[:MAX_CHANNELS])
                        if rows:
                            batch = rows[:MAX_PROGRAMS]
                            conn.executemany(
                                'INSERT OR REPLACE INTO epg_programs '
                                '(channel_key, start_ts, stop_ts, title) '
                                'VALUES (?, ?, ?, ?)',
                                [row[:4] for row in batch])
                            # V20: an updated programme that loses every
                            # <category> must not keep yesterday's genres.
                            # Clear this exact (channel, start) in the same
                            # transaction before writing the new categories.
                            conn.executemany(
                                'DELETE FROM epg_genres WHERE channel_key = ? AND start_ts = ?',
                                [(row[0], row[1]) for row in batch])
                            conn.executemany(
                                'INSERT OR REPLACE INTO epg_genres '
                                '(channel_key, start_ts, genre) VALUES (?, ?, ?)',
                                [(row[0], row[1], row[4]) for row in batch if row[4]])
                        conn.commit()
                        saved_any[0] = True
                        if status == 'full':
                            # V13 P1: remember WHICH channels this complete
                            # source actually owns. A second "bounded" source
                            # must never have its rows pruned by this feed.
                            full_source_keys.update(
                                str(r[0]) for r in channels[:MAX_CHANNELS])
                        if status == 'full':
                            self._log_sync('epg', f'EPG synkad · {len(channels):,} kanaler, '
                                                  f'{len(rows):,} program')
                        else:
                            # Bounded slice of a huge feed: useful data, but
                            # never prune the rest of the guide from it.
                            self._log_sync('epg', f'EPG synkad (begränsat urval) · '
                                                  f'{len(channels):,} kanaler, '
                                                  f'{len(rows):,} program')
                    except Exception as exc:
                        self._log_sync('warn', f'EPG-källa misslyckades · {exc}')
                        continue
                    finally:
                        if conn is not None:
                            conn.close()
                # V13 P1: prune ONLY channels owned by a source that reported
                # a complete import. Previously one small "full" feed could
                # delete good future programmes from a large bounded feed.
                cleanup_ok = True
                if full_source_keys and not self._sync_stopped():
                    try:
                        conn = self._connect()
                        try:
                            keys = sorted(full_source_keys)[:MAX_CHANNELS]
                            for offset in range(0, len(keys), 400):
                                if self._sync_stopped():
                                    break
                                chunk = keys[offset:offset + 400]
                                marks = ','.join('?' for _ in chunk)
                                conn.execute(
                                    f'DELETE FROM epg_programs WHERE stop_ts < ? '
                                    f'AND channel_key IN ({marks})',
                                    [now_ts - 3600] + chunk)
                                # V12 B1: prune genres by exact surviving
                                # (channel, start) pairs, scoped to this source.
                                conn.execute(
                                    f'DELETE FROM epg_genres WHERE channel_key IN ({marks}) '
                                    'AND NOT EXISTS (SELECT 1 FROM epg_programs p '
                                    'WHERE p.channel_key = epg_genres.channel_key '
                                    'AND p.start_ts = epg_genres.start_ts)', chunk)
                            conn.commit()
                            self._log_sync('epg', 'EPG-städning klar · gamla program borttagna')
                        finally:
                            conn.close()
                    except sqlite3.Error as exc:
                        cleanup_ok = False
                        self._log_sync('warn', f'EPG-städning misslyckades · {exc}')
            except Exception:
                pass
            finally:
                # P25/V22: stale rows AND bounded samples are part of the
                # result. A saved feed with failed cleanup or a truncated
                # import is partial, never a clean "ok".
                try:
                    self._sync_ok = bool(saved_any[0]) and not self._sync_stopped()
                    if not self._sync_ok:
                        self._sync_result = 'failed'
                    elif not cleanup_ok or bounded_seen[0]:
                        self._sync_result = 'partial'
                    else:
                        self._sync_result = 'ok'
                    invalidate_resolve_cache()
                finally:
                    # A failure in the outcome bookkeeping must never keep the
                    # lock. This is what made later syncs silently no-op.
                    self._sync_lock.release()
        try:
            threading.Thread(target=worker, daemon=True).start()
        except Exception:
            self._sync_ok = False
            self._sync_result = 'failed'
            self._sync_lock.release()

    @staticmethod
    def _normalize(name):
        return ''.join(c for c in (name or '').lower() if c.isalnum())

    @staticmethod
    def _name_score(a, b):
        """Conservative match score for long names; short names never fuzzy-match."""
        if len(a) < 6 or len(b) < 6:
            return 0.0
        if a == b:
            return 1.0
        if a.startswith(b) or b.startswith(a):
            return min(len(a), len(b)) / max(len(a), len(b))
        return 0.0

    def _resolve_keys(self, conn, channel_name):
        """Map a human channel name to one or more XMLTV channel keys.

        V9: an explicit user mapping (or a tvg-id imported from M3U) wins;
        otherwise the guessed result is cached for 45 s instead of rescanning
        the whole XMLTV channel table on every guide/remote refresh.
        """
        key = self._normalize(channel_name)
        if not key:
            return []
        try:
            import epg_mapping
            override = epg_mapping.lookup(channel_name, db_path=self.db_path)
        except Exception:
            override = ''
        if override:
            # V12 A4: a stale override (old tvg-id, removed XMLTV feed) used to
            # return a key that has no rows at all, producing an empty guide
            # with no explanation. Fall back to the heuristic in that case.
            try:
                exists = conn.execute(
                    'SELECT 1 FROM epg_channels WHERE channel_id = ? LIMIT 1',
                    (override,)).fetchone()
            except sqlite3.Error:
                exists = True
            if exists:
                return [override]
            try:
                import activity_log
                activity_log.log('warn', f'EPG-mappning saknar källa: {channel_name} → {override}')
            except Exception:
                pass
        import time as _time
        cache_key = (str(self.db_path), key)
        now = _time.monotonic()
        with _RESOLVE_LOCK:
            hit = _RESOLVE_CACHE.get(cache_key)
            if hit and now - hit[0] < _RESOLVE_TTL:
                return list(hit[1])
        exact, scored = [], []
        try:
            for cid, raw_names in conn.execute('SELECT channel_id, display_names FROM epg_channels'):
                cid = (cid or '').strip().lower()
                if not cid:
                    continue
                try:
                    names = json.loads(raw_names or '[]')
                except (ValueError, TypeError):
                    names = []
                normalized = [self._normalize(n) for n in names]
                if any(n and n == key for n in normalized):
                    exact.append(cid)
                    continue
                score = max((self._name_score(key, n) for n in normalized if n), default=0.0)
                if score >= 0.75:
                    scored.append((score, cid))
        except sqlite3.Error:
            pass
        if exact:
            keys = list(exact)
        elif scored:
            keys = [key] + [cid for _, cid in sorted(scored, key=lambda item: (-item[0], item[1]))[:8]]
        else:
            keys = [key]
        keys = list(dict.fromkeys(k for k in keys if k))
        with _RESOLVE_LOCK:
            _RESOLVE_CACHE[cache_key] = (now, list(keys))
            if len(_RESOLVE_CACHE) > 800:
                _RESOLVE_CACHE.clear()
        return keys

    def channel_names(self, limit=500):
        """Display names known to the guide, useful for populating a picker."""
        names = set()
        conn = None
        try:
            conn = self._connect()
            for (raw,) in conn.execute('SELECT display_names FROM epg_channels LIMIT ?', (limit,)):
                try:
                    for name in json.loads(raw or '[]')[:3]:
                        if name:
                            names.add(str(name))
                except ValueError:
                    continue
        except sqlite3.Error:
            pass
        finally:
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
        return sorted(names, key=str.lower)

    def list_programs(self, channel_name, start_ts, end_ts, limit=100):
        """Return [(start, stop, title)] for a channel in a time window."""
        conn = self._connect()
        try:
            keys = self._resolve_keys(conn, channel_name)
            if not keys:
                return []
            placeholders = ','.join('?' for _ in keys)
            return conn.execute(
                f'SELECT start_ts, stop_ts, title FROM epg_programs '
                f'WHERE (channel_key IN ({placeholders}) OR channel_key LIKE ?) '
                f'AND start_ts < ? AND stop_ts > ? '
                f'ORDER BY start_ts ASC LIMIT ?',
                (*keys, f'{self._normalize(channel_name)[:6]}%', end_ts, start_ts, limit),
            ).fetchall()
        except sqlite3.Error:
            return []
        finally:
            conn.close()

    def genres(self, limit=80):
        """Most common XMLTV categories currently in the local guide."""
        counts = {}
        conn = self._connect()
        try:
            # V12 B2: deterministic, newest-first sample. An unordered LIMIT
            # followed import order and could hide newly added categories
            # forever on a large guide.
            for (raw,) in conn.execute(
                    "SELECT genre FROM epg_genres WHERE genre <> '' "
                    "ORDER BY start_ts DESC LIMIT 4000"):
                for name in str(raw or '').split('|'):
                    name = name.strip()
                    if name:
                        counts[name] = counts.get(name, 0) + 1
        except sqlite3.Error:
            return []
        finally:
            conn.close()
        return sorted(counts, key=lambda g: (-counts[g], g.lower()))[:max(0, int(limit))]

    @staticmethod
    def _like(term):
        return str(term).replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')

    def list_programs_with_genre(self, channel_name, start_ts, end_ts, limit=100,
                                 genre=''):
        """Like list_programs() but keeps the genre as a 5th field."""
        conn = self._connect()
        try:
            keys = self._resolve_keys(conn, channel_name)
            if not keys:
                return []
            placeholders = ','.join('?' for _ in keys)
            sql = (
                'SELECT p.start_ts, p.stop_ts, p.title, COALESCE(g.genre, \'\') '
                'FROM epg_programs p LEFT JOIN epg_genres g '
                'ON g.channel_key = p.channel_key AND g.start_ts = p.start_ts '
                f'WHERE (p.channel_key IN ({placeholders}) OR p.channel_key LIKE ?) '
                'AND p.start_ts < ? AND p.stop_ts > ?')
            args = [*keys, f'{self._normalize(channel_name)[:6]}%', end_ts, start_ts]
            if str(genre or '').strip():
                sql += " AND g.genre LIKE ? ESCAPE '\\'"
                args.append(f'%{self._like(genre.strip())}%')
            sql += ' ORDER BY p.start_ts ASC LIMIT ?'
            args.append(int(limit))
            return conn.execute(sql, args).fetchall()
        except sqlite3.Error:
            return []
        finally:
            conn.close()

    def search_programs_with_genre(self, query, start_ts, end_ts, limit=120,
                                   genre=''):
        """Search all channels; returns (channel_key, start, stop, title, genre)."""
        term = str(query or '').strip()
        if not term:
            return []
        sql = (
            'SELECT p.channel_key, p.start_ts, p.stop_ts, p.title, '
            'COALESCE(g.genre, \'\') FROM epg_programs p '
            'LEFT JOIN epg_genres g ON g.channel_key = p.channel_key '
            'AND g.start_ts = p.start_ts '
            "WHERE p.title LIKE ? ESCAPE '\\' AND p.start_ts < ? AND p.stop_ts > ?")
        args = [f'%{self._like(term)}%', float(end_ts), float(start_ts)]
        if str(genre or '').strip():
            sql += " AND g.genre LIKE ? ESCAPE '\\'"
            args.append(f'%{self._like(genre.strip())}%')
        sql += ' ORDER BY p.start_ts ASC LIMIT ?'
        args.append(int(limit))
        conn = self._connect()
        try:
            return conn.execute(sql, args).fetchall()
        except sqlite3.Error:
            return []
        finally:
            conn.close()

    def programs_by_genre(self, genre, start_ts, end_ts, limit=400):
        """All guide entries matching a category (genre-only rule support)."""
        name = str(genre or '').strip()
        if not name:
            return []
        conn = self._connect()
        try:
            return conn.execute(
                'SELECT p.channel_key, p.start_ts, p.stop_ts, p.title, g.genre '
                'FROM epg_genres g JOIN epg_programs p '
                'ON p.channel_key = g.channel_key AND p.start_ts = g.start_ts '
                "WHERE g.genre LIKE ? ESCAPE '\\' AND p.start_ts < ? AND p.stop_ts > ? "
                'ORDER BY p.start_ts ASC LIMIT ?',
                (f'%{self._like(name)}%', float(end_ts), float(start_ts), int(limit)),
            ).fetchall()
        except sqlite3.Error:
            return []
        finally:
            conn.close()

    def search_programs(self, query, start_ts, end_ts, limit=120):
        """Search every EPG channel. Returns (channel_key, start, stop, title)."""
        term = str(query or '').strip()
        if not term:
            return []
        escaped = term.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        conn = self._connect()
        try:
            return conn.execute(
                'SELECT channel_key, start_ts, stop_ts, title FROM epg_programs '
                "WHERE title LIKE ? ESCAPE '\\' AND start_ts < ? AND stop_ts > ? "
                'ORDER BY start_ts ASC LIMIT ?',
                (f'%{escaped}%', float(end_ts), float(start_ts), int(limit)),
            ).fetchall()
        except (sqlite3.Error, ValueError, TypeError):
            return []
        finally:
            conn.close()

    def channel_labels(self, keys):
        """V9: batch variant of channel_label — one connection for N keys."""
        keys = [str(k or '').strip().lower() for k in (keys or [])]
        keys = [k for k in dict.fromkeys(keys) if k]
        result = {}
        if not keys:
            return result
        conn = self._connect()
        try:
            for i in range(0, len(keys), 400):
                part = keys[i:i + 400]
                marks = ','.join('?' for _ in part)
                for key, raw in conn.execute(
                        f'SELECT lower(channel_id), display_names FROM epg_channels '
                        f'WHERE lower(channel_id) IN ({marks})', part):
                    try:
                        names = json.loads(raw or '[]')
                        result[str(key)] = str(names[0]) if names else str(key)
                    except (ValueError, TypeError):
                        result[str(key)] = str(key)
        except sqlite3.Error:
            pass
        finally:
            conn.close()
        for key in keys:
            result.setdefault(key, key)
        return result

    def channel_label(self, channel_key):
        """Best human name for a raw EPG channel key."""
        key = str(channel_key or '').strip().lower()
        if not key:
            return ''
        conn = self._connect()
        try:
            for (raw,) in conn.execute(
                'SELECT display_names FROM epg_channels WHERE lower(channel_id) = ? LIMIT 1',
                (key,),
            ):
                try:
                    names = json.loads(raw or '[]')
                    if names:
                        return str(names[0])
                except ValueError:
                    pass
            return key
        except sqlite3.Error:
            return key
        finally:
            conn.close()

    def get_now_next(self, channel_name):
        if not self._normalize(channel_name):
            return ''
        now_ts = datetime.now(timezone.utc).timestamp()
        conn = self._connect()
        try:
            keys = self._resolve_keys(conn, channel_name)
            if not keys:
                return ''
            placeholders = ','.join('?' for _ in keys)
            current = conn.execute(
                f'SELECT title FROM epg_programs WHERE channel_key IN ({placeholders}) '
                f'AND start_ts <= ? AND stop_ts > ? ORDER BY start_ts DESC LIMIT 1',
                (*keys, now_ts, now_ts),
            ).fetchone()
            following = conn.execute(
                f'SELECT title FROM epg_programs WHERE channel_key IN ({placeholders}) '
                f'AND start_ts > ? ORDER BY start_ts ASC LIMIT 1',
                (*keys, now_ts),
            ).fetchone()
        finally:
            conn.close()
        parts = []
        if current and current[0]:
            parts.append(f'Nu: {current[0]}')
        if following and following[0]:
            parts.append(f'Nästa: {following[0]}')
        return '📅 ' + '  |  '.join(parts) if parts else ''

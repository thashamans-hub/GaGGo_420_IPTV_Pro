"""Lokal, ångringsbar städning för GaGGo 420 IPTV Pro (V13).

Modulen läser bara den lokala SQLite-databasen, hittar redundanta eller gamla
rader och raderar **endast** det anroparen uttryckligen väljer. Varje radering
sker i en enda transaktion och returneras som en snapshott som :func:`revert`
kan återställa exakt. Inga nätverksanrop, ingen Qt-import vid import, inga nya
beroenden och inga schemaändringar (V7-kontraktet orört: ``epg_programs`` har
fortfarande 4 kolumner och ``profile_meta`` v6 är orörd).

All text som kan innehålla en URL eller titel går igenom den enda redaction-
punkten i :mod:`safe_io`. Fältet ``_keys`` i rapporten är ett internt, opaket
handtag för :func:`apply` och ska aldrig skrivas ut eller exporteras.
Nyckelprefixen är tabellkodade: ``ch:``/``hist:``/``act:`` (id), ``url:``
(sha1 av URL i dead_urls) och ``health:`` (URL i stream_health).
"""
import collections
import csv
import hashlib
import io
import json
import sqlite3
import time

try:
    import safe_io
except Exception:  # pragma: no cover - fristående användning
    safe_io = None

MAX_ROWS = 500
AGE_DAYS = 90

_CHANNEL_COLUMNS = ('id', 'name', 'url', 'group_name', 'tvg_logo', 'tvg_id',
                    'is_favorite', 'backup_urls')
_TABLES = ('channels', 'dead_urls', 'stream_health', 'watch_history', 'activity')
_GROUPS = collections.OrderedDict((
    ('duplicates', 'Dubletter'),
    ('invalid', 'Ogiltiga URL:er'),
    ('blocked', 'Blockerade URL:er'),
    ('health_stale', 'Gammal strömhälsa'),
    ('history_old', 'Gammal tittarhistorik'),
    ('activity_old', 'Gammal aktivitet'),
))
_CHUNK = 400


# --------------------------------------------------------------------------- #
# Små, undantagståliga hjälpare
# --------------------------------------------------------------------------- #

def _redact(value):
    """Enda redaction-vägen för allt som visas eller exporteras."""
    text = str(value if value is not None else '')
    return safe_io.redact(text) if safe_io is not None else text


def _cell(value):
    """En säker CSV-cell: redact + neutralisera kalkylbladsformler."""
    text = _redact(value)
    text = text.replace('\r', ' ').replace('\n', ' ')
    if text[:1] in ('=', '+', '-', '@'):
        text = "'" + text
    return text


def _plain(value):
    """Gör en fristående kopia med enbart JSON-vänliga värden."""
    try:
        return json.loads(json.dumps(value))
    except (TypeError, ValueError):
        return value


def _row_dict(row, columns):
    if row is None:
        return {}
    try:
        data = dict(row)
    except (TypeError, ValueError):
        data = dict(zip(columns, row))
    return _plain(data)


def _tables(conn):
    try:
        return {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
    except sqlite3.Error:
        return set()


def _columns(conn, table):
    if not table:
        return []
    try:
        return [r[1] for r in conn.execute('PRAGMA table_info("%s")' % table)]
    except sqlite3.Error:
        return []


def _select(conn, table, columns, order=''):
    if not columns:
        return []
    sql = 'SELECT %s FROM "%s"%s' % (
        ', '.join('"%s"' % c for c in columns), table,
        (' ' + order) if order else '')
    try:
        return conn.execute(sql).fetchall()
    except sqlite3.Error:
        return []


def _sha1(value):
    return hashlib.sha1(str(value or '').encode('utf-8', 'replace')).hexdigest()


def _as_id(value):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _ts(value):
    """Epoch-sekunder, defensivt även för millisekunder och text."""
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return 0.0
    if number > 1e11:
        number /= 1000.0
    return number


def _parse_stamp(value):
    text = str(value if value is not None else '').strip()
    if not text:
        return 0.0
    if text.replace('.', '', 1).isdigit():
        return _ts(text)
    formats = ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d',
               '%Y/%m/%d %H:%M:%S', '%Y/%m/%d')
    for candidate in (text, text[:19], text[:10]):
        for fmt in formats:
            try:
                return float(time.mktime(time.strptime(candidate, fmt)))
            except (ValueError, OverflowError):
                continue
    return 0.0


def _date_text(stamp):
    if not stamp or stamp <= 0:
        return 'okänt datum'
    try:
        return time.strftime('%Y-%m-%d', time.localtime(stamp))
    except (ValueError, OverflowError, OSError):
        return 'okänt datum'


def _short(value, limit=160):
    """Redact först, trunkera sedan (aldrig tvärtom)."""
    return _redact(value)[:limit]


def _number(value):
    try:
        return '{:,}'.format(int(value or 0))
    except (TypeError, ValueError):
        return '0'


def _group(group_id, label, entries, limit):
    shown = entries[:limit] if limit > 0 else []
    return {'id': group_id, 'label': label, 'items': shown,
            'count': len(shown), 'total': len(entries)}


def _chunks(values, size=_CHUNK):
    for start in range(0, len(values), size):
        yield values[start:start + size]


# --------------------------------------------------------------------------- #
# scan
# --------------------------------------------------------------------------- #

def scan(db_path='iptv.db', all_channels=None, max_rows=500):
    """Returnera {'counts', 'groups', '_keys'} utan att ändra databasen.

    ``all_channels`` kan vara en redan inläst sekvens av kanalrader; annars
    läses channels-tabellen en gång. Alla grupper har ``total`` satt till det
    sanna antalet även när ``items`` kapas till ``max_rows``.
    """
    try:
        limit = max(0, int(max_rows))
    except (TypeError, ValueError):
        limit = MAX_ROWS

    now = time.time()
    cutoff = now - AGE_DAYS * 86400
    counts = {
        'channels': 0, 'dead_urls': 0, 'stream_health': 0,
        'watch_history': 0, 'activity': 0,
        'duplicate_name': 0, 'duplicate_url': 0,
        'generated': time.strftime('%Y-%m-%d %H:%M:%S'),
    }
    found = {gid: [] for gid in _GROUPS}
    keys = {}
    dup_kinds = collections.Counter()

    conn = None
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        present = _tables(conn)

        # --- kanaler: en enda läsning, en enda passage -------------------- #
        ch_cols = [c for c in _CHANNEL_COLUMNS
                   if c in _columns(conn, 'channels')] if 'channels' in present else []
        if all_channels is None:
            raw_channels = _select(conn, 'channels', ch_cols, 'ORDER BY id ASC')
        else:
            raw_channels = list(all_channels or [])
        channels = [_row_dict(r, ch_cols or _CHANNEL_COLUMNS) for r in raw_channels]
        counts['channels'] = len(channels)

        seen_names, seen_urls = set(), set()
        channel_use = collections.Counter()
        for row in channels:
            cid = _as_id(row.get('id'))
            name = str(row.get('name') or 'Okänd')
            url = str(row.get('url') or '').strip()
            if url:
                channel_use[url] += 1

            reasons = []
            name_key = name.strip().lower()
            if name_key and name_key in seen_names:
                reasons.append('namn')
                dup_kinds['name'] += 1
            if url and url in seen_urls:
                reasons.append('url')
                dup_kinds['url'] += 1
            if cid is not None and reasons:
                key = 'ch:%d' % cid
                keys[key] = row
                found['duplicates'].append({
                    'key': key,
                    'text': _redact('#%d %s — dubletter: %s' %
                                    (cid, name, ', '.join(reasons))),
                })

            if cid is not None and not url.lower().startswith(
                    ('http://', 'https://', 'file://')):
                key = 'ch:%d' % cid
                keys[key] = row
                found['invalid'].append({
                    'key': key,
                    'text': _redact('#%d %s — ogiltig URL: %s' %
                                    (cid, name, _short(url))),
                })

            if name_key:
                seen_names.add(name_key)
            if url:
                seen_urls.add(url)

        # --- blockerade URL:er -------------------------------------------- #
        dead = []
        if 'dead_urls' in present and 'url' in _columns(conn, 'dead_urls'):
            dead = [str(r[0]) for r in _select(
                conn, 'dead_urls', ['url'], 'ORDER BY url ASC')]
        counts['dead_urls'] = len(dead)
        for url in dead:
            key = 'url:' + _sha1(url)
            keys[key] = url
            found['blocked'].append({
                'key': key,
                'text': _redact('🚫 %s — %d kanaler' %
                                (_short(url), channel_use.get(url, 0))),
            })

        # --- gammal strömhälsa -------------------------------------------- #
        if 'stream_health' in present:
            hcols = _columns(conn, 'stream_health')
            if hcols:
                hrows = _select(conn, 'stream_health', hcols, 'ORDER BY url ASC')
                counts['stream_health'] = len(hrows)
                has_ok, has_ms = 'last_ok' in hcols, 'last_ms' in hcols
                has_url = 'url' in hcols
                for row in hrows:
                    data = _row_dict(row, hcols)
                    url = str(data.get('url') or '') if has_url else ''
                    last_ok = _ts(data.get('last_ok')) if has_ok else 0.0
                    last_ms = _ts(data.get('last_ms')) if has_ms else 0.0
                    stamp = last_ok or last_ms
                    if not url or (stamp > 0 and stamp >= cutoff):
                        continue
                    age = ('okänd ålder' if stamp <= 0 else
                           '%d dagar' % max(0, int((now - stamp) / 86400)))
                    key = 'health:' + url
                    keys[key] = url
                    found['health_stale'].append({
                        'key': key,
                        'text': _redact('🩺 %s — %s' % (_short(url), age)),
                    })

        # --- gammal tittarhistorik ---------------------------------------- #
        if 'watch_history' in present:
            wcols = _columns(conn, 'watch_history')
            if 'id' in wcols and 'watched_at' in wcols:
                wrows = _select(conn, 'watch_history', wcols, 'ORDER BY id ASC')
                counts['watch_history'] = len(wrows)
                for row in wrows:
                    data = _row_dict(row, wcols)
                    wid = _as_id(data.get('id'))
                    stamp = _parse_stamp(data.get('watched_at'))
                    if wid is None or not stamp or stamp >= cutoff:
                        continue
                    key = 'hist:%d' % wid
                    keys[key] = data
                    found['history_old'].append({
                        'key': key,
                        'text': _redact('📺 %s — %s' % (
                            _short(data.get('title') or 'Okänd', 120),
                            _date_text(stamp))),
                    })

        # --- gammal aktivitet --------------------------------------------- #
        if 'activity' in present:
            acols = _columns(conn, 'activity')
            if 'id' in acols:
                arows = _select(conn, 'activity', acols, 'ORDER BY id ASC')
                counts['activity'] = len(arows)
                has_ts = 'ts' in acols
                for row in arows:
                    data = _row_dict(row, acols)
                    aid = _as_id(data.get('id'))
                    stamp = _ts(data.get('ts')) if has_ts else 0.0
                    if aid is None or stamp <= 0 or stamp >= cutoff:
                        continue
                    key = 'act:%d' % aid
                    keys[key] = data
                    found['activity_old'].append({
                        'key': key,
                        'text': _redact('📝 %s: %s — %s' % (
                            _short(data.get('kind') or 'info', 24),
                            _short(data.get('message') or '', 120),
                            _date_text(stamp))),
                    })
    except sqlite3.Error:
        pass
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass

    counts['duplicate_name'] = dup_kinds['name']
    counts['duplicate_url'] = dup_kinds['url']
    groups = [_group(gid, label, found[gid], limit) for gid, label in _GROUPS.items()]
    return {'counts': counts, 'groups': groups, '_keys': keys}


# --------------------------------------------------------------------------- #
# apply / revert
# --------------------------------------------------------------------------- #

def _table_for_key(key):
    if key.startswith('ch:'):
        return 'channels'
    if key.startswith('url:'):
        return 'dead_urls'
    if key.startswith('health:'):
        return 'stream_health'
    if key.startswith('hist:'):
        return 'watch_history'
    if key.startswith('act:'):
        return 'activity'
    return None


def _empty_snapshot(db_path):
    return {
        'version': 1,
        'db_path': str(db_path),
        'created': time.time(),
        'keys': [],
        'rows': {table: [] for table in _TABLES},
        'counts': {table: 0 for table in _TABLES},
    }


def _delete_bucket(conn, table, entries, snapshot):
    """Capture fulla rader och radera dem i batchar på samma anslutning."""
    if not entries:
        return
    cols = _columns(conn, table)
    if not cols:
        return

    if table in ('channels', 'watch_history', 'activity'):
        if 'id' not in cols:
            return
        ids, seen = [], set()
        for _key, raw in entries:
            ident = _as_id(raw)
            if ident is not None and ident not in seen:
                seen.add(ident)
                ids.append(ident)
        where = 'id'
        values = ids
    else:
        if 'url' not in cols:
            return
        urls, seen = [], set()
        for _key, raw in entries:
            url = str(raw or '')
            if url and url not in seen:
                seen.add(url)
                urls.append(url)
        where = 'url'
        values = urls

    for chunk in _chunks(values):
        marks = ', '.join('?' for _ in chunk)
        try:
            rows = conn.execute('SELECT * FROM "%s" WHERE %s IN (%s)' % (
                table, where, marks), chunk).fetchall()
            for row in rows:
                snapshot['rows'][table].append(_row_dict(row, cols))
            conn.execute('DELETE FROM "%s" WHERE %s IN (%s)' % (
                table, where, marks), chunk)
        except sqlite3.Error:
            raise
    snapshot['counts'][table] = len(snapshot['rows'][table])


def apply(selected, db_path='iptv.db', scan_result=None):
    """Radera enbart valda nycklar i en transaktion. Returnera en snapshott."""
    snapshot = _empty_snapshot(db_path)
    conn = None
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        conn.isolation_level = None  # transaktionen styrs explicit nedan

        has_scan = isinstance(scan_result, dict) and bool(scan_result)
        scan_result = scan_result if has_scan else {}
        supplied = dict(scan_result.get('_keys') or {})
        allowed = set(supplied)
        for group in (scan_result.get('groups') or []):
            if not isinstance(group, dict):
                continue
            for item in (group.get('items') or []):
                if isinstance(item, dict) and item.get('key'):
                    allowed.add(str(item['key']))

        requested, seen = [], set()
        if isinstance(selected, dict):
            for group_id, keys in selected.items():
                if group_id not in _GROUPS:
                    continue
                if isinstance(keys, str):
                    keys = [keys]
                for key in (keys or []):
                    key = str(key)
                    if key in seen or not _table_for_key(key):
                        continue
                    if has_scan and key not in allowed:
                        continue
                    seen.add(key)
                    requested.append(key)
        snapshot['keys'] = list(requested)

        hash_cache = {}

        def resolve_hash(digest):
            if not hash_cache:
                try:
                    for (url,) in conn.execute('SELECT url FROM dead_urls'):
                        hash_cache[_sha1(url)] = url
                except sqlite3.Error:
                    pass
            return hash_cache.get(digest)

        buckets = {table: [] for table in _TABLES}
        for key in requested:
            if key in supplied:
                raw = supplied[key]
            else:
                kind, _sep, rest = key.partition(':')
                if kind in ('ch', 'hist', 'act'):
                    raw = _as_id(rest)
                elif kind == 'health':
                    raw = rest
                elif kind == 'url':
                    raw = resolve_hash(rest)
                else:
                    raw = None
            if isinstance(raw, dict):
                raw = raw.get('id')
            if raw is None or raw == '':
                continue
            buckets[_table_for_key(key)].append((key, raw))

        try:
            conn.execute('BEGIN IMMEDIATE')
            for table in _TABLES:
                _delete_bucket(conn, table, buckets[table], snapshot)
            conn.execute('COMMIT')
        except sqlite3.Error:
            try:
                conn.execute('ROLLBACK')
            except sqlite3.Error:
                pass
            snapshot = _empty_snapshot(db_path)
    except sqlite3.Error:
        pass
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass
    return snapshot


def revert(snapshot, db_path='iptv.db'):
    """Återställ exakt det som :func:`apply` tog bort. Returnera bool."""
    if not isinstance(snapshot, dict):
        return False
    rows = snapshot.get('rows') or {}
    if not isinstance(rows, dict) or not any(rows.get(t) for t in _TABLES):
        return True

    conn = None
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        conn.isolation_level = None
        try:
            conn.execute('BEGIN IMMEDIATE')
            for table in _TABLES:
                entries = rows.get(table) or []
                if not entries:
                    continue
                cols = _columns(conn, table)
                if not cols:
                    continue  # saknad/malformad valfri tabell: ignorera
                use = [c for c in cols if c]
                marks = ', '.join('?' for _ in use)
                collist = ', '.join('"%s"' % c for c in use)
                # URL-tabeller har url som PK -> REPLACE ger ingen dublett.
                verb = 'REPLACE' if table in ('dead_urls', 'stream_health') else 'IGNORE'
                sql = 'INSERT OR %s INTO "%s" (%s) VALUES (%s)' % (
                    verb, table, collist, marks)
                for entry in entries:
                    if not isinstance(entry, dict):
                        continue
                    conn.execute(sql, [entry.get(c) for c in use])
            conn.execute('COMMIT')
            return True
        except sqlite3.Error:
            try:
                conn.execute('ROLLBACK')
            except sqlite3.Error:
                pass
            return False
    except sqlite3.Error:
        return False
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


# --------------------------------------------------------------------------- #
# Export
# --------------------------------------------------------------------------- #

_SUMMARY_FIELDS = (
    ('channels', 'Kanaler'),
    ('dead_urls', 'Blockerade URL:er'),
    ('stream_health', 'Strömmar testade'),
    ('watch_history', 'Historikposter'),
    ('activity', 'Aktivitetsposter'),
    ('duplicate_name', 'Dubletter (namn)'),
    ('duplicate_url', 'Dubletter (URL)'),
)


def to_text(report):
    """Redigerbar, redacterad ren text. Nycklar exporteras aldrig."""
    r = report or {}
    counts = r.get('counts') or {}
    lines = [
        '🧹 Städning — lokal och ångringsbar',
        '   Genererad: %s' % counts.get('generated', ''),
        '   Kanaler: %s   Blockerade: %s   Historik: %s   Aktivitet: %s' % (
            _number(counts.get('channels')), _number(counts.get('dead_urls')),
            _number(counts.get('watch_history')), _number(counts.get('activity'))),
        '',
    ]
    for group in (r.get('groups') or []):
        lines.append('   %s: %s träffar (visar %s)' % (
            group.get('label', ''), _number(group.get('total')),
            _number(group.get('count'))))
        for item in (group.get('items') or []):
            lines.append('     • %s' % item.get('text', ''))
        lines.append('')
    return '\n'.join(_redact(line) for line in lines)


def to_csv(report):
    """Redacterad CSV med skydd mot kalkylbladsformler (jfr insights._cell)."""
    r = report or {}
    counts = r.get('counts') or {}
    out = io.StringIO(newline='')
    writer = csv.writer(out, lineterminator='\n')
    writer.writerow(['section', 'label', 'value'])
    for field, label in _SUMMARY_FIELDS:
        writer.writerow(['summary', _cell(label),
                         _cell(_number(counts.get(field)))])
    for group in (r.get('groups') or []):
        writer.writerow(['group', _cell(group.get('label', '')),
                         _cell(_number(group.get('total')))])
        for item in (group.get('items') or []):
            writer.writerow([_cell(group.get('id', '')),
                             _cell(item.get('text', '')), _cell('')])
    return out.getvalue()

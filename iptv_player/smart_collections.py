"""Rule-based local channel collections for GaGGo 420 IPTV Pro (V12).

Smart Collections turn the user's own 11k-channel playlist into live, saved
views: "Sport + favoriter", "Nyheter med backup", "Ej testade kanaler", etc.

Guaranteed local and boring on purpose:

* no network calls, no crawlers, no new dependencies;
* the ``url`` field is **not** selectable, so a rule can never carry an
  Xtream credential into a shared profile;
* a tiny validated grammar — no ``eval``/``exec``, no arbitrary Python;
* pure functions over channel dicts, so evaluation is fast and testable.

Storage is a small table in the existing local database.  Definitions are JSON
with a strict allowlist and bounded sizes.
"""
import json
import os
import sqlite3
import threading

try:
    import safe_io
except Exception:  # pragma: no cover - standalone use
    safe_io = None

try:
    import local_cache
except Exception:  # pragma: no cover - standalone use
    local_cache = None

DB_PATH = 'iptv.db'
CACHE_TTL = 2.0
CACHE_PREFIX = 'v17:collections:'
SCHEMA = """
CREATE TABLE IF NOT EXISTS smart_collections (
    name       TEXT PRIMARY KEY COLLATE NOCASE,
    definition TEXT NOT NULL,
    enabled    INTEGER NOT NULL DEFAULT 1,
    updated_at REAL NOT NULL DEFAULT 0
)
"""

# A deliberately small grammar.  Never add 'url' here.
FIELDS = frozenset(('name', 'group', 'country', 'tvg_id', 'logo',
                    'favorite', 'backups', 'number', 'dead', 'health',
                    'genre', 'watched'))
OPS = frozenset(('contains', 'equals', 'starts', 'in', 'not_in',
                 'set', 'unset', 'gte', 'lte'))
NUMERIC_OPS = frozenset(('gte', 'lte'))
MAX_RULES = 50
MAX_CONDITIONS = 8
MAX_VALUE = 64
MAX_TERMS = 16

_INITIALIZED = set()
_LOCK = threading.RLock()

_NUM_FIELDS = frozenset(('backups', 'number', 'health', 'watched',
                        'favorite', 'dead'))
_BOOL_FIELDS = frozenset(('favorite', 'dead'))


def init_table(db_path=DB_PATH):
    path = str(db_path)
    with _LOCK:
        if path in _INITIALIZED:
            return
    conn = sqlite3.connect(db_path, timeout=30.0)
    try:
        conn.execute(SCHEMA)
        conn.commit()
    finally:
        conn.close()
    with _LOCK:
        _INITIALIZED.add(path)


def _text(value, limit=MAX_VALUE):
    # V22: rules are shared through export/import, so condition values must
    # pass the same single redaction boundary as names and playlist labels.
    # Redact before truncating for the same reason as activity_log.
    text = str(value if value is not None else '')
    return (safe_io.redact(text) if safe_io else text)[:limit]


def normalize_condition(raw):
    """Validate one condition. Returns a clean dict or ``None``.

    Anything unexpected is rejected instead of being coerced — a malformed
    imported rule must never turn into a silent "match everything".
    """
    if not isinstance(raw, dict):
        return None
    field = str(raw.get('field') or '').strip().lower()
    op = str(raw.get('op') or '').strip().lower()
    if field not in FIELDS or op not in OPS:
        return None
    if op in ('set', 'unset'):
        return {'field': field, 'op': op, 'value': ''}
    value = raw.get('value')
    if op in ('in', 'not_in'):
        if not isinstance(value, (list, tuple)):
            return None
        terms = [_text(v) for v in list(value)[:MAX_TERMS] if str(v or '').strip()]
        if not terms:
            return None
        return {'field': field, 'op': op, 'value': terms}
    value = _text(value)
    if not value:
        return None
    if op in NUMERIC_OPS:
        try:
            float(value)
        except ValueError:
            return None
    return {'field': field, 'op': op, 'value': value}


def normalize_definition(raw):
    """Validate a whole collection definition (join + conditions)."""
    if not isinstance(raw, dict):
        return None
    join = str(raw.get('join') or 'AND').strip().upper()
    if join not in ('AND', 'OR'):
        return None
    conditions = raw.get('conditions')
    if not isinstance(conditions, (list, tuple)) or not conditions:
        return None
    clean = []
    for item in list(conditions)[:MAX_CONDITIONS]:
        cond = normalize_condition(item)
        if cond is None:
            return None
        clean.append(cond)
    return {'join': join, 'conditions': clean}


def _split_parts(value):
    text = _text(value, 512)
    parts = []
    for chunk in text.replace('|', ';').replace(',', ';').split(';'):
        part = chunk.strip()
        if part:
            parts.append(part)
    return parts


def _field_values(field, channel, ctx):
    """Return (text_values, numeric_value) for one field of one channel."""
    ch = channel if isinstance(channel, dict) else {}
    ctx = ctx if isinstance(ctx, dict) else {}
    if field in ('group', 'country'):
        return _split_parts(ch.get('group_name') or ch.get('group') or ''), None
    if field == 'name':
        return [_text(ch.get('name'), 256)], None
    if field == 'tvg_id':
        return [_text(ch.get('tvg_id'), 128)], None
    if field == 'logo':
        return [_text(ch.get('tvg_logo'), 256)], None
    if field == 'favorite':
        return [], (1 if ch.get('is_favorite') else 0)
    if field == 'backups':
        backups = ch.get('backup_urls') or []
        if isinstance(backups, str):
            try:
                backups = json.loads(backups or '[]')
            except (TypeError, ValueError):
                backups = []
        return [], len(backups) if isinstance(backups, (list, tuple)) else 0
    key = ch.get('id')
    name = str(ch.get('name') or '')
    url = str(ch.get('url') or '')
    if field == 'number':
        return [], (ctx.get('numbers') or {}).get(name) or 0
    if field == 'dead':
        return [], (1 if url in (ctx.get('dead') or set()) else 0)
    if field == 'health':
        return [], (ctx.get('health') or {}).get(url, -1)
    if field == 'genre':
        genres = (ctx.get('genres') or {}).get(name) or (ctx.get('genres') or {}).get(key) or []
        return [str(v) for v in genres], None
    if field == 'watched':
        return [], (ctx.get('watched') or {}).get(name, 0)
    return [], None


def condition_matches(cond, channel, ctx=None):
    """True when one validated condition matches one channel."""
    field = cond.get('field')
    op = cond.get('op')
    values, number = _field_values(field, channel, ctx)
    lowered = [str(v).casefold() for v in values if str(v)]
    if field in _BOOL_FIELDS and op not in NUMERIC_OPS and op not in ('set', 'unset'):
        lowered = ['true' if number else 'false']
    if op == 'set':
        return bool(lowered) or (number not in (None, 0, -1))
    if op == 'unset':
        return not lowered and number in (None, 0, -1)
    needle = cond.get('value')
    if op in NUMERIC_OPS:
        try:
            threshold = float(needle)
        except (TypeError, ValueError):
            return False
        # Unknown health (-1) must never look "good" or "bad"; it is neutral.
        if number is None or number < 0:
            return False
        return number >= threshold if op == 'gte' else number <= threshold
    if op in ('in', 'not_in'):
        terms = {str(v).casefold() for v in (needle or [])}
        hit = bool(terms.intersection(lowered))
        return hit if op == 'in' else not hit
    target = str(needle or '').casefold()
    if op == 'equals':
        return any(v == target for v in lowered)
    if op == 'starts':
        return any(v.startswith(target) for v in lowered)
    if op == 'contains':
        return any(target in v for v in lowered)
    return False


def match_reasons(channel, definition, ctx=None):
    """Swedish, URL-free explanation of which conditions matched."""
    clean = normalize_definition(definition)
    if not clean:
        return []
    reasons = []
    for cond in clean['conditions']:
        if condition_matches(cond, channel, ctx):
            value = cond.get('value') or ''
            if isinstance(value, list):
                value = ', '.join(str(v) for v in value)
            reasons.append(f"{cond['field']} {cond['op']} {value}".strip())
    return reasons


def matches(channel, definition, ctx=None):
    """True when a channel belongs to a collection."""
    clean = normalize_definition(definition)
    if not clean:
        return False
    results = [condition_matches(c, channel, ctx)
               for c in clean['conditions']]
    return all(results) if clean['join'] == 'AND' else any(results)


def evaluate(channels, collections, ctx=None):
    """Map collection name -> set of matching channel keys.

    ``channels`` is a list of channel dicts (the GUI already holds 11k of
    them), ``collections`` a list of ``(name, definition)`` tuples or dicts.
    The returned keys are channel ``id`` values, or the list index when a
    channel has no id, so the GUI can filter without re-running rules on every
    keystroke.
    """
    result = {}
    for item in (collections or []):
        if isinstance(item, dict):
            name = str(item.get('name') or '').strip()
            definition = item.get('definition')
            enabled = item.get('enabled', 1)
        else:
            try:
                name, definition = item
            except (TypeError, ValueError):
                continue
            enabled = 1
        if not name or not enabled:
            continue
        # V19: normalize once per collection, not once per channel. On an
        # 11k-channel list this removes ~11k redundant validations per rule.
        clean = normalize_definition(definition)
        if not clean:
            continue
        conditions = clean['conditions']
        join_all = clean['join'] == 'AND'
        hit = set()
        for index, ch in enumerate(channels or []):
            results = [condition_matches(c, ch, ctx) for c in conditions]
            if all(results) if join_all else any(results):
                hit.add(ch.get('id') if isinstance(ch, dict) and ch.get('id') is not None
                        else index)
        result[name] = hit
    return result


def load(db_path=DB_PATH):
    """Return a list of collection dicts, newest first."""
    init_table(db_path)
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        rows = conn.execute(
            'SELECT name, definition, enabled, updated_at FROM smart_collections '
            'ORDER BY updated_at DESC, name').fetchall()
        conn.close()
    except sqlite3.Error:
        return []
    out = []
    for name, raw, enabled, updated in rows:
        try:
            definition = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if normalize_definition(definition) is None:
            continue
        out.append({'name': str(name), 'definition': definition,
                    'enabled': bool(enabled), 'updated_at': float(updated or 0)})
    return out


def invalidate_cache(db_path=DB_PATH):
    """V17: drop the normalized rule snapshot after any write."""
    if local_cache is None:
        return 0
    return local_cache.invalidate(CACHE_PREFIX + str(db_path))


def cached_load(db_path=DB_PATH, ttl=CACHE_TTL):
    """V17: read and normalize rules once per short TTL window.

    The GUI manager used to call ``load()`` four times per single save, and
    ``load()`` re-parsed and re-normalized every JSON definition each time.
    The cached copy is normalized exactly once and invalidated by
    :func:`save`, :func:`remove` and :func:`import_json`.
    """
    if local_cache is None:
        return load(db_path)

    def factory():
        rows = load(db_path)
        clean = []
        for item in rows:
            definition = normalize_definition(item.get('definition'))
            if definition is None:
                continue
            row = dict(item)
            row['definition'] = definition
            clean.append(row)
        return clean

    return local_cache.get(CACHE_PREFIX + str(db_path), ttl, factory)


def save(name, definition, db_path=DB_PATH, enabled=True):
    """Create/update one collection. Returns False for invalid input."""
    name = str(name or '').strip()[:MAX_VALUE]
    clean = normalize_definition(definition)
    if not name or not clean:
        return False
    init_table(db_path)
    import time
    conn = sqlite3.connect(db_path, timeout=30.0)
    try:
        conn.execute(
            'INSERT INTO smart_collections (name, definition, enabled, updated_at) '
            'VALUES (?, ?, ?, ?) ON CONFLICT(name) DO UPDATE SET '
            'definition = excluded.definition, enabled = excluded.enabled, '
            'updated_at = excluded.updated_at',
            (name, json.dumps(clean, ensure_ascii=False), int(bool(enabled)), time.time()))
        conn.commit()
        invalidate_cache(db_path)
        return True
    except sqlite3.Error:
        return False
    finally:
        conn.close()


def remove(name, db_path=DB_PATH):
    init_table(db_path)
    conn = sqlite3.connect(db_path, timeout=30.0)
    try:
        cur = conn.execute('DELETE FROM smart_collections WHERE name = ?',
                           (str(name or ''),))
        conn.commit()
        invalidate_cache(db_path)
        # V18: a delete that removed nothing is not a successful delete.
        return int(cur.rowcount or 0) > 0
    except sqlite3.Error:
        return False
    finally:
        conn.close()


def export_json(path, collections=None, db_path=DB_PATH):
    """Write portable rule definitions. Never contains channel URLs."""
    data = collections if collections is not None else load(db_path)
    clean = []
    for item in (data or []):
        if not isinstance(item, dict):
            continue
        name = str(item.get('name') or '').strip()
        definition = normalize_definition(item.get('definition'))
        if name and definition:
            # V13: names are user text and may contain a pasted URL/token.
            clean.append({'name': safe_io.redact(name) if safe_io else str(name),
                          'definition': definition})
    payload = json.dumps({'format': 1, 'collections': clean},
                         ensure_ascii=False, indent=2)
    if safe_io:
        return bool(safe_io.atomic_write(path, payload))
    try:
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(payload)
        return True
    except OSError:
        return False


def import_json(path, db_path=DB_PATH):
    """Validate before storing. Returns the number of imported collections."""
    try:
        # V13: a hostile/oversized file must never be parsed into memory.
        if os.path.getsize(path) > 2 * 1024 * 1024:
            return 0
        with open(path, 'r', encoding='utf-8') as fh:
            data = json.load(fh)
    except (OSError, ValueError, UnicodeDecodeError):
        return 0
    items = data.get('collections') if isinstance(data, dict) else data
    if not isinstance(items, list):
        return 0
    count = 0
    for item in items[:MAX_RULES]:
        if not isinstance(item, dict):
            continue
        name = str(item.get('name') or '').strip()[:MAX_VALUE]
        # Same redaction boundary as export and the GUI list.
        if safe_io:
            name = safe_io.redact(name)
        definition = normalize_definition(item.get('definition'))
        if name and definition and save(name, definition, db_path):
            count += 1
    if count:
        invalidate_cache(db_path)
    return count

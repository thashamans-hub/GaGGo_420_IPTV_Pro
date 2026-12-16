"""Lokala, redacterade kanalanteckningar för GaGGo 420 IPTV Pro V16.

Designkontrakt / begränsningar:

* **Endast lokal JSON-lagring.** Inga nätverksanrop, ingen databas/SQL, inga
  QSettings och inga nya beroenden (endast standardbiblioteket).
* **Nyckeln är ``playlist_lens.identity(name, group)``** så anteckningen
  överlever URL-byten vid omkörning av spellistan. ``fp`` är alltid en kort
  SHA256-fingeravtryck från ``playlist_lens.fingerprint(url)`` — råa URL:er
  och credentials skrivs aldrig till disk. Saknas URL:en behålls tidigare fp.
* **En enda redactionsgräns:** all dynamisk text går igenom ``safe_io.redact``
  (importerad nedan). Ingen egen redaction eller logging av indata.
* **Hårda gränser:** högst ``MAX_NOTES`` poster (äldsta kastas först), högst
  ``MAX_NOTE_CHARS`` tecken per anteckning, ~120 tecken för namn/grupp och
  högst ``MAX_FILE_BYTES`` per fil — både vid läsning och skrivning.
* **Tolerant läsning:** saknad, för stor, korrupt eller felformad fil ger en
  tom defensiv dict; aldrig undantag. ``save`` är atomär och returnerar bara
  sant när filen faktiskt skrevs.
* **Export:** svensk rubrik, rader sorterade på namn, redaction + längdkap
  och ett apostrofprefex på celler som börjar med ``= + - @`` så att CSV:n
  är säker att öppna i kalkylprogram.
"""
import csv
import io
import json
import math
import os
import time

import playlist_lens
from safe_io import atomic_write, redact

NOTES_PATH = 'channel_notes.json'
VERSION = 1
MAX_NOTES = 2000
MAX_NOTE_CHARS = 280
MAX_FILE_BYTES = 512 * 1024

MAX_LABEL = 120
MAX_TOKEN = 64
MAX_EXPORT_ROWS = 100
_HEX = frozenset('0123456789abcdef')
_INJECTION = ('=', '+', '-', '@')

# V16: a file-signature cache keeps large note lists out of the GUI hot path.
# Every save updates the signature, so external edits are still observed.
_LOAD_CACHE = {}
LAST_TRIM = 0


def _stamp(path):
    """Cheap file signature used to invalidate the read cache (V19).

    A later ``_format_ts`` used to shadow this function, so every call with a
    path produced the constant '—' and external edits were never seen.
    """
    try:
        stat = os.stat(path)
        return (stat.st_mtime_ns, stat.st_size, stat.st_ino)
    except OSError:
        return None


def last_trim() -> int:
    """Rows dropped by the most recent successful ``save`` (V16 truthfulness)."""
    return int(LAST_TRIM)


def _copy(data):
    """Defensive shallow copy so callers can never mutate the cache."""
    return {key: dict(row) for key, row in (data or {}).items()}


def _clean(value, limit):
    """Redact and cap a string. ``redact`` is the only redaction boundary."""
    return redact(value)[:max(0, int(limit))]


def _token(value, limit=MAX_TOKEN):
    """Accept only a short hex token (identity / fingerprint), else ''."""
    text = redact(value).strip().lower()[:max(0, int(limit))]
    return text if text and all(ch in _HEX for ch in text) else ''


def _ts(value):
    """Finite, non-negative timestamp as float; 0.0 for bad values."""
    try:
        ts = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return ts if math.isfinite(ts) and ts > 0 else 0.0


def _row(raw):
    """Validate one stored row, or return None to drop it."""
    if not isinstance(raw, dict):
        return None
    note = _clean(raw.get('note'), MAX_NOTE_CHARS)
    name = _clean(raw.get('name'), MAX_LABEL)
    group = _clean(raw.get('group'), MAX_LABEL)
    if not note.strip() or (not name.strip() and not group.strip()):
        return None
    return {'name': name, 'group': group,
            'fp': _token(raw.get('fp'), 16),
            'note': note, 'ts': _ts(raw.get('ts'))}


def _normalize(notes):
    """Return a bounded, redacted ``{identity: row}`` dict from any input."""
    if not isinstance(notes, dict):
        return {}
    source = notes
    if 'v' in notes and isinstance(notes.get('items'), dict):
        source = notes['items']  # tolerate an envelope passed straight through
    clean = {}
    for key, raw in source.items():
        ident = _token(key)
        row = _row(raw)
        if not ident or row is None:
            continue
        prev = clean.get(ident)
        if prev is None or row['ts'] >= prev['ts']:
            clean[ident] = row  # newest duplicate wins
    if len(clean) > MAX_NOTES:
        newest = sorted(clean.items(),
                        key=lambda kv: (kv[1]['ts'], kv[0]),
                        reverse=True)[:MAX_NOTES]
        clean = dict(newest)
    return clean


def identity(name, group='') -> str:
    """Stable identity from name + group; delegate to playlist_lens."""
    return playlist_lens.identity(str(name or ''), str(group or ''))


def fingerprint(url) -> str:
    """Short SHA256 fingerprint of a URL; never expose the URL itself."""
    return playlist_lens.fingerprint(url)


def load(path=NOTES_PATH) -> dict:
    """Read a bounded notes file; always return a fresh, defensive dict.

    V16: unchanged files are served from a small signature-checked cache so
    the channel list can ask for notes on every repaint without re-parsing JSON.
    """
    global _LOAD_CACHE
    signature = _stamp(path)
    cached = _LOAD_CACHE.get(path)
    if cached is not None and cached[0] == signature:
        return _copy(cached[1])
    try:
        if signature is None or os.path.getsize(path) > MAX_FILE_BYTES:
            result = {}
        else:
            with open(path, 'r', encoding='utf-8') as fh:
                data = json.load(fh)
            if not isinstance(data, dict) or data.get('v') != VERSION:
                result = {}
            else:
                result = _normalize(data.get('items'))
    except (OSError, ValueError, TypeError):
        result = {}
    # V19: keep the signature cache bounded even when many profile paths are
    # visited during a long session.
    if len(_LOAD_CACHE) > 32:
        _LOAD_CACHE.clear()
    _LOAD_CACHE[path] = (signature, _copy(result))
    return _copy(result)


def save(notes, path=NOTES_PATH) -> bool:
    """Atomically save bounded notes; report any silent trim via ``last_trim``."""
    global _LOAD_CACHE, LAST_TRIM
    LAST_TRIM = 0
    try:
        clean = _normalize(notes)
        ordered = sorted(clean.items(),
                         key=lambda kv: (kv[1]['ts'], kv[0]),
                         reverse=True)
        original = len(ordered)
        while True:
            payload = {'v': VERSION, 'items': dict(ordered)}
            text = json.dumps(payload, ensure_ascii=False, indent=2)
            if (len(text.encode('utf-8')) <= MAX_FILE_BYTES
                    or len(ordered) <= 1):
                break
            ordered = ordered[:max(1, len(ordered) * 9 // 10)]
        if not atomic_write(path, text):
            return False
        LAST_TRIM = max(0, original - len(ordered))
        _LOAD_CACHE[path] = (_stamp(path), _copy(dict(ordered)))
        return True
    except (OSError, TypeError, ValueError):
        return False


def put(name, group, url, note, path=NOTES_PATH) -> bool:
    """Create/update one note. False for empty notes or an unchanged row."""
    text = _clean(note, MAX_NOTE_CHARS)
    if not text.strip():
        return False
    clean_name = _clean(name, MAX_LABEL)
    clean_group = _clean(group, MAX_LABEL)
    if not clean_name.strip() and not clean_group.strip():
        return False
    ident = identity(name, group)
    notes = load(path)
    old = notes.get(ident)
    fp = fingerprint(url) or (old.get('fp', '') if isinstance(old, dict) else '')
    if (isinstance(old, dict)
            and old.get('note') == text and old.get('fp') == fp
            and old.get('name') == clean_name
            and old.get('group') == clean_group):
        return False
    notes[ident] = {'name': clean_name, 'group': clean_group,
                    'fp': fp, 'note': text, 'ts': time.time()}
    return save(notes, path)


def get(name, group='', url='', path=NOTES_PATH) -> str:
    """Return a note by identity, with a newest-match fallback on fp."""
    notes = load(path)
    if not notes:
        return ''
    row = notes.get(identity(name, group))
    if isinstance(row, dict):
        return str(row.get('note') or '')
    fp = fingerprint(url)
    if not fp:
        return ''
    matches = [r for r in notes.values()
               if isinstance(r, dict) and r.get('fp') == fp]
    if not matches:
        return ''
    matches.sort(key=lambda r: r.get('ts', 0.0), reverse=True)
    return str(matches[0].get('note') or '')


def clear(name, group='', url='', path=NOTES_PATH) -> bool:
    """Remove the exact identity (or newest fp match); True only on write."""
    notes = load(path)
    if not notes:
        return False
    ident = identity(name, group)
    if ident in notes:
        del notes[ident]
    else:
        fp = fingerprint(url)
        if not fp:
            return False
        matches = [key for key, row in notes.items()
                   if isinstance(row, dict) and row.get('fp') == fp]
        if not matches:
            return False
        matches.sort(key=lambda key: (notes[key].get('ts', 0.0), key),
                     reverse=True)
        del notes[matches[0]]
    return save(notes, path)


def _sorted_rows(notes):
    rows = _normalize(notes)
    return sorted(rows.items(),
                  key=lambda kv: (kv[1]['name'].casefold(), kv[0]))


def _format_ts(ts):
    """Human-readable export timestamp (renamed in V19: no more shadowing)."""
    try:
        return time.strftime('%Y-%m-%d %H:%M', time.localtime(float(ts)))
    except (TypeError, ValueError, OSError, OverflowError):
        return '—'


def _cell(value, limit):
    """Redacted, capped and guarded against spreadsheet formula injection."""
    text = _clean(value, limit)
    if text[:1] in _INJECTION:
        text = "'" + text
    return text


def _line(value, limit):
    """One-line cell for the plain-text report."""
    return _cell(value, limit).replace('\r', ' ').replace('\n', ' ')


def to_text(notes, limit=MAX_EXPORT_ROWS) -> str:
    """Human-readable Swedish report; redacted and capped (100 rows default)."""
    try:
        rows = _sorted_rows(notes)
    except Exception:
        return ''
    limit = max(0, int(limit))
    lines = ['🦎 KANALANTECKNINGAR — lokala anteckningar (inga URL:er lagras)',
             f'Antal: {len(rows)}', '']
    for ident, row in rows[:limit]:
        lines.append(f"• {_line(row['name'], MAX_LABEL)} "
                     f"[{_line(row['group'], MAX_LABEL)}] — "
                     f"{_line(ident, MAX_TOKEN)}")
        lines.append(f"  Anteckning: {_line(row['note'], MAX_NOTE_CHARS)}")
        lines.append(f"  Uppdaterad: {_format_ts(row['ts'])} "
                     f"fp={_line(row['fp'], 16)}")
        lines.append('')
    if len(rows) > limit:
        lines.append(f'… +{len(rows) - limit} till')
    return '\n'.join(lines).rstrip() + '\n'


def to_csv(notes, limit=MAX_EXPORT_ROWS) -> str:
    """Redacted CSV, injection-guarded, name-sorted and row-bounded."""
    try:
        rows = _sorted_rows(notes)
    except Exception:
        return ''
    limit = max(0, int(limit))
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\r\n')
    writer.writerow(['id', 'namn', 'grupp', 'anteckning', 'fp', 'uppdaterad'])
    for ident, row in rows[:limit]:
        writer.writerow([
            _cell(ident, MAX_TOKEN),
            _cell(row['name'], MAX_LABEL),
            _cell(row['group'], MAX_LABEL),
            _cell(row['note'], MAX_NOTE_CHARS),
            _cell(row['fp'], 16),
            _cell(_format_ts(row['ts']), 32),
        ])
    return buf.getvalue()

"""Health Center — lokal, read-only självdiagnos för GaGGo 420 IPTV Pro (V16).

Designkontrakt:

* **Inga nätverksanrop.** Fjärrserverns status läses från ett context-objekt
  som GUI:n fyller i — modulen öppnar aldrig en socket.
* **Inga nya beroenden** utöver standardbiblioteket och befintliga lokala
  moduler.
* **Ingen state skrivs.** Alla kontroller är läsbara och kan köras när som helst.
  Destruktiva åtgärder ("fix") returneras bara som id:n; GUI:n ansvarar för
  undo och för att informera användaren.
* **En enda redactionsgräns:** varje dynamisk detalj går igenom
  ``safe_io.redact()``. Inga URL:er, PIN-koder eller lösenord lagras eller visas
  i klartext.
* Resultatet är en lista dictar: ``id``, ``label``, ``status``, ``detail``,
  ``fix``. Status är ``ok``, ``info``, ``warn`` eller ``fail``.
"""
import json
import os
import sqlite3
import time
import zipfile
from pathlib import Path

import local_cache
import safe_io

try:
    import flow_metrics
except Exception:  # pragma: no cover - standalone/test use
    flow_metrics = None

try:
    import perf_utils
except Exception:  # pragma: no cover - standalone/test use
    perf_utils = None

VERSION = 1
SLOW_MS = 250.0
STALE_BACKUP_HOURS = 48.0
MAX_DETAIL = 220
MAX_FIXES = 40

_STATUSES = {'fail': 0, 'warn': 1, 'info': 2, 'ok': 3}
_ICONS = {'fail': '🔴', 'warn': '🟡', 'info': 'ℹ️', 'ok': '🟢'}

_HERE = os.path.dirname(os.path.abspath(__file__))
_DB_PATH = os.path.join(_HERE, 'iptv.db')
_NOTES_PATH = os.path.join(_HERE, 'channel_notes.json')
_TIMELINE_PATH = os.path.join(_HERE, 'session_timeline.json')


def _detail(value):
    """Redacterad, boundad och alltid en sträng."""
    return safe_io.redact(str(value if value is not None else '')).strip()[:MAX_DETAIL]


def row(check_id, label, status, detail='', fix=''):
    """Normalisera en kontrollpost. Okänd status blir ``info``."""
    return {
        'id': str(check_id or ''),
        'label': _detail(label)[:120],
        'status': status if status in _STATUSES else 'info',
        'detail': _detail(detail),
        'fix': _detail(fix),
    }


# --------------------------------------------------------------- kontroller
def check_database(db_path=_DB_PATH):
    """SQLite:s egen ``quick_check`` — öppnar DB:n read-only."""
    if not os.path.isfile(db_path):
        return row('db', 'Databas', 'warn', 'Databasen finns inte ännu.', 'backup')
    conn = None
    try:
        uri = Path(db_path).resolve().as_uri() + '?mode=ro'
        conn = sqlite3.connect(uri, uri=True, timeout=5.0)
        result = conn.execute('PRAGMA quick_check').fetchone()
        healthy = bool(result and str(result[0]).lower() == 'ok')
        size = os.path.getsize(db_path)
        return row('db', 'Databas',
                   'ok' if healthy else 'fail',
                   ('%s · %.1f MiB' % ('quick_check OK' if healthy else 'quick_check misslyckades',
                                       size / 1048576.0)),
                   '' if healthy else 'restore')
    except Exception as exc:
        return row('db', 'Databas', 'fail', _detail(exc), 'restore')
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def check_backup(backup_dir=None):
    """Senaste lokala backup är giltig ZIP och inte för gammal."""
    try:
        import auto_backup
        folder = backup_dir or auto_backup.BACKUP_DIR
        prefix = getattr(auto_backup, 'PREFIX', 'gaggo420_auto_')
    except Exception:
        import auto_backup as _ab  # alltid närvarande i appen
        folder = backup_dir or _ab.BACKUP_DIR
        prefix = getattr(_ab, 'PREFIX', 'gaggo420_auto_')
    try:
        # V21: choose by real modification time, not by filename order.
        names = sorted((n for n in os.listdir(folder)
                        if n.startswith(prefix) and n.endswith('.zip')),
                       key=lambda n: os.path.getmtime(os.path.join(folder, n)),
                       reverse=True)
    except OSError:
        names = []
    if not names:
        return row('backup', 'Automatisk backup', 'warn',
                   'Ingen lokal backup hittades.', 'backup')
    newest = os.path.join(folder, names[0])
    try:
        with zipfile.ZipFile(newest) as zf:
            names_in_zip = set(zf.namelist())
            # V21: a readable central directory is not proof that the payload
            # can be restored. A corrupt member must be reported as corrupt.
            corrupt = zf.testzip()
        # B14: the writer requires iptv.db; an arbitrary readable ZIP is not a
        # recoverable backup.
        valid = 'iptv.db' in names_in_zip and corrupt is None
        stamp = getattr(Path(newest).stat(), 'st_mtime', 0)
        age_h = max(0.0, (time.time() - stamp) / 3600.0)
        status = 'ok' if valid and age_h <= STALE_BACKUP_HOURS else 'warn'
        return row('backup', 'Automatisk backup', status,
                   '%s · %.1f h gammal · %d filer' % (names[0], age_h, len(names_in_zip)),
                   'backup' if status != 'ok' else '')
    except Exception as exc:
        return row('backup', 'Automatisk backup', 'fail', _detail(exc), 'backup')


def check_state(path=None):
    """Livslängden från senaste stängning — aldrig ett påstående i taget."""
    try:
        import state_vault
        clean = state_vault.was_clean_shutdown(path)
        return row('state', 'Livslängd', 'ok' if clean else 'warn',
                   ('Senaste stängning: ren' if clean else
                    'Senaste stängning ofullständig — återhämtningstips visas vid start.'),
                   '' if clean else 'timeline')
    except Exception as exc:
        return row('state', 'Livslängd', 'fail', _detail(exc), '')


def check_vault():
    """Kan den lokala credential-vaulten dekryptera?"""
    try:
        import credential_vault
        available = bool(credential_vault.available())
        # V20: use the very same vault file as remote_server.py. A configured
        # PIN that cannot be decrypted must be reported, not silently ignored.
        path = credential_vault.vault_path()
        stored, state = credential_vault.read_secret_state(
            path, 'remote_pin', 'remote_pin')
        if state == 'failed':
            return row('vault', 'Lokal nyckelvault', 'fail',
                       'PIN-vaulten kan inte dekrypteras — fail-closed', 'settings')
        # B24: every stored purpose must decrypt, not just the remote PIN.
        # Only the state is inspected; no value is rendered or retained.
        _tmdb, tmdb_state = credential_vault.read_secret_state(
            path, 'tmdb_api_key', 'tmdb')
        if tmdb_state == 'failed':
            return row('vault', 'Lokal nyckelvault', 'fail',
                       'En lagring i vaulten kan inte dekrypteras — fail-closed',
                       'settings')
        if not available and (state == 'absent' or not stored):
            # No configured PIN means no-auth on the phone remote; DPAPI is
            # irrelevant until a secret is actually stored.
            return row('vault', 'Lokal nyckelvault', 'ok',
                       'Ingen PIN konfigurerad — ingen autentisering.', '')
        if not available:
            return row('vault', 'Lokal nyckelvault', 'warn',
                       'Vaulten kan inte dekrypteras — skyddade PIN:er förblir låsta (fail-closed).',
                       'settings')
        return row('vault', 'Lokal nyckelvault', 'ok',
                   'DPAPI/nyckel tillgänglig', '')
    except Exception as exc:
        return row('vault', 'Lokal nyckelvault', 'warn', _detail(exc), 'settings')


def check_notes(path=_NOTES_PATH):
    """Kanalanteckningar: storlek, formattolerans och postantal."""
    try:
        import channel_notes
        target = path or _NOTES_PATH
        if not os.path.isfile(target):
            return row('notes', 'Kanalanteckningar', 'info', 'Inga anteckningar sparade.', '')
        size = os.path.getsize(target)
        limit = int(getattr(channel_notes, 'MAX_FILE_BYTES', 512 * 1024))
        # B15: load() is tolerant by design; a health check must parse the
        # bytes itself and call malformed data what it is.
        with open(target, 'r', encoding='utf-8') as fh:
            raw = json.load(fh)
        valid = (isinstance(raw, dict)
                 and raw.get('v') == getattr(channel_notes, 'VERSION', None)
                 and isinstance(raw.get('items'), dict))
        data = channel_notes.load(target)
        status = 'ok' if valid and size <= limit else 'warn'
        detail = ('%d poster · %.1f KiB / %.1f KiB'
                  % (len(data), size / 1024.0, limit / 1024.0))
        if not valid:
            detail = 'Filen kunde inte tolkas: ' + detail
        return row('notes', 'Kanalanteckningar', status, detail,
                   'notes' if status != 'ok' else '')
    except Exception as exc:
        return row('notes', 'Kanalanteckningar', 'fail', _detail(exc), 'notes')


def check_profiles():
    """Snabprofiler: bara antal ifyllda slots, aldrig innehållet."""
    try:
        import quick_profiles
        data = quick_profiles.load() or {}
        used = sorted(k for k, v in data.items() if isinstance(v, dict) and v)
        return row('profiles', 'Snabprofiler', 'ok',
                   '%d / %d slots använda' % (len(used), int(getattr(quick_profiles, 'SLOTS', 8))), '')
    except Exception as exc:
        return row('profiles', 'Snabprofiler', 'warn', _detail(exc), 'settings')


def check_timeline(path=_TIMELINE_PATH):
    """Session timeline: storlek och läsbarhet."""
    try:
        import session_timeline
        target = path or _TIMELINE_PATH
        if not os.path.isfile(target):
            return row('timeline', 'Session Timeline', 'info', 'Ingen sparad tidslinje.', '')
        size = os.path.getsize(target)
        limit = int(getattr(session_timeline, 'MAX_IMPORT_BYTES', 2 * 1024 * 1024))
        # B15: a truncated or wrong-version timeline is not healthy.
        with open(target, 'r', encoding='utf-8') as fh:
            raw = json.load(fh)
        version_key = getattr(session_timeline, 'VERSION', None)
        valid = (isinstance(raw, dict)
                 and (version_key is None or raw.get('v') == version_key)
                 and isinstance(raw.get('entries'), list))
        status = 'ok' if valid and size <= limit else 'warn'
        detail = '%.1f KiB / %.1f KiB' % (size / 1024.0, limit / 1024.0)
        if not valid:
            detail = 'Filen kunde inte tolkas: ' + detail
        return row('timeline', 'Session Timeline', status, detail,
                   'timeline' if status != 'ok' else '')
    except Exception as exc:
        return row('timeline', 'Session Timeline', 'warn', _detail(exc), 'timeline')


def check_performance():
    """Ringbufferns långsammaste steg — tröskel bara för information."""
    if perf_utils is None:
        return row('perf', 'Prestanda', 'info', 'Mätningar inte tillgängliga.', 'perf')
    try:
        stats = perf_utils.stats()
        count = int(stats.get('count', 0))
        worst = float(stats.get('max_delta_ms', 0.0))
        slow = perf_utils.slowest(1)
        label = slow[0][1] if slow else '-'
        status = 'ok' if worst <= SLOW_MS else 'warn'
        return row('perf', 'Prestanda', status,
                   '%d markörer · max %.1f ms (%s)' % (count, worst, _detail(label)), 'perf')
    except Exception as exc:
        return row('perf', 'Prestanda', 'info', _detail(exc), 'perf')


def check_undo(manager=None):
    """Undo-stackens djup — varnar bara när den är full."""
    try:
        target = manager
        if target is None:
            import undo_manager
            target = undo_manager.DEFAULT
        entries = list(target.entries())
        import undo_manager as um
        limit = int(getattr(um, 'MAX_ENTRIES', 30))
        status = 'warn' if len(entries) >= limit else 'ok'
        return row('undo', 'Undo-stack', status,
                   '%d / %d steg' % (len(entries), limit), 'undo' if status == 'warn' else '')
    except Exception as exc:
        return row('undo', 'Undo-stack', 'info', _detail(exc), '')


def check_workers(snapshot=None):
    """Registrerade arbetstrådar — GUI:n skickar en defensiv kopia."""
    try:
        workers = list(snapshot() if callable(snapshot) else (snapshot or []))
        alive = [w for w in workers
                 if isinstance(w, dict) and getattr(w.get('thread'), 'is_alive', lambda: False)()]
        return row('workers', 'Bakgrundsarbete', 'ok',
                   '%d registrerade · %d aktiva' % (len(workers), len(alive)), '')
    except Exception as exc:
        return row('workers', 'Bakgrundsarbete', 'warn', _detail(exc), '')


def check_cache():
    """V16: local TTL-cache counters — no values, only bounded numbers."""
    try:
        stats = local_cache.stats()
        return row('cache', 'Lokal datafabric', 'ok',
                   '%d poster · %d träffar · %d missar'
                   % (int(stats.get('entries', 0)), int(stats.get('hits', 0)),
                      int(stats.get('misses', 0))), '')
    except Exception as exc:
        return row('cache', 'Lokal datafabric', 'info', _detail(exc), '')


def check_flow(metrics=None):
    """V18: bounded, local activity counters — never names, URLs or secrets."""
    if flow_metrics is None:
        return row('flow', 'Flöde', 'info', 'Mätare inte tillgängliga.', '')
    try:
        target = metrics or flow_metrics.DEFAULT
        data = target.snapshot()
        counts = data.get('counts', {})
        rates = data.get('rates', {})
        detail = ('%d kanalbyten · %d sök · %d kmdn · %.1f/min'
                  % (int(counts.get('zaps', 0)), int(counts.get('searches', 0)),
                     int(counts.get('commands', 0)), float(rates.get('zaps', 0.0))))
        return row('flow', 'Flöde', 'ok', detail, '')
    except Exception as exc:
        return row('flow', 'Flöde', 'info', _detail(exc), '')


def check_scheduler():
    """B25: a recorded scheduler DB error is a real health finding."""
    try:
        import recording_scheduler
        error = str(recording_scheduler.last_db_error() or '').strip()
        if not error:
            return row('scheduler', 'Inspelningsschema', 'ok',
                       'Inga DB-fel registrerade.', '')
        return row('scheduler', 'Inspelningsschema', 'fail',
                   safe_io.redact(error), 'schedule')
    except Exception as exc:
        return row('scheduler', 'Inspelningsschema', 'warn', _detail(exc), '')


def check_remote(running=None, url=''):
    """Fjärrserverns läge från context — ingen egen socket öppnas."""
    if running is None:
        return row('remote', 'Fjärrserver (8420)', 'info', 'Status ej tillgänglig i detta läge.', '')
    text = 'aktiv' if bool(running) else 'stoppad'
    if url:
        text += ' · ' + _detail(url)
    return row('remote', 'Fjärrserver (8420)', 'ok' if running else 'info', text, '')


# ----------------------------------------------------------------- samling
def run(context=None):
    """Kör alla kontroller. En trasig kontroll stoppar aldrig de andra."""
    ctx = dict(context or {})
    functions = [
        lambda: check_database(ctx.get('db_path', _DB_PATH)),
        check_backup,
        check_state,
        check_vault,
        lambda: check_notes(ctx.get('notes_path', _NOTES_PATH)),
        check_profiles,
        lambda: check_timeline(ctx.get('timeline_path', _TIMELINE_PATH)),
        check_performance,
        check_cache,
        lambda: check_flow(ctx.get('flow_metrics')),
        lambda: check_undo(ctx.get('undo')),
        lambda: check_workers(ctx.get('workers')),
        check_scheduler,
        lambda: check_remote(ctx.get('remote'), ctx.get('remote_url', '')),
    ]
    results = []
    for func in functions:
        try:
            results.append(func())
        except Exception as exc:
            results.append(row(getattr(func, '__name__', 'check'), 'Kontroll', 'fail', exc))
    return results[:MAX_FIXES]


def triage(results):
    """Allvarligast först, stabil sortering inom grupperna."""
    return sorted(results or [],
                  key=lambda r: (_STATUSES.get(r.get('status'), 2), str(r.get('id'))))


def score(results):
    """0–100. Fail väger tyngre än varning; information är neutral."""
    value = 100
    for item in results or []:
        status = item.get('status') if isinstance(item, dict) else ''
        value -= {'fail': 25, 'warn': 10}.get(status, 0)
    return max(0, min(100, int(value)))


def report(results, title='GaGGo 420 — HÄLSA (V20)'):
    """Redacterad, ren textbar rapport — lämplig för TXT-export."""
    rows = triage(results)
    lines = [title, 'Lokal självdiagnos · inga nätverksanrop · ingen telemetri',
             'Rapportformat: kompatibelt med V19.', '']
    for item in rows:
        icon = _ICONS.get(item.get('status'), 'ℹ️')
        lines.append('%s %-22s %s' % (icon, item.get('label', '?'), item.get('detail', '')))
        if item.get('fix'):
            lines.append('      Åtgärd: %s' % _detail(item.get('fix')))
    lines.extend(('', 'HÄLSPOÄNG: %d / 100' % score(rows),
                  'Skapad: ' + time.strftime('%Y-%m-%d %H:%M:%S')))
    return '\n'.join(lines)


__all__ = ['VERSION', 'SLOW_MS', 'STALE_BACKUP_HOURS', 'row', 'check_database',
           'check_backup', 'check_state', 'check_vault', 'check_notes',
           'check_profiles', 'check_timeline', 'check_performance', 'check_cache',
           'check_flow', 'check_undo', 'check_workers', 'check_scheduler',
           'check_remote', 'run',
           'triage', 'score', 'report']

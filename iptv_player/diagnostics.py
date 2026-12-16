"""Read-only, redacted diagnostics bundle for GaGGo 420 IPTV Pro (V10).

Collects local health facts into one text file under ``backups/``.  It never
reads credential files and redacts tokens/passwords and user:pass@ URLs.
"""
import os
import platform
import sqlite3
import sys
from datetime import datetime

import activity_log
import error_guard
import maintenance
import safe_io
import playlist_health
import stream_diag
from database import get_database

BACKUP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'backups')


def _section(title, lines):
    return [f'── {title} ' + '─' * max(2, 46 - len(title)), *[str(x) for x in lines], '']


def collect():
    lines = [
        'GaGGo 420 IPTV Pro — Diagnostikpaket (V10)',
        f'Tid:     {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}',
        f'Python:  {platform.python_version()} · {platform.system()} {platform.release()}',
        f'Modul:   {os.path.dirname(os.path.abspath(__file__))}',
        '',
    ]
    try:
        lines += _section('Databas / hälsa', [maintenance.health_score()])
    except Exception as exc:
        lines += _section('Databas / hälsa', [f'ej tillgänglig: {exc}'])
    try:
        channels = get_database().get_all_channels()
        stats = playlist_health.analyze(channels)
        lines += _section('Spellista', [playlist_health.report(stats)])
    except Exception as exc:
        lines += _section('Spellista', [f'ej tillgänglig: {exc}'])
    try:
        summary = stream_diag.summary()
        lines += _section('Stream health', [
            f'total={summary.get("total", 0)} good={summary.get("good", 0)} '
            f'bad={summary.get("bad", 0)} avg_ms={summary.get("avg_ms", 0)}',
            *[f'  {w.get("url", "")[:80]} — {w.get("label", w)}'
              for w in summary.get('worst', [])[:5]],
        ])
    except Exception as exc:
        lines += _section('Stream health', [f'ej tillgänglig: {exc}'])
    try:
        lines += _section('Senaste händelser', [
            f'[{datetime.fromtimestamp(ts).strftime("%H:%M:%S")}] {kind} {msg}'
            for ts, kind, msg, _detail in activity_log.recent(limit=25)])
    except Exception as exc:
        lines += _section('Senaste händelser', [f'ej tillgänglig: {exc}'])
    try:
        lines += _section('Fel (redigerade)', [str(x) for x in error_guard.recent(limit=25)])
    except Exception as exc:
        lines += _section('Fel', [f'ej tillgänglig: {exc}'])
    lines += ['All data är lokal. Inga konton, lösenord eller nycklar ingår.', '']
    return activity_log._redact('\n'.join(lines))


def export_bundle_payload():
    """V20: return ``(clean_filename, fully_redacted_text)``."""
    filename = f'gaggo420_diag_{datetime.now().strftime("%Y%m%d_%H%M%S")}.txt'
    text = '\n'.join(safe_io.redact(line) for line in collect().splitlines()) + '\n'
    return filename, text


def export(path=None):
    """Write the bundle and return its real path, or '' on failure."""
    try:
        os.makedirs(BACKUP_DIR, exist_ok=True)
    except OSError:
        return ''
    filename, text = export_bundle_payload()
    target = path or os.path.join(BACKUP_DIR, filename)
    try:
        # V20: atomic_write() returns '' on failure — never report success.
        written = safe_io.atomic_write(target, text)
        return written or ''
    except (OSError, TypeError, ValueError):
        return ''

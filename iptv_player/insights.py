"""Local insights & weekly digest for GaGGo 420 IPTV Pro (V12).

Read-only aggregation over the user's own local database.  No network, no
crawlers, no new dependencies.  Every exported cell passes through the single
redaction boundary in :mod:`safe_io`, and CSV cells are guarded against formula
injection.

The app keeps only the most recent 200 watch-history rows, so period reports
state that caveat instead of pretending to be a complete lifetime history.
"""
import csv
import io
import os
import sqlite3
from collections import Counter
from datetime import datetime, timedelta

try:
    import safe_io
except Exception:  # pragma: no cover - standalone use
    safe_io = None

DB_PATH = 'iptv.db'
HISTORY_CAP = 200


def _tables(conn):
    return {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}


def _count(conn, tables, name, sql='SELECT COUNT(*) FROM '):
    if name not in tables:
        return 0
    try:
        return int(conn.execute(sql + name).fetchone()[0] or 0)
    except sqlite3.Error:
        return 0


def _cell(value):
    """One safe CSV cell: redact credentials, neutralise spreadsheet formulas."""
    text = safe_io.redact(value) if safe_io else str(value if value is not None else '')
    text = str(text).replace('\r', ' ').replace('\n', ' ')
    if text[:1] in ('=', '+', '-', '@'):
        text = "'" + text
    return text


def build(days=30, db_path=DB_PATH, history_limit=HISTORY_CAP):
    """Return a JSON-friendly report dict. Never raises on a missing table."""
    report = {
        'days': int(days) if int(days) > 0 else 30,
        'generated': datetime.now().strftime('%Y-%m-%d %H:%M'),
        'capped': False, 'channels': 0, 'favorites': 0, 'groups': 0,
        'duplicates': 0, 'dead_urls': 0, 'streams_tested': 0,
        'health_score': 0, 'playlist_score': 0,
        'history_rows': 0, 'views': 0, 'top_groups': [], 'top_hours': [],
        'top_titles': [], 'library_movies': 0, 'positions': 0,
        'activity_rows': 0, 'scheduled': 0, 'saved_media': 0,
    }
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
    except sqlite3.Error:
        return report
    try:
        tables = _tables(conn)
        if 'channels' in tables:
            try:
                import playlist_health
                rows = conn.execute(
                    'SELECT name, url, group_name, tvg_logo, tvg_id, '
                    'is_favorite, backup_urls FROM channels').fetchall()
                report['playlist_score'] = int(playlist_health.analyze(
                    [dict(zip(('name', 'url', 'group_name', 'tvg_logo', 'tvg_id',
                               'is_favorite', 'backup_urls'), row)) for row in rows])['score'])
            except Exception:
                pass
        report['channels'] = _count(conn, tables, 'channels')
        report['favorites'] = _count(
            conn, tables, 'channels',
            'SELECT COUNT(*) FROM channels WHERE is_favorite = 1') if 'channels' in tables else 0
        if 'channels' in tables:
            try:
                groups = {str(r[0] or '').strip() for r in conn.execute(
                    'SELECT group_name FROM channels')}
                report['groups'] = len({g for group in groups
                                        for g in group.replace('|', ';').split(';') if g})
                report['duplicates'] = int(conn.execute(
                    'SELECT COUNT(*) FROM (SELECT lower(name) n, lower(url) u '
                    'FROM channels GROUP BY n, u HAVING COUNT(*) > 1)').fetchone()[0] or 0)
            except sqlite3.Error:
                pass
        report['dead_urls'] = _count(conn, tables, 'dead_urls')
        report['streams_tested'] = _count(conn, tables, 'stream_health')
        report['library_movies'] = _count(conn, tables, 'vod_movies')
        report['positions'] = _count(conn, tables, 'playback_positions')
        report['activity_rows'] = _count(conn, tables, 'activity')
        report['scheduled'] = _count(conn, tables, 'scheduled_recordings')
        report['saved_media'] = _count(conn, tables, 'media_saved')

        if 'watch_history' in tables:
            try:
                all_rows = conn.execute(
                    'SELECT title, group_name, watched_at FROM watch_history '
                    'ORDER BY id DESC LIMIT ?', (int(history_limit),)).fetchall()
            except sqlite3.Error:
                all_rows = []
            total_rows = _count(conn, tables, 'watch_history')
            report['capped'] = total_rows > len(all_rows)
            cutoff = datetime.now() - timedelta(days=int(report['days']))
            groups, hours, titles = Counter(), Counter(), Counter()
            kept = 0
            for title, group, watched in all_rows:
                stamp = None
                for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d'):
                    try:
                        stamp = datetime.strptime(str(watched or '')[:19], fmt)
                        break
                    except ValueError:
                        continue
                if stamp is not None and stamp < cutoff:
                    continue
                kept += 1
                part = str(group or 'Okänd').split(';')[0].strip() or 'Okänd'
                groups[part] += 1
                if stamp is not None:
                    hours[f'{stamp.hour:02d}:00'] += 1
                titles[str(title or 'Okänd')] += 1
            report['history_rows'] = kept
            report['views'] = kept
            report['top_groups'] = [[str(k), v] for k, v in groups.most_common(10)]
            report['top_hours'] = [[str(k), v] for k, v in sorted(hours.items())]
            report['top_titles'] = [[str(k), v] for k, v in titles.most_common(10)]
    finally:
        try:
            conn.close()
        except sqlite3.Error:
            pass

    try:
        import maintenance
        report['health_score'] = int(maintenance.health_score(db_path)[0] or 0)
    except Exception:
        pass
    return report


def summary_lines(report):
    """Swedish, copy-friendly lines. No raw URL ever reaches this output."""
    r = report or {}
    period = int(r.get('days') or 30)
    lines = [
        f'📄 Insikter — senaste {period} dagarna',
        f'   Genererad: {r.get("generated", "")}',
        f'   👁 Visningar: {r.get("views", 0):,}   📺 Kanaler: {r.get("channels", 0):,}'
        f'   ⭐ Favoriter: {r.get("favorites", 0):,}',
        f'   🩺 Hälsa: {r.get("health_score", 0)}/100'
        f'   📊 Spellista: {r.get("playlist_score", 0)}/100',
        f'   🚫 Blockerade URL:er: {r.get("dead_urls", 0):,}'
        f'   📡 Testade strömmar: {r.get("streams_tested", 0):,}',
        f'   🎬 VOD: {r.get("library_movies", 0):,}'
        f'   ⏱ Återuppta: {r.get("positions", 0):,}'
        f'   ⏺ Schemalagda: {r.get("scheduled", 0):,}',
    ]
    if r.get('top_groups'):
        lines.append('   🔥 Toppgrupper: ' + ', '.join(
            f'{_cell(k)} ({v})' for k, v in r['top_groups'][:5]))
    if r.get('top_hours'):
        lines.append('   🕐 Tittartimmar: ' + ', '.join(
            f'{_cell(k)} ({v})' for k, v in r['top_hours'][:12]))
    if r.get('top_titles'):
        lines.append('   🏆 Mest sedda: ' + ', '.join(
            f'{_cell(k)} ({v})' for k, v in r['top_titles'][:5]))
    if r.get('capped'):
        lines.append('   ⚠ Historiken sparas endast i de senaste '
                     f'{HISTORY_CAP} posterna — siffrorna är ett urval.')
    return [safe_io.redact(line) if safe_io else line for line in lines]


def to_txt(report):
    return '\n'.join(summary_lines(report))


def to_csv(report):
    """Small, safe CSV: one summary block plus the ranked tables."""
    r = report or {}
    out = io.StringIO(newline='')
    writer = csv.writer(out, lineterminator='\n')
    writer.writerow(['section', 'label', 'value'])
    for key, label in (('days', 'Period (dagar)'), ('views', 'Visningar'),
                       ('channels', 'Kanaler'), ('favorites', 'Favoriter'),
                       ('groups', 'Grupper'), ('duplicates', 'Dubletter'),
                       ('dead_urls', 'Blockerade URL:er'),
                       ('health_score', 'Hälsopoäng'),
                       ('playlist_score', 'Spellistepoäng'),
                       ('library_movies', 'VOD-filmer'),
                       ('positions', 'Återuppta'), ('scheduled', 'Schemalagda')):
        writer.writerow(['summary', _cell(label), _cell(r.get(key, 0))])
    for section in ('top_groups', 'top_hours', 'top_titles'):
        for label, value in (r.get(section) or []):
            writer.writerow([section, _cell(label), _cell(value)])
    return out.getvalue()

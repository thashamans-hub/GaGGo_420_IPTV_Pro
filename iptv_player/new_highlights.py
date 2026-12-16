"""V29 — read-only *höjdpunkter* (smart highlights + honest data-quality).

A second pure module next to :mod:`new_releases`. It receives already-loaded,
already-authorised, URL-free catalog rows (the GUI injects them; a caller may
also hand in an already-built :func:`new_releases.build` report). It never
opens a file, a socket, a database or a dialog: stdlib-only, no database
driver, no file reading, no URL fetching, no HTTP client, no network, no dialog
widget.

Truth first. On real catalogs ``year`` and ``rating`` are often ``None`` and
there may be a single source. This module never invents a year, a rating, a
source or a stream URL. ``safe_io.redact()`` is the only redaction boundary:
every string is redacted *before* truncation and the final report is redacted
again. ``has_stream``/``has_trailer``/``has_watch`` are capability flags, never
URLs.

Public API (exactly five, see ``__all__``):
    fingerprint · build · summarize · format_report · empty_state
"""
import hashlib
import json
import time

import safe_io

__all__ = ('fingerprint', 'build', 'summarize', 'format_report', 'empty_state')

MAX_INPUT_ROWS = 400
HIGHLIGHT_LIMIT = 8
MAX_TITLE = 140
MAX_OVERVIEW = 240
MAX_REPORT = 12000
ALLOWED_SOURCES = ('tmdb_metadata', 'archive_org', 'local_folder', 'xtream_vod')
EMPTY_STATE = 'Inga objekt att visa i höjdpunkterna ännu.'
SOURCE_LABELS = {
    'tmdb_metadata': 'TMDB-metadata',
    'archive_org': 'Archive.org public domain',
    'local_folder': 'Lokala filer',
    'xtream_vod': 'Eget Xtream-abonnemang',
    'unknown': 'Okänd källa',
}
KIND_LABELS = {'movie': 'film', 'series': 'serie'}
UNKNOWN_YEAR = 'okänt år'


def empty_state():
    """Return the exact honest empty message used everywhere in V29."""
    return EMPTY_STATE


def _clean_text(value, limit):
    """Redact first, then truncate — the only redaction boundary is safe_io."""
    return safe_io.redact(value)[:limit]


def _clean_bool(value):
    return value is True or value == 1 or value == '1' or value == 'True'


def _clean_year(value):
    try:
        year = int(value)
    except (TypeError, ValueError):
        return None
    return year if 1888 <= year <= 2200 else None


def _clean_rating(value):
    try:
        rating = float(value)
    except (TypeError, ValueError):
        return None
    return round(rating, 1) if 0.0 <= rating <= 10.0 else None


def _clean_source(value):
    text = _clean_text(value, 40).strip().lower()
    return text if text in ALLOWED_SOURCES else 'unknown'


def _source_of(row):
    """Accept both raw rows ('source_type') and built reports ('source')."""
    if 'source_type' in row and row.get('source_type') not in (None, ''):
        return _clean_source(row.get('source_type'))
    return _clean_source(row.get('source'))


def _kind_of(row):
    kind_raw = _clean_text(row.get('kind'), 20).strip().lower()
    return 'series' if kind_raw in ('series', 'tv', 'show') else 'movie'


def _norm_items(rows):
    """Return (items, meta, sources); tolerate raw rows or a built report."""
    raw_items = []
    meta = {}
    sources = []
    if isinstance(rows, dict):
        inner = rows.get('items')
        if isinstance(inner, (list, tuple)):
            raw_items = list(inner)
            if isinstance(rows.get('meta'), dict):
                meta = rows['meta']
            if isinstance(rows.get('sources'), list):
                sources = rows['sources']
        elif 'title' in rows:
            raw_items = [rows]
    elif isinstance(rows, (list, tuple)):
        raw_items = list(rows)

    items = []
    for row in raw_items[:MAX_INPUT_ROWS]:
        if not isinstance(row, dict):
            continue
        title = _clean_text(row.get('title'), MAX_TITLE).strip()
        if not title:
            continue
        items.append({
            'title': title,
            'kind': _kind_of(row),
            'year': _clean_year(row.get('year')),
            'rating': _clean_rating(row.get('rating')),
            'source': _source_of(row),
            'overview': _clean_text(row.get('overview'), MAX_OVERVIEW).strip(),
            'has_stream': _clean_bool(row.get('has_stream')),
            'has_trailer': _clean_bool(row.get('has_trailer')),
            'has_watch': _clean_bool(row.get('has_watch')),
        })

    clean_sources = []
    for source in sources[:20]:
        if not isinstance(source, dict):
            continue
        clean_sources.append({
            'id': _clean_text(source.get('id'), 80),
            'label': _clean_text(source.get('label'), 120),
            'type': _clean_source(source.get('type') or source.get('source_type')),
            'enabled': _clean_bool(source.get('enabled')),
        })
    return items, meta, clean_sources


def _public(item):
    return {
        'title': item['title'],
        'kind': item['kind'],
        'year': item['year'],
        'rating': item['rating'],
        'source': item['source'],
        'has_stream': item['has_stream'],
        'has_trailer': item['has_trailer'],
        'has_watch': item['has_watch'],
    }


def _decade(year):
    return '%ds' % (year // 10 * 10)


def build(rows=None, now=None):
    """Build a bounded, deterministic, honest highlights snapshot."""
    try:
        stamp = float(now) if now is not None else time.time()
    except (TypeError, ValueError):
        stamp = 0.0
    items, meta, sources = _norm_items(rows)
    total = len(items)
    movies = sum(1 for i in items if i['kind'] == 'movie')
    series = sum(1 for i in items if i['kind'] == 'series')

    # newest: known years first (desc), then unknown-year, then title.
    def new_key(i):
        return (i['year'] is None, -(i['year'] or 0), i['title'].casefold())
    newest = [_public(i) for i in sorted(items, key=new_key)[:HIGHLIGHT_LIMIT]]

    rated = [i for i in items if i['rating'] is not None]
    def rate_key(i):
        return (-(i['rating'] or 0.0), i['year'] is None,
                -(i['year'] or 0), i['title'].casefold())
    top_rated = [_public(i) for i in sorted(rated, key=rate_key)[:HIGHLIGHT_LIMIT]]

    unknown_year = sum(1 for i in items if i['year'] is None)
    none_rated = total - len(rated)

    by_kind = {'movie': movies, 'series': series}
    by_source = {}
    for i in items:
        by_source[i['source']] = by_source.get(i['source'], 0) + 1
    by_source = dict(sorted(by_source.items()))

    by_decade = {}
    for i in items:
        if i['year'] is None:
            continue
        key = _decade(i['year'])
        by_decade[key] = by_decade.get(key, 0) + 1
    by_decade = dict(sorted(by_decade.items()))

    playable = sum(1 for i in items if i['has_stream'])
    trailer = sum(1 for i in items if i['has_trailer'])
    legal_link = sum(1 for i in items if i['has_watch'])
    with_overview = sum(1 for i in items if i['overview'])
    with_year = total - unknown_year
    with_rating = len(rated)

    source_set = set(by_source)
    distinct_sources = len([s for s in source_set if s != 'unknown'])
    single_source = total > 0 and len(source_set) == 1

    def ratio(n):
        return (n / total) if total else 0.0
    # deterministic integer percent score; honest — missing data lowers it.
    score = int(round(
        20 * ratio(with_overview) + 20 * ratio(with_year) +
        20 * ratio(with_rating) + 20 * ratio(playable) +
        10 * ratio(trailer) + 10 * ratio(legal_link)))
    score = 0 if total == 0 else max(0, min(100, score))
    if total == 0:
        grade = 'tom'
    elif score >= 80:
        grade = 'rik'
    elif score >= 55:
        grade = 'god'
    else:
        grade = 'tunn'

    quality = {
        'total': total,
        'with_overview': with_overview,
        'with_year': with_year,
        'with_rating': with_rating,
        'with_trailer': trailer,
        'with_legal_link': legal_link,
        'playable': playable,
        'sources': distinct_sources,
        'single_source': single_source,
        'score': score,
        'grade': grade,
    }

    caveats = []
    if not _clean_bool(meta.get('tmdb_configured')):
        caveats.append('TMDB-nyckel saknas — inga online-metadata hämtades.')
    if _clean_bool(meta.get('tmdb_skipped')):
        caveats.append('TMDB hoppades över i denna körning; höjdpunkter visar bara lokalt/auktoriserat innehåll.')
    if total == 0:
        caveats.append(EMPTY_STATE)
    if unknown_year == total and total > 0:
        caveats.append('Inga årtal i katalogen — nyast kan inte rangordna efter år och inga decennier kan räknas.')
    if none_rated == total and total > 0:
        caveats.append('Inga betyg i katalogen — Högst betyg kan inte rangordna; tom lista är sann.')
    if single_source:
        caveats.append('En enda källa i katalogen: %s.' % SOURCE_LABELS.get(next(iter(source_set)), 'Okänd källa'))
    if trailer == 0 and total > 0:
        caveats.append('Inga trailers i katalogen.')
    if legal_link == 0 and total > 0:
        caveats.append('Inga legala titta-länkar i katalogen.')
    if playable < total and total > 0:
        caveats.append('Vissa rader är metadata-only (ingen spelbar ström från auktoriserad källa).')
    caveats.append('Höjdpunkterna är read-only: ingen källa kontaktas, inget spelas, ingen stream-URL emitteras.')

    return {
        'generated_at': stamp,
        'total': total,
        'movies': movies,
        'series': series,
        'newest': newest,
        'top_rated': top_rated,
        'unknown_year': unknown_year,
        'none_rated': none_rated,
        'by_kind': by_kind,
        'by_source': by_source,
        'by_decade': by_decade,
        'playable': playable,
        'trailer': trailer,
        'legal_link': legal_link,
        'quality': quality,
        'sources': sources,
        'caveats': caveats,
        'honest': True,
    }


def fingerprint(report=None, rows=None, now=None):
    """Deterministic SHA-256 over the canonical, redacted snapshot."""
    snapshot = build(rows, now=now) if report is None else report
    if not isinstance(snapshot, dict):
        snapshot = build(now=now)
    canonical = json.dumps(snapshot, sort_keys=True, ensure_ascii=False,
                           separators=(',', ':')).encode('utf-8', 'replace')
    return hashlib.sha256(canonical).hexdigest().upper()


def summarize(report):
    """Return small, safe facts suitable for a status line."""
    data = report if isinstance(report, dict) else build()
    quality = data.get('quality') if isinstance(data.get('quality'), dict) else {}
    return {
        'total': int(data.get('total') or 0),
        'movies': int(data.get('movies') or 0),
        'series': int(data.get('series') or 0),
        'newest': len(data.get('newest') or []),
        'top_rated': len(data.get('top_rated') or []),
        'sources': len(data.get('by_source') or {}),
        'single_source': bool(quality.get('single_source')),
        'unknown_year': int(data.get('unknown_year') or 0),
        'none_rated': int(data.get('none_rated') or 0),
        'playable': int(data.get('playable') or 0),
        'trailer': int(data.get('trailer') or 0),
        'legal_link': int(data.get('legal_link') or 0),
        'score': int(quality.get('score') or 0),
        'grade': str(quality.get('grade') or 'tom'),
        'honest': bool(data.get('honest')),
    }


def _fmt_item(item, index):
    label = KIND_LABELS.get(item.get('kind'), 'objekt')
    year = item.get('year')
    rating = item.get('rating')
    suffix = [str(year) if year else UNKNOWN_YEAR]
    if rating is not None:
        suffix.append('★ %.1f' % rating)
    suffix.append(SOURCE_LABELS.get(item.get('source'), SOURCE_LABELS['unknown']))
    flags = []
    if item.get('has_stream'):
        flags.append('spelbar')
    if item.get('has_trailer'):
        flags.append('trailer')
    if item.get('has_watch'):
        flags.append('legal länk')
    return '%02d. [%s] %s (%s) — %s' % (
        index, label, _clean_text(item.get('title'), MAX_TITLE),
        ' · '.join(suffix), ', '.join(flags) if flags else 'metadata')


def format_report(report):
    """Render the whole highlights report. Redact before truncation, then again.

    The fingerprint and honest caveats come before the item lists so the truth
    stays visible even when output reaches MAX_REPORT. Never emits a URL.
    """
    data = report if isinstance(report, dict) else build()
    info = summarize(data)
    q = data.get('quality') if isinstance(data.get('quality'), dict) else {}
    total = info['total']
    lines = [
        '✨ HÖJDPUNKTER — SANNA URVAL UR DEN LOKALA KATALOGEN',
        '=',
        'Totalt: %d · Filmer: %d · Serier: %d' % (total, info['movies'], info['series']),
        'Källor: %d · En källa: %s · Källstatus: read-only, ingen källa kontaktas' % (
            info['sources'], 'ja' if info['single_source'] else 'nej'),
        'Spelbara: %d · Trailer: %d · Legala länkar: %d (kapabilitet, aldrig URL)' % (
            info['playable'], info['trailer'], info['legal_link']),
        'Datakvalitet: %d/100 (%s) · saknat år: %d · saknade betyg: %d' % (
            info['score'], info['grade'], info['unknown_year'], info['none_rated']),
        'Fingerprint: ' + fingerprint(data),
        '',
        'Villkor:',
    ]
    for note in data.get('caveats') or []:
        lines.append('  • ' + _clean_text(note, MAX_OVERVIEW))
    if not data.get('caveats'):
        lines.append('  • Höjdpunkterna är read-only: ingen källa kontaktas, inget spelas.')

    lines.extend(['', 'Nyast:'])
    newest = data.get('newest') or []
    if not newest:
        lines.append(EMPTY_STATE if total == 0 else '  • (inga nyast att visa)')
    for index, item in enumerate(newest, 1):
        if isinstance(item, dict):
            lines.append(_fmt_item(item, index))

    lines.extend(['', 'Högst betyg:'])
    top_rated = data.get('top_rated') or []
    if not top_rated:
        lines.append('  • Inga betyg i katalogen — Högst betyg kan inte rangordna.' if total
                     else EMPTY_STATE)
    for index, item in enumerate(top_rated, 1):
        if isinstance(item, dict):
            lines.append(_fmt_item(item, index))

    lines.extend(['', 'Fördelning efter typ:'])
    by_kind = data.get('by_kind') or {}
    if not by_kind or total == 0:
        lines.append('  • (inga objekt)')
    for kind_key in sorted(by_kind):
        lines.append('  • %s: %d' % (KIND_LABELS.get(kind_key, kind_key), by_kind[kind_key]))

    lines.extend(['', 'Fördelning efter källa:'])
    by_source = data.get('by_source') or {}
    if not by_source or total == 0:
        lines.append('  • (inga objekt)')
    for source_key in sorted(by_source):
        lines.append('  • %s: %d' % (SOURCE_LABELS.get(source_key, SOURCE_LABELS['unknown']),
                                     by_source[source_key]))

    lines.extend(['', 'Per årtionde (endast kända år):'])
    by_decade = data.get('by_decade') or {}
    if not by_decade:
        lines.append('  • (inga kända år att räkna på)')
    for dec in sorted(by_decade):
        lines.append('  • %s: %d' % (dec, by_decade[dec]))
    if data.get('unknown_year'):
        lines.append('  • %s: %d' % (UNKNOWN_YEAR, data.get('unknown_year')))

    text = '\n'.join(lines)
    return safe_io.redact(text[:MAX_REPORT])

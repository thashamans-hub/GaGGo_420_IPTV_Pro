"""V27 — read-only report for *alla nya filmer och serier*.

The GUI injects already-loaded, already-authorised catalog rows. This module
never opens a file, a socket, a database or a dialog: it only normalises rows,
counts them and formats an honest report. TMDB is metadata/legal-links only;
local, Archive.org and the user's own Xtream subscription are the only sources
that may carry a playback URL, and this module never emits those URLs.
"""
import hashlib
import json
import time

import safe_io

__all__ = ('fingerprint', 'build', 'summarize', 'format_report', 'empty_state')

MAX_INPUT_ROWS = 400
MAX_ITEMS = 400
MAX_TITLE = 140
MAX_OVERVIEW = 240
MAX_REPORT = 12000
ALLOWED_SOURCES = ('tmdb_metadata', 'archive_org', 'local_folder', 'xtream_vod')
EMPTY_STATE = 'Inga nya objekt i auktoriserade källor ännu.'
SOURCE_LABELS = {
    'tmdb_metadata': 'TMDB-metadata',
    'archive_org': 'Archive.org public domain',
    'local_folder': 'Lokala filer',
    'xtream_vod': 'Eget Xtream-abonnemang',
    'unknown': 'Okänd källa',
}
KIND_LABELS = {'movie': 'film', 'series': 'serie'}

# V28 — additive filter vocabulary. The five public API functions above stay
# exactly the same; these are pure data used by the GUI filter bar.
KIND_FILTERS = ('alla', 'movie', 'series')
SOURCE_FILTERS = ('alla', 'local_folder', 'archive_org', 'tmdb_metadata', 'xtream_vod')
SORT_FILTERS = ('new', 'rating', 'title')
KIND_FILTER_LABELS = {'alla': 'Alla', 'movie': 'Filmer', 'series': 'Serier'}
SOURCE_FILTER_LABELS = {
    'alla': 'Alla källor',
    'local_folder': SOURCE_LABELS['local_folder'],
    'archive_org': SOURCE_LABELS['archive_org'],
    'tmdb_metadata': SOURCE_LABELS['tmdb_metadata'],
    'xtream_vod': SOURCE_LABELS['xtream_vod'],
}
SORT_FILTER_LABELS = {'new': 'Nyast först', 'rating': 'Högst betyg', 'title': 'Titel A–Ö'}


def empty_state():
    """Return the exact honest empty message used everywhere in V27."""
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


def _clean_choice(value, allowed, default):
    """V28: map a GUI choice onto a fixed vocabulary, redacting the input."""
    text = _clean_text(value, 40).strip().lower()
    return text if text in allowed else default


def _normalise_rows(rows):
    if isinstance(rows, dict):
        raw_items = rows.get('items') or []
        raw_meta = rows.get('meta') or {}
    elif isinstance(rows, (list, tuple)):
        raw_items = rows
        raw_meta = {}
    else:
        raw_items = []
        raw_meta = {}
    if not isinstance(raw_items, (list, tuple)):
        raw_items = []
    if not isinstance(raw_meta, dict):
        raw_meta = {}

    items = []
    for row in raw_items[:MAX_INPUT_ROWS]:
        if not isinstance(row, dict):
            continue
        title = _clean_text(row.get('title'), MAX_TITLE).strip()
        if not title:
            continue
        kind_raw = _clean_text(row.get('kind'), 20).strip().lower()
        kind = 'series' if kind_raw in ('series', 'tv', 'show') else 'movie'
        items.append({
            'title': title,
            'kind': kind,
            'year': _clean_year(row.get('year')),
            'rating': _clean_rating(row.get('rating')),
            'source': _clean_source(row.get('source_type')),
            'overview': _clean_text(row.get('overview'), MAX_OVERVIEW).strip(),
            'has_stream': _clean_bool(row.get('has_stream')),
            'has_trailer': _clean_bool(row.get('has_trailer')),
            'has_watch': _clean_bool(row.get('has_watch')),
        })

    def rank(item):
        return (item['year'] is None, -(item['year'] or 0), item['title'].casefold())

    items.sort(key=rank)
    items = items[:MAX_ITEMS]

    sources = []
    raw_sources = raw_meta.get('sources') or []
    if isinstance(raw_sources, (list, tuple)):
        for source in raw_sources[:20]:
            if not isinstance(source, dict):
                continue
            sources.append({
                'id': _clean_text(source.get('id'), 80),
                'label': _clean_text(source.get('label'), 120),
                'type': _clean_source(source.get('type')),
                'enabled': _clean_bool(source.get('enabled')),
            })
    meta = {
        'tmdb_configured': _clean_bool(raw_meta.get('tmdb_configured')),
        'tmdb_skipped': _clean_bool(raw_meta.get('tmdb_skipped')),
        'local_only': _clean_bool(raw_meta.get('local_only')),
        'last_refresh': _clean_text(raw_meta.get('last_refresh'), 80),
        'requested_kinds': _clean_text(raw_meta.get('requested_kinds'), 40) or 'movie+series',
    }
    return items, meta, sources


def build(rows=None, now=None):
    """Build a bounded, deterministic snapshot from injected catalog rows."""
    try:
        stamp = float(now) if now is not None else time.time()
    except (TypeError, ValueError):
        stamp = 0.0
    items, meta, sources = _normalise_rows(rows)

    counts = {
        'total': len(items),
        'movies': sum(1 for i in items if i['kind'] == 'movie'),
        'series': sum(1 for i in items if i['kind'] == 'series'),
        'by_source': {},
    }
    for item in items:
        key = item['source']
        counts['by_source'][key] = counts['by_source'].get(key, 0) + 1
    counts['by_source'] = dict(sorted(counts['by_source'].items()))

    caveats = []
    if not meta['tmdb_configured']:
        caveats.append('TMDB-nyckel saknas — inga online-metadata hämtades.')
    if meta['tmdb_skipped']:
        caveats.append('TMDB hoppades över i denna körning; listan visar bara lokalt/auktoriserat innehåll.')
    if not items:
        caveats.append(EMPTY_STATE)
    if any(i['source'] == 'tmdb_metadata' for i in items):
        caveats.append('TMDB-rader är metadata med trailers/legala länkar, aldrig en påhittad stream-URL.')
    caveats.append('Rapporten är read-only: den kontaktar ingen källa och spelar inget.')

    audit = [
        {'id': 'refresh.all', 'label': 'Hämta alla nya (filmer + serier)',
         'status': 'requested' if meta['requested_kinds'] == 'movie+series' else 'unknown'},
        {'id': 'source.tmdb', 'label': SOURCE_LABELS['tmdb_metadata'],
         'status': 'skipped' if meta['tmdb_skipped'] or not meta['tmdb_configured'] else 'ok'},
        {'id': 'source.archive', 'label': SOURCE_LABELS['archive_org'],
         'status': 'ok' if counts['by_source'].get('archive_org') else 'unknown'},
        {'id': 'source.local', 'label': SOURCE_LABELS['local_folder'],
         'status': 'ok' if counts['by_source'].get('local_folder') else 'unknown'},
        {'id': 'source.xtream', 'label': SOURCE_LABELS['xtream_vod'],
         'status': 'ok' if counts['by_source'].get('xtream_vod') else 'unknown'},
    ]

    return {
        'generated_at': stamp,
        'items': items,
        'counts': counts,
        'sources': sources,
        'meta': meta,
        'caveats': caveats,
        'audit': audit,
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
    counts = data.get('counts') if isinstance(data.get('counts'), dict) else {}
    meta = data.get('meta') if isinstance(data.get('meta'), dict) else {}
    items = data.get('items') if isinstance(data.get('items'), list) else []
    top = []
    for item in items[:5]:
        if isinstance(item, dict):
            top.append(_clean_text(item.get('title'), MAX_TITLE))
    return {
        'total': int(counts.get('total') or 0),
        'movies': int(counts.get('movies') or 0),
        'series': int(counts.get('series') or 0),
        'sources': len(data.get('sources') or []),
        'tmdb_configured': bool(meta.get('tmdb_configured')),
        'tmdb_skipped': bool(meta.get('tmdb_skipped')),
        'honest': bool(data.get('honest')),
        'top': top,
        'caveats': len(data.get('caveats') or []),
        # V28 (additive): the filtered view never hides the full catalog size.
        'shown': int(meta.get('v28_shown') or counts.get('total') or 0),
        'unfiltered': int(meta.get('v28_total') or counts.get('unfiltered') or
                          counts.get('total') or 0),
        'filter': meta.get('v28_filter') if isinstance(meta.get('v28_filter'), dict) else {},
    }


def filter_report(report=None, kind='alla', source='alla', query='', sort='new'):
    """V28: return a bounded, honest filtered copy of an existing report.

    Only the GUI's own filter state is applied. No source is contacted, no item
    is invented and the original catalog size is kept in the result so a narrow
    filter can never be presented as 'allt'.
    """
    data = report if isinstance(report, dict) else build()
    items = data.get('items') if isinstance(data.get('items'), list) else []
    meta = data.get('meta') if isinstance(data.get('meta'), dict) else {}
    chosen_kind = _clean_choice(kind, KIND_FILTERS, 'alla')
    chosen_source = _clean_choice(source, SOURCE_FILTERS, 'alla')
    chosen_sort = _clean_choice(sort, SORT_FILTERS, 'new')
    needle = _clean_text(query, 120).strip().casefold()

    visible = []
    for item in items:
        if not isinstance(item, dict):
            continue
        if chosen_kind != 'alla' and item.get('kind') != chosen_kind:
            continue
        if chosen_source != 'alla' and item.get('source') != chosen_source:
            continue
        if needle and needle not in str(item.get('title') or '').casefold() and \
                needle not in str(item.get('overview') or '').casefold():
            continue
        visible.append(dict(item))

    if chosen_sort == 'rating':
        key = lambda i: (i.get('rating') is None, -(i.get('rating') or 0.0),
                         i.get('year') is None, -(i.get('year') or 0),
                         str(i.get('title') or '').casefold())
    elif chosen_sort == 'title':
        key = lambda i: str(i.get('title') or '').casefold()
    else:
        key = lambda i: (i.get('year') is None, -(i.get('year') or 0),
                         str(i.get('title') or '').casefold())
    visible.sort(key=key)
    visible = visible[:MAX_ITEMS]

    counts = {
        'total': len(visible),
        'unfiltered': len(items),
        'movies': sum(1 for i in visible if i.get('kind') == 'movie'),
        'series': sum(1 for i in visible if i.get('kind') == 'series'),
        'by_source': {},
    }
    for item in visible:
        k = item.get('source')
        counts['by_source'][k] = counts['by_source'].get(k, 0) + 1
    counts['by_source'] = dict(sorted(counts['by_source'].items()))

    filter_state = {
        'kind': chosen_kind,
        'source': chosen_source,
        'sort': chosen_sort,
        'query': 'aktiv' if needle else 'ingen',
    }
    new_meta = dict(meta)
    new_meta['v28_shown'] = len(visible)
    new_meta['v28_total'] = len(items)
    new_meta['v28_filter'] = filter_state
    caveats = list(data.get('caveats') or [])
    caveats.append('Filtret gäller bara denna vy; källorna och katalogen är oförändrade.')

    result = dict(data)
    result['items'] = visible
    result['counts'] = counts
    result['meta'] = new_meta
    result['caveats'] = caveats
    return result


def format_summary(report=None):
    """V28: one short, true line for the status bar and the palette."""
    data = report if isinstance(report, dict) else build()
    info = summarize(data)
    state = info['filter']
    parts = [KIND_FILTER_LABELS.get(state.get('kind'), 'Alla'),
             SOURCE_FILTER_LABELS.get(state.get('source'), 'Alla källor'),
             SORT_FILTER_LABELS.get(state.get('sort'), 'Nyast först')]
    if state.get('query') == 'aktiv':
        parts.append('sökning aktiv')
    text = ('🆕 Alla nya: %d filmer · %d serier · visar %d av %d · %s · TMDB %s' % (
        info['movies'], info['series'], info['shown'], info['unfiltered'],
        ' / '.join(parts),
        'ansluten' if info['tmdb_configured'] else 'saknas'))
    return safe_io.redact(text[:400])


def format_report(report):
    """Render the whole report. Redact before truncation, then once at the end.

    The fingerprint and the caveats are written before the item list so the
    honest limits stay visible even when a long catalog reaches MAX_REPORT.
    """
    data = report if isinstance(report, dict) else build()
    info = summarize(data)
    meta = data.get('meta') if isinstance(data.get('meta'), dict) else {}
    lines = [
        '🆕 ALLA NYA FILMER OCH SERIER',
        '=',
        'Filmer: %d · Serier: %d · Totalt: %d' %
        (info['movies'], info['series'], info['total']),
        'Källor i rapporten: %d · TMDB-nyckel: %s · TMDB i denna körning: %s' %
        (info['sources'],
         'konfigurerad' if info['tmdb_configured'] else 'saknas',
         'använd' if not info['tmdb_skipped'] else 'hoppades över'),
        'Senaste uppdatering: %s' % (meta.get('last_refresh') or 'okänd'),
        'Fingerprint: ' + fingerprint(data),
        '',
        'Villkor:',
    ]
    state = meta.get('v28_filter') if isinstance(meta.get('v28_filter'), dict) else {}
    if state:
        lines.insert(5, 'Visar %d av %d objekt · %s / %s / %s · sökning %s' % (
            info['shown'], info['unfiltered'],
            KIND_FILTER_LABELS.get(state.get('kind'), 'Alla'),
            SOURCE_FILTER_LABELS.get(state.get('source'), 'Alla källor'),
            SORT_FILTER_LABELS.get(state.get('sort'), 'Nyast först'),
            state.get('query') or 'ingen'))
    for note in data.get('caveats') or []:
        lines.append('  • ' + _clean_text(note, MAX_OVERVIEW))
    lines.extend(['', 'Objekt:'])
    items = data.get('items') if isinstance(data.get('items'), list) else []
    if not items:
        lines.append(EMPTY_STATE)
    for index, item in enumerate(items, 1):
        if not isinstance(item, dict):
            continue
        label = KIND_LABELS.get(item.get('kind'), 'objekt')
        year = item.get('year')
        rating = item.get('rating')
        suffix = []
        if year:
            suffix.append(str(year))
        if rating:
            suffix.append('★ %.1f' % rating)
        suffix.append(SOURCE_LABELS.get(item.get('source'), SOURCE_LABELS['unknown']))
        flags = []
        if item.get('has_stream'):
            flags.append('spelbar')
        if item.get('has_trailer'):
            flags.append('trailer')
        if item.get('has_watch'):
            flags.append('legal länk')
        line = '%02d. [%s] %s%s — %s' % (
            index, label, _clean_text(item.get('title'), MAX_TITLE),
            (' (' + ' · '.join(suffix) + ')') if suffix else '',
            ', '.join(flags) if flags else 'metadata')
        lines.append(line)
        if item.get('overview'):
            lines.append('    ' + _clean_text(item.get('overview'), MAX_OVERVIEW))
    lines.extend(['', 'Källstatus:'])
    for row in data.get('audit') or []:
        if isinstance(row, dict):
            lines.append('  - %s: %s' % (
                _clean_text(row.get('label'), 120),
                _clean_text(row.get('status'), 20)))
    text = '\n'.join(lines)
    return safe_io.redact(text[:MAX_REPORT])

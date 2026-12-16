"""Standalone, read-only generator for a SEPARATE static Netlify web companion.

This is NOT a "ny ren modul" inside iptv_player and NOT part of the pinned app.
It does not modify the app, remote_server, player, schema, requirements or any
pinned contract. It reads the local catalog read-only and emits a bounded,
redacted, URL-free snapshot ``web/data.json`` reusing the app's pure modules
(``new_releases`` + ``new_highlights`` + ``safe_io``). No stream URL, no
playback_url, no credential, no PIN, no profile_meta is ever written. No
network. No invented year/rating/source/TMDB hit. No new runtime dependency.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.normpath(os.path.join(HERE, '..', 'iptv_player'))
sys.path.insert(0, APP)

import safe_io  # noqa: E402
import new_releases  # noqa: E402
import new_highlights  # noqa: E402

FORBIDDEN_KEYS = ('playback_url', 'trailer_url', 'watch_url', 'poster_url',
                  'backdrop_url', 'url', 'api_key', 'token', 'password', 'pass',
                  'secret', 'pin', 'remote_pin', 'profile_meta', 'config')


def _rows():
    """URL-free rows from the local catalog, read-only. Mirrors _v27_rows."""
    try:
        from media_catalog.service import MediaCatalogService
        service = MediaCatalogService()
        discovered = service.discover(kind=None, query='', limit=400, sort='new')
    except Exception:
        discovered = []
    sources = []
    try:
        for source in service.sources():
            sources.append({
                'id': safe_io.redact(str(getattr(source, 'id', '') or '')),
                'label': safe_io.redact(str(getattr(source, 'name', '') or '')),
                'type': str(getattr(getattr(source, 'type', None), 'value',
                                    getattr(source, 'type', '') or '')),
                'enabled': bool(getattr(source, 'enabled', False)),
            })
    except Exception:
        sources = []
    tmdb = False
    try:
        tmdb = bool(service.tmdb_key_configured())
    except Exception:
        tmdb = False

    items = []
    for media in discovered:
        try:
            source_type = getattr(media, 'source_type', None)
            items.append({
                'title': safe_io.redact(str(getattr(media, 'title', '') or '')),
                'kind': str(getattr(getattr(media, 'kind', None), 'value',
                                    getattr(media, 'kind', 'movie') or 'movie')),
                'year': getattr(media, 'year', None),
                'rating': getattr(media, 'rating', None),
                'overview': safe_io.redact(str(getattr(media, 'overview', '') or '')),
                'source_type': str(getattr(source_type, 'value', source_type or '')),
                # capability flags ONLY — never a URL
                'has_stream': bool(getattr(media, 'playback_url', '')),
                'has_trailer': bool(getattr(media, 'trailer_url', '')),
                'has_watch': bool(getattr(media, 'watch_url', '')),
            })
        except Exception:
            continue
    return {
        'items': items,
        'meta': {
            'tmdb_configured': tmdb,
            'tmdb_skipped': not tmdb,
            'local_only': not tmdb,
            'last_refresh': '',
            'requested_kinds': 'movie+series',
            'sources': sources,
        },
    }


def main():
    rows = _rows()
    report = new_releases.build(rows, now=0.0)
    highlights = new_highlights.build(rows, now=0.0)
    snapshot = {
        'generated_by': 'web/build_web_snapshot.py (read-only, local)',
        'read_only': True,
        'title': 'GaGGo 420 IPTV Pro — read-only web companion',
        'note': ('Separate static companion. NOT the PyQt5+VLC app. No streams, '
                 'no stream-URLs, no playback URLs, no accounts, no backend. '
                 'Title/overview text is shown verbatim and redacted; capability '
                 'flags only. Only authorised sources; nothing invented.'),
        'totals': new_releases.summarize(report),
        'highlights': new_highlights.summarize(highlights),
        # V29 web companion: structured, read-only Höjdpunkter detail.
        'highlights_report': {
            'quality': highlights.get('quality', {}),
            'by_kind': highlights.get('by_kind', {}),
            'by_source': highlights.get('by_source', {}),
            'by_decade': highlights.get('by_decade', {}),
            'newest': highlights.get('newest', []),
            'top_rated': highlights.get('top_rated', []),
            'unknown_year': highlights.get('unknown_year', 0),
            'none_rated': highlights.get('none_rated', 0),
            'playable': highlights.get('playable', 0),
            'trailer': highlights.get('trailer', 0),
            'legal_link': highlights.get('legal_link', 0),
            'caveats': highlights.get('caveats', []),
            'honest': bool(highlights.get('honest')),
        },
        'report_text': new_releases.format_report(report),
        'highlights_text': new_highlights.format_report(highlights),
        'new_releases_fingerprint': new_releases.fingerprint(report),
        'new_highlights_fingerprint': new_highlights.fingerprint(highlights),
        'caveats': report.get('caveats', []),
        'tmdb_configured': bool(report.get('meta', {}).get('tmdb_configured')),
        'items': report.get('items', []),
    }
    text = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, indent=2)
    text = safe_io.redact(text)
    out = os.path.join(HERE, 'data.json')
    tmp = out + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        fh.write(text)
    os.replace(tmp, out)

    # hard safety re-check on the emitted bytes
    lowered = text.lower()
    for key in FORBIDDEN_KEYS:
        if '"%s"' % key in lowered:
            raise SystemExit('refusing: forbidden key %s in snapshot' % key)
    if 'enc:v1:' in text:
        raise SystemExit('refusing: encrypted token in snapshot')
    print('WEB_SNAPSHOT items=%d bytes=%d out=%s'
          % (len(snapshot['items']), len(text.encode('utf-8')), out))


if __name__ == '__main__':
    main()

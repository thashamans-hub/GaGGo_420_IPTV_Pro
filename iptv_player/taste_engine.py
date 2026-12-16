"""Local taste model for GaGGo 420 IPTV Pro (V5).

Learns from THIS machine only: saved items, watch history, resume positions and
genre tags.  No external service, no account, no network calls.  Every public
function is defensive and never raises.
"""
import json
import math
import sqlite3
from collections import Counter

DB_PATH = 'iptv.db'

GENRE_NAMES = {
    '12': 'Adventure', '14': 'Fantasy', '16': 'Animation', '18': 'Drama',
    '27': 'Horror', '28': 'Action', '35': 'Comedy', '36': 'History',
    '37': 'Western', '53': 'Thriller', '80': 'Crime', '99': 'Documentary',
    '878': 'Sci-Fi', '9648': 'Mystery', '10402': 'Music', '10749': 'Romance',
    '10751': 'Family', '10752': 'War', '10759': 'Action', '10762': 'Kids',
    '10763': 'News', '10764': 'Reality', '10765': 'Sci-Fi', '10766': 'Soap',
    '10767': 'Talk', '10768': 'War',
}


def _norm_tag(tag):
    t = str(tag or '').strip()
    t = GENRE_NAMES.get(t, t)
    return t.lower()


def _parse_tags(raw):
    if isinstance(raw, list):
        return [_norm_tag(t) for t in raw]
    raw = str(raw or '')
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [_norm_tag(t) for t in parsed]
    except (ValueError, TypeError):
        pass
    return [_norm_tag(t) for t in raw.split(',') if t.strip()]


def _connect(db_path):
    conn = sqlite3.connect(db_path, timeout=30.0)
    conn.row_factory = sqlite3.Row
    return conn


def build_profile(db_path=DB_PATH):
    """Return a Counter of genre weights learned from local activity."""
    weights = Counter()
    try:
        conn = _connect(db_path)
        try:
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if 'media_items' not in tables:
                return weights
            items = {}
            for row in conn.execute('SELECT uid, title, tags FROM media_items'):
                tags = _parse_tags(row['tags'])
                items[str(row['uid'])] = tags
                items[str(row['title']).lower()] = tags

            # Saved items are the strongest signal.
            if 'media_saved' in tables:
                for row in conn.execute('SELECT uid, title FROM media_saved'):
                    tags = items.get(str(row['uid'])) or items.get(str(row['title']).lower()) or []
                    for tag in set(tags):
                        weights[tag] += 6.0

            # Watch history: match by title, fall back to group as a weak tag.
            if 'watch_history' in tables:
                for row in conn.execute('SELECT title, group_name FROM watch_history LIMIT 400'):
                    title = str(row['title'] or '').lower()
                    tags = items.get(title)
                    if tags:
                        for tag in set(tags):
                            weights[tag] += 2.0
                    else:
                        group = str(row['group_name'] or '').strip().lower()
                        if group and group not in ('general', 'recent', 'unknown'):
                            weights[group] += 0.35

            # Resume positions mean real engagement.
            if 'playback_positions' in tables:
                for row in conn.execute('SELECT title FROM playback_positions WHERE position_ms > 30000'):
                    tags = items.get(str(row['title'] or '').lower()) or []
                    for tag in set(tags):
                        weights[tag] += 3.0
        finally:
            conn.close()
    except (sqlite3.Error, OSError, ValueError):
        pass
    return weights


def top_tags(limit=8, db_path=DB_PATH):
    return [name for name, _ in build_profile(db_path).most_common(limit)]


def score(item, weights):
    """Score one MediaItem against a learned taste profile."""
    if not weights:
        return 0.0
    tags = {t for t in _parse_tags(getattr(item, 'tags', None))}
    if not tags:
        return 0.0
    overlap = [weights.get(t, 0.0) for t in tags]
    hits = sum(1 for value in overlap if value > 0)
    raw = sum(overlap) + hits * 0.75
    # Diminishing returns keep a single dominant genre from taking over.
    return raw / (1.0 + 0.08 * max(0, hits - 1))


def explain(item, weights, limit=3):
    tags = sorted({t for t in _parse_tags(getattr(item, 'tags', None))},
                  key=lambda t: weights.get(t, 0.0), reverse=True)
    names = []
    for tag in tags[:limit]:
        if weights.get(tag, 0.0) > 0:
            names.append(GENRE_NAMES.get(tag, tag.title()))
    return ', '.join(names)


def recommend(items, limit=10, db_path=DB_PATH, exclude_uids=None):
    """Rank authored catalogue items by local taste; never raises."""
    try:
        weights = build_profile(db_path)
        if not weights:
            return []
        excluded = set(exclude_uids or ())
        scored = []
        for item in (items or []):
            uid = str(getattr(item, 'uid', '') or '')
            if uid in excluded:
                continue
            value = score(item, weights)
            if value > 0:
                scored.append((value, str(getattr(item, 'title', '')).lower(), item))
        scored.sort(key=lambda row: (-row[0], row[1]))
        return [row[2] for row in scored[:max(0, int(limit))]]
    except Exception:
        return []

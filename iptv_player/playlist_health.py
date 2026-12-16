"""Local playlist quality report for GaGGo 420 IPTV Pro (V9).

Works purely on channels already in the user's own database — no crawling and
no network access.  Useful after importing or rescanning an M3U playlist.
"""
from collections import Counter

VALID_SCHEMES = ('http://', 'https://', 'udp://', 'rtmp://', 'rtmps://', 'file://')


def analyze(channels, limit_examples=8):
    """Return counts plus short examples for a list of channel dicts."""
    channels = list(channels or [])
    names, urls = Counter(), Counter()
    missing_group = missing_logo = missing_tvg = bad_url = backups = favorites = 0
    examples_bad, examples_dup = [], []
    for ch in channels:
        name = str(ch.get('name') or '').strip()
        url = str(ch.get('url') or '').strip()
        if name:
            names[name.casefold()] += 1
        if url:
            urls[url] += 1
        if not str(ch.get('group_name') or '').strip():
            missing_group += 1
        if not str(ch.get('tvg_logo') or '').strip():
            missing_logo += 1
        if not str(ch.get('tvg_id') or '').strip():
            missing_tvg += 1
        if url and not url.lower().startswith(VALID_SCHEMES):
            bad_url += 1
            if len(examples_bad) < limit_examples:
                examples_bad.append(name or url[:40])
        if ch.get('backup_urls'):
            backups += 1
        if ch.get('is_favorite'):
            favorites += 1
    dup_names = [(n, c) for n, c in names.items() if c > 1]
    dup_urls = [(u, c) for u, c in urls.items() if c > 1]
    for n, c in sorted(dup_names, key=lambda x: -x[1])[:limit_examples]:
        examples_dup.append(f'{n} ×{c}')
    total = max(1, len(channels))
    # 100 when nothing is missing; each issue costs a bounded share.
    score = 100
    score -= min(30, int(30 * len(dup_names) / total * 4))
    score -= min(20, int(20 * len(dup_urls) / total * 4))
    score -= min(20, int(20 * missing_tvg / total))
    score -= min(15, int(15 * missing_logo / total))
    score -= min(10, int(10 * missing_group / total))
    score -= min(15, int(15 * bad_url / total))
    return {
        'total': len(channels), 'favorites': favorites, 'backups': backups,
        'duplicate_names': len(dup_names), 'duplicate_urls': len(dup_urls),
        'missing_group': missing_group, 'missing_logo': missing_logo,
        'missing_tvg': missing_tvg, 'bad_url': bad_url,
        'examples_dup': examples_dup, 'examples_bad': examples_bad,
        'score': max(0, int(score)),
    }


def issues(channels, limit=300):
    """Actionable issue rows for the V11 cleanup console.

    Pure local computation. Each row carries the channel identity so the GUI
    can jump to it, blacklist its URL, or delete a duplicate — the old
    ``analyze()`` only returned aggregate counts and display-name examples.
    """
    channels = list(channels or [])
    seen_names, seen_urls = {}, {}
    rows = []
    for ch in channels:
        cid = ch.get('id')
        name = str(ch.get('name') or '').strip()
        url = str(ch.get('url') or '').strip()
        key = name.casefold()
        dup = False
        if key and key in seen_names:
            dup = True
        elif key:
            seen_names[key] = cid
        if url and url in seen_urls:
            dup = True
        elif url:
            seen_urls[url] = cid
        problems = []
        if dup:
            problems.append('Dubletter')
        if url and not url.lower().startswith(VALID_SCHEMES):
            problems.append('Ogiltig URL')
        if not str(ch.get('group_name') or '').strip():
            problems.append('Saknar grupp')
        if not str(ch.get('tvg_logo') or '').strip():
            problems.append('Saknar logo')
        if not str(ch.get('tvg_id') or '').strip():
            problems.append('Saknar tvg-id')
        for problem in problems:
            rows.append({'kind': problem, 'name': name, 'url': url, 'cid': cid,
                         'channel': ch})
            if len(rows) >= limit:
                return rows
    return rows


def report(stats):
    """Swedish, copy-friendly multi-line summary."""
    s = stats or {}
    total = s.get('total', 0)
    grade = 'Utmärkt' if s.get('score', 0) >= 90 else (
        'Bra' if s.get('score', 0) >= 70 else (
            'Okej' if s.get('score', 0) >= 50 else 'Behöver städning'))
    lines = [
        f'📊 Spellista-hälsa: {s.get("score", 0)}/100 · {grade}',
        f'   Kanaler: {total:,}   Favoriter: {s.get("favorites", 0):,}'
        f'   Med backup-URL: {s.get("backups", 0):,}',
        f'   Dubbla namn: {s.get("duplicate_names", 0):,}'
        f'   Dubbla URL:er: {s.get("duplicate_urls", 0):,}',
        f'   Saknar group-title: {s.get("missing_group", 0):,}'
        f'   Saknar logo: {s.get("missing_logo", 0):,}'
        f'   Saknar tvg-id: {s.get("missing_tvg", 0):,}',
        f'   Ogiltig URL-scheme: {s.get("bad_url", 0):,}',
    ]
    if s.get('examples_dup'):
        lines.append('   Exempel dubletter: ' + ', '.join(s['examples_dup']))
    if s.get('examples_bad'):
        lines.append('   Exempel ogiltiga: ' + ', '.join(s['examples_bad']))
    return '\n'.join(lines)

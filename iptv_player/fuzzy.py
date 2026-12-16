"""Small dependency-free fuzzy matcher for the Command Palette (V7)."""
import unicodedata


def _norm(text):
    value = str(text or '').strip().lower()
    return ''.join(c for c in unicodedata.normalize('NFKD', value)
                   if not unicodedata.combining(c))


def score(query, text):
    """Return 0-100 match strength, or -1 for no match."""
    q, t = _norm(query), _norm(text)
    if not q:
        return 1
    if not t:
        return -1
    if q == t:
        return 100
    if t.startswith(q):
        return 92
    if q in t:
        return 78 + int(8 * len(q) / max(1, len(t)))

    # Subsequence match: "cgd" should find "Öppna Guide".
    pos, gaps = 0, 0
    for ch in q:
        found = t.find(ch, pos)
        if found < 0:
            return -1
        gaps += found - pos
        pos = found + 1
    words = t.replace('-', ' ').split()
    initials = ''.join(w[0] for w in words if w)
    bonus = 14 if q in initials else 0
    return max(1, 64 - gaps * 2 + bonus)


def rank(query, items, key=None, recent=None):
    """Sort [(label, payload)] by score, then by recency (newest first)."""
    key = key or (lambda item: item[0])
    recent = list(recent or [])
    scored = []
    for item in items:
        value = score(query, key(item))
        if value >= 0:
            try:
                idx = recent.index(key(item))
            except ValueError:
                idx = -1
            recency = 100 - idx * 8 if idx >= 0 else 0
            scored.append((value + recency, item))
    scored.sort(key=lambda pair: (-pair[0], str(key(pair[1])).lower()))
    return [item for _strength, item in scored]

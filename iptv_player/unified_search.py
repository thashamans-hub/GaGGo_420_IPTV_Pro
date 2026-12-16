"""One search box for everything local — GaGGo 420 IPTV Pro (V8).

Providers return plain ``(category, label, payload)`` tuples.  The GUI supplies
the providers (channels, EPG, macros, rules, recordings, commands) so this
module never imports the database or plays anything itself.
"""
import fuzzy

MAX_RESULTS = 80


def build(query, providers, recent=None, limit=MAX_RESULTS):
    """Rank results from all providers; never raise because one provider fails."""
    items = []
    for provider in providers or []:
        try:
            results = provider(query) or []
        except Exception:
            continue
        for entry in results:
            if not isinstance(entry, (tuple, list)) or len(entry) < 3:
                continue
            category, label, payload = entry[0], entry[1], entry[2]
            items.append((f'[{category}] {label}', payload))
    ranked = fuzzy.rank(query, items, recent=recent)
    return ranked[:max(0, int(limit))]


def channels(query, all_channels):
    term = str(query or '').strip().lower()
    out = []
    for channel in all_channels or []:
        name = str(channel.get('name', ''))
        group = str(channel.get('group_name', ''))
        if not term or term in name.lower() or term in group.lower():
            out.append(('Kanal', name, ('play_channel', channel)))
    return out[:120]


def epg(query, manager, start_ts, end_ts, limit=120):
    term = str(query or '').strip()
    if not term or manager is None:
        return []
    get = getattr(manager, 'search_programs_with_genre', None) or getattr(
        manager, 'search_programs', None)
    if get is None:
        return []
    try:
        rows = get(term, start_ts, end_ts, limit)
    except Exception:
        return []
    out = []
    for row in rows:
        key, start, stop, title = row[:4]
        label = manager.channel_label(key)
        out.append(('EPG', f'{title} · {label}', ('play_epg', (label, key, start, stop, title))))
    return out


def macros(query, macro_data):
    term = str(query or '').strip().lower()
    out = []
    for slot, macro in (macro_data or {}).items():
        name = str(macro.get('name', f'Makro {slot}'))
        if not term or term in name.lower() or any(term in c.lower() for c in macro.get('commands', [])):
            out.append(('Makro', f'{slot}. {name}', ('play_macro', int(slot))))
    return out


def commands(query, registry=None, limit=60):
    """Search the one command registry used by palette and help (V16).

    Results carry ``('run_command', command_id)`` so Enter invokes the exact
    same callable the palette would, instead of a duplicated GUI branch.
    """
    if registry is None:
        return []
    term = str(query or '').strip()
    try:
        found = registry.search(term, limit=limit)
    except Exception:
        return []
    out = []
    tokens = term.casefold().split()
    for command in found:
        text = command.search_text
        # V17: every typed token must be present somewhere in the alias-rich
        # search text. The old whole-string test rejected legitimate multi-word
        # queries such as "hälso kontroll" even though the registry ranked them.
        if tokens and not all(token in text for token in tokens):
            continue
        out.append(('Kommando', f'{command.label} — {command.category}',
                    ('run_command', command.id)))
    return out


def recordings(query, limit=60):
    """Local recordings with sidecar metadata (never a stream URL)."""
    term = str(query or '').strip().lower()
    try:
        import recording_library
        items = recording_library.list_recordings(limit=limit)
    except Exception:
        return []
    out = []
    for item in items:
        meta = item.get('meta') or {}
        label = meta.get('title') or item.get('name', '')
        hay = f"{label} {meta.get('channel', '')} {item.get('name', '')}".lower()
        if not term or term in hay:
            out.append(('Inspelning', f'{label} · {item.get("when", "")}',
                        ('play_recording', item)))
    return out


def rules(query, rule_data):
    term = str(query or '').strip().lower()
    out = []
    for rule in rule_data or []:
        label = (f"#{rule.get('id')} {rule.get('channel') or 'alla kanaler'} · "
                 f"{rule.get('keyword') or 'alla titlar'} · {rule.get('genre') or 'alla genrer'}")
        if not term or term in label.lower():
            out.append(('Regel', label, ('toggle_rule', rule.get('id'))))
    return out

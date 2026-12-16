"""Local, named scene presets for GaGGo 420 IPTV Pro (V13).

A scene is just a small dictionary of appearance/playback values. This module
is a pure-data layer: it validates, stores and exchanges scenes without Qt at
import time, without a database and without any network access. Scenes live in
QSettings under ``scenes/v1`` as JSON; only ``export_json`` writes a file.
"""
import json
import os
import re

# B18: no identity fallback. Scene import/export is an output boundary and
# must use the same redactor as every other surface.
from safe_io import atomic_write, redact


STORE_KEY = 'scenes/v1'
MAX_SCENES = 50
MAX_IMPORT_BYTES = 2 * 1024 * 1024

FIELDS = frozenset((
    'wallpaper', 'wallpaper_enabled', 'wallpaper_dim', 'wallpaper_blur',
    'palette', 'accent', 'font_scale', 'contrast', 'reduced_motion',
    'ambient', 'cinema', 'split', 'volume', 'sleep_minutes',
))

_BOOL_FIELDS = frozenset((
    'wallpaper_enabled', 'contrast', 'reduced_motion',
    'ambient', 'cinema', 'split',
))
_RANGES = {
    'font_scale': (80, 150),
    'wallpaper_dim': (0, 90),
    'wallpaper_blur': (0, 20),
    'volume': (0, 200),
    'sleep_minutes': (0, 240),
}
_STRING_FIELDS = frozenset(('wallpaper', 'palette', 'accent'))
_FORBIDDEN_KEY = re.compile(r'url|pass|token|pin', re.IGNORECASE)
_URL = re.compile(r'(?i)(?:^//|[a-z][a-z0-9+.\-]*://)')
_CONTROL = re.compile(r'[\x00-\x1f\x7f]')
# V19: accent reaches a stylesheet and wallpaper reaches a local file path.
_ACCENT = re.compile(r'^#[0-9a-fA-F]{6}$')
_WALLPAPER = re.compile(r'^[A-Za-z0-9._\-]+$')


def _bounded(value, low, high):
    """Return an int clamped to [low, high], or None for a bad value."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value != value or value in (float('inf'), float('-inf')):
        return None
    return max(low, min(high, int(value)))


def sanitize(payload):
    """Return a validated copy of ``payload``, or None if it is not safe."""
    if not isinstance(payload, dict):
        return None
    clean = {}
    for key, value in payload.items():
        if not isinstance(key, str) or key not in FIELDS:
            return None
        if _FORBIDDEN_KEY.search(key):
            return None
        if key in _BOOL_FIELDS:
            if type(value) is not bool:
                return None
            clean[key] = value
        elif key in _RANGES:
            number = _bounded(value, *_RANGES[key])
            if number is None:
                return None
            clean[key] = number
        elif key in _STRING_FIELDS:
            if not isinstance(value, str):
                return None
            value = value.strip()
            if _URL.search(value) or _CONTROL.search(value):
                return None
            value = value[:64]
            # V19: reject CSS injection and path traversal before the value
            # can reach _apply_scene_payload() in the GUI.
            if key == 'accent' and not _ACCENT.fullmatch(value):
                return None
            if key == 'wallpaper' and (value in ('.', '..')
                                       or not _WALLPAPER.fullmatch(value)):
                return None
            clean[key] = value
        else:  # FIELDS and the type tables must always agree.
            return None
    return {key: clean[key] for key in sorted(clean)}


def _settings():
    """Create the local QSettings store; PyQt5 is imported lazily here."""
    from PyQt5.QtCore import QSettings
    return QSettings('GaGGo', 'IPTVPro')


def _valid_name(name):
    """Return a stripped scene name, or None when it cannot be stored."""
    if not isinstance(name, str):
        return None
    name = name.strip()
    if not name or len(name) > 40:
        return None
    if _URL.search(name) or _CONTROL.search(name):
        return None
    return name


def _decode(raw):
    """Parse stored JSON into a list; anything else yields an empty list."""
    if isinstance(raw, bytes):
        try:
            raw = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            return []
    if not isinstance(raw, str) or not raw.strip():
        return []
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return []
    return data if isinstance(data, list) else []


def _normalize(entries):
    """Validate, de-duplicate (case-insensitively), sort and cap entries."""
    result = []
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        name = _valid_name(entry.get('name'))
        payload = sanitize(entry.get('payload'))
        if name is None or payload is None:
            continue
        folded = name.casefold()
        if folded in seen:
            continue
        seen.add(folded)
        result.append({'name': name, 'payload': payload})
    result.sort(key=lambda item: (item['name'].casefold(), item['name']))
    return result[:MAX_SCENES]


def load():
    """Return up to 50 valid scenes as ``[{'name': str, 'payload': dict}]``."""
    try:
        return _normalize(_decode(_settings().value(STORE_KEY, '')))
    except Exception:
        return []


def _write(entries):
    """Persist the scene list and verify it really landed (V19).

    ``QSettings.sync()`` reports errors through ``status()`` rather than by
    raising, so the old unconditional ``True`` produced false "saved" toasts
    whenever the local settings file was read-only or full.
    """
    entries = list(entries)[:MAX_SCENES]
    text = json.dumps(entries, ensure_ascii=False, sort_keys=True)
    try:
        settings = _settings()
        if entries:
            settings.setValue(STORE_KEY, text)
        else:
            settings.remove(STORE_KEY)
        settings.sync()
        try:
            if int(settings.status()) != 0:
                return False
        except Exception:
            return False
        if entries:
            return str(settings.value(STORE_KEY, '') or '') == text
        return not str(settings.value(STORE_KEY, '') or '')
    except Exception:
        return False


def save(name, payload):
    """Upsert a scene (case-insensitive name), keeping at most 50 entries."""
    clean_name = _valid_name(name)
    clean_payload = sanitize(payload)
    if clean_name is None or clean_payload is None:
        return False
    entries = load()
    folded = clean_name.casefold()
    for index, entry in enumerate(entries):
        if entry['name'].casefold() == folded:
            entries[index] = {'name': clean_name, 'payload': clean_payload}
            break
    else:
        entries.append({'name': clean_name, 'payload': clean_payload})
        entries.sort(key=lambda item: (item['name'].casefold(), item['name']))
        entries = entries[:MAX_SCENES]
    return _write(entries)


def remove(name):
    """Delete a scene by name (case-insensitive); True if one was removed."""
    clean_name = _valid_name(name)
    if clean_name is None:
        return False
    entries = load()
    folded = clean_name.casefold()
    kept = [e for e in entries if e['name'].casefold() != folded]
    if len(kept) == len(entries):
        return False
    return _write(kept)


def export_json(path):
    """Atomically write redacted names and sanitized scenes to local JSON."""
    if atomic_write is None:
        return False
    try:
        data = [
            {'name': redact(entry['name']), 'payload': entry['payload']}
            for entry in load()
        ]
        text = json.dumps(data, ensure_ascii=False, indent=2,
                          sort_keys=True) + '\n'
        return bool(atomic_write(os.fspath(path), text))
    except (OSError, TypeError, ValueError):
        return False


def import_json(path):
    """Import scenes from local JSON in one verified write (V19).

    Returns the number of *actually added* scenes, not the number of input
    rows, so replaced duplicates are never reported as new imports.
    """
    try:
        path = os.fspath(path)
        if os.path.getsize(path) > MAX_IMPORT_BYTES:
            return 0
        with open(path, 'rb') as handle:
            raw = handle.read(MAX_IMPORT_BYTES + 1)
        if len(raw) > MAX_IMPORT_BYTES:
            return 0
        data = json.loads(raw.decode('utf-8-sig'))
    except (OSError, ValueError, TypeError, UnicodeError):
        return 0
    if not isinstance(data, list):
        return 0
    before = load()
    # Validate every row first; imported values win over the same local name.
    merged = _normalize(list(data) + before)
    if not _write(merged):
        return 0
    return max(0, len(load()) - len(before))


def previews():
    """Return three ready-made ``(name, payload)`` scenes for the GUI."""
    return [
        ('Fokusläge', {
            'wallpaper': 'canopy.png', 'wallpaper_enabled': True,
            'wallpaper_dim': 20, 'wallpaper_blur': 0,
            'palette': '420 Canopy', 'accent': '#22c55e',
            'font_scale': 92, 'contrast': False, 'reduced_motion': True,
            'ambient': False, 'cinema': False, 'split': False,
            'volume': 60, 'sleep_minutes': 0,
        }),
        ('FilmAfton', {
            'wallpaper': 'canopy.png', 'wallpaper_enabled': True,
            'wallpaper_dim': 65, 'wallpaper_blur': 6,
            'palette': 'Amber Haze', 'accent': '#f5b53a',
            'font_scale': 100, 'contrast': False, 'reduced_motion': False,
            'ambient': False, 'cinema': True, 'split': False,
            'volume': 100, 'sleep_minutes': 0,
        }),
        ('Lugn natt', {
            'wallpaper': 'canopy.png', 'wallpaper_enabled': True,
            'wallpaper_dim': 80, 'wallpaper_blur': 12,
            'palette': 'Night Reptile', 'accent': '#2dd4bf',
            'font_scale': 105, 'contrast': True, 'reduced_motion': True,
            'ambient': True, 'cinema': False, 'split': False,
            'volume': 35, 'sleep_minutes': 30,
        }),
    ]

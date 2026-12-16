"""Local quick-switch profile slots for GaGGo 420 IPTV Pro (V15).

Eight named slots over the existing scene_studio/theme payload format. The
whole store is one bounded JSON string in QSettings; payloads are checked by
``scene_studio.sanitize`` so no URLs, stream data or credentials can survive.
Pure local data layer: no network, no database, no schema changes.
"""
import json

import safe_io
import scene_studio

STORE_KEY = 'quick_profiles/v1'
SLOTS = 8
MAX_STORE_BYTES = 1024 * 1024

__all__ = (
    'STORE_KEY', 'SLOTS', 'MAX_STORE_BYTES',
    'clean', 'load', 'save', 'get', 'put', 'remove', 'name_for',
)

_VALID_SLOTS = frozenset(str(index) for index in range(1, SLOTS + 1))


def _settings():
    """Create the local QSettings store; PyQt5 is imported lazily here."""
    from PyQt5.QtCore import QSettings
    return QSettings('GaGGo', 'IPTVPro')


def clean(payload):
    """Return a sanitized scene payload (``{}`` allowed), or None if unsafe."""
    return scene_studio.sanitize(payload)


def _slot_key(slot):
    """Return the canonical '1'..'8' slot key, or None for a bad slot."""
    if isinstance(slot, bool):
        return None
    if isinstance(slot, int):
        key = str(slot)
    elif isinstance(slot, str):
        key = slot
    else:
        return None
    return key if key in _VALID_SLOTS else None


def _valid_name(name):
    """Scene_studio name rules plus the shared redaction of user text."""
    checked = scene_studio._valid_name(name)
    if checked is None:
        return None
    checked = safe_io.redact(checked)
    return scene_studio._valid_name(checked)


def _entry(value):
    """Return a normalized {'name', 'payload'} entry, or None if invalid."""
    if not isinstance(value, dict):
        return None
    name = _valid_name(value.get('name'))
    payload = clean(value.get('payload'))
    if name is None or payload is None:
        return None
    return {'name': safe_io.redact(name), 'payload': payload}


def _decode(raw):
    """Parse one bounded JSON string into a dict; anything bad yields {}."""
    if isinstance(raw, bytes):
        if len(raw) > MAX_STORE_BYTES:
            return {}
        try:
            raw = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            return {}
    if not isinstance(raw, str) or not raw.strip():
        return {}
    if len(raw.encode('utf-8', 'ignore')) > MAX_STORE_BYTES:
        return {}
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def _normalize(data):
    """Keep only valid str slot keys 1..SLOTS with valid entries."""
    if not isinstance(data, dict):
        return {}
    result = {}
    for key, value in data.items():
        slot = _slot_key(key)
        if slot is None:
            continue
        entry = _entry(value)
        if entry is not None:
            result[slot] = entry
    return result


def load():
    """Return ``{'1': {'name': str, 'payload': dict}, ...}``; never raises."""
    try:
        return _normalize(_decode(_settings().value(STORE_KEY, '')))
    except Exception:
        return {}


def save(data):
    """Write the validated slot dict with setValue + sync; truthful result."""
    if not isinstance(data, dict):
        return False
    normalized = _normalize(data)
    try:
        text = json.dumps(normalized, ensure_ascii=False, sort_keys=True)
        if len(text.encode('utf-8', 'ignore')) > MAX_STORE_BYTES:
            return False
        settings = _settings()
        settings.setValue(STORE_KEY, text)
        settings.sync()
        # V16: QSettings.sync() can fail silently on a full/read-only store.
        # Only report success when Qt agrees and the value can be read back.
        if int(settings.status()) != 0:
            return False
        written = settings.value(STORE_KEY, '')
        if isinstance(written, bytes):
            try:
                written = written.decode('utf-8-sig')
            except UnicodeDecodeError:
                return False
        return str(written or '') == text
    except Exception:
        return False


def get(slot):
    """Return one slot's {'name', 'payload'} copy, or None when unset."""
    key = _slot_key(slot)
    if key is None:
        return None
    entry = load().get(key)
    if entry is None:
        return None
    return {'name': safe_io.redact(entry['name']), 'payload': entry['payload']}


def put(slot, name, payload):
    """Upsert one slot; bad input never touches the existing store."""
    key = _slot_key(slot)
    if key is None:
        return False
    entry = _entry({'name': name, 'payload': payload})
    if entry is None:
        return False
    data = load()
    data[key] = entry
    return save(data)


def remove(slot):
    """Delete one slot; True only when it existed and was written."""
    key = _slot_key(slot)
    if key is None:
        return False
    data = load()
    if key not in data:
        return False
    data.pop(key)
    return save(data)


def name_for(slot):
    """Return the redacted slot name, or '' when the slot is unset."""
    entry = get(slot)
    return entry['name'] if entry else ''

"""Local-only credential vault for GaGGo 420 IPTV Pro (V11).

Secrets (Xtream user/password, TMDB key, remote PIN) are encrypted with the
Windows Data Protection API, bound to the current user *and* machine.  The
blob is useless if copied to another account/PC.  Nothing leaves the device;
there is no network call and no new dependency.

Storage format (JSON, atomic write)::

    {"v": 1, "scheme": "dpapi", "values": {"key": "<base64 blob>", ...}}

Legacy plaintext files are migrated on first successful read and then rewritten
encrypted.  If DPAPI is unavailable, ``available()`` is False and callers keep
their previous behaviour but log a clear warning — security must never lock a
legitimate user out of their own data.
"""
import base64
import json
import os
import sys
import tempfile

from safe_io import atomic_write

_MAGIC = b'G420'
_SCHEME = 'dpapi'
# Fixed, public, app-specific extra entropy. It prevents a blob created for one
# purpose (e.g. the remote PIN) from being replayed as another (e.g. TMDB key).
_ENTROPY = b'GaGGo420-IPTV-Pro-V11-credential-vault'
_CACHE = {}
# V20: file signature kept *alongside* each cached value. A replaced or
# corrupted vault file is noticed even when the in-memory value looks valid.
_SIGNATURES = {}
_LOCK = None


def _lock():
    global _LOCK
    if _LOCK is None:
        import threading
        _LOCK = threading.RLock()
    return _LOCK


def _api():
    if sys.platform != 'win32':
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [('cbData', wintypes.DWORD),
                        ('pbData', ctypes.POINTER(ctypes.c_byte))]

        crypt32 = ctypes.windll.crypt32
        crypt32.CryptProtectData.argtypes = [
            ctypes.POINTER(DATA_BLOB), wintypes.LPCWSTR,
            ctypes.POINTER(DATA_BLOB), wintypes.HANDLE,
            ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
        crypt32.CryptProtectData.restype = wintypes.BOOL
        crypt32.CryptUnprotectData.argtypes = [
            ctypes.POINTER(DATA_BLOB), ctypes.POINTER(wintypes.LPWSTR),
            ctypes.POINTER(DATA_BLOB), wintypes.HANDLE,
            ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
        crypt32.CryptUnprotectData.restype = wintypes.BOOL
        free = ctypes.windll.kernel32.LocalFree
        free.argtypes = [ctypes.c_void_p]
        return crypt32, DATA_BLOB, ctypes, free
    except Exception:
        return None


VAULT_NAME = '.credentials.vault.json'


def vault_path(base_dir=None):
    """Shared, local-only vault file next to the app configuration."""
    if base_dir:
        return os.path.join(str(base_dir), VAULT_NAME)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), VAULT_NAME)


def available():
    """True when DPAPI protection can be used on this machine."""
    return _api() is not None


def protect(text, purpose='generic'):
    """Encrypt a string. Returns a base64 token, or ``''`` if unsupported."""
    api = _api()
    if api is None:
        return ''
    crypt32, Blob, ctypes, free = api
    raw = str(text or '').encode('utf-8')
    try:
        # Keep the backing buffers alive for the whole call — otherwise ctypes
        # can free them before DPAPI reads the pointers.
        src_buf = ctypes.create_string_buffer(raw)
        ent_bytes = _ENTROPY + purpose.encode('utf-8')
        ent_buf = ctypes.create_string_buffer(ent_bytes)
        src = Blob(len(raw), ctypes.cast(src_buf, ctypes.POINTER(ctypes.c_byte)))
        ent = Blob(len(ent_bytes), ctypes.cast(ent_buf, ctypes.POINTER(ctypes.c_byte)))
        out = Blob()
        # V21: the DPAPI buffer is released even if string_at()/b64encode fail.
        try:
            # CRYPTPROTECT_UI_FORBIDDEN (0x1): never show a consent dialog.
            if not crypt32.CryptProtectData(ctypes.byref(src),
                                            'GaGGo420 IPTV Pro',
                                            ctypes.byref(ent), None, None, 1,
                                            ctypes.byref(out)):
                return ''
            blob = ctypes.string_at(out.pbData, out.cbData)
            return base64.b64encode(_MAGIC + blob).decode('ascii')
        finally:
            if out.pbData:
                free(out.pbData)
    except Exception:
        return ''


def _unprotect_state(token, purpose='generic'):
    """Return ``('ok', value)`` or ``('failed', '')``.

    V20: a *valid* empty plaintext is a legitimate secret (remote no-auth), so
    it must be distinguishable from a decrypt failure. This is the only place
    that makes that distinction; :func:`unprotect` keeps its old string API.
    """
    if not token:
        return 'failed', ''
    try:
        raw = base64.b64decode(token)
    except Exception:
        return 'failed', ''
    if not raw.startswith(_MAGIC):
        return 'failed', ''
    api = _api()
    if api is None:
        return 'failed', ''
    crypt32, Blob, ctypes, free = api
    blob = raw[len(_MAGIC):]
    try:
        src_buf = ctypes.create_string_buffer(blob)
        ent_bytes = _ENTROPY + str(purpose).encode('utf-8')
        ent_buf = ctypes.create_string_buffer(ent_bytes)
        src = Blob(len(blob), ctypes.cast(src_buf, ctypes.POINTER(ctypes.c_byte)))
        ent = Blob(len(ent_bytes), ctypes.cast(ent_buf, ctypes.POINTER(ctypes.c_byte)))
        out = Blob()
        # V21: always release the DPAPI buffer, including on UTF-8 errors.
        try:
            if not crypt32.CryptUnprotectData(ctypes.byref(src), None,
                                              ctypes.byref(ent), None, None, 1,
                                              ctypes.byref(out)):
                return 'failed', ''
            value = ctypes.string_at(out.pbData, out.cbData).decode('utf-8')
            return 'ok', value
        finally:
            if out.pbData:
                free(out.pbData)
    except Exception:
        return 'failed', ''


def unprotect(token, purpose='generic'):
    """Decrypt a token produced by :func:`protect`. ``''`` on any failure."""
    _state, value = _unprotect_state(token, purpose)
    return value


def _load(path):
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _signature(path):
    """V20: stat triple that changes when the vault file is replaced."""
    try:
        st = os.stat(path)
        return (int(getattr(st, 'st_mtime_ns', 0)), int(st.st_size), int(st.st_ino))
    except (OSError, TypeError, ValueError):
        return None


def read_secret_state(path, key, purpose='generic', legacy=None):
    """Read one secret and report how it was obtained.

    Returns ``(value, state)`` where state is one of:
    ``absent`` (no token, no legacy), ``ok`` (token decrypted),
    ``migrated`` (legacy plaintext moved into the vault) or ``failed``
    (a token EXISTS but could not be decrypted). Callers that gate access
    must treat ``failed`` as "fail closed", never as an empty PIN.
    """
    with _lock():
        cache_key = (os.path.abspath(path), str(key), str(purpose))
        signature = _signature(path)
        if cache_key in _CACHE:
            cached_signature = _SIGNATURES.get(cache_key)
            if cached_signature is None or cached_signature == signature:
                return _CACHE[cache_key], 'ok'
            # V20: the vault was replaced/corrupted behind our cache.
            _CACHE.pop(cache_key, None)
            _SIGNATURES.pop(cache_key, None)
        else:
            _SIGNATURES.pop(cache_key, None)
        data = _load(path)
        values = data.get('values') if isinstance(data.get('values'), dict) else {}
        token = values.get(key)
        if token:
            state, value = _unprotect_state(token, purpose)
            if state == 'failed':
                # Never cache a decryption failure as an empty secret.
                return '', 'failed'
            # V20: state == 'ok' is valid even when value == ''.
            _CACHE[cache_key] = value
            _SIGNATURES[cache_key] = signature
            return value, 'ok'
        if legacy:
            value = str(legacy)
            if not value:
                return '', 'absent'
            if write_secret(path, key, value, purpose):
                _CACHE[cache_key] = value
                _SIGNATURES[cache_key] = _signature(path)
                return value, 'migrated'
            # V19: a legacy PIN that could not be migrated must never be
            # reported as an empty PIN. Callers fail closed on 'failed'.
            return '', 'failed'
        return '', 'absent'


def read_secret(path, key, purpose='generic', legacy=None):
    """Read one secret. ``legacy`` is a fallback plaintext value (migrated)."""
    value, _state = read_secret_state(path, key, purpose, legacy)
    return value


def write_secret(path, key, value, purpose='generic'):
    """Store one secret encrypted. Returns True on success."""
    token = protect(value, purpose)
    if not token:
        return False
    with _lock():
        data = _load(path)
        if data.get('scheme') != _SCHEME:
            data = {'v': 1, 'scheme': _SCHEME}
        values = data.get('values')
        if not isinstance(values, dict):
            values = {}
        values[str(key)] = token
        data['values'] = values
        try:
            # V19: atomic_write() reports failures as '' instead of raising.
            # Trust its result before touching the cache or reporting success.
            if not atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2)):
                return False
        except (OSError, TypeError, ValueError):
            return False
        _CACHE[(os.path.abspath(path), str(key), str(purpose))] = str(value or '')
        _SIGNATURES[(os.path.abspath(path), str(key), str(purpose))] = _signature(path)
        return True


def delete_secret(path, key, purpose='generic'):
    with _lock():
        data = _load(path)
        values = data.get('values')
        if isinstance(values, dict):
            values.pop(str(key), None)
        try:
            # V19: same truthful-write rule as write_secret().
            if not atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2)):
                return False
        except (OSError, TypeError, ValueError):
            return False
        _CACHE.pop((os.path.abspath(path), str(key), str(purpose)), None)
        # V20: deleting one purpose invalidates *every* cached purpose for this
        # vault file, not just the key that happened to be requested.
        vault = os.path.abspath(path)
        for entry in [k for k in _CACHE if k[0] == vault]:
            _CACHE.pop(entry, None)
        for entry in [k for k in _SIGNATURES if k[0] == vault]:
            _SIGNATURES.pop(entry, None)
        return True


def migrate_plaintext(path, mapping, purge_keys=(), dst_path=None):
    """Migrate a whole legacy plaintext JSON file into the encrypted store.

    ``mapping`` maps old keys to ``(new_key, purpose)`` and the function returns
    the number of migrated values. Every legacy value is snapshotted *before*
    the first write, so an atomic failure can never lose a key that a later
    mapping would have read from an already-rewritten file.

    The source file is never modified: values go to ``dst_path`` (the shared
    vault by default). ``purge_keys`` is accepted for old callers but deletion
    remains the caller's explicit decision.
    """
    data = _load(path)
    jobs = []
    for old_key, target in (mapping or {}).items():
        try:
            new_key, purpose = target
        except (TypeError, ValueError):
            continue
        value = data.get(old_key)
        if value:
            jobs.append((new_key, purpose, value))
    destination = str(dst_path or vault_path())
    moved = 0
    for new_key, purpose, value in jobs:
        if write_secret(destination, new_key, value, purpose):
            moved += 1
    return moved

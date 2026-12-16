"""Local brute-force protection for the GaGGo 420 phone remote (V8/V10).

The remote PIN is read and written through the encrypted credential_vault;
QSettings is used only for a one-time legacy migration. This module adds a
small, per-client failed-attempt ledger with exponential backoff.
V10 keys the ledger by client IP: one device guessing badly can no longer lock
the legitimate user's phone out for the whole family.  Nothing is sent off the
machine and no credential is ever written here.
"""
import hmac
import json
import os
import tempfile
import threading
import time

# V20: one process-wide lock for the whole read/modify/write cycle. Without it
# concurrent wrong PINs could each save a stale counter, and a successful PIN
# could be re-blocked by a later save of an older ledger state.
_LOCK = threading.RLock()

STATE_FILE = 'remote_security.json'
MAX_BYTES = 256 * 1024
MAX_ATTEMPTS = 6
BASE_DELAY = 3.0
MAX_DELAY = 900.0
WINDOW = 24 * 3600
MAX_CLIENTS = 256
LEGACY_IP = '_local'


def _path(path=None):
    return path or STATE_FILE


def _blank():
    return {'failed': 0, 'first': 0.0, 'last': 0.0, 'blocked_until': 0.0}


def _read_state(path):
    """Return ``(clients, ok)``. V21: a broken ledger is never clean history."""
    try:
        if not os.path.isfile(path):
            # No ledger yet is a clean slate, not a corrupted one.
            return {}, True
        if os.path.getsize(path) > MAX_BYTES:
            return {}, False
        with open(path, 'r', encoding='utf-8') as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return {}, False
        # V8 shape: flat record. V10 shape: {"clients": {ip: record}}.
        if isinstance(data.get('clients'), dict):
            return {str(k): _normalize(v) for k, v in data['clients'].items()}, True
        if any(k in data for k in ('failed', 'first', 'last', 'blocked_until')):
            return {LEGACY_IP: _normalize(data)}, True
        return {}, True
    except (OSError, ValueError, TypeError):
        return {}, False


def _read(path):
    """Compatibility wrapper for callers that only need the data."""
    return _read_state(path)[0]


def _normalize(data):
    try:
        return {
            'failed': max(0, int(data.get('failed') or 0)),
            'first': float(data.get('first') or 0),
            'last': float(data.get('last') or 0),
            'blocked_until': float(data.get('blocked_until') or 0),
        }
    except (AttributeError, TypeError, ValueError):
        return _blank()


def _save(clients, path=None):
    p = _path(path)
    now = time.time()
    trimmed = {k: v for k, v in clients.items()
               if v.get('blocked_until', 0) > now
               or (v.get('last', 0) and now - v['last'] <= WINDOW)}
    if len(trimmed) > MAX_CLIENTS:
        # B23: an unexpired block is a security decision, never a disposable
        # cache entry. Only non-blocked clients compete for the remaining slots.
        blocked = {k: v for k, v in trimmed.items()
                   if v.get('blocked_until', 0) > now}
        others = {k: v for k, v in trimmed.items()
                  if k not in blocked}
        room = max(0, MAX_CLIENTS - len(blocked))
        kept = dict(sorted(others.items(),
                           key=lambda kv: kv[1].get('last', 0),
                           reverse=True)[:room])
        kept.update(blocked)
        trimmed = kept
    try:
        folder = os.path.dirname(os.path.abspath(p)) or '.'
        fd, tmp = tempfile.mkstemp(prefix='remote_sec_', suffix='.tmp', dir=folder)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as fh:
                json.dump({'clients': trimmed}, fh)
            os.replace(tmp, p)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        return True
    except OSError:
        return False


def load(path=None, ip=None):
    """Return one client's record (or the legacy/local aggregate)."""
    data = _read(_path(path))
    return dict(data.get(str(ip or LEGACY_IP) or LEGACY_IP) or _blank())


def verify(pin, candidate, path=None, now=None, ip=None):
    """Return (ok, retry_after_seconds). Constant-time PIN comparison.

    V10: ``ip`` scopes the failure counter. Callers without an IP keep the
    legacy single-client behaviour, so older code and tests still work.
    """
    with _LOCK:
        now = float(now if now is not None else time.time())
        clients, readable = _read_state(_path(path))
        key = str(ip or LEGACY_IP) or LEGACY_IP
        if not readable:
            # V21: a corrupt/oversized ledger must never grant free guesses.
            return False, int(MAX_DELAY)
        state = dict(clients.get(key) or _blank())
        if state['blocked_until'] > now:
            return False, int(state['blocked_until'] - now) + 1
        if state['first'] and now - state['first'] > WINDOW:
            state = _blank()

        expected = str(pin or '').strip()
        supplied = str(candidate or '').strip()
        # V22: compare_digest's str API rejects non-ASCII and would raise into
        # the request handler. UTF-8 bytes keep constant-time comparison for
        # every PIN and make odd input an ordinary failed attempt.
        try:
            ok = bool(expected) and hmac.compare_digest(
                expected.encode('utf-8'), supplied.encode('utf-8'))
        except (TypeError, UnicodeError):
            ok = False
        if ok:
            if state['failed'] or key in clients:
                clients.pop(key, None)
                if not _save(clients, path):
                    # V19: the failure ledger is still on disk. Do not announce a
                    # clean session when the client is about to be blocked by it.
                    return False, max(1, int(state['failed'] or 1))
            return True, 0

        state['failed'] += 1
        state['last'] = now
        if not state['first']:
            state['first'] = now
        # V21: the computed backoff is enforced from the third failure and the
        # counter survives the block. The first two mistakes keep the legacy
        # retry_after=0 contract, so a single typo never locks a user out.
        delay = min(MAX_DELAY, BASE_DELAY * (2 ** min(state['failed'] - 1, 8)))
        if state['failed'] >= MAX_ATTEMPTS:
            delay = MAX_DELAY
            state['blocked_until'] = now + delay
            state['first'] = now
        elif state['failed'] >= 3:
            state['blocked_until'] = now + delay
        clients[key] = state
        if not _save(clients, path):
            # V19: a failure counter that was not persisted must not hand the
            # caller a free retry on the next request. Fail closed, keep the
            # two-value contract used by pin_ok()/pin_denied().
            return False, max(1, int(delay or BASE_DELAY))
        return False, int(delay if state['blocked_until'] > now else 0)


def remaining(now=None, path=None, ip=None):
    now = float(now if now is not None else time.time())
    state = load(path, ip)
    return max(0, int(state['blocked_until'] - now) + 1) if state['blocked_until'] > now else 0


def reset(path=None, ip=None):
    with _LOCK:
        p = _path(path)
        if ip is None:
            return _save({}, p)
        clients = _read(p)
        clients.pop(str(ip), None)
        return _save(clients, p)


def report(path=None):
    """Return a redaction-safe summary for diagnostics/settings UI."""
    data = _read(_path(path))
    return {'clients': len(data),
            'blocked': sum(1 for v in data.values() if v.get('blocked_until', 0) > time.time())}

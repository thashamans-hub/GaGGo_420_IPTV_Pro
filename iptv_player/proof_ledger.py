"""APEX Proof Ledger - hash-chained local audit view (V22).

The ledger is *derived*, never a second source of truth: it seals the already
redacted ``session_timeline`` entries plus the live undo/redo labels into a
SHA-256 chain. If someone edits the local timeline, ``verify()`` detects the
broken link. Nothing is uploaded, nothing is written, and no stream URL or
credential can enter the chain (every field passes ``safe_io.redact()``).
"""
import hashlib
import json
import time

import safe_io

GENESIS = '0' * 64
MAX_ENTRIES = 200
MAX_TEXT = 160


def _text(value, limit=MAX_TEXT):
    return safe_io.redact(str(value if value is not None else '')).strip()[:limit]


def _int(value, default=0):
    """Parse an untrusted counter/timestamp without ever raising."""
    try:
        return int(value or 0)
    except (TypeError, ValueError, OverflowError):
        return default


def _material(number, ts, label, detail):
    payload = [int(number), int(ts), str(label), str(detail)]
    return json.dumps(payload, ensure_ascii=False, separators=(',', ':'))


def build(events=None, undo_labels=None, redo_labels=None):
    """Seal redacted local events into a bounded hash chain, oldest first."""
    rows = []
    for event in events or ():
        if isinstance(event, dict):
            label = _text(event.get('label'))
            detail = _text(event.get('detail'))
            ts = _int(event.get('ts'))
        elif isinstance(event, (tuple, list)) and len(event) >= 2:
            label = _text(event[1])
            detail = _text(event[2]) if len(event) > 2 else ''
            ts = _int(event[0])
        else:
            continue
        if not label:
            continue
        rows.append({'ts': ts, 'label': label, 'detail': detail})
    for label in undo_labels or ():
        text = _text(label)
        if text:
            # V22: redact the COMPOSED label. Adding the prefix after the 160
            # character cut made verify() hash different material and report a
            # false broken chain for perfectly honest long undo labels.
            rows.append({'ts': 0, 'label': _text('UNDO · ' + text), 'detail': ''})
    for label in redo_labels or ():
        text = _text(label)
        if text:
            rows.append({'ts': 0, 'label': _text('REDO · ' + text), 'detail': ''})
    rows = rows[-MAX_ENTRIES:]

    previous = GENESIS
    sealed = []
    for index, row in enumerate(rows, 1):
        digest = hashlib.sha256(
            (previous + _material(index, row['ts'], row['label'],
                                  row['detail'])).encode('utf-8')).hexdigest()
        sealed.append({'index': index, 'ts': row['ts'], 'label': row['label'],
                       'detail': row['detail'], 'prev': previous,
                       'hash': digest})
        previous = digest
    return sealed


def verify(entries, expected_head=None, expected_length=None):
    """Return ``(ok, broken_index)`` for a chain produced by :func:`build`.

    ``expected_head``/``expected_length`` are an optional in-process anchor.
    They let a later rebuild accept honest appends while rejecting an edited,
    reordered or shortened timeline (which would otherwise just produce a new
    self-consistent chain).
    """
    rows = [row for row in (entries or ()) if isinstance(row, dict)]
    if len(rows) > MAX_ENTRIES:
        return False, 1
    previous = GENESIS
    for index, row in enumerate(rows, 1):
        if _int(row.get('index'), -1) != index:
            return False, index
        stamp = _int(row.get('ts'))
        expected = hashlib.sha256(
            (previous + _material(index, stamp,
                                  _text(row.get('label')),
                                  _text(row.get('detail')))).encode('utf-8')
        ).hexdigest()
        if str(row.get('prev') or '') != previous or str(row.get('hash') or '') != expected:
            return False, index
        previous = expected
    anchor = str(expected_head or '')
    if anchor and anchor != GENESIS:
        length = max(0, _int(expected_length, len(rows)))
        if len(rows) < length:
            return False, 1
        if length:
            prefix = rows[:length]
            if not prefix or str(prefix[-1].get('hash') or '') != anchor:
                return False, 1
        elif rows and str(rows[-1].get('hash') or '') != anchor:
            return False, 1
    return True, 0


def summarize(entries, expected_head=None, expected_length=None):
    rows = [row for row in (entries or ()) if isinstance(row, dict)]
    ok, broken = verify(rows, expected_head, expected_length)
    labels = {}
    stamps = []
    for row in rows:
        key = str(row.get('label') or '?')
        labels[key] = labels.get(key, 0) + 1
        stamp = _int(row.get('ts'))
        if stamp:
            stamps.append(stamp)
    return {
        'total': len(rows), 'chain_ok': ok, 'broken_at': broken,
        'first': min(stamps) if stamps else 0,
        'last': max(stamps) if stamps else 0,
        'top': sorted(labels.items(), key=lambda kv: (-kv[1], kv[0]))[:5],
    }


def format_report(entries, expected_head=None, expected_length=None):
    """Read-only, redacted report; never includes a raw URL or credential."""
    rows = [row for row in (entries or ()) if isinstance(row, dict)]
    ok, broken = verify(rows, expected_head, expected_length)
    stamp = time.strftime('%Y-%m-%d %H:%M:%S')
    lines = ['🔗 APEX PROOF LEDGER — lokal, redacterad', 'Genererad: ' + stamp,
             'Kedja: %s (%d poster)' % ('GILTIG' if ok else 'BRUTEN vid %d' % broken,
                                       len(rows))]
    for row in rows:
        lines.append('%03d  %s  %s%s' % (
            _int(row.get('index')),
            _text(row.get('ts'), 20) or '-',
            _text(row.get('label'), 90),
            (' · ' + _text(row.get('detail'), 60)) if row.get('detail') else ''))
    if not rows:
        lines.append(empty_state())
    return safe_io.redact('\n'.join(lines))


def empty_state():
    return 'Ingen lokal historik ännu - ledger:n är tom, inte manipulerad.'


__all__ = ['GENESIS', 'MAX_ENTRIES', 'build', 'verify', 'summarize',
           'format_report', 'empty_state']

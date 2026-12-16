"""Session Timeline — lokal, redacterad ångringshistorik (V14).

Kompletterar V13:s undo-stack med ett läsbart "tidsresor"-lager:

* varje ångringsbar åtgärd kan loggas med tidsstämpel och fritext;
* historiken kan sparas/öppnas lokalt (bounds + atomisk write);
* ``steps_to()`` räknar hur många undo-steg som krävs för att hoppa till en
  given punkt i historiken;
* all export passerar ``safe_io.redact()``.

Inga nätverksanrop, inga nya beroenden. Rensning av historiken är destruktiv
och måste därför göras ångringsbar av anroparen (GUI:n pushar en undo-closure
som återställer ``replace()``).
"""
import json
import os
import time
from collections import Counter

from safe_io import atomic_write, redact

VERSION = 1
MAX_ENTRIES = 300
MAX_IMPORT_BYTES = 2 * 1024 * 1024
MAX_LABEL = 160


def _stamp(ts):
    try:
        return time.strftime('%H:%M:%S', time.localtime(int(ts)))
    except (ValueError, TypeError, OSError):
        return '--:--:--'


def steps_to(total, index):
    """Undo steps needed to jump from ``total`` entries back to ``index``.

    Indices are 1-based and oldest first (same convention as
    ``UndoManager.entries()``). Returns ``0`` for invalid targets.
    """
    try:
        total, index = int(total), int(index)
    except (TypeError, ValueError):
        return 0
    if total <= 0 or index < 1 or index > total:
        return 0
    return total - index


class Timeline:
    def __init__(self, max_entries=MAX_ENTRIES):
        self.max_entries = max(1, int(max_entries))
        self._entries = []

    def record(self, label, detail=''):
        text = redact(str(label or '')).strip()[:MAX_LABEL]
        if not text:
            return False
        self._entries.append({'ts': int(time.time()), 'label': text,
                              'detail': redact(str(detail or '')).strip()[:MAX_LABEL]})
        if len(self._entries) > self.max_entries:
            self._entries = self._entries[-self.max_entries:]
        return True

    def entries(self):
        """Return a defensive copy, oldest first."""
        return [dict(item) for item in self._entries]

    def replace(self, entries):
        """Restore entries (used by undo of a clear operation)."""
        if not isinstance(entries, list):
            return False
        clean = []
        for row in entries[:self.max_entries]:
            if not isinstance(row, dict) or not row.get('label'):
                continue
            try:
                ts = int(row.get('ts') or 0)
            except (TypeError, ValueError):
                ts = 0
            clean.append({'ts': ts,
                          'label': redact(row.get('label'))[:MAX_LABEL],
                          'detail': redact(row.get('detail'))[:MAX_LABEL]})
        self._entries = clean
        return True

    def clear(self):
        previous = self.entries()
        self._entries = []
        return previous

    def steps_to(self, index):
        return steps_to(len(self._entries), index)

    def summary(self):
        counts = Counter(item['label'] for item in self._entries)
        return counts.most_common(12)

    def save(self, path):
        data = {'v': VERSION, 'count': len(self._entries),
                'entries': self.entries()}
        return bool(atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2)))

    def load(self, path):
        try:
            if not os.path.isfile(path) or os.path.getsize(path) > MAX_IMPORT_BYTES:
                return False
            with open(path, 'r', encoding='utf-8') as fh:
                data = json.load(fh)
        except (OSError, ValueError, TypeError):
            return False
        if not isinstance(data, dict) or data.get('v') != VERSION:
            return False
        return self.replace(data.get('entries'))

    def to_text(self):
        if not self._entries:
            return '🕘 Tidslinjen är tom.'
        lines = ['🕘 SESSION TIMELINE — lokal, redacterad', '']
        for number, item in enumerate(self._entries, 1):
            row = f"{number:>3}. {_stamp(item['ts'])}  {item['label']}"
            if item['detail']:
                row += f"  — {item['detail']}"
            lines.append(redact(row))
        lines.extend(('', 'VANLIGASTE ÅTGÄRDER:'))
        for label, count in self.summary():
            lines.append(f'  {count:>3}× {redact(label)}')
        return '\n'.join(lines)

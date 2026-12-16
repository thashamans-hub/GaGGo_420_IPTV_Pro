"""Command Registry + Palette 2.0 data model for GaGGo 420 IPTV Pro (V12).

One registry is the single source of truth for:

* the command palette (labels, aliases, categories and shortcut badges);
* the generated "all commands" section of the built-in help;
* source-level smoke checks (every command has an id, a label and a callable).

The module is deliberately GUI-free and dependency-free so it can be tested
without Qt.  Ranking delegates to the app's existing :mod:`fuzzy` helper when
available and falls back to a small, deterministic substring scorer otherwise.
"""
from collections import OrderedDict

try:
    import fuzzy
except Exception:  # pragma: no cover - standalone use
    fuzzy = None


class Command:
    """One palette entry. ``keywords`` are aliases, never secret material.

    V15: ``binding`` is the executable key sequence (empty for palette-only or
    raw handlers) and ``kind`` says how it is handled: ``shortcut`` (installed
    from this registry), ``raw`` (single keys handled in ``keyPressEvent``) or
    ``chord`` (two-key sequence). The displayed badge is derived from the
    binding whenever one exists, so help and runtime can no longer drift.
    """

    __slots__ = ('id', 'label', 'action', 'category', 'keywords', 'shortcut',
                 'binding', 'kind')

    def __init__(self, id, label, action, category='Övrigt', keywords=(),
                 shortcut='', binding='', kind=''):
        self.id = str(id or '').strip()
        self.label = str(label or '').strip()
        self.action = action
        self.category = str(category or 'Övrigt').strip()
        self.keywords = tuple(str(k).strip().lower() for k in (keywords or ())
                              if str(k or '').strip())
        self.binding = str(binding or '').strip()
        self.shortcut = str(shortcut or '').strip() or self.binding
        self.kind = str(kind or '').strip() or (
            'shortcut' if self.binding else 'palette')

    @property
    def search_text(self):
        return ' '.join([self.label, self.category, self.shortcut,
                         *self.keywords]).casefold()

    def display(self):
        badge = f'  [{self.shortcut}]' if self.shortcut else ''
        return f'{self.label} — {self.category}{badge}'

    def __repr__(self):  # pragma: no cover - debugging only
        return f'<Command {self.id!r} {self.label!r}>'


class Registry:
    """Ordered, id-unique collection of commands."""

    def __init__(self):
        self._commands = OrderedDict()
        self._usage = {}

    def register(self, id, label, action, category='Övrigt', keywords=(),
                 shortcut='', binding='', kind=''):
        cmd = Command(id, label, action, category, keywords, shortcut,
                      binding, kind)
        if not cmd.id or not cmd.label or not callable(cmd.action):
            return False
        if cmd.id in self._commands:
            return False
        self._commands[cmd.id] = cmd
        return True

    def add_many(self, rows):
        """Register rows with 6–8 fields; older six-tuples stay valid."""
        for row in (rows or []):
            try:
                self.register(*row)
            except TypeError:
                continue
        return self

    def shortcuts(self):
        """V15: commands with an executable ``QKeySequence`` binding."""
        return [cmd for cmd in self.all() if cmd.binding and cmd.kind == 'shortcut']

    def shortcut_text(self):
        """V15: generated runtime shortcut legend (one source of truth)."""
        lines = []
        for cmd in self.shortcuts():
            lines.append(f'   • {cmd.binding:<16} {cmd.label}')
        for cmd in self.all():
            if cmd.kind == 'raw' and cmd.shortcut:
                lines.append(f'   • {cmd.shortcut:<16} {cmd.label}')
        return '\n'.join(lines)

    def all(self):
        return list(self._commands.values())

    def get(self, id):
        return self._commands.get(str(id or ''))

    def categories(self):
        seen = []
        for cmd in self._commands.values():
            if cmd.category not in seen:
                seen.append(cmd.category)
        return sorted(seen)

    def by_category(self):
        grouped = OrderedDict()
        for cmd in self._commands.values():
            grouped.setdefault(cmd.category, []).append(cmd)
        return grouped

    def __init_usage(self):
        if not hasattr(self, '_usage'):
            self._usage = {}

    def note_use(self, command_id):
        """V13: remember frequency locally so favourites float to the top."""
        self.__init_usage()
        key = str(command_id or '')
        if key in self._commands:
            self._usage[key] = min(999, int(self._usage.get(key, 0)) + 1)

    def usage(self):
        self.__init_usage()
        return dict(self._usage)

    def load_usage(self, values):
        self.__init_usage()
        for key, value in dict(values or {}).items():
            if str(key) in self._commands:
                try:
                    self._usage[str(key)] = max(0, min(999, int(value)))
                except (TypeError, ValueError):
                    pass
        return self

    def _rank(self, query, limit, recent_ids):
        commands = self.all()
        q = str(query or '').strip()
        if not q:
            return sorted(commands, key=lambda c: (
                -int(self.usage().get(c.id, 0)),
                recent_ids.index(c.id) if c.id in recent_ids else 10**6,
                c.label.casefold()))[:limit]
        tokens = q.casefold().split()
        usage = self.usage()
        if fuzzy is not None:
            try:
                # Search each token's alias-augmented text, then merge by best
                # rank. Recency and frequency get small deterministic boosts.
                found = OrderedDict()
                for token in tokens or [q.casefold()]:
                    ranked = fuzzy.rank(token, commands, key=lambda c: c.search_text)
                    for index, cmd in enumerate(ranked):
                        bonus = (20 - recent_ids.index(cmd.id)
                                 if cmd.id in recent_ids else 0)
                        strength = index - bonus - min(6, int(usage.get(cmd.id, 0)) // 3)
                        if cmd.id not in found or strength < found[cmd.id]:
                            found[cmd.id] = strength
                ordered = sorted(found, key=lambda key: (found[key], key))
                return [self._commands[key] for key in ordered[:limit]]
            except Exception:
                pass
        scored = []
        for cmd in commands:
            text = cmd.search_text
            score = sum(3 if t in cmd.label.casefold() else
                        1 if t in text else 0 for t in tokens)
            if score:
                if cmd.id in recent_ids:
                    score += max(1, 12 - recent_ids.index(cmd.id))
                score += min(6, int(usage.get(cmd.id, 0)) // 3)
                scored.append((-score, cmd))
        scored.sort(key=lambda pair: (pair[0], pair[1].label.casefold()))
        return [cmd for _neg, cmd in scored[:limit]]

    def search(self, query='', limit=80, recent=None, context=''):
        """Rank by query, recency and frequency, then append context matches.

        ``context`` is optional (e.g. the active tab label). It never outranks
        an explicit query hit; it only fills the remaining slots, which makes
        the palette feel predictive without hiding what the user typed.
        """
        limit = max(0, int(limit))
        recent_ids = [str(x) for x in (recent or [])]
        ordered = self._rank(query, limit, recent_ids)
        seen = {cmd.id for cmd in ordered}
        context_text = str(context or '').strip()
        if context_text and len(ordered) < limit:
            for cmd in self._rank(context_text, limit, recent_ids):
                if cmd.id not in seen:
                    ordered.append(cmd)
                    seen.add(cmd.id)
                    if len(ordered) >= limit:
                        break
        return ordered

    def help_text(self, max_per_category=24):
        """Plain text grouped by category — safe to paste into a QTextEdit."""
        lines = []
        for category, commands in self.by_category().items():
            lines.append(f'▌ {category}')
            for cmd in commands[:max(0, int(max_per_category))]:
                badge = f'  [{cmd.shortcut}]' if cmd.shortcut else ''
                lines.append(f'   • {cmd.label}{badge}')
            if len(commands) > max_per_category:
                lines.append(f'   … +{len(commands) - max_per_category} fler i ⌘-paletten')
        return '\n'.join(lines)

"""Small, dependency-free undo/redo stack for local actions (V5 → V19).

Each entry is (label, undo callable, redo callable). The GUI pushes a reversible
closure before performing an action; Ctrl+Z pops and runs the undo closure.
V13 added a redo stack, and V19 lets callers supply a *different* redo closure:
GUI closures capture the state before the action, so re-running the same undo
closure created duplicates or silently did nothing. When no redo closure is
given, the undo closure remains the legacy default, so older callers and tests
keep their original behaviour.
"""
import threading

MAX_ENTRIES = 30


class UndoManager:
    def __init__(self, max_entries=MAX_ENTRIES):
        self.max_entries = int(max_entries)
        self._entries = []
        self._redo = []
        self._lock = threading.RLock()

    def push(self, label, action, redo_action=None):
        """Record a reversible action. A fresh action clears the redo stack.

        ``redo_action`` is optional; pass it whenever re-applying the undo
        closure is not the same operation (V19).
        """
        if not callable(action):
            return False
        redo = redo_action if callable(redo_action) else action
        with self._lock:
            self._entries.append((str(label or 'Åtgärd'), action, redo))
            if len(self._entries) > self.max_entries:
                self._entries.pop(0)
            self._redo.clear()
        return True

    def can_undo(self):
        with self._lock:
            return bool(self._entries)

    def can_redo(self):
        with self._lock:
            return bool(self._redo)

    def peek(self):
        with self._lock:
            return self._entries[-1][0] if self._entries else ''

    def peek_redo(self):
        with self._lock:
            return self._redo[-1][0] if self._redo else ''

    def labels(self, limit=10):
        with self._lock:
            return [label for label, _undo, _redo in self._entries[-limit:]]

    def redo_labels(self, limit=10):
        with self._lock:
            return [label for label, _undo, _redo in self._redo[-limit:]]

    def entries(self):
        """Return a snapshot of undo history, oldest first."""
        with self._lock:
            return [(index + 1, label)
                    for index, (label, _undo, _redo) in enumerate(self._entries)]

    def undo(self):
        """Execute the most recent undo closure, then move it to redo.

        V13: the action runs BEFORE the stacks change. V19: an action that
        explicitly returns False is also a failure and keeps its entry.
        """
        with self._lock:
            if not self._entries:
                return False, ''
            label, action, redo = self._entries[-1]
        try:
            result = action()
        except Exception:
            return False, label
        if result is False:
            return False, label
        moved = False
        with self._lock:
            if self._entries and self._entries[-1][1] is action:
                self._entries.pop()
                self._redo.append((label, action, redo))
                if len(self._redo) > self.max_entries:
                    self._redo.pop(0)
                moved = True
        # V21: truthful feedback — if a concurrent push replaced the entry the
        # undo ran on, the stack did not change and we must not claim success.
        return moved, label

    def redo(self):
        """Apply the dedicated redo closure with the same safe ordering."""
        with self._lock:
            if not self._redo:
                return False, ''
            label, action, redo = self._redo[-1]
        try:
            result = redo()
        except Exception:
            return False, label
        if result is False:
            return False, label
        moved = False
        with self._lock:
            if self._redo and self._redo[-1][1] is action:
                self._redo.pop()
                self._entries.append((label, action, redo))
                if len(self._entries) > self.max_entries:
                    self._entries.pop(0)
                moved = True
        # V21: same truthful contract as undo().
        return moved, label

    def undo_to(self, target_remaining=0):
        """V20: unwind until at most ``target_remaining`` entries remain.

        Returns ``(changed, failed)``. Any closure that reports failure stops
        the unwinding immediately and marks the result failed, so a partially
        undone state is never reported as a completed time-travel action.
        """
        with self._lock:
            depth = len(self._entries)
        target = max(0, min(int(target_remaining or 0), depth))
        changed = 0
        while True:
            with self._lock:
                current = len(self._entries)
            if current <= target:
                break
            done, _label = self.undo()
            if not done:
                return changed, True
            changed += 1
            with self._lock:
                if len(self._entries) >= current:
                    # A concurrent push kept the depth from shrinking.
                    return changed, True
        return changed, False

    def clear(self):
        with self._lock:
            self._entries.clear()
            self._redo.clear()


DEFAULT = UndoManager()

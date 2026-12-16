"""Themed, non-blocking toast notifications for the GaGGo 420 Pro shell."""
import time

from PyQt5.QtCore import Qt, QTimer, QPropertyAnimation, QEasingCurve
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (QWidget, QLabel, QHBoxLayout, QFrame,
                             QGraphicsDropShadowEffect, QPushButton)

import safe_io
import theme


ACCENTS = {
    'info': 'primary',
    'ok': 'light',
    'warn': 'amber',
    'error': 'purple',
}


class Toast(QWidget):
    """A single frameless notification card that fades in and out."""

    def __init__(self, host, message, kind='info', duration=3200,
                 action_label='', action=None):
        super().__init__(host, Qt.Tool | Qt.FramelessWindowHint)
        self.host = host
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowOpacity(0.0)
        self._closed = False
        # V19: keep the auto-dismiss timer and the undo callback reachable so
        # shutdown() can stop them before the host window disappears.
        self._action = action if callable(action) else None
        self._action_button = None
        self._dismiss_timer = None

        c = theme.palette()
        accent = c.get(ACCENTS.get(kind, 'info'), c['light'])
        icon = {'info': '🌿', 'ok': '✅', 'warn': '⚠️', 'error': '🛑'}.get(kind, '🌿')

        self.setStyleSheet(
            f'QFrame#ToastCard {{ background-color: {c["panel"]}; '
            f'border: 1px solid {accent}; border-left: 4px solid {accent}; '
            f'border-radius: 12px; }}'
            f'QLabel {{ color: {c["text"]}; font-size: 12px; font-weight: 700; '
            f'background: transparent; }}'
            f'QLabel#ToastIcon {{ color: {accent}; font-size: 16px; }}'
        )

        card = QFrame(self)
        card.setObjectName('ToastCard')
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(18)
        shadow.setColor(QColor(0, 0, 0, 180))
        shadow.setOffset(0, 3)
        card.setGraphicsEffect(shadow)

        lay = QHBoxLayout(card)
        lay.setContentsMargins(12, 9, 14, 9)
        lay.setSpacing(9)
        ic = QLabel(icon)
        ic.setObjectName('ToastIcon')
        txt = QLabel(str(message))
        txt.setWordWrap(True)
        txt.setMaximumWidth(420)
        lay.addWidget(ic)
        lay.addWidget(txt, 1)
        if action_label and callable(action):
            btn = QPushButton(action_label)
            btn.setObjectName('ToastAction')
            btn.setStyleSheet(
                f'QPushButton#ToastAction {{ background: {accent}; color: {c["bg"]}; '
                'border: none; border-radius: 8px; padding: 5px 10px; '
                'font-size: 11px; font-weight: 900; }')
            self._action_button = btn
            btn.clicked.connect(lambda: (self._action and self._action(),
                                         self.dismiss()))
            lay.addWidget(btn)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)
        outer.addWidget(card)
        self.adjustSize()

        self._anim = QPropertyAnimation(self, b'windowOpacity', self)
        self._anim.setEasingCurve(QEasingCurve.InOutQuad)
        self._anim.setDuration(240)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()
        # V19: an owned single-shot timer can be stopped on close; the former
        # QTimer.singleShot() kept a bound method alive after deleteLater().
        self._dismiss_timer = QTimer(self)
        self._dismiss_timer.setSingleShot(True)
        self._dismiss_timer.timeout.connect(self.dismiss)
        self._dismiss_timer.start(max(900, int(duration)))

    def closeEvent(self, event):
        """V19: never let a fade animation or timer outlive the toast."""
        timer = getattr(self, '_dismiss_timer', None)
        if timer is not None:
            timer.stop()
        anim = getattr(self, '_anim', None)
        if anim is not None:
            try:
                anim.stop()
            except Exception:
                pass
        self._closed = True
        super().closeEvent(event)

    def place(self, index):
        """Stack toasts upward from the host window's bottom-right corner."""
        host = self.host
        geo = host.geometry()
        x = geo.right() - self.width() - 22
        y = geo.bottom() - 28 - (index + 1) * (self.height() + 8)
        self.move(max(geo.left(), x), max(geo.top(), y))

    def dismiss(self):
        if self._closed:
            return
        timer = getattr(self, '_dismiss_timer', None)
        if timer is not None:
            timer.stop()
        self._closed = True
        try:
            self._anim.stop()
            self._anim.setStartValue(self.windowOpacity())
            self._anim.setEndValue(0.0)
            self._anim.finished.connect(self._finish)
            self._anim.start()
        except Exception:
            self._finish()

    def _finish(self):
        manager = getattr(self.host, '_toast_manager', None)
        if manager:
            manager._remove(self)
        self.close()
        self.deleteLater()


class ToastManager:
    """Owns the toast list so new messages never overwrite each other."""

    DEDUP_WINDOW = 2.0

    def __init__(self, host):
        self.host = host
        self._items = []
        self._recent = {}

    def show(self, message, kind='info', duration=3200,
             action_label='', action=None):
        # V20: the single redaction boundary also covers toast text/buttons.
        # Double redaction (if a caller already redacted) is harmless.
        message = safe_io.redact(message)
        action_label = safe_io.redact(action_label)
        try:
            # V8: coalesce identical messages so a chatty watchdog cannot spam
            # the corner of the screen. Action toasts are always shown.
            if not action:
                key = (str(message), str(kind))
                now = time.monotonic()
                last = self._recent.get(key, 0.0)
                if now - last < self.DEDUP_WINDOW:
                    return None
                self._recent[key] = now
                if len(self._recent) > 200:
                    cutoff = now - self.DEDUP_WINDOW
                    self._recent = {k: v for k, v in self._recent.items() if v >= cutoff}
            # V21: remove the displaced toast from the managed list directly.
            # Waiting for the 240 ms fade left the same object selectable by
            # the next burst, so action toasts could grow without a bound.
            while len(self._items) >= 5:
                oldest = self._items.pop(0)
                oldest.dismiss()
                anim = getattr(oldest, '_anim', None)
                if anim is not None:
                    try:
                        anim.stop()
                    except Exception:
                        pass
                    oldest._anim = None
                oldest._finish()
            toast = Toast(self.host, message, kind, duration,
                          action_label=action_label, action=action)
            self._items.append(toast)
            self._reposition()
            toast.show()
            return toast
        except Exception:
            return None

    info = lambda self, m, d=3200: self.show(m, 'info', d)
    ok = lambda self, m, d=3200: self.show(m, 'ok', d)
    warn = lambda self, m, d=3600: self.show(m, 'warn', d)
    error = lambda self, m, d=4200: self.show(m, 'error', d)

    def show_undo(self, message, action, label='↩ Ångra', duration=6000):
        """Toast with a clickable Undo button."""
        return self.show(message, 'info', duration,
                         action_label=label, action=action)

    def shutdown(self):
        """V19: stop every toast timer/callback during main-window shutdown."""
        items = list(self._items)
        self._items = []
        self._recent = {}
        for toast in items:
            try:
                toast._action = None
                button = getattr(toast, '_action_button', None)
                if button is not None:
                    try:
                        button.disconnect()
                    except Exception:
                        pass
                timer = getattr(toast, '_dismiss_timer', None)
                if timer is not None:
                    timer.stop()
                toast._closed = True
                anim = getattr(toast, '_anim', None)
                if anim is not None:
                    try:
                        anim.stop()
                    except Exception:
                        pass
                toast.close()
                toast.deleteLater()
            except Exception:
                pass

    def _remove(self, toast):
        if toast in self._items:
            self._items.remove(toast)
        self._reposition()

    def _reposition(self):
        for index, toast in enumerate(self._items):
            try:
                toast.place(index)
            except Exception:
                pass

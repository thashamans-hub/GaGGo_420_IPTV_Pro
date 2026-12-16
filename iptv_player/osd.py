"""Transient on-screen display over the video surface (V6)."""
from PyQt5.QtCore import Qt, QTimer, QPoint
from PyQt5.QtWidgets import QWidget, QLabel, QVBoxLayout, QFrame


class OSDOverlay(QWidget):
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowOpacity(0.0)
        card = QFrame(self)
        card.setObjectName('GlassPanel')
        card.setStyleSheet(
            'QFrame#GlassPanel { background: rgba(4,18,10,225); '
            'border: 1px solid #22c55e; border-radius: 12px; }')
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 9, 14, 9)
        self.label = QLabel('')
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setStyleSheet('color:#dcfce7;font-size:16px;font-weight:900;')
        lay.addWidget(self.label)
        self.sub = QLabel('')
        self.sub.setAlignment(Qt.AlignCenter)
        self.sub.setStyleSheet('color:#86efac;font-size:11px;')
        lay.addWidget(self.sub)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self._anchor = None

    def show_message(self, text, sub='', anchor=None, duration=1900):
        self.label.setText(str(text or '')[:90])
        self.sub.setText(str(sub or '')[:120])
        self._anchor = anchor
        if anchor is not None and anchor.isVisible():
            pos = anchor.mapToGlobal(QPoint(0, 0))
            w = min(460, max(230, anchor.width() // 2))
            self.setGeometry(pos.x() + (anchor.width() - w) // 2,
                             pos.y() + 28, w, 84)
        else:
            self.adjustSize()
        self.show()
        self.raise_()
        self.setWindowOpacity(1.0)
        self._timer.start(max(400, int(duration)))

    def hide_now(self):
        self._timer.stop()
        self.hide()

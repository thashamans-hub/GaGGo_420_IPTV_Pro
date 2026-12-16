"""Draggable always-on-top mini player control pod (V6).

It mirrors the real player and emits the same action strings as Ambient; it
never opens a second stream or duplicates VLC state.
"""
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import (QWidget, QLabel, QPushButton, QHBoxLayout,
                             QVBoxLayout, QProgressBar, QFrame)


class MiniPlayer(QWidget):
    action = pyqtSignal(str)

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setWindowTitle('GaGGo Mini Player')
        self.setFixedSize(420, 158)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self._drag_origin = None
        self._progress = 0

        card = QFrame(self)
        card.setObjectName('GlassPanel')
        card.setGeometry(0, 0, 420, 158)
        card.setStyleSheet(
            'QFrame#GlassPanel { background: qlineargradient(x1:0,y1:0,x2:1,y2:1,'
            'stop:0 #04120a, stop:0.55 #0d2b18, stop:1 #241038); '
            'border: 1px solid #22c55e; border-radius: 14px; }')
        root = QVBoxLayout(card)
        root.setContentsMargins(10, 7, 10, 8)
        root.setSpacing(4)

        head = QHBoxLayout()
        self.title = QLabel('🦎 GaGGo 420')
        self.title.setStyleSheet('color:#4ade80;font-size:13px;font-weight:900;')
        head.addWidget(self.title, 1)
        self.rec = QLabel('')
        self.rec.setStyleSheet('color:#f87171;font-size:11px;font-weight:900;')
        head.addWidget(self.rec)
        close = QPushButton('✕')
        close.setFixedWidth(26)
        close.setStyleSheet(
            'QPushButton{background:#0b1910;color:#86efac;border:1px solid #14532d;'
            'border-radius:7px;padding:2px;}')
        close.clicked.connect(self.hide)
        head.addWidget(close)
        root.addLayout(head)

        self.meta = QLabel('⏸ Inget spelas')
        self.meta.setStyleSheet('color:#a7f3d0;font-size:11px;')
        self.meta.setWordWrap(True)
        root.addWidget(self.meta)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setFixedHeight(5)
        self.bar.setTextVisible(False)
        self.bar.setStyleSheet(
            'QProgressBar{border:none;background:#0b1910;border-radius:3px;}'
            'QProgressBar::chunk{background:#22c55e;border-radius:3px;}')
        root.addWidget(self.bar)

        row = QHBoxLayout()
        for label, action, style in (
            ('⏮', 'prev', ''),
            ('⏯', 'playpause', 'color:#03150a;background:#22c55e;'),
            ('⏭', 'next', ''),
            ('⏺', 'record', 'color:#fff;background:#991b1b;border-color:#f87171;'),
            ('🔉', 'voldown', ''),
            ('🔊', 'volup', ''),
            ('🔇', 'mute', ''),
        ):
            b = QPushButton(label)
            b.setFixedHeight(25)
            b.setStyleSheet(
                'QPushButton{background:#112619;color:#dcfce7;border:1px solid #22c55e;'
                'border-radius:7px;font-size:12px;font-weight:bold;' + style + '}')
            b.clicked.connect(lambda _checked=False, a=action: self.action.emit(a))
            row.addWidget(b)
        root.addLayout(row)

    # ---- dragging on the whole pod ----
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_origin = event.globalPos() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if self._drag_origin is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPos() - self._drag_origin)
            event.accept()

    def mouseReleaseEvent(self, event):
        self._drag_origin = None

    def set_info(self, title='', meta='', progress=0, recording=False):
        self.title.setText(str(title or '🦎 GaGGo 420')[:60])
        self.meta.setText(str(meta or '⏸ Inget spelas')[:140])
        self._progress = max(0, min(100, int(progress or 0)))
        self.bar.setValue(self._progress)
        self.rec.setText('⏺ REC' if recording else '')

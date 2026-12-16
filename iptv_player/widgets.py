"""Pro UI widgets for GaGGo 420 IPTV Pro: equalizer, ON AIR strip and charts."""
import math

from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QPainter, QPen, QBrush
from PyQt5.QtWidgets import QWidget, QLabel, QPushButton, QHBoxLayout, QFrame

import theme


class Equalizer(QWidget):
    """Small animated spectrum that pulses while media is playing."""

    def __init__(self, parent=None, bars=7, width=64, height=22):
        super().__init__(parent)
        self._bars = bars
        self.setFixedSize(width, height)
        self._phase = 0
        self._active = False
        self._timer = QTimer(self)
        self._timer.setInterval(90)
        self._timer.timeout.connect(self._tick)

    def set_active(self, active):
        self._active = bool(active)
        if self._active:
            self._timer.start()
        else:
            self._timer.stop()
            self.update()

    def _tick(self):
        self._phase = (self._phase + 1) % 360
        self.update()

    def paintEvent(self, event):
        c = theme.palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        w = self.width() / self._bars
        for i in range(self._bars):
            if self._active:
                wave = abs(math.sin(math.radians(self._phase + i * 37)))
                h = max(3.0, (0.25 + 0.75 * wave) * self.height())
            else:
                h = 3.0
            x = i * w + 1
            y = self.height() - h
            color = QColor(c['light'] if self._active else c['dim'])
            painter.setBrush(QBrush(color))
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(int(x), int(y), int(max(2, w - 2)), int(h), 2, 2)
        painter.end()


class OnAirBar(QFrame):
    """Cinematic now-playing strip shown above the video surface."""

    refresh_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('OnAirBar')
        self.setFixedHeight(52)
        self._dot_phase = 0
        self._playing = False

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 5, 12, 5)
        lay.setSpacing(10)

        self.dot = QLabel('●')
        self.dot.setFixedWidth(14)
        lay.addWidget(self.dot)

        self.title = QLabel('🦎 GaGGo 420 Studio  •  redo att streama')
        self.title.setObjectName('OnAirTitle')
        lay.addWidget(self.title, 1)

        self.meta = QLabel('')
        self.meta.setObjectName('OnAirMeta')
        self.meta.setMaximumWidth(560)
        lay.addWidget(self.meta, 2)

        self.eq = Equalizer(self)
        lay.addWidget(self.eq)

        self.btn_refresh = QPushButton('↻')
        self.btn_refresh.setToolTip('Hämta EPG på nytt')
        self.btn_refresh.setFixedWidth(30)
        self.btn_refresh.clicked.connect(self.refresh_requested.emit)
        lay.addWidget(self.btn_refresh)

        self._pulse = QTimer(self)
        self._pulse.setInterval(700)
        self._pulse.timeout.connect(self._pulse_dot)
        self._pulse.start()

        self.retheme()
        self.set_playing(False)

    def _pulse_dot(self):
        c = theme.palette()
        if not self._playing:
            self.dot.setStyleSheet(f'color: {c["dim"]}; font-size: 16px; font-weight: 900;')
            return
        self._dot_phase = (self._dot_phase + 1) % 2
        self.dot.setStyleSheet(
            f'color: {c["purple"] if self._dot_phase else c["light"]}; '
            f'font-size: 16px; font-weight: 900;'
        )

    def set_info(self, title='', meta=''):
        self.title.setText(title or '🦎 GaGGo 420 Studio  •  redo att streama')
        self.meta.setText(meta or '')

    def set_playing(self, playing):
        self._playing = bool(playing)
        self.eq.set_active(self._playing)
        self._pulse_dot()

    def stop(self):
        """V13: stop the always-on pulse and equaliser during shutdown."""
        try:
            self._pulse.stop()
        except Exception:
            pass
        try:
            self.eq.set_active(False)
        except Exception:
            pass

    def retheme(self):
        c = theme.palette()
        self.setStyleSheet(
            f'QFrame#OnAirBar {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, '
            f'stop:0 {c["panel"]}, stop:0.6 {c["panel_alt"]}, stop:1 {c["purple_dark"]}); '
            f'border: 1px solid {c["border"]}; border-radius: 12px; }}'
            f'QLabel#OnAirTitle {{ color: {c["light"]}; font-size: 14px; font-weight: 900; '
            f'background: transparent; }}'
            f'QLabel#OnAirMeta {{ color: {c["dim"]}; font-size: 11px; font-weight: 700; '
            f'background: transparent; }}'
            f'QPushButton {{ background-color: {c["panel_alt"]}; color: {c["light"]}; '
            f'border: 1px solid {c["border"]}; border-radius: 8px; font-weight: 900; }}'
        )


class StatChart(QWidget):
    """Simple horizontal bar chart painted from a list of (label, value, max)."""

    def __init__(self, parent=None, row_height=28):
        super().__init__(parent)
        self._rows = []
        self._row_height = row_height
        self.setMinimumHeight(row_height)

    def set_data(self, rows):
        self._rows = list(rows or [])
        self.setMinimumHeight(max(1, len(self._rows)) * self._row_height + 8)
        self.updateGeometry()
        self.update()

    def paintEvent(self, event):
        c = theme.palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        font = painter.font()
        font.setPointSize(9)
        font.setBold(True)
        painter.setFont(font)

        bar_colors = [c['light'], c['primary'], c['lime'], c['amber'], c['purple']]
        for i, row in enumerate(self._rows):
            if len(row) < 2:
                continue
            label, value = row[0], row[1]
            maxval = row[2] if len(row) > 2 else None
            y = i * self._row_height
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(QColor(c['panel_alt'])))
            painter.drawRoundedRect(0, y + 4, self.width(), 16, 8, 8)

            ratio = 0.0
            try:
                if maxval and float(maxval) > 0:
                    ratio = min(1.0, float(value) / float(maxval))
                elif maxval is None:
                    ratio = min(1.0, float(value) / 100.0)
            except (TypeError, ValueError):
                ratio = 0.0
            if ratio > 0:
                color = QColor(bar_colors[i % len(bar_colors)])
                painter.setBrush(QBrush(color))
                painter.drawRoundedRect(0, y + 4, max(6, int(self.width() * ratio)), 16, 8, 8)

            painter.setPen(QColor(c['text']))
            painter.drawText(8, y + 16, f'{label}')
            text = f'{value:g}' if isinstance(value, float) else str(value)
            painter.drawText(self.width() - 60, y + 16, text)

        painter.end()

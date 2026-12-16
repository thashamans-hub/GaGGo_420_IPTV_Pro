"""Ambient Now Playing overlay — theGaGGo 420 chill-mode showpiece.

A frameless, themed canvas with a large animated equalizer, clock, EPG
progress and transport controls.  It never replaces the real player: it only
emits action strings that the main window handles.
"""
import math
import os
from datetime import datetime

try:
    from PIL import Image
except Exception:  # Pillow is optional — ambient simply skips colour sampling.
    Image = None

from PyQt5.QtCore import Qt, QTimer, QPropertyAnimation, QEasingCurve, pyqtSignal
from PyQt5.QtGui import (QColor, QPainter, QLinearGradient, QRadialGradient,
                         QFont, QPixmap)
from PyQt5.QtWidgets import (QWidget, QLabel, QPushButton, QHBoxLayout, QVBoxLayout,
                             QProgressBar, QGraphicsDropShadowEffect, QGraphicsOpacityEffect)

import theme
from widgets import Equalizer


class AmbientOverlay(QWidget):
    action = pyqtSignal(str)

    def __init__(self, host):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.host = host
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowOpacity(0.0)
        self._visible = False
        self._phase = 0
        self._playing = False
        self._initial = '🦎'
        self._backdrop_path = ''
        self._accent = None  # V6: sampled from a LOCAL logo/poster only.

        # V4: crossfading backdrop image + oversized channel initial.
        self.backdrop = QLabel(self)
        self.backdrop.setScaledContents(True)
        self.backdrop.setAlignment(Qt.AlignCenter)
        self._bd_effect = QGraphicsOpacityEffect(self.backdrop)
        self._bd_effect.setOpacity(0.0)
        self.backdrop.setGraphicsEffect(self._bd_effect)
        self._bd_anim = QPropertyAnimation(self._bd_effect, b'opacity', self)
        self._bd_anim.setDuration(650)
        self._bd_anim.setEasingCurve(QEasingCurve.InOutQuad)
        self._bd_out = QPropertyAnimation(self._bd_effect, b'opacity', self)
        self._bd_out.setDuration(300)
        self._bd_out.finished.connect(self._finish_backdrop_swap)
        self._pending_pixmap = None

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 22)
        root.setSpacing(10)

        top = QHBoxLayout()
        self.badge = QLabel('🦎  GAGGO 420  •  AMBIENT MODE')
        self.badge.setObjectName('AmbBadge')
        self.clock = QLabel('')
        self.clock.setObjectName('AmbClock')
        self.btn_close = QPushButton('✕  Stäng (Esc)')
        self.btn_close.setObjectName('AmbClose')
        self.btn_close.clicked.connect(self.hide_overlay)
        top.addWidget(self.badge, 1)
        top.addWidget(self.clock, 0, Qt.AlignRight)
        top.addWidget(self.btn_close, 0, Qt.AlignRight)
        root.addLayout(top)

        root.addStretch(1)

        self.eq = Equalizer(self, bars=48, width=720, height=190)
        self.eq.setFixedHeight(190)
        eq_row = QHBoxLayout()
        eq_row.addStretch(1)
        eq_row.addWidget(self.eq, 0, Qt.AlignCenter)
        eq_row.addStretch(1)
        root.addLayout(eq_row)

        self.title = QLabel('🦎 Redo att streama')
        self.title.setObjectName('AmbTitle')
        self.title.setAlignment(Qt.AlignCenter)
        root.addWidget(self.title)

        self.meta = QLabel('')
        self.meta.setObjectName('AmbMeta')
        self.meta.setAlignment(Qt.AlignCenter)
        root.addWidget(self.meta)

        self.progress = QProgressBar()
        self.progress.setFixedHeight(6)
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        root.addWidget(self.progress)

        root.addStretch(1)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        for label, cmd, obj in (
            ('⏮', 'prev', 'AmbBtn'),
            ('⏯', 'playpause', 'AmbBtnPrimary'),
            ('⏭', 'next', 'AmbBtn'),
            ('⏺', 'record', 'AmbBtnRec'),
            ('📸', 'snapshot', 'AmbBtn'),
            ('🎲', 'roulette', 'AmbBtnPurple'),
        ):
            btn = QPushButton(label)
            btn.setObjectName(obj)
            btn.setFixedSize(54, 44)
            btn.clicked.connect(lambda _, c=cmd: self.action.emit(c))
            controls.addWidget(btn)
        controls.addStretch(1)
        vol = QPushButton('🔊 Volym')
        vol.setObjectName('AmbBtn')
        vol.clicked.connect(lambda: self.action.emit('volup'))
        controls.addWidget(vol)
        root.addLayout(controls)

        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._tick_clock)
        self._clock_timer.start(1000)
        self._tick_clock()
        self._anim = QPropertyAnimation(self, b'windowOpacity', self)
        self._anim.setEasingCurve(QEasingCurve.InOutQuad)
        self._anim.setDuration(320)
        self.retheme()

    # ------------------------------------------------------------- painting
    def paintEvent(self, event):
        c = theme.palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        grad = QLinearGradient(0, 0, self.width(), self.height())
        grad.setColorAt(0.0, QColor(c['bg']))
        grad.setColorAt(0.45, QColor(c['panel_alt']))
        grad.setColorAt(1.0, QColor(c['purple_dark']))
        painter.fillRect(self.rect(), grad)

        # Soft moving glows for a calm, cinematic feel.
        t = self._phase / 60.0
        for cx, cy, color_key in (
            (0.18 + 0.05 * math.sin(t), 0.2, 'primary'),
            (0.82 + 0.04 * math.cos(t * 0.8), 0.75, 'purple'),
        ):
            radius = max(self.width(), self.height()) * 0.5
            glow = QRadialGradient(self.width() * cx, self.height() * cy, radius)
            accent = self._accent if (self._accent is not None and color_key == 'primary') \
                else QColor(c[color_key])
            glow.setColorAt(0.0, accent)
            glow.setColorAt(1.0, QColor(c['bg']))
            painter.setOpacity(0.16)
            painter.fillRect(self.rect(), glow)
            painter.setOpacity(1.0)
        # V4: oversized translucent channel initial behind the equalizer.
        if self._initial:
            painter.setOpacity(0.055)
            font = QFont('Segoe UI', 1)
            font.setPixelSize(max(120, self.height() // 2))
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor(c['light']))
            painter.drawText(self.rect(), Qt.AlignCenter, self._initial)
            painter.setOpacity(1.0)
        painter.end()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.backdrop.setGeometry(self.rect())

    def set_accent_from_image(self, path):
        """Sample a dominant vivid colour from a LOCAL image. No URL fetching."""
        if Image is None or not path or not os.path.isfile(str(path)):
            self._accent = None
            return None
        try:
            with Image.open(str(path)) as img:
                img = img.convert('RGB').resize((32, 32))
                best = None
                best_score = -1.0
                for r, g, b in img.getdata():
                    mx, mn = max(r, g, b), min(r, g, b)
                    sat = mx - mn
                    if mx < 45 or sat < 24:
                        continue
                    score = sat + mx * 0.12
                    if score > best_score:
                        best_score, best = score, (r, g, b)
                self._accent = QColor(*best) if best else None
                if self._accent is not None:
                    self._accent.setAlpha(255)
                self.update()
                return self._accent
        except Exception:
            self._accent = None
            return None

    def set_backdrop(self, path):
        """Crossfade to a local image (poster/logo). Never fetches URLs."""
        path = str(path or '')
        if not path or path == self._backdrop_path:
            return
        try:
            pm = QPixmap(path)
        except Exception:
            return
        if pm.isNull():
            return
        self._backdrop_path = path
        self._pending_pixmap = pm
        if self._bd_effect.opacity() > 0.01:
            self._bd_out.stop()
            self._bd_out.setStartValue(self._bd_effect.opacity())
            self._bd_out.setEndValue(0.0)
            self._bd_out.start()
        else:
            self._finish_backdrop_swap()

    def _finish_backdrop_swap(self):
        pm = self._pending_pixmap
        if pm is None:
            return
        self._pending_pixmap = None
        try:
            scaled = pm.scaled(self.size(), Qt.KeepAspectRatioByExpanding,
                               Qt.SmoothTransformation)
            self.backdrop.setPixmap(scaled)
        except Exception:
            return
        self._bd_anim.stop()
        self._bd_anim.setStartValue(self._bd_effect.opacity())
        self._bd_anim.setEndValue(0.24)
        self._bd_anim.start()

    def clear_backdrop(self):
        self._backdrop_path = ''
        self._pending_pixmap = None
        self._bd_anim.stop()
        self._bd_anim.setStartValue(self._bd_effect.opacity())
        self._bd_anim.setEndValue(0.0)
        self._bd_anim.start()

    def _tick_clock(self):
        self.clock.setText(datetime.now().strftime('%H:%M:%S'))
        if self._visible:
            self._phase = (self._phase + 1) % 360
            self.update()

    # --------------------------------------------------------------- content
    def set_info(self, title='', meta='', progress=None):
        self.title.setText(title or '🦎 Redo att streama')
        clean = str(title or '').replace('🔴', '').strip()
        self._initial = (clean[:1].upper() if clean else '🦎')
        self.meta.setText(meta or 'Ingen EPG-data just nu')
        if progress is not None:
            try:
                self.progress.setValue(max(0, min(100, int(progress))))
            except (TypeError, ValueError):
                self.progress.setValue(0)

    def set_playing(self, playing):
        self._playing = bool(playing)
        self.eq.set_active(self._playing)

    def set_volume(self, value):
        self.badge.setText(f'🦎  GAGGO 420  •  AMBIENT MODE   🔊 {int(value)}%')

    def retheme(self):
        c = theme.palette()
        self.setStyleSheet(f'''
            QLabel#AmbBadge {{ color: {c['light']}; font-size: 12px; font-weight: 900;
                               letter-spacing: 2px; background: transparent; }}
            QLabel#AmbClock {{ color: {c['lime']}; font-size: 15px; font-weight: 900;
                               background: transparent; }}
            QLabel#AmbTitle {{ color: {c['text']}; font-size: 34px; font-weight: 900;
                               background: transparent; }}
            QLabel#AmbMeta {{ color: {c['dim']}; font-size: 16px; font-weight: 700;
                               background: transparent; }}
            QPushButton {{ border-radius: 12px; font-size: 18px; font-weight: 900;
                           border: 1px solid {c['border']}; }}
            QPushButton#AmbBtn {{ background: {c['panel_alt']}; color: {c['text']}; }}
            QPushButton#AmbBtn:hover {{ background: {c['primary_dark']}; }}
            QPushButton#AmbBtnPrimary {{ background: {c['primary']}; color: {c['bg']};
                                         font-size: 22px; }}
            QPushButton#AmbBtnRec {{ background: {c['panel_alt']}; color: #ff6b6b; }}
            QPushButton#AmbBtnPurple {{ background: {c['purple_dark']}; color: {c['text']}; }}
            QPushButton#AmbClose {{ background: transparent; color: {c['dim']}; font-size: 11px;
                                    border: none; }}
            QProgressBar {{ background: {c['panel']}; border: none; border-radius: 3px; }}
            QProgressBar::chunk {{ background: {c['primary']}; border-radius: 3px; }}
        ''')
        for widget in (self.title, self.meta):
            effect = QGraphicsDropShadowEffect(widget)
            effect.setBlurRadius(24)
            effect.setColor(QColor(0, 0, 0, 200))
            effect.setOffset(0, 2)
            widget.setGraphicsEffect(effect)

    # ------------------------------------------------------------ visibility
    def show_overlay(self):
        if self._visible:
            self.raise_()
            return
        self._visible = True
        try:
            self.setGeometry(self.host.geometry())
        except Exception:
            self.showMaximized()
        self.retheme()
        self.show()
        self.backdrop.lower()
        self.raise_()
        self._anim.stop()
        if theme.reduced_motion():
            # V8 accessibility: no fade when the user asked for less motion.
            self.setWindowOpacity(1.0)
        else:
            self._anim.setStartValue(self.windowOpacity())
            self._anim.setEndValue(1.0)
            self._anim.start()

    def hide_overlay(self):
        if not self._visible:
            return
        self._visible = False
        self.eq.set_active(False)
        self._anim.stop()
        if theme.reduced_motion():
            self.setWindowOpacity(0.0)
            self._finish_hide()
            return
        self._anim.setStartValue(self.windowOpacity())
        self._anim.setEndValue(0.0)
        try:
            self._anim.finished.connect(self._finish_hide)
        except Exception:
            pass
        if self._anim.state() != self._anim.Running:
            self._finish_hide()
        else:
            self._anim.start()

    def _finish_hide(self):
        try:
            self._anim.finished.disconnect(self._finish_hide)
        except Exception:
            pass
        self.hide()

    def stop(self):
        """V12: stop every timer before the host window closes.

        The overlay is a parentless top-level widget, so its 1 Hz clock and
        the equalizer animation survive a main-window close unless stopped
        explicitly — V11 only stopped ``_anim``.
        """
        for name in ('_clock_timer',):
            timer = getattr(self, name, None)
            if timer is not None:
                try:
                    timer.stop()
                except Exception:
                    pass
        for name in ('_anim', '_bd_anim', '_bd_out'):
            anim = getattr(self, name, None)
            if anim is not None:
                try:
                    anim.stop()
                except Exception:
                    pass
        try:
            self.eq.set_active(False)
        except Exception:
            pass
        self._playing = False

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Escape, Qt.Key_Space):
            if event.key() == Qt.Key_Space:
                self.action.emit('playpause')
            else:
                self.hide_overlay()
            event.accept()
        else:
            super().keyPressEvent(event)

    def mouseDoubleClickEvent(self, event):
        self.hide_overlay()

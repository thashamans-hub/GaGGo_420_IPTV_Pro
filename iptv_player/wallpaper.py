"""Local Wallpaper Engine for GaGGo 420 IPTV Pro (V13).

Everything is rendered from files inside ``assets/wallpapers``. There are no
network calls, no crawlers and no new dependencies. If the bundled image is
missing, a deterministic 1920×1080 canopy wallpaper is painted once with Qt
and cached to disk.

The default image is deliberately dark in the middle so the whole UI can live
"som en bakgrundsbild" without losing text legibility.
"""
import os
import random

from PyQt5.QtCore import Qt, QSettings
from PyQt5.QtGui import (QBrush, QColor, QImage, QLinearGradient, QPainter,
                         QPen, QPixmap, QRadialGradient)
from PyQt5.QtWidgets import (QGraphicsBlurEffect, QGraphicsPixmapItem,
                             QGraphicsScene)

import safe_io
import theme

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WALL_DIR = os.path.join(BASE_DIR, 'assets', 'wallpapers')
TRASH_DIR = os.path.join(WALL_DIR, '.trash')
DEFAULT_NAME = 'canopy.png'
EXTS = ('.png', '.jpg', '.jpeg', '.webp')
MAX_BYTES = 25 * 1024 * 1024

_SETTINGS = QSettings('GaGGo', 'IPTVPro')


def ensure_dirs():
    os.makedirs(WALL_DIR, exist_ok=True)
    os.makedirs(TRASH_DIR, exist_ok=True)


def _safe_name(name):
    """Plain filename only — never a path, never a traversal."""
    value = os.path.basename(str(name or '').replace('\\', '/'))
    if not value or value in ('.', '..') or '\x00' in value:
        return ''
    if value.casefold().endswith(EXTS):
        return value
    return ''


def ensure_default():
    """Create the bundled canopy wallpaper once, using Qt only."""
    ensure_dirs()
    path = os.path.join(WALL_DIR, DEFAULT_NAME)
    try:
        if os.path.isfile(path) and os.path.getsize(path) > 12000:
            return path
    except OSError:
        pass
    w, h = 1920, 1080
    img = QImage(w, h, QImage.Format_RGB32)
    painter = QPainter(img)
    try:
        base = QLinearGradient(0, 0, w, h)
        base.setColorAt(0.0, QColor('#04120f'))
        base.setColorAt(0.48, QColor('#073a2d'))
        base.setColorAt(1.0, QColor('#160b22'))
        painter.fillRect(img.rect(), base)

        haze = QRadialGradient(w * 0.84, h * 0.14, h * 0.72)
        haze.setColorAt(0.0, QColor(124, 58, 237, 52))
        haze.setColorAt(1.0, QColor(124, 58, 237, 0))
        painter.fillRect(img.rect(), haze)

        amber = QRadialGradient(w * 0.18, h * 0.76, h * 0.55)
        amber.setColorAt(0.0, QColor(245, 158, 11, 34))
        amber.setColorAt(1.0, QColor(245, 158, 11, 0))
        painter.fillRect(img.rect(), amber)

        # Restrained reptile scales: texture without competing with the UI.
        painter.setPen(QPen(QColor(110, 231, 183, 22), 1))
        step_x, step_y = 64, 48
        for row, y in enumerate(range(-step_y, h + step_y, step_y)):
            offset = step_x // 2 if row % 2 else 0
            for x in range(-step_x, w + step_x, step_x):
                painter.drawArc(x + offset, y, step_x, step_y, 15 * 16, 150 * 16)

        rnd = random.Random(420)
        for _ in range(46):
            x = rnd.randint(0, w)
            y = rnd.randint(0, h)
            radius = rnd.randint(5, 34)
            palette = (QColor(245, 158, 11, rnd.randint(8, 22)),
                       QColor(16, 185, 129, rnd.randint(8, 20)),
                       QColor(192, 132, 252, rnd.randint(6, 16)))
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(palette[rnd.randrange(len(palette))]))
            painter.drawEllipse(x, y, radius, radius)

        vignette = QRadialGradient(w / 2, h / 2, min(w, h) * 0.22,
                                   w / 2, h / 2, max(w, h) * 0.70)
        vignette.setColorAt(0.0, QColor(0, 0, 0, 0))
        vignette.setColorAt(1.0, QColor(0, 0, 0, 205))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(vignette))
        painter.fillRect(img.rect(), vignette)
    finally:
        painter.end()
    img.save(path, 'PNG')
    return path


def resolve(name_or_path=''):
    """Return a safe absolute path inside the wallpaper folder, or ''."""
    ensure_dirs()
    name = _safe_name(name_or_path)
    if not name:
        return ''
    candidate = os.path.abspath(os.path.join(WALL_DIR, name))
    try:
        if os.path.commonpath([os.path.abspath(WALL_DIR), candidate]) != os.path.abspath(WALL_DIR):
            return ''
    except ValueError:
        return ''
    return candidate if os.path.isfile(candidate) else ''


def list_wallpapers():
    """Bundled + user-added local images, oldest first, never directories."""
    ensure_dirs()
    ensure_default()
    rows = []
    for name in sorted(os.listdir(WALL_DIR), key=str.casefold):
        if not _safe_name(name):
            continue
        path = os.path.join(WALL_DIR, name)
        if os.path.isfile(path):
            label = name.rsplit('.', 1)[0].replace('_', ' ').title()
            rows.append({'name': name, 'path': path, 'label': label})
    return rows


def current_name():
    name = _safe_name(_SETTINGS.value('wallpaper_name', DEFAULT_NAME))
    if name and resolve(name):
        return name
    return DEFAULT_NAME if resolve(DEFAULT_NAME) else ''


def enabled():
    return bool(_SETTINGS.value('wallpaper_enabled', True))


def dim():
    try:
        return max(0, min(92, int(_SETTINGS.value('wallpaper_dim', 52) or 52)))
    except (TypeError, ValueError):
        return 52


def blur():
    try:
        return max(0, min(24, int(_SETTINGS.value('wallpaper_blur', 0) or 0)))
    except (TypeError, ValueError):
        return 0


def set_current(name):
    value = _safe_name(name)
    if value and resolve(value):
        _SETTINGS.setValue('wallpaper_name', value)
        _SETTINGS.sync()
        return True
    return False


def set_enabled(value):
    _SETTINGS.setValue('wallpaper_enabled', bool(value))
    _SETTINGS.sync()


def set_dim(value):
    _SETTINGS.setValue('wallpaper_dim', max(0, min(92, int(value))))
    _SETTINGS.sync()


def set_blur(value):
    _SETTINGS.setValue('wallpaper_blur', max(0, min(24, int(value))))
    _SETTINGS.sync()


def add_wallpaper(src_path):
    """Copy one local image into the wallpaper folder. Returns its safe name."""
    ensure_dirs()
    try:
        source = os.path.abspath(str(src_path or ''))
        if not _safe_name(source) or not os.path.isfile(source):
            return ''
        if os.path.getsize(source) > MAX_BYTES:
            return ''
        with open(source, 'rb') as fh:
            data = fh.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            return ''
        stem = _safe_name(os.path.basename(source)).rsplit('.', 1)[0]
        ext = os.path.splitext(source)[1].lower()
        name = f'{stem}{ext}'
        candidate = resolve(name)
        index = 2
        while candidate:
            name = f'{stem}_{index}{ext}'
            candidate = resolve(name)
            index += 1
        return os.path.basename(safe_io.atomic_write(
            os.path.join(WALL_DIR, name), data, binary=True) or '')
    except (OSError, TypeError, ValueError):
        return ''


def remove_wallpaper(name):
    """Move an added image to .trash. The bundled default is protected."""
    value = _safe_name(name)
    if not value or value == DEFAULT_NAME:
        return ''
    path = resolve(value)
    if not path:
        return ''
    trash = os.path.join(TRASH_DIR, value)
    try:
        if os.path.exists(trash):
            os.unlink(trash)
        os.replace(path, trash)
        if current_name() == value:
            set_current(DEFAULT_NAME)
        return path
    except OSError:
        return ''


def restore_wallpaper(name):
    value = _safe_name(name)
    if not value:
        return False
    trash = os.path.join(TRASH_DIR, value)
    if not os.path.isfile(trash):
        return False
    try:
        os.replace(trash, os.path.join(WALL_DIR, value))
        return True
    except OSError:
        return False


def style_for_dialog():
    """A restrained CSS background for dialogs parented to the main window."""
    if not enabled():
        return ''
    path = resolve(current_name())
    if not path:
        return ''
    url = path.replace('\\', '/').replace("'", '%27')
    alpha = max(90, min(220, 105 + dim()))
    return ("\n/* V13 wallpaper */\n"
            "QDialog { background-image: url('%s'); background-position: center; "
            "background-repeat: no-repeat; background-color: rgba(4, 14, 12, %d); }\n"
            % (url, alpha))


class WallpaperBackground(theme.ScaleBackground):
    """Central widget backdrop: local image + tint + the classic scale motif."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('WallpaperBackground')
        self._source = QPixmap()
        self._scaled = QPixmap()
        self._scaled_size = None
        self._scale_cache = QPixmap()
        self.refresh()

    def refresh(self):
        path = resolve(current_name()) if enabled() else ''
        source = QPixmap(path) if path else QPixmap()
        radius = blur()
        if not source.isNull() and radius > 0:
            try:
                scene = QGraphicsScene()
                item = QGraphicsPixmapItem(source)
                effect = QGraphicsBlurEffect()
                effect.setBlurRadius(radius)
                item.setGraphicsEffect(effect)
                scene.addItem(item)
                blurred = QPixmap(source.size())
                blurred.fill(Qt.transparent)
                painter = QPainter(blurred)
                scene.render(painter)
                painter.end()
                source = blurred
            except Exception:
                pass
        self._source = source
        self._scaled = QPixmap()
        self._scaled_size = None
        self.update()
        return not source.isNull()

    def set_palette(self, name=None):
        super().set_palette(name)
        self._scale_cache = QPixmap()
        self.update()

    def _cover(self, size):
        if self._scaled_size == (size.width(), size.height()) and not self._scaled.isNull():
            return self._scaled
        if self._source.isNull():
            self._scaled = QPixmap()
        else:
            ratio = max(size.width() / float(self._source.width()),
                        size.height() / float(self._source.height()))
            width = max(1, int(round(self._source.width() * ratio)))
            height = max(1, int(round(self._source.height() * ratio)))
            self._scaled = self._source.scaled(
                width, height, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self._scaled_size = (size.width(), size.height())
        return self._scaled

    def paintEvent(self, event):
        colors = theme.palette(self._palette)
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(colors['bg']))
        if not self._source.isNull():
            pixmap = self._cover(self.size())
            x = (self.width() - pixmap.width()) // 2
            y = (self.height() - pixmap.height()) // 2
            painter.drawPixmap(x, y, pixmap)
            overlay = QColor(colors['bg'])
            overlay.setAlpha(int(round(255 * dim() / 100.0)))
            painter.fillRect(self.rect(), overlay)
        if self._scale_cache.size() != self.size() or self._scale_cache.isNull():
            self._scale_cache = QPixmap(self.size())
            self._scale_cache.fill(Qt.transparent)
            cp = QPainter(self._scale_cache)
            cp.setPen(QPen(QColor(colors['scale']), 1))
            step_x, step_y = 34, 26
            for row, yy in enumerate(range(-step_y, self.height() + step_y, step_y)):
                offset = (step_x // 2) if row % 2 else 0
                for xx in range(-step_x, self.width() + step_x, step_x):
                    cp.drawArc(xx + offset, yy, step_x, step_y, 15 * 16, 150 * 16)
            cp.end()
        painter.drawPixmap(0, 0, self._scale_cache)
        painter.end()

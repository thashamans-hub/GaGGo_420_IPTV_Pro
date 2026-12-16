"""
GaGGo 420 PRO theme
===================
Emerald canopy + amber highs + purple haze + a subtle reptile-scale backdrop.

This module owns every colour used by the Qt UI so the whole app can be
re-skinned from a single place.  Palettes are selected with ``cycle_palette``
or programmatically with ``set_palette``.

No external image assets are required: the scales are painted with QPainter
and cached to a pixmap.
"""
import re
from string import Template

from PyQt5.QtCore import Qt, QSettings
from PyQt5.QtGui import QColor, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import QWidget

# name -> colour map.  All values are valid Qt CSS colours.
PALETTES = {
    "420 Canopy": {
        "bg": "#040a07",
        "bg_soft": "#07110b",
        "panel": "#0a1710",
        "panel_alt": "#0e2015",
        "text": "#e8fff0",
        "dim": "#9dc4a9",
        "primary": "#22c55e",
        "primary_dark": "#15803d",
        "light": "#4ade80",
        "lime": "#a3e635",
        "amber": "#f5b53a",
        "purple": "#a855f7",
        "purple_dark": "#3b1566",
        "border": "#1c6b3a",
        "border_soft": "#123a22",
        "scale": "#0E4ADE80",
    },
    "Amber Haze": {
        "bg": "#0a0703",
        "bg_soft": "#120d05",
        "panel": "#1a1208",
        "panel_alt": "#241808",
        "text": "#fff6e5",
        "dim": "#cfb38b",
        "primary": "#f5b53a",
        "primary_dark": "#b7791f",
        "light": "#fcd34d",
        "lime": "#a3e635",
        "amber": "#fb923c",
        "purple": "#c084fc",
        "purple_dark": "#4a1d6b",
        "border": "#8a5a12",
        "border_soft": "#4a3210",
        "scale": "#0FF5B53A",
    },
    "Purple Haze": {
        "bg": "#08040e",
        "bg_soft": "#0e0718",
        "panel": "#160c24",
        "panel_alt": "#1e1030",
        "text": "#f7edff",
        "dim": "#bca6d4",
        "primary": "#a855f7",
        "primary_dark": "#7e22ce",
        "light": "#c084fc",
        "lime": "#a3e635",
        "amber": "#f5b53a",
        "purple": "#d8b4fe",
        "purple_dark": "#4c1d95",
        "border": "#6b21a8",
        "border_soft": "#3b1566",
        "scale": "#0EC084FC",
    },
    "Night Reptile": {
        "bg": "#03080a",
        "bg_soft": "#061014",
        "panel": "#0a181c",
        "panel_alt": "#0e2228",
        "text": "#e6fbff",
        "dim": "#93bfc7",
        "primary": "#2dd4bf",
        "primary_dark": "#0f766e",
        "light": "#5eead4",
        "lime": "#a3e635",
        "amber": "#f5b53a",
        "purple": "#a855f7",
        "purple_dark": "#3b1566",
        "border": "#176b63",
        "border_soft": "#0f3d3a",
        "scale": "#0E2DD4BF",
    },
}

PALETTE_ORDER = list(PALETTES)
_SETTINGS = QSettings('GaGGo', 'IPTVPro')
_stored = str(_SETTINGS.value('palette', '') or '')
_current = _stored if _stored in PALETTES else PALETTE_ORDER[0]


def palette(name=None):
    """Return the active (or named) colour map, with a safe fallback."""
    chosen = name or _current
    return PALETTES.get(chosen, PALETTES[PALETTE_ORDER[0]])


def active_palette_name():
    return _current


def set_palette(name):
    global _current
    if name in PALETTES:
        _current = name
        _SETTINGS.setValue('palette', name)
        _SETTINGS.sync()
    return _current


def cycle_palette():
    idx = (PALETTE_ORDER.index(_current) + 1) % len(PALETTE_ORDER)
    return set_palette(PALETTE_ORDER[idx])


_STYLE = Template(
    """
QMainWindow, QWidget {
    background-color: $bg;
    color: $text;
    font-family: 'Segoe UI', 'Inter', Arial, sans-serif;
    font-size: 12px;
}
QFrame#GlassPanel, QFrame#FxBar, QFrame#ZapDock {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 $panel, stop:0.5 $panel_alt, stop:1 $bg_soft);
    border: 1px solid $border;
    border-radius: 12px;
}
QFrame#BrandHeader {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 $panel, stop:0.45 $panel_alt, stop:1 $purple_dark);
    border: 1px solid $primary;
    border-radius: 14px;
}
QLabel#BrandLogo {
    font-size: 25px; font-weight: 900; color: $light;
    background: transparent; letter-spacing: 1px;
}
QLabel#BrandSub {
    font-size: 10px; font-weight: 800; color: $dim; background: transparent;
}
QLabel#HeroTitle {
    font-size: 15px; font-weight: 900; color: $amber; background: transparent;
}
QLabel#SectionTitle {
    font-size: 11px; font-weight: 900; color: $lime;
    text-transform: uppercase; background: transparent;
}
QLabel#MadeByBadge {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 $purple_dark, stop:1 $purple);
    color: $text; border: 1px solid $light; border-radius: 12px;
    padding: 3px 12px; font-size: 10px; font-weight: 900;
}
QLabel#StatusChip {
    background: $panel_alt; color: $light; border: 1px solid $border;
    border-radius: 10px; padding: 3px 9px; font-size: 10px; font-weight: 800;
}
QTabWidget::pane {
    border: 1px solid $border; border-radius: 13px;
    background-color: $bg_soft; margin-top: 5px;
}
QTabBar::tab {
    background-color: $panel;
    color: $dim;
    padding: 9px 10px;
    min-width: 62px;
    margin-right: 3px;
    border: 1px solid $border_soft;
    border-top-left-radius: 10px;
    border-top-right-radius: 10px;
    font-weight: 800;
    font-size: 11px;
}
QTabBar::tab:hover { background-color: $panel_alt; color: $light; }
QTabBar::tab:selected {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 $primary_dark, stop:1 $primary);
    color: $bg; border: 1px solid $light;
}
QLineEdit, QComboBox, QSpinBox {
    padding: 8px 12px;
    border: 1px solid $border;
    border-radius: 10px;
    background-color: $panel;
    color: $text;
    font-size: 12px;
    font-weight: 600;
    selection-background-color: $primary_dark;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border: 1px solid $light; background-color: $panel_alt;
}
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView {
    background-color: $panel; color: $text;
    border: 1px solid $border; border-radius: 8px;
    selection-background-color: $primary_dark;
}
QListWidget, QTreeWidget, QTableView {
    background-color: $bg_soft;
    color: $text;
    border: 1px solid $border;
    border-radius: 11px;
    font-size: 13px;
    outline: none;
    padding: 3px;
}
QListWidget::item {
    padding: 10px 12px;
    border-bottom: 1px solid $border_soft;
    border-radius: 8px;
    margin: 2px 3px;
}
QListWidget::item:selected {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 $primary_dark, stop:1 $primary);
    color: $bg; font-weight: 900; border: 1px solid $light;
}
QListWidget::item:hover:!selected { background-color: $panel_alt; }
QPushButton {
    padding: 8px 11px;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 $panel_alt, stop:1 $panel);
    color: $text;
    border: 1px solid $border;
    border-radius: 10px;
    font-weight: 800;
    font-size: 11px;
}
QPushButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 $primary_dark, stop:1 $primary);
    color: $bg; border-color: $light;
}
QPushButton:pressed { padding: 9px 10px 7px 12px; }
QPushButton:disabled { color: $dim; border-color: $border_soft; background: $panel; }
QPushButton#PrimaryBtn {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 $primary_dark, stop:1 $primary);
    color: $bg; border: 1px solid $light;
}
QPushButton#PurpleBtn {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 $purple_dark, stop:1 $purple);
    color: $text; border: 1px solid $light;
}
QPushButton#AmberBtn {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 $primary_dark, stop:1 $amber);
    color: $bg; border: 1px solid $light;
}
QPushButton#ZapPill {
    background-color: $panel_alt; border: 1px solid $primary;
    border-radius: 12px; padding: 4px 10px; font-size: 11px; color: $light;
}
QPushButton#ZapPill:hover { background-color: $primary; color: $bg; }
QFrame#FxBar QLabel, QFrame#FxBar QSlider, QFrame#ZapDock QLabel {
    background: transparent; color: $dim; font-weight: bold; font-size: 11px;
}
QSlider::groove:horizontal {
    border: 1px solid $border_soft; height: 6px;
    background: $bg; border-radius: 3px;
}
QSlider::sub-page:horizontal {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 $primary_dark, stop:1 $light);
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: $light; border: 2px solid $bg; width: 14px; height: 14px;
    margin: -5px 0; border-radius: 7px;
}
QCheckBox { color: $dim; font-weight: bold; font-size: 11px; spacing: 5px; }
QCheckBox::indicator {
    width: 15px; height: 15px; border-radius: 4px;
    border: 1px solid $primary; background: $panel;
}
QCheckBox::indicator:checked { background: $primary; border-color: $light; }
QScrollBar:vertical {
    background: $bg_soft; width: 10px; margin: 2px; border-radius: 5px;
}
QScrollBar::handle:vertical {
    background: $primary_dark; border-radius: 5px; min-height: 24px;
}
QScrollBar::handle:vertical:hover { background: $primary; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar:horizontal {
    background: $bg_soft; height: 10px; margin: 2px; border-radius: 5px;
}
QScrollBar::handle:horizontal {
    background: $primary_dark; border-radius: 5px; min-width: 24px;
}
QMenu {
    background-color: $panel; color: $text;
    border: 1px solid $border; border-radius: 10px;
}
QMenu::item:selected { background-color: $primary_dark; color: $text; }
QToolTip {
    background-color: $panel_alt; color: $text;
    border: 1px solid $primary; border-radius: 6px; padding: 4px 7px;
}
QDialog { background-color: $bg; }
QLabel { background: transparent; }
"""
)


def font_scale():
    """UI font scale as a percent (80-150)."""
    try:
        return max(80, min(150, int(_SETTINGS.value('ui_font_scale', 100) or 100)))
    except (TypeError, ValueError):
        return 100


def set_font_scale(value):
    try:
        value = max(80, min(150, int(value)))
    except (TypeError, ValueError):
        value = 100
    _SETTINGS.setValue('ui_font_scale', value)
    _SETTINGS.sync()
    return value


def high_contrast():
    return bool(_SETTINGS.value('high_contrast', False) in (True, 'true', '1', 1))


def set_high_contrast(enabled):
    _SETTINGS.setValue('high_contrast', bool(enabled))
    _SETTINGS.sync()
    return high_contrast()


def reduced_motion():
    return bool(_SETTINGS.value('reduced_motion', False) in (True, 'true', '1', 1))


def set_reduced_motion(enabled):
    _SETTINGS.setValue('reduced_motion', bool(enabled))
    _SETTINGS.sync()
    return reduced_motion()


def custom_accent():
    """Return the persisted custom accent colour (or an empty string)."""
    raw = str(_SETTINGS.value('accent', '') or '').strip()
    return raw if re.fullmatch(r'#[0-9a-fA-F]{6}', raw) else ''


def set_custom_accent(color):
    """Persist (or clear with '') a custom accent colour and return the active one."""
    color = str(color or '').strip()
    if color and not re.fullmatch(r'#[0-9a-fA-F]{6}', color):
        return custom_accent()
    if color:
        _SETTINGS.setValue('accent', color)
    else:
        _SETTINGS.remove('accent')
    _SETTINGS.sync()
    return custom_accent()


def build_stylesheet(name=None):
    """Return the full stylesheet with accent, contrast and font scale applied."""
    colors = dict(palette(name))
    accent = custom_accent()
    if accent:
        colors['primary'] = accent
        colors['lime'] = accent
    if high_contrast():
        colors.update({
            'bg': '#000000', 'bg_soft': '#0a0a0a', 'panel': '#0d0d0d',
            'panel_alt': '#161616', 'text': '#ffffff', 'dim': '#e8e8e8',
            'light': '#ffffff', 'border': '#ffffff', 'border_soft': '#aaaaaa',
            'primary_dark': colors.get('primary', '#39ff88'),
        })
    sheet = _STYLE.substitute(colors)
    # V10: make the existing "Mjuka skuggor och glaspaneler" switch real.
    # Off = flat, opaque panels (also a small accessibility/perf win).
    try:
        soft = bool(_SETTINGS.value('soft_effects', True))
    except Exception:
        soft = True
    if not soft:
        # G21: use the active palette's soft background; a hard-coded canopy
        # colour used to override high-contrast and every custom theme.
        flat_bg = colors.get('bg_soft') or colors.get('bg') or '#07110b'
        sheet += (
            '\nQFrame, QTabWidget::pane, QListWidget, QTextEdit, QPlainTextEdit '
            '{ background: %s; border-radius: 0px; }\n' % flat_bg +
            'QPushButton, QLineEdit, QComboBox { border-radius: 0px; }')
    scale = font_scale()
    if scale != 100:
        size = max(8, int(round(12 * scale / 100)))
        sheet += (
            '\nQWidget { font-size: %dpx; }\n'
            'QPushButton, QLabel, QLineEdit, QComboBox, QListWidget, '
            'QTabWidget, QCheckBox, QSpinBox, QTextEdit { font-size: %dpx; }'
            % (size, size))
    return sheet


class ScaleBackground(QWidget):
    """Central-widget backdrop painted with a subtle reptile-scale pattern."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ScaleBackground")
        self._palette = _current
        self._cache = QPixmap()

    def set_palette(self, name=None):
        self._palette = (name or _current) if (name or _current) in PALETTES else PALETTE_ORDER[0]
        self._cache = QPixmap()
        self.update()

    def paintEvent(self, event):
        colors = palette(self._palette)
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(colors["bg"]))
        if self._cache.size() != self.size() or self._cache.isNull():
            self._cache = QPixmap(self.size())
            self._cache.fill(Qt.transparent)
            cp = QPainter(self._cache)
            pen = QPen(QColor(colors["scale"]), 1)
            cp.setPen(pen)
            step_x, step_y = 34, 26
            for row, y in enumerate(range(-step_y, self.height() + step_y, step_y)):
                offset = (step_x // 2) if row % 2 else 0
                for x in range(-step_x, self.width() + step_x, step_x):
                    cp.drawArc(x + offset, y, step_x, step_y, 15 * 16, 150 * 16)
            cp.end()
        painter.drawPixmap(0, 0, self._cache)
        painter.end()

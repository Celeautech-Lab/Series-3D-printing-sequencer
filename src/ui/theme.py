"""Monochrome design system shared with CeleauCloud.

Strict black on white (light) or white on black (dark) with a few neutral grays
for surfaces and secondary text. No accent color: states are carried by shape,
weight and icons. Values mirror ``lib/core/theme/app_theme.dart`` of
CeleauCloud (radii 12 / 16 / 20, 44 px buttons, bordered cards).
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

import settings


@dataclass(frozen=True)
class Tokens:
    dark: bool
    fg: str
    bg: str
    muted: str              # onSurfaceVariant: secondary text, inactive icons
    outline: str            # input / outlined button borders
    outline_variant: str    # card borders, dividers
    surface_low: str
    surface: str
    surface_high: str
    surface_highest: str
    filled_hover: str


def _gray(value: int) -> str:
    return f"#{value:02X}{value:02X}{value:02X}"


def make_tokens(dark: bool) -> Tokens:
    def g(light: int, dark_value: int) -> str:
        return _gray(dark_value if dark else light)

    return Tokens(
        dark=dark,
        fg="#FFFFFF" if dark else "#000000",
        bg="#000000" if dark else "#FFFFFF",
        muted=g(0x5C, 0xA3),
        outline=g(0x8A, 0x6E),
        outline_variant=g(0xDA, 0x2C),
        surface_low=g(0xFA, 0x0A),
        surface=g(0xF4, 0x11),
        surface_high=g(0xEE, 0x18),
        surface_highest=g(0xE6, 0x22),
        filled_hover=g(0x2B, 0xD9),
    )


def mono_font(size: int = 13) -> QFont:
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    font.setPixelSize(size)
    return font


def _palette(t: Tokens) -> QPalette:
    fg, bg = QColor(t.fg), QColor(t.bg)
    p = QPalette()
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        p.setColor(group, QPalette.ColorRole.Window, bg)
        p.setColor(group, QPalette.ColorRole.WindowText, fg)
        p.setColor(group, QPalette.ColorRole.Base, bg)
        p.setColor(group, QPalette.ColorRole.AlternateBase, QColor(t.surface_low))
        p.setColor(group, QPalette.ColorRole.Text, fg)
        p.setColor(group, QPalette.ColorRole.Button, bg)
        p.setColor(group, QPalette.ColorRole.ButtonText, fg)
        p.setColor(group, QPalette.ColorRole.BrightText, fg)
        p.setColor(group, QPalette.ColorRole.Highlight, fg)
        p.setColor(group, QPalette.ColorRole.HighlightedText, bg)
        p.setColor(group, QPalette.ColorRole.ToolTipBase, fg)
        p.setColor(group, QPalette.ColorRole.ToolTipText, bg)
        p.setColor(group, QPalette.ColorRole.PlaceholderText, QColor(t.muted))
        p.setColor(group, QPalette.ColorRole.Link, fg)
        p.setColor(group, QPalette.ColorRole.LinkVisited, fg)
        p.setColor(group, QPalette.ColorRole.Light, QColor(t.surface_low))
        p.setColor(group, QPalette.ColorRole.Midlight, QColor(t.surface_high))
        p.setColor(group, QPalette.ColorRole.Mid, QColor(t.outline_variant))
        p.setColor(group, QPalette.ColorRole.Dark, QColor(t.outline))
        p.setColor(group, QPalette.ColorRole.Shadow, QColor("#000000"))
    disabled = QPalette.ColorGroup.Disabled
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text,
                 QPalette.ColorRole.ButtonText):
        p.setColor(disabled, role, QColor(t.outline))
    for role in (QPalette.ColorRole.Window, QPalette.ColorRole.Base,
                 QPalette.ColorRole.Button):
        p.setColor(disabled, role, bg)
    p.setColor(disabled, QPalette.ColorRole.Highlight, QColor(t.outline_variant))
    p.setColor(disabled, QPalette.ColorRole.HighlightedText, QColor(t.muted))
    return p


def stylesheet(t: Tokens) -> str:
    return f"""
* {{ outline: 0; }}
QWidget {{ color: {t.fg}; background: {t.bg}; font-size: 13px; }}
QLabel {{ background: transparent; }}
QToolTip {{ color: {t.bg}; background: {t.fg}; border: none; border-radius: 8px;
            padding: 4px 8px; font-size: 12px; }}

/* ---------- Shell ---------- */
#Sidebar {{ border-right: 1px solid {t.outline_variant}; }}
#SidebarFooter {{ color: {t.muted}; font-size: 12px; }}
QPushButton#NavButton {{ text-align: left; padding: 0 14px; min-height: 44px;
    border: none; border-radius: 12px; color: {t.muted}; background: transparent;
    font-weight: 500; font-size: 14px; }}
QPushButton#NavButton[compact="true"] {{ text-align: center; padding: 0; }}
QPushButton#NavButton:hover {{ background: {t.surface_high}; color: {t.fg}; }}
QPushButton#NavButton:checked {{ background: {t.fg}; color: {t.bg}; font-weight: 700; }}

#AppBar {{ border-bottom: 1px solid {t.outline_variant}; }}
#PageTitle {{ font-size: 20px; font-weight: 700; }}
#Footer {{ border-top: 1px solid {t.outline_variant}; }}

/* ---------- Cards and text ---------- */
#Card {{ border: 1px solid {t.outline_variant}; border-radius: 16px; }}
#CardTitle {{ font-size: 15px; font-weight: 700; }}
#Muted, #CardSubtitle {{ color: {t.muted}; }}
#CardSubtitle {{ font-size: 12px; }}
#Tile {{ border: 1px solid {t.outline_variant}; border-radius: 12px; }}
#TileLabel {{ color: {t.muted}; font-size: 12px; font-weight: 500; }}
#TileValue {{ font-size: 21px; font-weight: 800; }}
#EmptyTitle {{ font-size: 16px; font-weight: 700; }}
#DialogTitle {{ font-size: 18px; font-weight: 700; }}
#Strong {{ font-weight: 700; }}
#Mono {{ color: {t.fg}; }}
#Pill {{ border: 1px solid {t.fg}; border-radius: 12px; padding: 0 10px;
    font-size: 12px; font-weight: 700; }}
#Pill[filled="true"] {{ background: {t.fg}; color: {t.bg}; }}
#Issue {{ border-bottom: 1px solid {t.outline_variant}; }}

/* ---------- Buttons ---------- */
QPushButton {{ min-height: 42px; padding: 0 18px; border-radius: 12px;
    border: 1px solid {t.outline}; background: transparent; color: {t.fg};
    font-weight: 600; }}
QPushButton:hover {{ background: {t.surface_high}; }}
QPushButton:pressed {{ background: {t.surface_highest}; }}
QPushButton:focus {{ border: 1px solid {t.fg}; }}
QPushButton:disabled {{ color: {t.outline}; border-color: {t.outline_variant}; }}
QPushButton[variant="filled"] {{ background: {t.fg}; color: {t.bg};
    border: 1px solid {t.fg}; font-weight: 700; }}
QPushButton[variant="filled"]:hover {{ background: {t.filled_hover}; border-color: {t.filled_hover}; }}
QPushButton[variant="filled"]:disabled {{ background: {t.outline_variant};
    border-color: {t.outline_variant}; color: {t.muted}; }}
QPushButton[variant="text"] {{ border: none; padding: 0 12px; }}
QPushButton[variant="step"] {{ min-height: 40px; max-height: 40px; min-width: 40px;
    max-width: 40px; padding: 0; }}
QPushButton[segment="first"], QPushButton[segment="middle"], QPushButton[segment="last"] {{ border-radius: 0; min-width: 84px; padding: 0 14px; }}
QPushButton[segment="first"] {{ border-top-left-radius: 12px; border-bottom-left-radius: 12px; }}
QPushButton[segment="last"] {{ border-top-right-radius: 12px; border-bottom-right-radius: 12px; }}
QPushButton[segment="middle"], QPushButton[segment="last"] {{ border-left: none; }}
QPushButton[segment="first"]:checked, QPushButton[segment="middle"]:checked, QPushButton[segment="last"]:checked {{ background: {t.fg}; color: {t.bg}; border-color: {t.fg}; font-weight: 700; }}

QPushButton#Chip {{ min-height: 34px; padding: 0 14px; border-radius: 10px; font-weight: 600; }}
QPushButton#Chip:checked {{ background: {t.fg}; color: {t.bg}; border-color: {t.fg}; font-weight: 700; }}
QPushButton#Token {{ min-height: 28px; padding: 0 8px; border-radius: 8px; border: 1px solid {t.outline_variant};
    font-family: monospace; font-size: 12px; font-weight: 500; }}

/* ---------- Inputs ---------- */
QSpinBox, QDoubleSpinBox, QDateTimeEdit, QLineEdit {{ border: 1px solid {t.outline}; border-radius: 12px;
    padding: 0 10px; min-height: 38px; background: {t.bg};
    selection-background-color: {t.fg}; selection-color: {t.bg}; }}
QSpinBox:focus, QDoubleSpinBox:focus, QDateTimeEdit:focus, QLineEdit:focus {{ border: 2px solid {t.fg}; padding: 0 9px; }}
QSpinBox#Stepper {{ font-size: 16px; font-weight: 700; min-width: 64px; }}
QSpinBox#CellSpin {{ min-height: 0; border-radius: 10px; font-weight: 700; padding: 0 6px; }}
QPlainTextEdit {{ border: 1px solid {t.outline}; border-radius: 12px; padding: 8px;
    background: {t.bg}; selection-background-color: {t.fg}; selection-color: {t.bg}; }}
QPlainTextEdit:focus {{ border: 2px solid {t.fg}; padding: 7px; }}

/* ---------- Table ---------- */
QTreeWidget {{ border: none; background: {t.bg}; }}
QTreeWidget::item {{ border-bottom: 1px solid {t.outline_variant}; }}
QTreeWidget::item:hover {{ background: {t.surface_low}; }}
QTreeWidget::item:selected {{ background: {t.surface_high}; color: {t.fg}; }}
QTableWidget {{ border: none; background: {t.bg}; gridline-color: {t.outline_variant}; }}
QTableWidget::item {{ border-bottom: 1px solid {t.outline_variant}; padding: 0 6px; }}
QTableWidget::item:selected {{ background: {t.surface_high}; color: {t.fg}; }}
QPushButton::menu-indicator {{ image: none; width: 0; }}
QDateTimeEdit::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right;
    width: 26px; border: none; background: transparent; }}
QHeaderView {{ background: {t.bg}; border: none; }}
QHeaderView::section {{ background: {t.bg}; color: {t.muted}; font-weight: 600;
    font-size: 12px; border: none; border-bottom: 1px solid {t.outline_variant};
    padding: 8px 6px; }}

QProgressBar {{ border: none; background: {t.outline_variant}; border-radius: 3px;
    max-height: 6px; min-height: 6px; }}
QProgressBar::chunk {{ background: {t.fg}; border-radius: 3px; }}

/* ---------- Scrolling ---------- */
QScrollArea {{ border: none; }}
QScrollBar:vertical {{ width: 10px; background: transparent; margin: 2px; }}
QScrollBar:horizontal {{ height: 10px; background: transparent; margin: 2px; }}
QScrollBar::handle {{ background: {t.outline}; border-radius: 3px; }}
QScrollBar::handle:vertical {{ min-height: 32px; }}
QScrollBar::handle:horizontal {{ min-width: 32px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

/* ---------- Overlays ---------- */
#Snackbar {{ background: {t.fg}; color: {t.bg}; border-radius: 12px;
    padding: 12px 18px; font-weight: 500; }}
QMenu {{ border: 1px solid {t.outline_variant}; border-radius: 12px; padding: 6px; }}
QMenu::item {{ padding: 8px 16px; border-radius: 8px; }}
QMenu::item:selected {{ background: {t.surface_high}; }}
"""


class ThemeManager(QObject):
    """Applies the theme to the application and follows the OS color scheme."""

    changed = Signal(object)  # Tokens

    def __init__(self, app: QApplication):
        super().__init__(app)
        self._app = app
        self._mode = settings.load_theme()
        self._applying = False
        self.tokens = make_tokens(False)
        app.setStyle("Fusion")
        app.styleHints().colorSchemeChanged.connect(self._on_system_scheme)
        self._apply()

    @property
    def mode(self) -> str:
        return self._mode

    def set_mode(self, mode: str, persist: bool = True) -> None:
        if mode not in settings.THEMES or mode == self._mode:
            return
        self._mode = mode
        if persist:
            try:
                settings.save_theme(mode)
            except OSError:
                pass  # Cosmetic preference: never block the UI on it.
        self._apply()

    def _system_is_dark(self) -> bool:
        return self._app.styleHints().colorScheme() == Qt.ColorScheme.Dark

    def _on_system_scheme(self, *_args) -> None:
        if self._mode == "system" and not self._applying:
            self._apply()

    def _apply(self) -> None:
        self._applying = True
        try:
            hints = self._app.styleHints()
            # Qt >= 6.8: also switches native title bars (Windows / macOS).
            if hasattr(hints, "setColorScheme"):
                hints.setColorScheme({
                    "light": Qt.ColorScheme.Light,
                    "dark": Qt.ColorScheme.Dark,
                }.get(self._mode, Qt.ColorScheme.Unknown))
            dark = self._mode == "dark" or (self._mode == "system" and self._system_is_dark())
            self.tokens = make_tokens(dark)
            self._app.setPalette(_palette(self.tokens))
            self._app.setStyleSheet(stylesheet(self.tokens))
        finally:
            self._applying = False
        self.changed.emit(self.tokens)


_manager: ThemeManager | None = None


def install(app: QApplication) -> ThemeManager:
    global _manager
    _manager = ThemeManager(app)
    return _manager


def manager() -> ThemeManager:
    if _manager is None:
        raise RuntimeError("theme.install() must be called first")
    return _manager


def tokens() -> Tokens:
    return manager().tokens


def screen_dpr() -> float:
    screen = QGuiApplication.primaryScreen()
    return max(1.0, screen.devicePixelRatio() if screen else 1.0, 2.0)

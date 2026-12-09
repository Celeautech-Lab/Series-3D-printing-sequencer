"""Reusable widgets of the CeleauTech design system (Qt port)."""

from __future__ import annotations

from PySide6.QtCore import (
    QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt, QTimer, Signal,
)
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractSpinBox, QFrame, QGraphicsOpacityEffect,
    QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSpinBox, QVBoxLayout, QWidget,
)

import resources
from ui import icons, theme


def repolish(widget: QWidget) -> None:
    """Re-apply the stylesheet after a dynamic property change."""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def label(text: str = "", name: str | None = None, *, wrap: bool = False,
          selectable: bool = False) -> QLabel:
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    if selectable:
        lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return lab


class Button(QPushButton):
    """Push button with variant (filled / outlined / text) and themed icon."""

    def __init__(self, text: str = "", icon_name: str | None = None,
                 variant: str = "outlined", parent: QWidget | None = None):
        super().__init__(text, parent)
        self._icon_name = icon_name
        self._variant = variant
        self.setProperty("variant", variant)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(icons.ICON_SIZE)
        theme.manager().changed.connect(self._refresh)
        self._refresh()

    def set_icon_name(self, name: str | None) -> None:
        self._icon_name = name
        self._refresh()

    def _refresh(self, *_args) -> None:
        if self._icon_name:
            role = "on_fg" if self._variant == "filled" else "fg"
            self.setIcon(icons.icon(self._icon_name, role))


class NavButton(QPushButton):
    def __init__(self, text: str, icon_name: str, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setObjectName("NavButton")
        self._text = text
        self._icon_name = icon_name
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(22, 22))
        self.setToolTip(text)
        theme.manager().changed.connect(self._refresh)
        self._refresh()

    def set_compact(self, compact: bool) -> None:
        self.setText("" if compact else "  " + self._text)
        self.setProperty("compact", "true" if compact else "false")
        repolish(self)

    def _refresh(self, *_args) -> None:
        self.setIcon(icons.icon(self._icon_name, "nav", 22))


class IconLabel(QLabel):
    """A themed icon as a label."""

    def __init__(self, icon_name: str, size: int = 20, role: str = "fg",
                 parent: QWidget | None = None):
        super().__init__(parent)
        self._name, self._size, self._role = icon_name, size, role
        self.setFixedSize(size, size)
        theme.manager().changed.connect(self._refresh)
        self._refresh()

    def _refresh(self, *_args) -> None:
        t = theme.tokens()
        color = {"fg": t.fg, "muted": t.muted}.get(self._role, t.fg)
        self.setPixmap(icons.pixmap(self._name, color, self._size))


class BrandLogo(QLabel):
    """CeleauTech logo tinted with the foreground color (light / dark)."""

    def __init__(self, wide: bool = True, height: int = 30,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self._wide, self._height = wide, height
        self.setAccessibleName("CeleauTech")
        theme.manager().changed.connect(self._refresh)
        self._refresh()

    def set_wide(self, wide: bool, height: int) -> None:
        self._wide, self._height = wide, height
        self._refresh()

    def _refresh(self, *_args) -> None:
        name = "logo_wide.png" if self._wide else "logo_square.png"
        pm = icons.tinted_image(str(resources.asset("images", name)),
                                theme.tokens().fg, self._height)
        if pm.isNull():  # Missing asset: never crash, show the word mark.
            self.setText("CELEAUTECH")
            self.setObjectName("Strong")
        else:
            self.setPixmap(pm)


class Card(QFrame):
    """Bordered card with a header (icon, title, subtitle, trailing widgets)."""

    def __init__(self, title: str, subtitle: str | None = None,
                 icon_name: str | None = None, parent: QWidget | None = None,
                 body_margins: tuple[int, int, int, int] = (16, 4, 16, 16)):
        super().__init__(parent)
        self.setObjectName("Card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header = QHBoxLayout()
        header.setContentsMargins(16, 14, 12, 10)
        header.setSpacing(12)
        if icon_name:
            header.addWidget(IconLabel(icon_name, 22), 0, Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.title_label = label(title, "CardTitle")
        texts.addWidget(self.title_label)
        self.subtitle_label = label(subtitle or "", "CardSubtitle", wrap=True)
        self.subtitle_label.setVisible(bool(subtitle))
        texts.addWidget(self.subtitle_label)
        header.addLayout(texts, 1)
        self.trailing = QHBoxLayout()
        self.trailing.setSpacing(8)
        header.addLayout(self.trailing)
        outer.addLayout(header)

        self.body = QVBoxLayout()
        self.body.setContentsMargins(*body_margins)
        self.body.setSpacing(12)
        outer.addLayout(self.body, 1)

    def set_subtitle(self, text: str | None) -> None:
        self.subtitle_label.setText(text or "")
        self.subtitle_label.setVisible(bool(text))


class AppBar(QFrame):
    """Page header: bold title, bottom border, actions on the right."""

    def __init__(self, title: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("AppBar")
        self.setFixedHeight(68)
        row = QHBoxLayout(self)
        row.setContentsMargins(24, 0, 20, 0)
        row.setSpacing(8)
        row.addWidget(label(title, "PageTitle"))
        row.addStretch(1)
        self.actions = row


class Pill(QLabel):
    """Status badge: filled = positive state, outlined = neutral / warning."""

    def __init__(self, text: str = "", filled: bool = False,
                 parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setObjectName("Pill")
        self.setFixedHeight(26)  # Radius 12 must stay below half the height.
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_state(text, filled)

    def set_state(self, text: str, filled: bool) -> None:
        self.setText(text)
        self.setProperty("filled", "true" if filled else "false")
        repolish(self)


class MetricTile(QFrame):
    """Label + big value, like CeleauCloud's MetricTile."""

    def __init__(self, icon_name: str, caption: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("Tile")
        self.setMinimumWidth(132)
        self.setMinimumHeight(92)
        col = QVBoxLayout(self)
        col.setContentsMargins(14, 10, 14, 12)
        col.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(IconLabel(icon_name, 16, "muted"))
        top.addWidget(label(caption, "TileLabel"), 1)
        col.addLayout(top)
        self.value = label("0", "TileValue")
        col.addWidget(self.value)
        self.detail = label("", "TileLabel", wrap=True)
        self.detail.hide()
        col.addWidget(self.detail)
        col.addStretch(1)  # Values stay aligned at the top of every tile.

    def set_value(self, text: str, detail: str | None = None) -> None:
        self.value.setText(text)
        # Keep "25 €/kg" on one line: no break inside a number + unit.
        shown = (detail or "").replace(" €", "\u00a0€").replace("€/kg", "€/\u2060kg")
        self.detail.setText(shown)
        self.detail.setVisible(bool(detail))
        self._fit()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        """Shrink the value font (21 → 14 px) rather than clipping it."""
        available = self.contentsRect().width() - 28
        font = self.value.font()
        for size in range(21, 13, -1):
            font.setPixelSize(size)
            if QFontMetrics(font).horizontalAdvance(self.value.text()) <= available:
                break
        self.value.setStyleSheet(f"font-size: {font.pixelSize()}px;")


class Stepper(QWidget):
    """[-] value [+] integer input with large touch targets."""

    valueChanged = Signal(int)

    def __init__(self, minimum: int, maximum: int, value: int,
                 parent: QWidget | None = None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.minus = Button("", "minus", "step")
        self.minus.setAccessibleName("Decrease")
        self.plus = Button("", "plus", "step")
        self.plus.setAccessibleName("Increase")
        self.spin = QSpinBox()
        self.spin.setObjectName("Stepper")
        self.spin.setRange(minimum, maximum)
        self.spin.setValue(value)
        self.spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin.setKeyboardTracking(True)
        self.spin.setFixedHeight(40)
        row.addWidget(self.minus)
        row.addWidget(self.spin)
        row.addWidget(self.plus)
        self.minus.clicked.connect(self.spin.stepDown)
        self.plus.clicked.connect(self.spin.stepUp)
        self.spin.valueChanged.connect(self._changed)
        self._changed(value)

    def _changed(self, value: int) -> None:
        self.minus.setEnabled(value > self.spin.minimum())
        self.plus.setEnabled(value < self.spin.maximum())
        self.valueChanged.emit(value)

    def value(self) -> int:
        return self.spin.value()

    def setValue(self, value: int) -> None:  # noqa: N802 (Qt naming)
        self.spin.setValue(value)


class Segmented(QWidget):
    """Segmented button (single choice), as in CeleauCloud settings."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], current: str,
                 parent: QWidget | None = None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self._buttons: dict[str, QPushButton] = {}
        for i, (key, text) in enumerate(options):
            btn = QPushButton(text)
            btn.setCheckable(True)
            btn.setAutoExclusive(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            pos = "first" if i == 0 else "last" if i == len(options) - 1 else "middle"
            btn.setProperty("segment", pos)
            btn.setChecked(key == current)
            btn.clicked.connect(lambda _=False, k=key: self.changed.emit(k))
            row.addWidget(btn)
            self._buttons[key] = btn
        row.addStretch(1)


class EmptyState(QWidget):
    def __init__(self, icon_name: str, title: str, text: str,
                 action: QPushButton | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        col = QVBoxLayout(self)
        col.setContentsMargins(24, 24, 24, 32)
        col.setSpacing(10)
        col.addStretch(1)
        col.addWidget(IconLabel(icon_name, 48, "muted"), 0, Qt.AlignmentFlag.AlignHCenter)
        t = label(title, "EmptyTitle")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col.addWidget(t)
        body = label(text, "Muted", wrap=True)
        body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.setMaximumWidth(460)
        centered = QHBoxLayout()  # Keeps height-for-width of the wrapped text.
        centered.addStretch(1)
        centered.addWidget(body, 3)
        centered.addStretch(1)
        col.addLayout(centered)
        if action is not None:
            col.addSpacing(6)
            col.addWidget(action, 0, Qt.AlignmentFlag.AlignHCenter)
        col.addStretch(2)


class Snackbar(QLabel):
    """Transient message at the bottom of the window (fades in and out)."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("Snackbar")
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Maximum)
        self._effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._effect)
        self._anim = QPropertyAnimation(self._effect, b"opacity", self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade_out)
        self.hide()

    def show_message(self, text: str, msecs: int = 3500) -> None:
        self.setText(text)
        self.setMaximumWidth(min(560, self.parentWidget().width() - 48))
        self.adjustSize()
        self.reposition()
        self.raise_()
        self.show()
        self._anim.stop()
        try:
            self._anim.finished.disconnect(self.hide)
        except (RuntimeError, TypeError):
            pass
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()
        self._timer.start(msecs)

    def reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        x = (parent.width() - self.width()) // 2
        y = parent.height() - self.height() - 24
        self.move(max(12, x), max(12, y))

    def _fade_out(self) -> None:
        self._anim.stop()
        self._anim.setStartValue(1.0)
        self._anim.setEndValue(0.0)
        self._anim.finished.connect(self.hide)
        self._anim.start()



class Switch(QAbstractButton):
    """On/off switch drawn like CeleauCloud's (filled track when on)."""

    def __init__(self, checked: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(46, 26)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        theme.manager().changed.connect(self.update)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(46, 26)

    def paintEvent(self, _event) -> None:  # noqa: N802
        t = theme.tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(1, 1, self.width() - 2, self.height() - 2)
        on = self.isChecked()
        enabled = self.isEnabled()
        if on:
            p.setPen(QPen(QColor(t.fg if enabled else t.outline_variant), 1))
            p.setBrush(QColor(t.fg if enabled else t.outline_variant))
        else:
            p.setPen(QPen(QColor(t.outline if enabled else t.outline_variant), 1.5))
            p.setBrush(QColor(t.bg))
        p.drawRoundedRect(track, track.height() / 2, track.height() / 2)
        d = track.height() - (8 if on else 10)
        x = track.right() - d - 4 if on else track.left() + 5
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.bg if on else (t.outline if enabled else t.outline_variant)))
        p.drawEllipse(QRectF(x, track.center().y() - d / 2, d, d))
        if self.hasFocus():
            p.setPen(QPen(QColor(t.fg), 1, Qt.PenStyle.DotLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 13, 13)
        p.end()


class SwitchRow(QWidget):
    """Title + description on the left, switch on the right (list tile)."""

    def __init__(self, title: str, description: str, checked: bool,
                 parent: QWidget | None = None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 4, 0, 4)
        row.setSpacing(16)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(label(title, "Strong"))
        texts.addWidget(label(description, "Muted", wrap=True))
        row.addLayout(texts, 1)
        self.switch = Switch(checked)
        self.switch.setAccessibleName(title)
        row.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignVCenter)

    def isChecked(self) -> bool:  # noqa: N802
        return self.switch.isChecked()


class Chip(QPushButton):
    """Checkable rounded chip (transition presets)."""

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setObjectName("Chip")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

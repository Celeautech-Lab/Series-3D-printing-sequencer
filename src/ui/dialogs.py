"""Modal dialogs in the CeleauTech style (replace QMessageBox)."""

from __future__ import annotations

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget,
)

import app_info
from ui.widgets import Button, IconLabel, label


class Dialog(QDialog):
    """Title + optional icon, body layout, button row on the right."""

    def __init__(self, parent: QWidget | None, title: str,
                 icon_name: str | None = None, width: int = 460):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(width)
        self.result_key: str | None = None

        col = QVBoxLayout(self)
        col.setContentsMargins(24, 22, 24, 20)
        col.setSpacing(14)
        head = QHBoxLayout()
        head.setSpacing(12)
        if icon_name:
            head.addWidget(IconLabel(icon_name, 26), 0, Qt.AlignmentFlag.AlignVCenter)
        head.addWidget(label(title, "DialogTitle"), 1)
        col.addLayout(head)
        self.body = QVBoxLayout()
        self.body.setSpacing(10)
        col.addLayout(self.body, 1)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(8)
        self.buttons.setContentsMargins(0, 6, 0, 0)
        col.addLayout(self.buttons)
        self._has_stretch = False

    def _fit_height(self) -> None:
        """Grow to the height the wrapped texts need at the current width.

        Qt computes a window's minimum size without height-for-width, so a
        dialog with wrapped labels can end up too short and its rows overlap.
        """
        layout = self.layout()
        if layout is None:
            return
        needed = (layout.totalHeightForWidth(self.width()) if layout.hasHeightForWidth()
                  else layout.totalMinimumSize().height())
        if self.minimumHeight() != needed:
            self.setMinimumHeight(needed)
        if self.height() < needed:
            self.resize(self.width(), needed)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._fit_height()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_height()

    def add_button(self, key: str, text: str, variant: str = "outlined",
                   icon_name: str | None = None, default: bool = False,
                   left: bool = False, closes: bool = True,
                   on_click=None) -> Button:
        btn = Button(text, icon_name, variant)
        if left:
            self.buttons.insertWidget(0, btn)
        else:
            if not self._has_stretch:
                self.buttons.addStretch(1)
                self._has_stretch = True
            self.buttons.addWidget(btn)
        if default:
            btn.setDefault(True)
            btn.setFocus()

        def clicked() -> None:
            if on_click is not None:
                on_click()
            if closes:
                self.result_key = key
                self.accept()

        btn.clicked.connect(clicked)
        return btn


def ask(parent: QWidget | None, title: str, text: str,
        buttons: list[tuple[str, str, str]], icon_name: str | None = None) -> str | None:
    """Show a message; ``buttons`` = [(key, text, variant)]. Esc returns None."""
    dlg = Dialog(parent, title, icon_name)
    dlg.body.addWidget(label(text, "Muted", wrap=True))
    for i, (key, btn_text, variant) in enumerate(buttons):
        dlg.add_button(key, btn_text, variant, default=i == len(buttons) - 1)
    dlg.exec()
    return dlg.result_key


def error(parent: QWidget | None, title: str, text: str) -> None:
    ask(parent, title, text, [("ok", "OK", "filled")], "warning")


def info(parent: QWidget | None, title: str, text: str) -> None:
    ask(parent, title, text, [("ok", "OK", "filled")], "info")


def open_url(url: str) -> None:
    QDesktopServices.openUrl(QUrl(url))


class ValidationReportDialog(Dialog):
    """Excluded G-code files and serie.csv problems."""

    def __init__(self, parent: QWidget | None, issues: list,
                 csv_errors: list[tuple[str, list[str]]], compat: list | None = None,
                 on_tag=None):
        compat = compat or []
        total = len(issues) + sum(len(items) for _, items in csv_errors) + len(compat)
        super().__init__(parent, "Validation report", "warning", width=560)
        self.resize(600, 480)
        self.body.addWidget(label(
            f"{total} problem(s) found. Excluded files are not loaded in the print order; "
            "compatibility warnings concern the parts with at least one occurrence.",
            "Muted", wrap=True))

        content = QWidget()
        rows = QVBoxLayout(content)
        rows.setContentsMargins(0, 0, 8, 0)
        rows.setSpacing(0)

        if issues:
            rows.addWidget(self._section("Tag validation"))
            for issue in issues:
                rows.addWidget(self._row(issue.path.name, issue.reason))
        for error_type, items in csv_errors:
            rows.addWidget(self._section(error_type))
            for item in items:
                rows.addWidget(self._row(item, None))
        if compat:
            rows.addWidget(self._section("Compatibility of the selected parts"))
            for warning in compat:
                rows.addWidget(self._row(warning.title, warning.detail))
        rows.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)
        self.body.addWidget(scroll, 1)

        self.add_button("doc", "Documentation", "text", "open", left=True,
                        closes=False, on_click=lambda: open_url(app_info.DOC_URL))
        if on_tag is not None and issues:
            # Closes the report first, then opens the tagging dialog.
            self.add_button("tag", "Tag files…", "outlined", "tag", left=False)
            self.finished.connect(lambda _r: on_tag() if self.result_key == "tag" else None)
        self.add_button("ok", "OK", "filled", default=True)

    @staticmethod
    def _section(text: str) -> QWidget:
        lab = label(text.upper(), "TileLabel")
        lab.setContentsMargins(0, 14, 0, 6)
        return lab

    @staticmethod
    def _row(title: str, detail: str | None) -> QWidget:
        frame = QFrame()
        frame.setObjectName("Issue")
        col = QVBoxLayout(frame)
        col.setContentsMargins(0, 10, 0, 10)
        col.setSpacing(2)
        col.addWidget(label(title, "Strong", wrap=True, selectable=True))
        if detail:
            col.addWidget(label(detail, "Muted", wrap=True))
        return frame

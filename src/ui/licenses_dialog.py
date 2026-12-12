"""Licenses: the application's own license and the third-party notices."""

from __future__ import annotations

from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QPlainTextEdit, QWidget

import resources
from ui import theme
from ui.dialogs import Dialog
from ui.widgets import Chip, label

DOCUMENTS = [
    ("Third-party notices", ("licenses", "THIRD_PARTY_NOTICES.txt")),
    ("This application", None),
    ("GNU LGPL 3.0", ("licenses", "LGPL-3.0.txt")),
    ("GNU GPL 3.0", ("licenses", "GPL-3.0.txt")),
    ("Python (PSF)", ("licenses", "Python-PSF-2.0.txt")),
]


def read_document(parts) -> str:
    path = (resources.bundle_root() / "LICENSE") if parts is None else resources.asset(*parts)
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return f"{path.name} is missing from this build."


class LicensesDialog(Dialog):
    def __init__(self, parent: QWidget | None):
        super().__init__(parent, "Licenses", "info", width=720)
        self.resize(780, 620)
        self.body.addWidget(label(
            "Print Series Generator is under the PolyForm Noncommercial License 1.0.0. "
            "The libraries it bundles keep their own licenses.", "Muted", wrap=True))
        row = QHBoxLayout()
        row.setSpacing(8)
        group = QButtonGroup(self)
        group.setExclusive(True)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setFont(theme.mono_font(12))
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.text.setMinimumHeight(380)
        self.chips = {}
        for i, (title, parts) in enumerate(DOCUMENTS):
            chip = Chip(title)
            chip.clicked.connect(lambda _=False, p=parts: self.show_document(p))
            group.addButton(chip)
            row.addWidget(chip)
            self.chips[title] = chip
            if i == 0:
                chip.setChecked(True)
        row.addStretch(1)
        self.body.addLayout(row)
        self.body.addWidget(self.text, 1)
        self.add_button("ok", "Close", "filled", default=True)
        self.show_document(DOCUMENTS[0][1])

    def show_document(self, parts) -> None:
        self.text.setPlainText(read_document(parts))
        self.text.moveCursor(self.text.textCursor().MoveOperation.Start)

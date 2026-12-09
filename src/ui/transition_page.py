"""Editor of the inter-part transition G-code."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QPlainTextEdit, QVBoxLayout, QWidget

import settings
from ui import dialogs, theme
from ui.widgets import AppBar, Button, Card, IconLabel, label


class TransitionPage(QWidget):
    message = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.saved_text = settings.load_transition()

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        bar = AppBar("Transition G-code")
        restore = Button("Restore default", "restore", "outlined")
        restore.clicked.connect(self._restore_default)
        bar.actions.addWidget(restore)
        root.addWidget(bar)

        content = QVBoxLayout()
        content.setContentsMargins(24, 20, 24, 20)
        content.setSpacing(16)
        root.addLayout(content, 1)

        warning = Card("Adapt this block to your machine", None, "warning")
        warning.body.addWidget(label(
            "The default block is an example for a Klipper belt printer, not a "
            "machine-ready routine. Check the belt distance, speed, endstop, "
            "positioning mode (G90/G91, M82/M83) and the state expected by the next "
            "part, then test it without a part before a production series.",
            "Muted", wrap=True))
        content.addWidget(warning)

        card = Card("Inter-part transition",
                    "Inserted as is after every part, including the last one, "
                    "before the final ; BODYEND.", "transition")
        self.editor = QPlainTextEdit()
        self.editor.setFont(theme.mono_font(13))
        self.editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.editor.setTabChangesFocus(False)
        self.editor.setPlainText(self.saved_text)
        self.editor.setAccessibleName("Transition G-code")
        self.editor.textChanged.connect(self._update_state)
        card.body.addWidget(self.editor, 1)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.state_icon = IconLabel("check", 16, "muted")
        self.state_label = label("", "Muted")
        row.addWidget(self.state_icon, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.state_label, 1)
        self.discard_btn = Button("Discard changes", None, "outlined")
        self.discard_btn.clicked.connect(self.discard)
        self.save_btn = Button("Save", "save", "filled")
        self.save_btn.clicked.connect(self._save_clicked)
        row.addWidget(self.discard_btn)
        row.addWidget(self.save_btn)
        card.body.addLayout(row)
        content.addWidget(card, 1)

        self._update_state()

    # ----------------------------------------------------------------- state

    def is_dirty(self) -> bool:
        return self.editor.toPlainText() != self.saved_text

    def _update_state(self) -> None:
        dirty = self.is_dirty()
        self.state_label.setText("Unsaved changes" if dirty else "Saved")
        self.state_icon.setVisible(not dirty)
        self.discard_btn.setEnabled(dirty)
        self.save_btn.setEnabled(dirty)

    # --------------------------------------------------------------- actions

    def save(self) -> bool:
        text = self.editor.toPlainText()
        try:
            settings.save_transition(text)
        except OSError as exc:
            dialogs.error(self.window(), "Transition not saved", str(exc))
            return False
        self.saved_text = text
        self._update_state()
        return True

    def _save_clicked(self) -> None:
        if self.save():
            self.message.emit("Transition G-code saved")

    def discard(self) -> None:
        self.editor.setPlainText(self.saved_text)

    def _restore_default(self) -> None:
        choice = dialogs.ask(
            self.window(), "Restore default",
            "Replace the current transition with the default block? "
            "The current text is lost.",
            [("cancel", "Cancel", "outlined"), ("restore", "Restore", "filled")],
            "restore")
        if choice != "restore":
            return
        try:
            default = settings.reset_transition()
        except OSError as exc:
            dialogs.error(self.window(), "Transition not saved", str(exc))
            return
        self.saved_text = default
        self.editor.setPlainText(default)
        self.message.emit("Default transition restored")

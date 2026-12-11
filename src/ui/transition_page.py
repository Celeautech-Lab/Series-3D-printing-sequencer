"""Transition G-code: named presets, editor and variables."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox, QButtonGroup, QDoubleSpinBox, QHBoxLayout, QLineEdit, QMenu,
    QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

import sequencer
import settings
import snippets
from ui import dialogs, theme
from ui.dialogs import Dialog
from ui.widgets import AppBar, Button, Card, Chip, IconLabel, label

MAX_NAME = 40


def ask_name(parent: QWidget, title: str, current: str, taken: set[str]) -> str | None:
    """Ask for a unique, non-empty preset name."""
    dlg = Dialog(parent, title, None, width=420)
    edit = QLineEdit(current)
    edit.setMaxLength(MAX_NAME)
    edit.selectAll()
    error = label("", "Muted")
    dlg.body.addWidget(edit)
    dlg.body.addWidget(error)
    result: dict[str, str] = {}

    def accept() -> None:
        name = edit.text().strip()
        if not name:
            error.setText("Enter a name.")
        elif name in taken:
            error.setText("A preset with this name already exists.")
        else:
            result["name"] = name
            dlg.result_key = "ok"
            dlg.accept()

    dlg.add_button("cancel", "Cancel", "outlined")
    dlg.add_button("ok", "OK", "filled", default=True, closes=False, on_click=accept)
    edit.returnPressed.connect(accept)
    edit.setFocus()
    dlg.exec()
    return result.get("name")


class TransitionPage(QWidget):
    message = Signal(str)
    saved_changed = Signal()  # active preset or its saved G-code changed

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.presets, self.active = settings.load_presets()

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

        # ---- Presets
        presets_card = Card("Presets",
                            "One transition per machine or setup. The selected preset is "
                            "used for generation.", "settings")
        row = QHBoxLayout()
        row.setSpacing(8)
        self.chips_row = QHBoxLayout()
        self.chips_row.setSpacing(8)
        row.addLayout(self.chips_row)
        row.addStretch(1)
        self.new_btn = Button("New", "plus", "text")
        self.new_btn.setToolTip("New preset, starting from a copy of the selected one")
        self.rename_btn = Button("Rename", None, "text")
        self.delete_btn = Button("Delete", "close", "text")
        self.new_btn.clicked.connect(self._new_preset)
        self.rename_btn.clicked.connect(self._rename_preset)
        self.delete_btn.clicked.connect(self._delete_preset)
        for b in (self.new_btn, self.rename_btn, self.delete_btn):
            row.addWidget(b)
        presets_card.body.addLayout(row)

        duration_row = QHBoxLayout()
        duration_row.setSpacing(10)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(label("Measured duration of one transition", "Strong"))
        texts.addWidget(label("Time it really takes on the machine (lift, ejection, homing). "
                              "Used for the total duration and the planning; 0 = not set.",
                              "Muted", wrap=True))
        duration_row.addLayout(texts, 1)
        self.duration = QDoubleSpinBox()
        self.duration.setRange(0, 3600)
        self.duration.setDecimals(0)
        self.duration.setSuffix(" s")
        self.duration.setSpecialValueText("Not set")
        self.duration.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.duration.setFixedWidth(120)
        self.duration.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.duration.editingFinished.connect(self._save_duration)
        duration_row.addWidget(self.duration, 0, Qt.AlignmentFlag.AlignVCenter)
        presets_card.body.addLayout(duration_row)
        content.addWidget(presets_card)
        self.chip_group = QButtonGroup(self)
        self.chip_group.setExclusive(True)
        self._chips: dict[str, Chip] = {}

        # ---- Editor
        card = Card("Inter-part transition",
                    "Inserted after every part, including the last one, before the "
                    "final ; BODYEND.", "transition")
        self.editor = QPlainTextEdit()
        self.editor.setFont(theme.mono_font(13))
        self.editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.editor.setAccessibleName("Transition G-code")
        self.editor.textChanged.connect(self._update_state)
        card.body.addWidget(self.editor, 1)

        tokens = QHBoxLayout()
        tokens.setSpacing(6)
        tokens.addWidget(label("Variables (part just printed):", "Muted"))
        for name in sequencer.TRANSITION_VARIABLES:
            btn = QPushButton("{" + name + "}")
            btn.setObjectName("Token")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip({
                "PART_INDEX": "Number of the part in the series (1…N)",
                "PART_COUNT": "Number of parts in the series (N)",
                "PART_NAME": "File name of the part",
                "CYCLE": "Current cycle (1…C)",
                "CYCLE_COUNT": "Number of cycles (C)",
            }[name] + ". Example: M117 Part {PART_INDEX}/{PART_COUNT}")
            btn.clicked.connect(lambda _=False, t="{" + name + "}": self._insert(t))
            tokens.addWidget(btn)
        tokens.addStretch(1)
        self.snippet_btn = Button("Insert snippet", "plus", "outlined")
        self.snippet_btn.setToolTip("Ready-made blocks; replace every <SET_…> value with yours")
        menu = QMenu(self)
        for title, description, code in snippets.SNIPPETS:
            action = menu.addAction(title, lambda c=code: self._insert_block(c))
            action.setToolTip(description)
        menu.setToolTipsVisible(True)
        self.snippet_btn.setMenu(menu)
        tokens.addWidget(self.snippet_btn)
        card.body.addLayout(tokens)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.state_icon = IconLabel("check", 16, "muted")
        self.state_label = label("", "Muted")
        bottom.addWidget(self.state_icon, 0, Qt.AlignmentFlag.AlignVCenter)
        bottom.addWidget(self.state_label, 1)
        self.discard_btn = Button("Discard changes", None, "outlined")
        self.discard_btn.clicked.connect(self.discard)
        self.save_btn = Button("Save", "save", "filled")
        self.save_btn.clicked.connect(self._save_clicked)
        bottom.addWidget(self.discard_btn)
        bottom.addWidget(self.save_btn)
        card.body.addLayout(bottom)
        content.addWidget(card, 1)

        self._rebuild_chips()
        self.editor.setPlainText(self.saved_text)
        self._load_duration()
        self._update_state()

    # ----------------------------------------------------------------- state

    @property
    def saved_text(self) -> str:
        return dict(self.presets)[self.active]

    def is_dirty(self) -> bool:
        return self.editor.toPlainText() != self.saved_text

    def _update_state(self) -> None:
        dirty = self.is_dirty()
        self.state_label.setText("Unsaved changes" if dirty else f"Saved in “{self.active}”")
        self.state_icon.setVisible(not dirty)
        self.discard_btn.setEnabled(dirty)
        self.save_btn.setEnabled(dirty)
        self.delete_btn.setEnabled(len(self.presets) > 1)

    def _rebuild_chips(self) -> None:
        for chip in self._chips.values():
            self.chip_group.removeButton(chip)
            self.chips_row.removeWidget(chip)
            chip.hide()  # deleteLater only runs on the next event loop turn
            chip.deleteLater()
        self._chips = {}
        for name, _ in self.presets:
            chip = Chip(name)
            chip.setChecked(name == self.active)
            chip.clicked.connect(lambda _=False, n=name: self._select(n))
            self.chip_group.addButton(chip)
            self.chips_row.addWidget(chip)
            self._chips[name] = chip

    def _persist(self) -> bool:
        try:
            settings.save_presets(self.presets, self.active)
        except (OSError, ValueError) as exc:
            dialogs.error(self.window(), "Presets not saved", str(exc))
            return False
        return True

    def _resolve_unsaved(self) -> bool:
        """Ask what to do with unsaved edits; False = cancel the action."""
        if not self.is_dirty():
            return True
        choice = dialogs.ask(
            self.window(), "Unsaved transition",
            f"The preset “{self.active}” has unsaved changes.",
            [("cancel", "Cancel", "text"), ("discard", "Discard", "outlined"),
             ("save", "Save", "filled")], "warning")
        if choice == "save":
            return self.save()
        if choice == "discard":
            self.discard()
            return True
        return False

    # --------------------------------------------------------------- presets

    def _select(self, name: str) -> None:
        if name == self.active:
            return
        if not self._resolve_unsaved():
            self._chips[self.active].setChecked(True)
            return
        self.active = name
        self._persist()
        self.editor.setPlainText(self.saved_text)
        self._load_duration()
        self._update_state()
        self.saved_changed.emit()

    def _new_preset(self) -> None:
        if not self._resolve_unsaved():
            return
        taken = {n for n, _ in self.presets}
        name = ask_name(self.window(), "New preset", f"{self.active} copy", taken)
        if not name:
            return
        duration = self.duration_s()
        self.presets.append((name, self.saved_text))
        self.active = name
        if self._persist():
            if duration:
                settings.save_duration(name, duration)
            self._load_duration()
            self._rebuild_chips()
            self._update_state()
            self.saved_changed.emit()
            self.message.emit(f"Preset “{name}” created")

    def _rename_preset(self) -> None:
        taken = {n for n, _ in self.presets} - {self.active}
        name = ask_name(self.window(), "Rename preset", self.active, taken)
        if not name or name == self.active:
            return
        old = self.active
        durations = settings.load_durations()
        self.presets = [(name if n == old else n, g) for n, g in self.presets]
        self.active = name
        try:
            settings.save_presets(self.presets, self.active,
                                  {name: durations.get(old), old: None})
        except (OSError, ValueError) as exc:
            dialogs.error(self.window(), "Presets not saved", str(exc))
            return
        self._rebuild_chips()
        self._update_state()
        self.saved_changed.emit()

    def _delete_preset(self) -> None:
        if len(self.presets) <= 1:
            return
        choice = dialogs.ask(
            self.window(), "Delete preset",
            f"Delete the preset “{self.active}”? Its G-code is lost.",
            [("cancel", "Cancel", "outlined"), ("delete", "Delete", "filled")], "warning")
        if choice != "delete":
            return
        removed = self.active
        self.presets = [(n, g) for n, g in self.presets if n != removed]
        self.active = self.presets[0][0]
        if self._persist():
            self._rebuild_chips()
            self.editor.setPlainText(self.saved_text)
            self._load_duration()
            self._update_state()
            self.saved_changed.emit()
            self.message.emit(f"Preset “{removed}” deleted")

    # -------------------------------------------------------------- duration

    def duration_s(self) -> float | None:
        """Measured duration of the selected preset, or None."""
        return settings.load_durations().get(self.active)

    def _load_duration(self) -> None:
        self.duration.blockSignals(True)
        self.duration.setValue(self.duration_s() or 0)
        self.duration.blockSignals(False)

    def _save_duration(self) -> None:
        value = self.duration.value()
        if (self.duration_s() or 0) == value:
            return
        try:
            settings.save_duration(self.active, value if value > 0 else None)
        except (OSError, KeyError) as exc:
            dialogs.error(self.window(), "Duration not saved", str(exc))
            return
        self.saved_changed.emit()

    # --------------------------------------------------------------- editing

    def _insert_block(self, code: str) -> None:
        """Insert a snippet on its own lines at the cursor."""
        cursor = self.editor.textCursor()
        cursor.movePosition(cursor.MoveOperation.EndOfLine)
        prefix = "\n" if cursor.block().text().strip() else ""
        cursor.insertText(prefix + code + "\n")
        self.editor.setTextCursor(cursor)
        self.editor.setFocus()
        if "<SET_" in code:
            self.message.emit("Replace every <SET_…> value before saving")

    def _insert(self, token: str) -> None:
        self.editor.insertPlainText(token)
        self.editor.setFocus()

    def save(self) -> bool:
        text = self.editor.toPlainText()
        previous = self.presets
        self.presets = [(n, text if n == self.active else g) for n, g in self.presets]
        if not self._persist():
            self.presets = previous
            return False
        self._update_state()
        self.saved_changed.emit()
        return True

    def _save_clicked(self) -> None:
        if self.save():
            self.message.emit("Transition G-code saved")

    def discard(self) -> None:
        self.editor.setPlainText(self.saved_text)

    def _restore_default(self) -> None:
        choice = dialogs.ask(
            self.window(), "Restore default",
            f"Replace the G-code of “{self.active}” with the default block? "
            "The current text is lost.",
            [("cancel", "Cancel", "outlined"), ("restore", "Restore", "filled")],
            "restore")
        if choice != "restore":
            return
        self.editor.setPlainText(settings.default_transition())
        if self.save():
            self.message.emit("Default transition restored")

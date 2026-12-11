"""Preview and write tagged copies of untagged slicer files."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QScrollArea, QVBoxLayout, QWidget

import tagging
from ui import theme
from ui.dialogs import Dialog
from ui.widgets import label
from validator import BODYEND_TAG, BODYSTART_TAG

TAGGED_DIR = "tagged"


def _preview(context: list[str], insert_at: int, tag: str) -> str:
    out = []
    for i, line in enumerate(context):
        if i == insert_at:
            out.append(f"+ {tag}")
        out.append(f"  {line}")
    if insert_at >= len(context):
        out.append(f"+ {tag}")
    return "\n".join(out)


class TaggingDialog(Dialog):
    """``paths``: tag-invalid files. Copies go to ``<folder>/tagged/``."""

    def __init__(self, parent: QWidget | None, folder: Path, paths: list[Path]):
        super().__init__(parent, "Tag files", "tag", width=640)
        self.resize(700, 600)
        self.target_dir = folder / TAGGED_DIR
        self.written: list[Path] = []
        self.skipped: list[str] = []
        self.proposals: list[tagging.Proposal] = []
        no_guess: list[str] = []
        for path in paths:
            try:
                prop = tagging.propose(path)
            except OSError:
                prop = None
            if prop is None:
                no_guess.append(path.name)
            else:
                self.proposals.append(prop)

        self.body.addWidget(label(
            "Proposed positions: BODYSTART before the first layer marker of the slicer, "
            "BODYEND after the last move that extrudes. The final retraction and lift stay "
            "in the footer, so the transition must clear the part. Check each preview; the "
            f"originals are not modified, tagged copies go to “{TAGGED_DIR}/”.",
            "Muted", wrap=True))

        content = QWidget()
        rows = QVBoxLayout(content)
        rows.setContentsMargins(0, 0, 8, 0)
        rows.setSpacing(0)
        for prop in self.proposals:
            frame = QFrame()
            frame.setObjectName("Issue")
            col = QVBoxLayout(frame)
            col.setContentsMargins(0, 10, 0, 10)
            col.setSpacing(4)
            col.addWidget(label(prop.path.name, "Strong"))
            col.addWidget(label(f"BODYSTART before “{prop.marker}” (line {prop.start_line + 1}), "
                                f"BODYEND after line {prop.end_line + 1}", "Muted", wrap=True))
            start_at = min(tagging.CONTEXT, prop.start_line)
            end_at = min(tagging.CONTEXT, prop.end_line + 1)
            for title, text in (
                    ("Start of the body", _preview(prop.start_context, start_at, BODYSTART_TAG)),
                    ("End of the body", _preview(prop.end_context, end_at, BODYEND_TAG))):
                col.addWidget(label(title, "TileLabel"))
                code = QLabel(text)
                code.setFont(theme.mono_font(11))
                code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                col.addWidget(code)
            rows.addWidget(frame)
        if no_guess:
            frame = QFrame()
            frame.setObjectName("Issue")
            col = QVBoxLayout(frame)
            col.setContentsMargins(0, 10, 0, 10)
            col.addWidget(label("No safe guess", "Strong"))
            col.addWidget(label(
                f"{', '.join(no_guess)}: no layer marker or no extruding move found, or the "
                "file is already partly tagged. Add the tags by hand or in the slicer "
                "(Settings → Slicer setup).", "Muted", wrap=True))
            rows.addWidget(frame)
        rows.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)
        scroll.setMinimumHeight(260)
        self.body.addWidget(scroll, 1)

        self.add_button("cancel", "Cancel", "outlined")
        write = self.add_button("write", f"Write {len(self.proposals)} tagged cop"
                                f"{'y' if len(self.proposals) == 1 else 'ies'}",
                                "filled", "tag", default=True, closes=False,
                                on_click=self._write)
        write.setEnabled(bool(self.proposals))

    def _write(self) -> None:
        for prop in self.proposals:
            try:
                self.written.append(tagging.write_tagged(prop, self.target_dir))
            except FileExistsError:
                self.skipped.append(f"{prop.path.name} (already in {TAGGED_DIR}/)")
            except OSError as exc:
                self.skipped.append(f"{prop.path.name} ({exc})")
        self.result_key = "write"
        self.accept()

"""Generation dialog: summary, compatibility warnings, resume and options."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

import gcode_meta
import sequencer
import settings
from ui.dialogs import Dialog
from ui.widgets import IconLabel, MetricTile, Stepper, SwitchRow, label


def cost_text(grams: float | None, price_per_kg: float | None) -> str | None:
    if grams is None or not price_per_kg:
        return None
    return f"≈ {grams / 1000 * price_per_kg:.2f} € at {price_per_kg:g} €/kg"


class GenerateDialog(Dialog):
    def __init__(self, parent: QWidget | None, part_metas: list[gcode_meta.FileMeta],
                 warnings: list[gcode_meta.CompatWarning], preset_name: str):
        """``part_metas``: one entry per part, in print order."""
        super().__init__(parent, "Generate G-code", "generate", width=680)
        options = settings.load_options()
        self._parts = part_metas

        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        self.parts_tile = MetricTile("check", "Parts")
        self.time_tile = MetricTile("sequence", "Estimated time")
        self.fil_tile = MetricTile("file", "Filament")
        for tile in (self.parts_tile, self.time_tile, self.fil_tile):
            tiles.addWidget(tile, 1)
        self.body.addLayout(tiles)
        self._price = options["filament_price_per_kg"]

        self.body.addWidget(label(
            f"Transition: {preset_name}. Slicer estimates per file; transitions, "
            "heating and ejection are not included.", "Muted", wrap=True))

        if warnings:
            self.body.addWidget(self._warnings(warnings))

        start_row = QHBoxLayout()
        start_row.setSpacing(16)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(label("Start at part", "Strong"))
        texts.addWidget(label(
            "Resume an interrupted series. The header (heating, homing) is taken "
            "from the file of that part.", "Muted", wrap=True))
        start_row.addLayout(texts, 1)
        self.start = Stepper(1, max(1, len(part_metas)), 1)
        self.start.valueChanged.connect(self._refresh)
        start_row.addWidget(self.start, 0, Qt.AlignmentFlag.AlignVCenter)
        self.body.addLayout(start_row)

        self.markers = SwitchRow(
            "Part markers",
            "Comment “; PART i/N - file - cycle c/C” before each part. No effect on the machine.",
            options["part_markers"])
        self.m117 = SwitchRow(
            "Progress message (M117)",
            "Shows “Part i/N” on the printer display. The firmware must support "
            "M117 (Klipper: [display_status]).",
            options["progress_m117"])
        self.body.addWidget(self.markers)
        self.body.addWidget(self.m117)

        self.add_button("cancel", "Cancel", "outlined")
        self.add_button("generate", "Generate anyway" if warnings else "Generate",
                        "filled", "generate", default=True)
        self._refresh()

    def _warnings(self, warnings) -> QWidget:
        content = QWidget()
        col = QVBoxLayout(content)
        col.setContentsMargins(0, 0, 8, 0)
        col.setSpacing(0)
        for w in warnings:
            frame = QFrame()
            frame.setObjectName("Issue")
            row = QHBoxLayout(frame)
            row.setContentsMargins(0, 10, 0, 10)
            row.setSpacing(10)
            row.addWidget(IconLabel("warning", 18), 0, Qt.AlignmentFlag.AlignTop)
            texts = QVBoxLayout()
            texts.setSpacing(2)
            texts.addWidget(label(w.title, "Strong", wrap=True))
            texts.addWidget(label(w.detail, "Muted", wrap=True, selectable=True))
            row.addLayout(texts, 1)
            col.addWidget(frame)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)
        scroll.setMaximumHeight(220)
        scroll.setMinimumHeight(min(220, 74 * len(warnings)))
        return scroll

    def _refresh(self, *_args) -> None:
        total = len(self._parts)
        start = self.start.value()
        rest = self._parts[start - 1:]
        self.parts_tile.set_value(
            str(len(rest)), f"of {total}, from part {start}" if start > 1 else None)
        no_time = {m.path.name for m in rest if m.time_s is None}
        no_weight = {m.path.name for m in rest if m.filament_g is None}
        time_s = None if no_time or not rest else sum(m.time_s for m in rest)
        grams = None if no_weight or not rest else sum(m.filament_g for m in rest)
        self.time_tile.set_value(
            gcode_meta.format_duration(time_s),
            f"No estimate in {len(no_time)} file(s)" if no_time else None)
        detail = (f"No weight in {len(no_weight)} file(s)" if no_weight
                  else cost_text(grams, self._price))
        self.fil_tile.set_value(gcode_meta.format_mass(grams), detail)

    def options(self) -> sequencer.ComposeOptions:
        return sequencer.ComposeOptions(
            start_part=self.start.value(),
            part_markers=self.markers.isChecked(),
            progress_m117=self.m117.isChecked(),
        )

    def remember_options(self) -> None:
        try:
            settings.save_options(part_markers=self.markers.isChecked(),
                                  progress_m117=self.m117.isChecked())
        except OSError:
            pass

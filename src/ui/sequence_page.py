"""Main page: source folder, print order, cycles, export.

The behaviour is the one of version 1.x (folder scan, tag validation,
``serie.csv`` import, composition); only the presentation changed.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QHBoxLayout, QStackedWidget,
    QVBoxLayout, QWidget,
)

import csv_parser
import sequencer
from plan import ExecutionPlan, PlanItem
from ui import dialogs
from ui.sequence_table import SequenceTable
from ui.widgets import (
    AppBar, Button, Card, EmptyState, MetricTile, Pill, Stepper, label,
)
from validator import check_files

GCODE_EXTENSIONS = {".gcode", ".gco", ".g"}
SERIE_CSV_NAME = "serie.csv"
MAX_CYCLES = 9999  # serie.csv accepts any cycles value >= 1


class SequencePage(QWidget):
    generated = Signal(object, object)  # ExecutionPlan, Path
    message = Signal(str)

    def __init__(self, get_transition: Callable[[], str | None],
                 parent: QWidget | None = None):
        super().__init__(parent)
        self._get_transition = get_transition
        self.selected_folder: Path | None = None
        self.valid_files: list[Path] = []
        self.invalid_files: list[Path] = []
        self.issues: list = []
        self.csv_errors: list[tuple[str, list[str]]] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        bar = AppBar("Print sequence")
        self.select_btn = Button("Select folder", "folder", "outlined")
        self.select_btn.clicked.connect(self.select_folder)
        bar.actions.addWidget(self.select_btn)
        root.addWidget(bar)

        content = QVBoxLayout()
        content.setContentsMargins(24, 20, 24, 16)
        content.setSpacing(16)
        root.addLayout(content, 1)

        # ---- Source folder
        self.folder_card = Card("Source folder", "No folder selected", "folder")
        self.status_pill = Pill("")
        self.status_pill.hide()
        self.report_btn = Button("View report", "warning", "text")
        self.report_btn.hide()
        self.report_btn.clicked.connect(self._show_report)
        self.folder_card.trailing.addWidget(self.status_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        self.folder_card.trailing.addWidget(self.report_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self.folder_card.body.setContentsMargins(0, 0, 0, 4)
        content.addWidget(self.folder_card)

        # ---- Print order
        order = Card("Print order",
                     "Drag rows to reorder. Double-click an occurrence (or press +/−) to change it.",
                     "sequence", body_margins=(8, 0, 8, 8))
        self.stack = QStackedWidget()
        empty_btn = Button("Select folder", "folder", "filled")
        empty_btn.clicked.connect(self.select_folder)
        self.stack.addWidget(EmptyState(
            "file", "No folder selected",
            "Choose the folder that directly contains your tagged G-code files "
            "(.gcode, .gco, .g). A serie.csv in that folder is loaded automatically.",
            empty_btn))
        self.table = SequenceTable()
        self.table.changed.connect(self._update_totals)
        self.stack.addWidget(self.table)
        order.body.addWidget(self.stack, 1)
        content.addWidget(order, 1)

        # ---- Cycles and totals
        summary = QHBoxLayout()
        summary.setSpacing(12)
        cycles_card = Card("Cycles", "The print order is repeated this many times.")
        self.cycles = Stepper(1, MAX_CYCLES, 1)
        self.cycles.valueChanged.connect(lambda _v: self._update_totals())
        cycles_card.body.addWidget(self.cycles, 0, Qt.AlignmentFlag.AlignLeft)
        summary.addWidget(cycles_card, 0)
        self.per_cycle_tile = MetricTile("sequence", "Parts per cycle")
        self.total_tile = MetricTile("check", "Total parts")
        self.files_tile = MetricTile("file", "Valid files")
        for tile in (self.per_cycle_tile, self.total_tile, self.files_tile):
            summary.addWidget(tile, 1)
        content.addLayout(summary)

        # ---- Footer actions
        footer = QFrame()
        footer.setObjectName("Footer")
        row = QHBoxLayout(footer)
        row.setContentsMargins(24, 12, 24, 12)
        row.setSpacing(8)
        self.formula = label("", "Muted")
        row.addWidget(self.formula, 1)
        self.save_btn = Button("Save series", "save", "outlined")
        self.save_btn.setToolTip(f"Write {SERIE_CSV_NAME} in the source folder")
        self.save_btn.clicked.connect(self.save_series)
        self.generate_btn = Button("Generate G-code", "generate", "filled")
        self.generate_btn.clicked.connect(self.generate_gcode)
        row.addWidget(self.save_btn)
        row.addWidget(self.generate_btn)
        root.addWidget(footer)

        self._update_totals()

    # ================================================================ folder

    def select_folder(self) -> None:
        start = str(self.selected_folder) if self.selected_folder else ""
        folder = QFileDialog.getExistingDirectory(self, "Select folder", start)
        if folder:
            self.load_folder(Path(folder))

    @staticmethod
    def _scan_gcode_files(folder: Path) -> list[Path]:
        return sorted(
            f for f in folder.glob("*")
            if f.is_file() and f.suffix.lower() in GCODE_EXTENSIONS
        )

    def load_folder(self, folder: Path, show_report: bool = True) -> bool:
        """Scan, validate and load a folder (same rules as version 1.x)."""
        gcode_files = self._scan_gcode_files(folder)
        if not gcode_files:
            dialogs.error(self, "No G-code files",
                          f"No .gcode, .gco or .g file was found in:\n{folder}")
            return False

        self.selected_folder = folder
        self.issues = check_files(gcode_files)
        invalid_paths = {issue.path for issue in self.issues}
        self.valid_files = [f for f in gcode_files if f not in invalid_paths]
        self.invalid_files = [f for f in gcode_files if f in invalid_paths]

        csv_config = None
        self.csv_errors = []
        csv_path = folder / SERIE_CSV_NAME
        if csv_path.exists():
            try:
                csv_config = csv_parser.parse_serie_csv(csv_path)
                valid_names = {f.name for f in self.valid_files}
                invalid_names = {f.name for f in self.invalid_files}
                missing, excluded, kept = [], [], []
                for item in csv_config.items:
                    if item.filename in valid_names:
                        kept.append(item)
                    elif item.filename in invalid_names:
                        excluded.append(item.filename)
                    else:
                        missing.append(item.filename)
                csv_config = csv_parser.SerieConfig(cycles=csv_config.cycles, items=kept)
                if missing:
                    self.csv_errors.append(("Listed in serie.csv but not found", missing))
                if excluded:
                    self.csv_errors.append(("Listed in serie.csv but tag-invalid", excluded))
            except csv_parser.CSVFormatError as exc:
                csv_config = None
                self.csv_errors.append(("serie.csv format error", [str(exc)]))

        self._populate(csv_config)
        self._update_folder_card()
        if show_report and (self.issues or self.csv_errors):
            self._show_report()
        elif not self.issues and not self.csv_errors:
            self.message.emit(f"{len(self.valid_files)} valid file(s) loaded")
        return True

    def _populate(self, csv_config: csv_parser.SerieConfig | None) -> None:
        csv_map: dict[str, int] = {}
        ordered: list[Path] = []
        if csv_config:
            for csv_item in csv_config.items:
                csv_map[csv_item.filename] = csv_item.occurrences
                for f in self.valid_files:
                    if f.name == csv_item.filename:
                        ordered.append(f)
                        break
            self.cycles.setValue(min(csv_config.cycles, MAX_CYCLES))
        for f in self.valid_files:
            if f not in ordered:
                ordered.append(f)
        self.table.set_rows([(f, csv_map.get(f.name, 0)) for f in ordered])
        self.stack.setCurrentWidget(self.table)

    def _update_folder_card(self) -> None:
        self.folder_card.set_subtitle(str(self.selected_folder) if self.selected_folder
                                      else "No folder selected")
        problems = len(self.issues) + sum(len(i) for _, i in self.csv_errors)
        if self.selected_folder is None:
            self.status_pill.hide()
        elif self.issues:
            self.status_pill.set_state(f"{len(self.issues)} excluded", False)
            self.status_pill.show()
        else:
            self.status_pill.set_state("All files valid", True)
            self.status_pill.show()
        self.report_btn.setVisible(problems > 0)
        self.files_tile.set_value(
            f"{len(self.valid_files)}" + (f" / {len(self.valid_files) + len(self.invalid_files)}"
                                          if self.invalid_files else ""))

    def _show_report(self) -> None:
        dialogs.ValidationReportDialog(self.window(), self.issues, self.csv_errors).exec()

    # ================================================================ totals

    def _update_totals(self) -> None:
        per_cycle = self.table.parts_per_cycle()
        cycles = self.cycles.value()
        total = per_cycle * cycles
        self.per_cycle_tile.set_value(str(per_cycle))
        self.total_tile.set_value(str(total))
        if not self.selected_folder:
            self.files_tile.set_value("0")
        if per_cycle:
            self.formula.setText(
                f"{cycles} cycle{'s' if cycles > 1 else ''} × {per_cycle} parts = {total} parts")
        else:
            self.formula.setText("Set at least one occurrence to generate a series."
                                 if self.valid_files else "")
        self.generate_btn.setEnabled(bool(self.valid_files) and per_cycle > 0)

    # ================================================================ serie.csv

    def save_series(self) -> None:
        target = self.selected_folder
        if target is None:
            chosen = QFileDialog.getExistingDirectory(self, "Select folder to save serie.csv")
            if not chosen:
                return
            target = Path(chosen)
        items = [
            csv_parser.SerieItem(rank=rank, filename=path.name, occurrences=count)
            for rank, (path, count) in enumerate(self.table.rows(), start=1)
        ]
        config = csv_parser.SerieConfig(cycles=self.cycles.value(), items=items)
        try:
            written = csv_parser.write_serie_csv(target / SERIE_CSV_NAME, config)
        except (csv_parser.CSVFormatError, OSError) as exc:
            dialogs.error(self, "Series not saved", str(exc))
            return
        self.message.emit(f"Series saved to {written.name}")

    # ================================================================ G-code

    def generate_gcode(self) -> None:
        if not self.valid_files:
            dialogs.error(self, "Nothing to generate", "No valid G-code file is loaded.")
            return
        cycles = max(1, self.cycles.value())
        valid = {str(f): f for f in self.valid_files}
        items = [PlanItem(valid[str(path)], count)
                 for path, count in self.table.rows()
                 if count > 0 and str(path) in valid]
        if not items:
            dialogs.error(self, "Nothing to generate",
                          "No parts selected: all occurrences are 0.")
            return
        transition = self._get_transition()
        if transition is None:
            return
        plan = ExecutionPlan(mode="normal", repetitions=cycles, items=items)

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            content = sequencer.compose(plan, transition)
        except Exception as exc:  # noqa: BLE001 - shown to the user as is.
            QApplication.restoreOverrideCursor()
            dialogs.error(self, "Composition failed", str(exc))
            return
        QApplication.restoreOverrideCursor()

        start = str((self.selected_folder or Path.home()) / "serie.gcode")
        target, _ = QFileDialog.getSaveFileName(
            self, "Save compiled G-code", start,
            "G-code (*.gcode *.gco *.g);;All files (*)")
        if not target:
            return
        out = Path(target)
        if not out.suffix:
            out = out.with_suffix(".gcode")
        try:
            out.write_text(content, encoding="utf-8")
        except OSError as exc:
            dialogs.error(self, "Save failed", str(exc))
            return

        total = sequencer.count_parts(plan)
        self.generated.emit(plan, out)
        choice = dialogs.ask(
            self.window(), "G-code generated",
            f"{out.name}\n{total} parts · {cycles} cycle{'s' if cycles > 1 else ''}\n\n"
            "Review the whole file (header, bodies, transitions, footer) before "
            "sending it to the printer.",
            [("show", "Show in folder", "outlined"), ("done", "Done", "filled")],
            "check")
        if choice == "show":
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(out.parent)))

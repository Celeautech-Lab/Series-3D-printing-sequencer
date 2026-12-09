"""Main page: source folder, print order, cycles, estimates, export.

Folder loading, validation and composition rules are those of version 1.x
(see ``series.py`` and ``sequencer.py``); this page only presents them.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QHBoxLayout, QProgressDialog,
    QStackedWidget, QVBoxLayout, QWidget,
)

import csv_parser
import gcode_meta
import sequencer
import series
import settings
from plan import ExecutionPlan, PlanItem
from series import SERIE_CSV_NAME
from ui import dialogs
from ui.generate_dialog import GenerateDialog, cost_text
from ui.sequence_table import SequenceTable
from ui.widgets import (
    AppBar, Button, Card, EmptyState, MetricTile, Pill, Stepper, label,
)

MAX_CYCLES = 9999  # serie.csv accepts any cycles value >= 1


class SequencePage(QWidget):
    generated = Signal(object, object)  # ExecutionPlan, Path
    message = Signal(str)

    def __init__(self, get_transition: Callable[[], str | None],
                 current_transition: Callable[[], tuple[str, str]],
                 parent: QWidget | None = None):
        """``get_transition`` may ask about unsaved edits (None = cancel);
        ``current_transition`` returns (preset name, saved G-code)."""
        super().__init__(parent)
        self._get_transition = get_transition
        self._current_transition = current_transition
        self.loaded: series.LoadedFolder | None = None
        self.compat: list[gcode_meta.CompatWarning] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        bar = AppBar("Print sequence")
        self.select_btn = Button("Select folder", "folder", "outlined")
        self.select_btn.setToolTip("Select folder (Ctrl+O). You can also drop a folder on the window.")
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
        self.warning_pill = Pill("")
        self.warning_pill.hide()
        self.report_btn = Button("View report", "warning", "text")
        self.report_btn.hide()
        self.report_btn.clicked.connect(self.show_report)
        for w in (self.status_pill, self.warning_pill, self.report_btn):
            self.folder_card.trailing.addWidget(w, 0, Qt.AlignmentFlag.AlignVCenter)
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
            "Choose or drop the folder that directly contains your tagged G-code files "
            "(.gcode, .gco, .g). A serie.csv in that folder is loaded automatically.",
            empty_btn))
        self.table = SequenceTable()
        self.table.changed.connect(self._on_table_changed)
        self.stack.addWidget(self.table)
        order.body.addWidget(self.stack, 1)
        content.addWidget(order, 1)

        # ---- Cycles and estimates
        summary = QHBoxLayout()
        summary.setSpacing(12)
        cycles_card = Card("Cycles", "Repetitions of the print order.")
        self.cycles = Stepper(1, MAX_CYCLES, 1)
        self.cycles.valueChanged.connect(lambda _v: self._update_totals())
        cycles_card.body.addWidget(self.cycles, 0, Qt.AlignmentFlag.AlignLeft)
        summary.addWidget(cycles_card, 0)
        self.parts_tile = MetricTile("check", "Total parts")
        self.time_tile = MetricTile("sequence", "Estimated time")
        self.fil_tile = MetricTile("file", "Filament")
        self.time_tile.setToolTip("Sum of the slicer estimates of each part. Transitions, "
                                  "heating and ejection are not included.")
        for tile in (self.parts_tile, self.time_tile, self.fil_tile):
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
        self.save_btn.setToolTip(f"Write {SERIE_CSV_NAME} in the source folder (Ctrl+S)")
        self.save_btn.clicked.connect(self.save_series)
        self.generate_btn = Button("Generate G-code", "generate", "filled")
        self.generate_btn.setToolTip("Generate G-code (Ctrl+G)")
        self.generate_btn.clicked.connect(self.generate_gcode)
        row.addWidget(self.save_btn)
        row.addWidget(self.generate_btn)
        root.addWidget(footer)

        self._update_totals()

    # ================================================================ folder

    @property
    def selected_folder(self) -> Path | None:
        return self.loaded.folder if self.loaded else None

    @property
    def valid_files(self) -> list[Path]:
        return self.loaded.valid_files if self.loaded else []

    def select_folder(self) -> None:
        start = str(self.selected_folder) if self.selected_folder else ""
        folder = QFileDialog.getExistingDirectory(self, "Select folder", start)
        if folder:
            self.load_folder(Path(folder))

    def load_folder(self, folder: Path, show_report: bool = True) -> bool:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            loaded = series.load_folder(folder)
        finally:
            QApplication.restoreOverrideCursor()
        if loaded is None:
            dialogs.error(self.window(), "No G-code files",
                          f"No .gcode, .gco or .g file was found in:\n{folder}")
            return False
        self.loaded = loaded
        if loaded.csv_config:
            self.cycles.setValue(min(loaded.csv_config.cycles, MAX_CYCLES))
        self.table.set_rows(loaded.rows(), loaded.metas)
        self.stack.setCurrentWidget(self.table)
        self._update_folder_card()
        if show_report and (loaded.issues or loaded.csv_errors):
            self.show_report()
        elif not loaded.issues and not loaded.csv_errors:
            self.message.emit(f"{len(loaded.valid_files)} valid file(s) loaded")
        return True

    def _used_metas(self) -> list[gcode_meta.FileMeta]:
        if not self.loaded:
            return []
        return [self.loaded.metas.get(p) or gcode_meta.FileMeta(path=p)
                for p, count in self.table.rows() if count > 0]

    def refresh_warnings(self) -> None:
        """Re-check compatibility (selection or transition changed)."""
        _name, transition = self._current_transition()
        used = self._used_metas()
        self.compat = gcode_meta.check_compatibility(used, transition) if used else []
        if self.compat:
            self.warning_pill.set_state(f"{len(self.compat)} warning(s)", False)
            self.warning_pill.show()
        else:
            self.warning_pill.hide()
        self._update_report_button()

    def _update_folder_card(self) -> None:
        loaded = self.loaded
        self.folder_card.set_subtitle(str(loaded.folder) if loaded else "No folder selected")
        if loaded is None:
            self.status_pill.hide()
        else:
            total = len(loaded.valid_files) + len(loaded.invalid_files)
            if loaded.invalid_files:
                self.status_pill.set_state(f"{len(loaded.valid_files)}/{total} valid", False)
            else:
                self.status_pill.set_state(f"{total} valid", True)
            self.status_pill.show()
        self.refresh_warnings()

    def _update_report_button(self) -> None:
        loaded = self.loaded
        problems = bool(self.compat) or bool(loaded and (loaded.issues or loaded.csv_errors))
        self.report_btn.setVisible(problems)

    def show_report(self) -> None:
        loaded = self.loaded
        dialogs.ValidationReportDialog(
            self.window(), loaded.issues if loaded else [],
            loaded.csv_errors if loaded else [], self.compat).exec()

    # ================================================================ totals

    def _on_table_changed(self) -> None:
        self._update_totals()
        self.refresh_warnings()

    def _update_totals(self) -> None:
        cycles = self.cycles.value()
        metas = self.loaded.metas if self.loaded else {}
        rows = [(metas.get(p) or gcode_meta.FileMeta(path=p), c) for p, c in self.table.rows()]
        t = gcode_meta.totals(rows, cycles)
        per_cycle = self.table.parts_per_cycle()
        self.parts_tile.set_value(str(t.parts), f"{per_cycle} per cycle" if per_cycle else None)
        if t.parts == 0:
            self.time_tile.set_value("—")
            self.fil_tile.set_value("—")
        else:
            self.time_tile.set_value(
                gcode_meta.format_duration(t.time_s),
                f"No estimate in {len(t.missing_time)} file(s)" if t.missing_time else None)
            price = settings.load_options()["filament_price_per_kg"]
            if t.missing_filament:
                detail = f"No weight in {len(t.missing_filament)} file(s)"
            else:
                detail = cost_text(t.filament_g, price)
            self.fil_tile.set_value(gcode_meta.format_mass(t.filament_g), detail)
        if per_cycle:
            self.formula.setText(
                f"{cycles} cycle{'s' if cycles > 1 else ''} × {per_cycle} parts = {t.parts} parts")
        else:
            self.formula.setText("Set at least one occurrence to generate a series."
                                 if self.valid_files else "")
        self.generate_btn.setEnabled(bool(self.valid_files) and per_cycle > 0)

    def refresh_estimates(self) -> None:
        """Re-read the price setting (called when it changes)."""
        self._update_totals()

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
            dialogs.error(self.window(), "Series not saved", str(exc))
            return
        self.message.emit(f"Series saved to {written.name}")

    # ================================================================ G-code

    def generate_gcode(self) -> None:
        if not self.valid_files:
            dialogs.error(self.window(), "Nothing to generate", "No valid G-code file is loaded.")
            return
        cycles = max(1, self.cycles.value())
        valid = {str(f): f for f in self.valid_files}
        items = [PlanItem(valid[str(path)], count)
                 for path, count in self.table.rows()
                 if count > 0 and str(path) in valid]
        if not items:
            dialogs.error(self.window(), "Nothing to generate",
                          "No parts selected: all occurrences are 0.")
            return
        transition = self._get_transition()
        if transition is None:
            return
        self.refresh_warnings()
        plan = ExecutionPlan(mode="normal", repetitions=cycles, items=items)
        metas = self.loaded.metas
        part_metas = [metas.get(p) or gcode_meta.FileMeta(path=p)
                      for p, _cycle in sequencer.expand(plan)]
        preset_name, _ = self._current_transition()

        dlg = GenerateDialog(self.window(), part_metas, self.compat, preset_name)
        dlg.exec()
        if dlg.result_key != "generate":
            return
        dlg.remember_options()
        options = dlg.options()

        default_name = "serie.gcode" if options.start_part == 1 else \
            f"serie_from_part_{options.start_part}.gcode"
        start = str((self.selected_folder or Path.home()) / default_name)
        target, _ = QFileDialog.getSaveFileName(
            self, "Save compiled G-code", start,
            "G-code (*.gcode *.gco *.g);;All files (*)")
        if not target:
            return
        out = Path(target)
        if not out.suffix:
            out = out.with_suffix(".gcode")

        total = len(part_metas) - options.start_part + 1
        progress = QProgressDialog("Writing G-code…", "Cancel", 0, total, self.window())
        progress.setWindowTitle("Generate G-code")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(400)
        progress.setValue(0)

        def on_progress(done: int, _total: int) -> bool:
            progress.setValue(done)
            QApplication.processEvents()
            return not progress.wasCanceled()

        try:
            sequencer.write_gcode(out, plan, transition, options, on_progress)
        except sequencer.Cancelled:
            progress.close()
            self.message.emit("Generation cancelled: no file written")
            return
        except Exception as exc:  # noqa: BLE001 - shown to the user as is.
            progress.close()
            dialogs.error(self.window(), "Generation failed", str(exc))
            return
        progress.close()

        self.generated.emit(plan, out)
        choice = dialogs.ask(
            self.window(), "G-code generated",
            f"{out.name}\n{total} parts"
            + (f" (from part {options.start_part})" if options.start_part > 1 else "")
            + f" · {cycles} cycle{'s' if cycles > 1 else ''}\n\n"
            "Review the whole file (header, bodies, transitions, footer) before "
            "sending it to the printer.",
            [("show", "Show in folder", "outlined"), ("done", "Done", "filled")],
            "check")
        if choice == "show":
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(out.parent)))

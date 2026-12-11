"""Planning: realistic duration, end time of every part, split into files,
production sheet export."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QDateTime, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QDateTimeEdit, QFileDialog, QFrame, QHBoxLayout, QHeaderView,
    QLineEdit, QMenu, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

import export
import gcode_meta
import planning
import settings
from ui import dialogs
from ui.widgets import AppBar, Button, Card, MetricTile, SwitchRow, label


def parse_number(text: str) -> float | None:
    """'' → None; '12,5' or '12.5' → 12.5; invalid → ValueError."""
    text = text.strip().replace(",", ".")
    if not text:
        return None
    return float(text)


def number_field(value: float | None, placeholder: str, width: int = 110) -> QLineEdit:
    edit = QLineEdit("" if value is None else f"{value:g}")
    edit.setPlaceholderText(placeholder or "not set")
    edit.setFixedWidth(width)
    edit.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return edit


def fmt_clock(moment: datetime | None, start: datetime) -> str:
    if moment is None:
        return "—"
    if moment.date() == start.date():
        return moment.strftime("%H:%M")
    return moment.strftime("%a %d %H:%M")


class PlanningPage(QWidget):
    """Reads the series from the main window through ``source``:

    ``source.series_parts()`` → [(FileMeta, cycle)], ``source.series_rows()``,
    ``source.series_cycles()``, ``source.series_folder()``,
    ``source.current_transition()`` → (name, G-code), ``source.transition_duration()``,
    ``source.series_warnings()`` → [CompatWarning].
    """

    message = Signal(str)
    split_changed = Signal()

    def __init__(self, source, parent: QWidget | None = None):
        super().__init__(parent)
        self.source = source
        options = settings.load_options()
        self.schedule: planning.Schedule | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        bar = AppBar("Planning")
        self.export_btn = Button("Export sheet", "save", "outlined")
        self.export_btn.setToolTip("Production sheet of the series (PDF or CSV)")
        menu = QMenu(self)
        menu.addAction("PDF…", lambda: self.export("pdf"))
        menu.addAction("CSV…", lambda: self.export("csv"))
        self.export_btn.setMenu(menu)
        bar.actions.addWidget(self.export_btn)
        root.addWidget(bar)

        content = QVBoxLayout()
        content.setContentsMargins(24, 20, 24, 20)
        content.setSpacing(16)
        root.addLayout(content, 1)

        # ---- Start and totals
        top = QHBoxLayout()
        top.setSpacing(12)
        start_card = Card("Start", "When the first file is started.", "clock")
        self.start_edit = QDateTimeEdit(self._default_start())
        self.start_edit.setDisplayFormat("ddd dd MMM yyyy  HH:mm")
        self.start_edit.setCalendarPopup(True)
        self.start_edit.setMinimumHeight(40)
        self.start_edit.dateTimeChanged.connect(lambda *_: self.refresh())
        start_card.body.addWidget(self.start_edit)
        top.addWidget(start_card, 0)
        self.total_tile = MetricTile("clock", "Total duration")
        self.end_tile = MetricTile("check", "Expected end")
        self.files_tile = MetricTile("file", "Output files")
        for tile in (self.total_tile, self.end_tile, self.files_tile):
            top.addWidget(tile, 1)
        content.addLayout(top)

        self.model_label = label("", "Muted", wrap=True)
        content.addWidget(self.model_label)

        # ---- Split
        split_card = Card("Split the output",
                          "Several files, each under a filament and/or duration limit "
                          "(spool, night, shift). A part is never cut.", "sequence")
        self.split_switch = SwitchRow("Split into several files",
                                      "Files are named serie_1of3.gcode, serie_2of3.gcode…",
                                      options["split_enabled"])
        self.split_switch.switch.toggled.connect(self._save_split)
        split_card.body.addWidget(self.split_switch)
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(label("Max filament per file", "Strong"))
        self.max_g = number_field(options["split_max_g"], "")
        row.addWidget(self.max_g)
        row.addWidget(label("g", "Muted"))
        row.addSpacing(20)
        row.addWidget(label("Max duration per file", "Strong"))
        self.max_h = number_field(options["split_max_h"], "")
        row.addWidget(self.max_h)
        row.addWidget(label("h", "Muted"))
        row.addStretch(1)
        for edit in (self.max_g, self.max_h):
            edit.editingFinished.connect(self._save_split)
        split_card.body.addLayout(row)
        self.split_errors = label("", "Muted", wrap=True)
        self.split_errors.hide()
        split_card.body.addWidget(self.split_errors)
        content.addWidget(split_card)

        # ---- Timeline
        timeline = Card("Timeline", "End time of every part, assuming each file is "
                        "started right after the previous one.", "clock",
                        body_margins=(8, 0, 8, 8))
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["#", "File", "Cycle", "Output", "Start", "End"])
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setFrameShape(QFrame.Shape.NoFrame)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setDefaultSectionSize(36)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for col, width in ((0, 64), (2, 70), (3, 80), (4, 120), (5, 120)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            header.resizeSection(col, width)
        timeline.body.addWidget(self.table, 1)
        content.addWidget(timeline, 1)

    # ------------------------------------------------------------- helpers

    @staticmethod
    def _default_start() -> QDateTime:
        now = datetime.now().replace(second=0, microsecond=0)
        now += timedelta(minutes=(5 - now.minute % 5) % 5)
        return QDateTime(now)

    def start_datetime(self) -> datetime:
        return self.start_edit.dateTime().toPython()

    def split_limits(self) -> tuple[float | None, float | None]:
        """(max grams, max seconds) when splitting is on, else (None, None)."""
        options = settings.load_options()
        if not options["split_enabled"]:
            return None, None
        hours = options["split_max_h"]
        return options["split_max_g"], hours * 3600 if hours else None

    def _save_split(self, *_args) -> None:
        try:
            max_g = parse_number(self.max_g.text())
            max_h = parse_number(self.max_h.text())
            settings.save_options(split_enabled=self.split_switch.isChecked(),
                                  split_max_g=max_g, split_max_h=max_h)
        except ValueError:
            self.split_errors.setText("Enter positive numbers, or leave a limit empty.")
            self.split_errors.show()
            return
        except OSError as exc:
            dialogs.error(self.window(), "Settings not saved", str(exc))
            return
        self.split_changed.emit()
        self.refresh()

    def build_schedule(self, start_part: int = 1) -> planning.Schedule | None:
        parts = self.source.series_parts()
        if not parts:
            return None
        max_g, max_s = self.split_limits()
        return planning.build(parts, self.source.transition_duration(),
                              settings.load_options()["startup_s"], start_part, max_g, max_s)

    # ------------------------------------------------------------- refresh

    def refresh(self) -> None:
        sched = self.build_schedule()
        self.schedule = sched
        start = self.start_datetime()
        transition_s = self.source.transition_duration()
        startup_s = settings.load_options()["startup_s"]
        self.model_label.setText(
            "Duration = slicer estimate of each part"
            + (f" + transition {gcode_meta.format_seconds(transition_s)} per part"
               if transition_s else " (transition duration not set: Transition page)")
            + (f" + startup {gcode_meta.format_seconds(startup_s)} per file"
               if startup_s else " (startup not set: Settings)") + ".")
        self.table.setRowCount(0)
        self.export_btn.setEnabled(sched is not None)
        if sched is None:
            for tile in (self.total_tile, self.end_tile, self.files_tile):
                tile.set_value("—")
            self.split_errors.hide()
            return
        self.total_tile.set_value(gcode_meta.format_duration(sched.total_s),
                                  None if sched.total_s is not None else "Some files have no estimate")
        end = start + timedelta(seconds=sched.total_s) if sched.total_s is not None else None
        self.end_tile.set_value(end.strftime("%H:%M") if end else "—",
                                end.strftime("%a %d %b") if end else None)
        self.files_tile.set_value(str(len(sched.files)),
                                  "split" if len(sched.files) > 1 else None)
        self.split_errors.setText("\n".join(sched.errors))
        self.split_errors.setVisible(bool(sched.errors))

        self.table.setRowCount(len(sched.slots))
        for row, slot in enumerate(sched.slots):
            begin = start + timedelta(seconds=slot.start_s) if slot.start_s is not None else None
            finish = sched.eta(start, slot)
            values = [str(slot.number), slot.path.name, str(slot.cycle),
                      f"{slot.file_index}/{len(sched.files)}",
                      fmt_clock(begin, start), fmt_clock(finish, start)]
            for col, text in enumerate(values):
                item = QTableWidgetItem(text)
                if col != 1:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, col, item)

    # -------------------------------------------------------------- export

    def build_sheet(self) -> export.Sheet | None:
        sched = self.build_schedule()
        if sched is None:
            return None
        options = settings.load_options()
        name, _gcode = self.source.current_transition()
        return export.build_sheet(
            self.source.series_rows(), self.source.series_cycles(), sched,
            self.source.series_folder().name, name,
            datetime.now().astimezone().strftime("%Y-%m-%d %H:%M"),
            options["filament_price_per_kg"], options["machine_rate_per_h"],
            [f"{w.title}: {w.detail}" for w in self.source.series_warnings()])

    def export(self, kind: str) -> Path | None:
        sheet = self.build_sheet()
        if sheet is None:
            dialogs.error(self.window(), "Nothing to export",
                          "Load a folder and set at least one occurrence.")
            return None
        folder = self.source.series_folder()
        suggested = str(folder / f"production_sheet.{kind}")
        target, _ = QFileDialog.getSaveFileName(
            self, "Export production sheet", suggested,
            "PDF (*.pdf)" if kind == "pdf" else "CSV (*.csv)")
        if not target:
            return None
        path = Path(target)
        if path.suffix.lower() != f".{kind}":
            path = path.with_suffix(f".{kind}")
        try:
            if kind == "csv":
                export.write_csv(sheet, path)
            else:
                write_pdf(export.to_html(sheet), path)
        except OSError as exc:
            dialogs.error(self.window(), "Export failed", str(exc))
            return None
        self.message.emit(f"Production sheet saved: {path.name}")
        return path


def write_pdf(html_text: str, path: Path) -> None:
    """Render the sheet HTML to an A4 PDF with Qt (no extra dependency)."""
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument

    writer = QPdfWriter(str(path))
    writer.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4),
                                     QPageLayout.Orientation.Portrait,
                                     QMarginsF(15, 15, 15, 15), QPageLayout.Unit.Millimeter))
    writer.setResolution(300)
    writer.setTitle("Production sheet")
    writer.setCreator("Print Series Generator")
    doc = QTextDocument()
    doc.setHtml(html_text)
    doc.print_(writer)  # Lays the document out on the writer's A4 page.
    if not path.is_file():
        raise OSError(f"could not write {path}")

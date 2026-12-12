"""Appearance, time and costs, machine limits, output, slicer setup,
storage location and about."""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QGridLayout, QHBoxLayout, QLineEdit, QScrollArea, QVBoxLayout, QWidget,
)

import app_info
import settings
import tagging
from ui import dialogs, theme
from ui.planning_page import number_field, parse_number
from ui.widgets import AppBar, BrandLogo, Button, Card, Segmented, SwitchRow, label
from validator import BODYEND_TAG, BODYSTART_TAG


class SettingsPage(QWidget):
    changed = Signal()  # an option used by estimates or checks changed
    message = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        options = settings.load_options()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(AppBar("Settings"))

        inner = QWidget()
        col = QVBoxLayout(inner)
        col.setContentsMargins(24, 20, 24, 24)
        col.setSpacing(16)

        # ---- Appearance
        appearance = Card("Appearance", "Black and white, light or dark.", "palette")
        seg = Segmented([("system", "System"), ("light", "Light"), ("dark", "Dark")],
                        theme.manager().mode)
        seg.changed.connect(theme.manager().set_mode)
        appearance.body.addWidget(seg)
        col.addWidget(appearance)

        # ---- Time and costs
        costs = Card("Time and costs",
                     "Used by the estimates, the planning and the production sheet. "
                     "Leave a field empty to leave it out.", "clock")
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        startup_min = options["startup_s"] / 60 if options["startup_s"] else None
        self.startup = number_field(startup_min, "")
        self.price = number_field(options["filament_price_per_kg"], "")
        self.rate = number_field(options["machine_rate_per_h"], "")
        rows = [
            ("Startup of a file", "Heating, homing and purge before the first part.",
             self.startup, "min"),
            ("Filament price", "Material cost next to the filament estimate.", self.price, "€/kg"),
            ("Machine rate", "Machine cost per hour on the production sheet.", self.rate, "€/h"),
        ]
        for r, (title, hint, field, unit) in enumerate(rows):
            texts = QVBoxLayout()
            texts.setSpacing(2)
            texts.addWidget(label(title, "Strong"))
            texts.addWidget(label(hint, "Muted", wrap=True))
            grid.addLayout(texts, r, 0)
            grid.addWidget(field, r, 1)
            grid.addWidget(label(unit, "Muted"), r, 2)
            field.editingFinished.connect(self._save_costs)
        grid.setColumnStretch(0, 1)
        costs.body.addLayout(grid)
        self.costs_error = label("", "Muted")
        self.costs_error.hide()
        costs.body.addWidget(self.costs_error)
        col.addWidget(costs)

        # ---- Machine limits
        limits = Card("Machine limits",
                      "Body moves are checked against these values (nozzle positions in "
                      "machine coordinates). Leave empty to skip a check.", "warning")
        lim = options["limits"]
        self.limit_fields: dict[str, QLineEdit] = {}
        lgrid = QGridLayout()
        lgrid.setHorizontalSpacing(10)
        lgrid.setVerticalSpacing(10)
        for r, (axis, lo, hi) in enumerate((("X", "x_min", "x_max"), ("Y", "y_min", "y_max"))):
            lgrid.addWidget(label(f"Bed {axis}", "Strong"), r, 0)
            for c, key in enumerate((lo, hi)):
                f = number_field(lim[key], "", 90)
                self.limit_fields[key] = f
                lgrid.addWidget(f, r, 1 + c * 2)
                lgrid.addWidget(label("mm" if c else "→", "Muted"), r, 2 + c * 2)
        lgrid.addWidget(label("Max part height", "Strong"), 2, 0)
        f = number_field(lim["max_z"], "", 90)
        self.limit_fields["max_z"] = f
        lgrid.addWidget(f, 2, 3)
        lgrid.addWidget(label("mm (clearance for the ejection)", "Muted"), 2, 4)
        lgrid.setColumnStretch(5, 1)
        for field in self.limit_fields.values():
            field.editingFinished.connect(self._save_limits)
        limits.body.addLayout(lgrid)
        self.limits_error = label("", "Muted")
        self.limits_error.hide()
        limits.body.addWidget(self.limits_error)
        col.addWidget(limits)

        # ---- Output
        output = Card("Output file", None, "generate")
        self.trace = SwitchRow(
            "Traceability header",
            "Comment block at the top of every output: version, date, options, transition "
            "preset and the SHA-256 of each source file. File names only, no folder path.",
            options["traceability"])
        self.trace.switch.toggled.connect(self._save_trace)
        output.body.addWidget(self.trace)
        col.addWidget(output)

        # ---- Slicer setup
        slicer = Card("Slicer setup",
                      "The reliable way to tag files: add the two tags once in the slicer's "
                      "printer profile, then every exported file is ready.", "tag")
        sgrid = QGridLayout()
        sgrid.setHorizontalSpacing(16)
        sgrid.setVerticalSpacing(8)
        for c, head in enumerate(("Slicer", "Where", BODYSTART_TAG, BODYEND_TAG)):
            sgrid.addWidget(label(head, "TileLabel"), 0, c)
        for r, (name, where, start, end) in enumerate(tagging.SLICER_SETUP, start=1):
            sgrid.addWidget(label(name, "Strong"), r, 0)
            sgrid.addWidget(label(where, "Muted", wrap=True), r, 1)
            sgrid.addWidget(label(start, "Muted", wrap=True), r, 2)
            sgrid.addWidget(label(end, "Muted", wrap=True), r, 3)
        sgrid.setColumnStretch(1, 2)
        sgrid.setColumnStretch(2, 1)
        sgrid.setColumnStretch(3, 1)
        slicer.body.addLayout(sgrid)
        copy_row = QHBoxLayout()
        copy_row.setSpacing(8)
        for tag in (BODYSTART_TAG, BODYEND_TAG):
            btn = Button(f"Copy {tag}", "copy", "outlined")
            btn.clicked.connect(lambda _=False, t=tag: self._copy(t))
            copy_row.addWidget(btn)
        copy_row.addStretch(1)
        slicer.body.addLayout(copy_row)
        col.addWidget(slicer)

        # ---- Storage
        storage = Card("Storage",
                       "Presets, theme, options, costs and machine limits are stored in your "
                       "user configuration folder. Nothing is sent anywhere.", "storage")
        path = label(str(settings.settings_path()), "Mono", wrap=True, selectable=True)
        path.setFont(theme.mono_font(12))
        storage.body.addWidget(path)
        open_btn = Button("Open folder", "folder", "outlined")
        open_btn.clicked.connect(self._open_config_dir)
        storage.body.addWidget(open_btn, 0, Qt.AlignmentFlag.AlignLeft)
        col.addWidget(storage)

        # ---- About
        about = Card("About", None, "info")
        head = QHBoxLayout()
        head.setSpacing(14)
        head.addWidget(BrandLogo(True, 26), 0, Qt.AlignmentFlag.AlignVCenter)
        head.addStretch(1)
        about.body.addLayout(head)
        about.body.addWidget(label(f"{app_info.NAME} {app_info.VERSION}", "Strong"))
        about.body.addWidget(label(
            f"{app_info.COPYRIGHT}\nDistributed under the {app_info.LICENSE}. "
            f"Commercial use requires a written agreement: {app_info.COMMERCIAL_CONTACT}. "
            "The bundled libraries (Qt for Python, Qt, Python) keep their own licenses. "
            "The CeleauTech name and logos are not covered by these licenses.",
            "Muted", wrap=True, selectable=True))
        links = QHBoxLayout()
        links.setSpacing(8)
        for text, url in (("Documentation", app_info.DOC_URL),
                          ("Source code", app_info.SOURCE_URL)):
            btn = Button(text, "open", "outlined")
            btn.clicked.connect(lambda _=False, u=url: dialogs.open_url(u))
            links.addWidget(btn)
        self.licenses_btn = Button("Licenses and third-party notices", "info", "outlined")
        self.licenses_btn.clicked.connect(self.show_licenses)
        links.addWidget(self.licenses_btn)
        links.addStretch(1)
        about.body.addLayout(links)
        col.addWidget(about)
        col.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)

    # ---------------------------------------------------------------- saving

    def _save_costs(self) -> None:
        try:
            startup = parse_number(self.startup.text())
            values = {
                "startup_s": startup * 60 if startup else None,
                "filament_price_per_kg": parse_number(self.price.text()),
                "machine_rate_per_h": parse_number(self.rate.text()),
            }
            settings.save_options(**values)
        except ValueError:
            self.costs_error.setText("Enter positive numbers, or leave the field empty.")
            self.costs_error.show()
            return
        except OSError as exc:
            dialogs.error(self.window(), "Settings not saved", str(exc))
            return
        self.costs_error.hide()
        self.changed.emit()

    def _save_limits(self) -> None:
        try:
            values = {k: parse_number(f.text()) for k, f in self.limit_fields.items()}
            if values["max_z"] is not None and values["max_z"] <= 0:
                raise ValueError("max_z must be positive")
            settings.save_options(limits=values)
        except ValueError as exc:
            self.limits_error.setText(
                "Enter numbers (min lower than max), or leave a field empty."
                if "must be" not in str(exc) else str(exc).replace("_", " ") + ".")
            self.limits_error.show()
            return
        except OSError as exc:
            dialogs.error(self.window(), "Settings not saved", str(exc))
            return
        self.limits_error.hide()
        self.changed.emit()

    def _save_trace(self, checked: bool) -> None:
        try:
            settings.save_options(traceability=bool(checked))
        except OSError as exc:
            dialogs.error(self.window(), "Settings not saved", str(exc))

    def show_licenses(self) -> None:
        from ui.licenses_dialog import LicensesDialog

        LicensesDialog(self.window()).exec()

    def _copy(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)
        self.message.emit(f"Copied: {text}")

    def _open_config_dir(self) -> None:
        folder = settings.user_config_dir()
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            dialogs.error(self.window(), "Folder unavailable", str(exc))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

"""Appearance, storage location and about."""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractSpinBox, QDoubleSpinBox, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget,
)

import app_info
import settings
from ui import dialogs, theme
from ui.widgets import AppBar, BrandLogo, Button, Card, Segmented, label


class SettingsPage(QWidget):
    price_changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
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

        # ---- Cost
        cost = Card("Filament cost",
                    "Used to show an approximate material cost next to the filament "
                    "estimate. Leave at 0 to hide it.", "file")
        price_row = QHBoxLayout()
        price_row.setSpacing(12)
        price_row.addWidget(label("Price per kilogram", "Strong"))
        self.price = QDoubleSpinBox()
        self.price.setRange(0, 1000)
        self.price.setDecimals(2)
        self.price.setSingleStep(1)
        self.price.setSuffix(" €/kg")
        self.price.setSpecialValueText("Not set")
        self.price.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.price.setFixedWidth(150)
        self.price.setValue(settings.load_options()["filament_price_per_kg"] or 0)
        self.price.editingFinished.connect(self._save_price)
        price_row.addWidget(self.price)
        price_row.addStretch(1)
        cost.body.addLayout(price_row)
        col.addWidget(cost)

        # ---- Storage
        storage = Card("Storage",
                       "Transition presets, theme, generation options and filament price "
                       "are stored in your user configuration folder. Nothing is sent anywhere.",
                       "storage")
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
            f"Commercial use requires a written agreement: {app_info.COMMERCIAL_CONTACT}.",
            "Muted", wrap=True, selectable=True))
        links = QHBoxLayout()
        links.setSpacing(8)
        for text, url in (("Documentation", app_info.DOC_URL),
                          ("Source code", app_info.SOURCE_URL),
                          ("License", app_info.LICENSE_URL)):
            btn = Button(text, "open", "outlined")
            btn.clicked.connect(lambda _=False, u=url: dialogs.open_url(u))
            links.addWidget(btn)
        links.addStretch(1)
        about.body.addLayout(links)
        col.addWidget(about)
        col.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)

    def _save_price(self) -> None:
        value = round(self.price.value(), 2)
        try:
            settings.save_options(filament_price_per_kg=value if value > 0 else None)
        except OSError as exc:
            dialogs.error(self.window(), "Price not saved", str(exc))
            return
        self.price_changed.emit()

    def _open_config_dir(self) -> None:
        folder = settings.user_config_dir()
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            dialogs.error(self.window(), "Folder unavailable", str(exc))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

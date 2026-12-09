"""Adaptive shell: navigation rail on the left, pages on the right."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QMainWindow, QStackedWidget, QVBoxLayout,
    QWidget,
)

import app_info
from ui import dialogs
from ui.sequence_page import SequencePage
from ui.settings_page import SettingsPage
from ui.transition_page import TransitionPage
from ui.widgets import BrandLogo, NavButton, Snackbar, label

COMPACT_BELOW = 960  # px: the rail shows icons only below this window width


class Sidebar(QFrame):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("Sidebar")
        col = QVBoxLayout(self)
        col.setContentsMargins(12, 20, 12, 16)
        col.setSpacing(6)
        self.logo = BrandLogo(True, 30)
        col.addWidget(self.logo, 0, Qt.AlignmentFlag.AlignHCenter)
        col.addSpacing(22)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: list[NavButton] = []
        self._col = col
        self.footer = label(f"v{app_info.VERSION}", "SidebarFooter")
        self.footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._compact = None
        self.set_compact(False)

    def add(self, text: str, icon_name: str) -> NavButton:
        btn = NavButton(text, icon_name)
        btn.set_compact(bool(self._compact))
        self.group.addButton(btn, len(self.buttons))
        self.buttons.append(btn)
        self._col.addWidget(btn)
        return btn

    def finish(self) -> None:
        self._col.addStretch(1)
        self._col.addWidget(self.footer)

    def set_compact(self, compact: bool) -> None:
        if compact == self._compact:
            return
        self._compact = compact
        self.setFixedWidth(84 if compact else 236)
        self.logo.set_wide(not compact, 36 if compact else 30)
        self.footer.setText(f"v{app_info.VERSION}" if compact
                            else f"{app_info.NAME}\nv{app_info.VERSION}")
        for btn in self.buttons:
            btn.set_compact(compact)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(app_info.NAME)
        self.setMinimumSize(780, 620)
        self.resize(1180, 800)
        self.last_plan = None
        self.last_output = None

        central = QWidget()
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.sidebar = Sidebar()
        row.addWidget(self.sidebar)
        self.stack = QStackedWidget()
        row.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.transition_page = TransitionPage()
        self.sequence_page = SequencePage(self.transition_for_generation,
                                          self.current_transition)
        self.settings_page = SettingsPage()
        for page, text, icon_name in (
            (self.sequence_page, "Sequence", "sequence"),
            (self.transition_page, "Transition", "transition"),
            (self.settings_page, "Settings", "settings"),
        ):
            self.stack.addWidget(page)
            btn = self.sidebar.add(text, icon_name)
            btn.clicked.connect(lambda _=False, p=page: self.stack.setCurrentWidget(p))
        self.sidebar.finish()
        self.sidebar.buttons[0].setChecked(True)

        self.snackbar = Snackbar(central)
        for page in (self.sequence_page, self.transition_page):
            page.message.connect(self.snackbar.show_message)
        self.sequence_page.generated.connect(self._remember)
        self.transition_page.saved_changed.connect(self.sequence_page.refresh_warnings)
        self.settings_page.price_changed.connect(self.sequence_page.refresh_estimates)
        self.sequence_page.table.urls_dropped.connect(self.open_paths)
        self.setAcceptDrops(True)

        for i, btn in enumerate(self.sidebar.buttons):
            sc = QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self)
            sc.activated.connect(btn.click)
        QShortcut(QKeySequence.StandardKey.Open, self).activated.connect(
            self.sequence_page.select_folder)
        QShortcut(QKeySequence.StandardKey.Save, self).activated.connect(self._save_shortcut)
        QShortcut(QKeySequence("Ctrl+G"), self).activated.connect(self._generate_shortcut)

    def show_page(self, index: int) -> None:
        self.sidebar.buttons[index].click()

    # --------------------------------------------------------------- events

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if not hasattr(self, "snackbar"):
            return
        self.sidebar.set_compact(self.width() < COMPACT_BELOW)
        self.snackbar.reposition()

    def closeEvent(self, event):  # noqa: N802
        if self.transition_page.is_dirty():
            choice = dialogs.ask(
                self, "Unsaved transition",
                "The transition G-code has unsaved changes.",
                [("cancel", "Cancel", "text"), ("discard", "Discard", "outlined"),
                 ("save", "Save", "filled")], "warning")
            if choice == "save":
                if not self.transition_page.save():
                    event.ignore()
                    return
            elif choice != "discard":
                event.ignore()
                return
        event.accept()

    # --------------------------------------------------------------- wiring

    def current_transition(self) -> tuple[str, str]:
        page = self.transition_page
        return page.active, page.saved_text

    def transition_for_generation(self) -> str | None:
        page = self.transition_page
        if not page.is_dirty():
            return page.saved_text
        choice = dialogs.ask(
            self, "Unsaved transition",
            "The transition G-code has unsaved changes. Which version should be "
            "inserted between the parts?",
            [("cancel", "Cancel", "text"), ("saved", "Use saved version", "outlined"),
             ("save", "Save and use", "filled")], "warning")
        if choice == "save":
            return page.saved_text if page.save() else None
        if choice == "saved":
            return page.saved_text
        return None

    def _save_shortcut(self) -> None:
        if self.stack.currentWidget() is self.transition_page:
            if self.transition_page.is_dirty() and self.transition_page.save():
                self.snackbar.show_message("Transition G-code saved")
        else:
            self.sequence_page.save_series()

    def _generate_shortcut(self) -> None:
        self.show_page(0)
        if self.sequence_page.generate_btn.isEnabled():
            self.sequence_page.generate_gcode()

    # ---------------------------------------------------------- drag & drop

    @staticmethod
    def _local_paths(event) -> list[Path]:
        data = event.mimeData()
        if not data.hasUrls():
            return []
        return [Path(u.toLocalFile()) for u in data.urls() if u.isLocalFile()]

    def dragEnterEvent(self, event):  # noqa: N802
        if self._local_paths(event):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):  # noqa: N802
        if self._local_paths(event):
            event.acceptProposedAction()

    def dropEvent(self, event):  # noqa: N802
        paths = self._local_paths(event)
        if paths:
            event.acceptProposedAction()
            self.open_paths(paths)

    def open_paths(self, paths: list[Path]) -> None:
        """Open a dropped folder, or the folder of dropped G-code / serie.csv files."""
        folders = {p if p.is_dir() else p.parent for p in paths if p.exists()}
        if len(folders) != 1:
            self.snackbar.show_message(
                "Drop one folder, or files from a single folder")
            return
        self.show_page(0)
        self.sequence_page.load_folder(folders.pop())

    def _remember(self, plan, output) -> None:
        self.last_plan, self.last_output = plan, output

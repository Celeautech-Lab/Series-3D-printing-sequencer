"""gui.py — Start the Print Series Generator interface (PySide6)."""

from __future__ import annotations

import sys
from pathlib import Path

_SRC = str(Path(__file__).resolve().parent)
if _SRC not in sys.path:  # The interface modules use absolute imports.
    sys.path.insert(0, _SRC)

from plan import ExecutionPlan, PlanItem  # noqa: E402,F401  (public names kept from 1.x)


def create_app(argv: list[str] | None = None):
    """Create the QApplication, install the theme and return (app, window)."""
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    import app_info
    import resources
    from ui import theme

    app = QApplication.instance() or QApplication(argv if argv is not None else sys.argv)
    QCoreApplication.setApplicationName(app_info.NAME)
    QCoreApplication.setOrganizationName(app_info.ORGANIZATION)
    QCoreApplication.setApplicationVersion(app_info.VERSION)
    app.setWindowIcon(QIcon(str(resources.asset("icon", "app_icon.png"))))
    theme.install(app)

    from ui.main_window import MainWindow

    return app, MainWindow()


def run_gui():
    """Run the interface; return (last generated plan, its output path)."""
    app, window = create_app()
    window.show()
    app.exec()
    return window.last_plan, window.last_output

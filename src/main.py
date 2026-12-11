"""
main.py — Entry point.
GUI → tag validation → sequence composition → file export.

Usage:
  (no argument)  open the interface
  check ...      command line, see ``cli.py`` or ``check --help``
  generate ...   command line, see ``cli.py`` or ``generate --help``
  --version      print the version and exit
  --self-test    build the window off screen and exit (used by CI on the
                 packaged binaries to check that Qt and the assets load)
"""

from __future__ import annotations

import sys
from pathlib import Path

_SRC = str(Path(__file__).resolve().parent)
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

import app_info  # noqa: E402


def _self_test() -> int:
    from PySide6.QtCore import QTimer

    from gui import create_app

    app, window = create_app([sys.argv[0]])
    window.show()
    for index in range(window.stack.count()):
        window.show_page(index)
        app.processEvents()
    QTimer.singleShot(200, app.quit)
    app.exec()
    print(f"{app_info.NAME} {app_info.VERSION}: self-test OK")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if args and args[0] in ("check", "generate", "sheet", "-h", "--help"):
        import cli

        cli.attach_windows_console()
        return cli.run(args)
    if "--version" in args:
        print(f"{app_info.NAME} {app_info.VERSION}")
        return 0
    if "--self-test" in args:
        return _self_test()

    from gui import run_gui

    plan, output_path = run_gui()
    if plan is None:
        print("No sequence generated.")
        return 0

    print("Last generated sequence:")
    print(f"  Mode: {plan.mode}")
    print(f"  Series repetitions: {plan.repetitions}")
    print("  Items (selected order):")
    for item in plan.items:
        print(f"    - {item.path.name} x{item.count}")
    paths = output_path if isinstance(output_path, list) else [output_path]
    for path in paths:
        print(f"  Output file: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Locate read-only files shipped with the application (logos, icon, defaults).

Source runs read them from the repository; PyInstaller builds read them from
the bundle extraction directory (``sys._MEIPASS``). Nothing is ever written
here: user data goes to the OS configuration folder (see ``settings.py``).
"""

from __future__ import annotations

import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent
REPO_ROOT = SRC_DIR.parent


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_root() -> Path:
    """Root that contains ``assets/`` (and ``settings.json`` when frozen)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if is_frozen() and meipass:
        return Path(meipass)
    return REPO_ROOT


def asset(*parts: str) -> Path:
    return bundle_root().joinpath("assets", *parts)

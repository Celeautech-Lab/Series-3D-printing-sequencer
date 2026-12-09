"""Persistent user settings: inter-part transition G-code and theme.

Settings are stored in the per-user configuration folder of the OS, never
beside the executable (read-only inside a macOS ``.app`` or ``Program Files``,
temporary inside a PyInstaller one-file build) and never in the repository:

* Windows: ``%APPDATA%\\CeleauTech\\PrintSeriesGenerator\\settings.json``
* macOS:   ``~/Library/Application Support/CeleauTech/PrintSeriesGenerator/settings.json``
* Linux:   ``$XDG_CONFIG_HOME/celeautech/print-series-generator/settings.json``
  (``~/.config`` when ``XDG_CONFIG_HOME`` is unset)

The file holds no personal data: only the transition text and the theme.
A ``settings.json`` written by version 1.x (beside the executable, or in
``src/`` for source runs) is read once as a fallback, so an existing custom
transition is kept; the next save writes to the new location.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

try:
    from .resources import SRC_DIR, bundle_root, is_frozen
except ImportError:  # Supports execution with ``src`` on ``sys.path``.
    from resources import SRC_DIR, bundle_root, is_frozen

FILE_NAME = "settings.json"
THEMES = ("system", "light", "dark")
DEFAULT_THEME = "system"

DEFAULT_TRANSITION = """; --- BELT TRANSITION ---
G91
G1 Z15 F600
G90
G28 X Y
MANUAL_STEPPER STEPPER=convoyeur MOVE=400 SPEED=50 STOP_ON_ENDSTOP=1
G28
; --- END BELT TRANSITION ---"""


# ----------------------------------------------------------------------------
# Locations
# ----------------------------------------------------------------------------

def user_config_dir() -> Path:
    """Per-user configuration folder of this application."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Roaming"
        return root / "CeleauTech" / "PrintSeriesGenerator"
    if sys.platform == "darwin":
        return (
            Path.home() / "Library" / "Application Support"
            / "CeleauTech" / "PrintSeriesGenerator"
        )
    xdg = os.environ.get("XDG_CONFIG_HOME")
    root = Path(xdg) if xdg and Path(xdg).is_absolute() else Path.home() / ".config"
    return root / "celeautech" / "print-series-generator"


def settings_path() -> Path:
    return user_config_dir() / FILE_NAME


def _legacy_paths() -> list[Path]:
    """Locations used by version 1.x, read only as a migration fallback."""
    if is_frozen():
        return [Path(sys.executable).resolve().parent / FILE_NAME]
    return [SRC_DIR / FILE_NAME]


def _bundled_default_paths() -> list[Path]:
    """Read-only defaults shipped with the application."""
    if is_frozen():
        root = bundle_root()
        return [root / FILE_NAME, root / "src" / FILE_NAME]
    return [SRC_DIR / FILE_NAME]


# ----------------------------------------------------------------------------
# Low-level JSON access
# ----------------------------------------------------------------------------

def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(values: dict) -> None:
    """Merge ``values`` into the user settings file (atomic replace)."""
    path = settings_path()
    data = _read(path)
    data.update(values)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".settings-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _first_string(paths: list[Path], key: str) -> str | None:
    for path in paths:
        value = _read(path).get(key)
        if isinstance(value, str):
            return value
    return None


# ----------------------------------------------------------------------------
# Transition G-code
# ----------------------------------------------------------------------------

def default_transition() -> str:
    """Bundled default transition (falls back to the built-in constant)."""
    value = _first_string(_bundled_default_paths(), "transition_gcode")
    return value if value is not None else DEFAULT_TRANSITION


def load_transition() -> str:
    """User transition, else a 1.x transition, else the bundled default."""
    paths = [settings_path()]
    paths += [p for p in _legacy_paths() if p not in paths]
    value = _first_string(paths, "transition_gcode")
    return value if value is not None else default_transition()


def save_transition(gcode: str) -> None:
    _write({"transition_gcode": gcode})


def reset_transition() -> str:
    """Restore and persist the default transition G-code."""
    default = default_transition()
    save_transition(default)
    return default


# ----------------------------------------------------------------------------
# Theme
# ----------------------------------------------------------------------------

def load_theme() -> str:
    value = _read(settings_path()).get("theme")
    return value if value in THEMES else DEFAULT_THEME


def save_theme(theme: str) -> None:
    if theme not in THEMES:
        raise ValueError(f"unknown theme: {theme!r}")
    _write({"theme": theme})

"""Persistent user settings: inter-part transition G-code and theme.

Settings are stored in the per-user configuration folder of the OS, never
beside the executable (read-only inside a macOS ``.app`` or ``Program Files``,
temporary inside a PyInstaller one-file build) and never in the repository:

* Windows: ``%APPDATA%\\CeleauTech\\PrintSeriesGenerator\\settings.json``
* macOS:   ``~/Library/Application Support/CeleauTech/PrintSeriesGenerator/settings.json``
* Linux:   ``$XDG_CONFIG_HOME/celeautech/print-series-generator/settings.json``
  (``~/.config`` when ``XDG_CONFIG_HOME`` is unset)

The file holds no personal data: transition presets (with their measured
duration), theme, generation options, costs and machine limits.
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
# Transition G-code and named presets
# ----------------------------------------------------------------------------

DEFAULT_PRESET_NAME = "Default"


def default_transition() -> str:
    """Bundled default transition (falls back to the built-in constant)."""
    value = _first_string(_bundled_default_paths(), "transition_gcode")
    return value if value is not None else DEFAULT_TRANSITION


def _single_transition() -> str:
    """Pre-preset value: user ``transition_gcode``, a 1.x file, or the default."""
    paths = [settings_path()]
    paths += [p for p in _legacy_paths() if p not in paths]
    value = _first_string(paths, "transition_gcode")
    return value if value is not None else default_transition()


def load_presets() -> tuple[list[tuple[str, str]], str]:
    """Return ([(name, gcode)], active name). Always at least one preset."""
    data = _read(settings_path())
    presets: list[tuple[str, str]] = []
    raw = data.get("transitions")
    if isinstance(raw, list):
        for entry in raw:
            if (isinstance(entry, dict) and isinstance(entry.get("name"), str)
                    and isinstance(entry.get("gcode"), str) and entry["name"].strip()
                    and entry["name"] not in (n for n, _ in presets)):
                presets.append((entry["name"], entry["gcode"]))
    if not presets:
        presets = [(DEFAULT_PRESET_NAME, _single_transition())]
    names = [n for n, _ in presets]
    active = data.get("active_transition")
    return presets, active if active in names else names[0]


def load_durations() -> dict[str, float]:
    """Measured duration (s) of each preset's transition, when set."""
    raw = _read(settings_path()).get("transitions")
    out: dict[str, float] = {}
    if isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, dict) and isinstance(entry.get("name"), str):
                value = entry.get("duration_s")
                if _positive(value):
                    out[entry["name"]] = float(value)
    return out


def save_presets(presets: list[tuple[str, str]], active: str,
                 durations: dict[str, float | None] | None = None) -> None:
    """Write the presets. Durations not given are kept (renamed presets lose theirs)."""
    names = [n for n, _ in presets]
    if not presets or len(set(names)) != len(names) or active not in names:
        raise ValueError("invalid transition presets")
    merged: dict[str, float | None] = dict(load_durations())
    merged.update(durations or {})
    entries = []
    for name, gcode in presets:
        entry: dict = {"name": name, "gcode": gcode}
        if _positive(merged.get(name)):
            entry["duration_s"] = float(merged[name])
        entries.append(entry)
    _write({"transitions": entries, "active_transition": active})


def save_duration(name: str, seconds: float | None) -> None:
    presets, active = load_presets()
    if name not in (n for n, _ in presets):
        raise KeyError(name)
    durations: dict[str, float | None] = dict(load_durations())
    durations[name] = seconds if _positive(seconds) else None
    save_presets(presets, active, durations)


def load_transition(name: str | None = None) -> str:
    """G-code of the preset ``name`` (default: the active preset)."""
    presets, active = load_presets()
    wanted = name or active
    for preset_name, gcode in presets:
        if preset_name == wanted:
            return gcode
    raise KeyError(wanted)


def save_transition(gcode: str) -> None:
    """Replace the G-code of the active preset."""
    presets, active = load_presets()
    save_presets([(n, gcode if n == active else g) for n, g in presets], active)


def reset_transition() -> str:
    """Restore and persist the default G-code in the active preset."""
    default = default_transition()
    save_transition(default)
    return default


# ----------------------------------------------------------------------------
# Generation options
# ----------------------------------------------------------------------------

BOOL_OPTIONS = {
    "part_markers": True,       # comments only: no machine effect
    "progress_m117": False,     # M117 needs display support in the firmware
    "traceability": True,       # comment block with version, options, file hashes
    "split_enabled": False,     # split the output into several files
}
NUMBER_OPTIONS = (              # positive numbers, None = not set
    "filament_price_per_kg",
    "machine_rate_per_h",       # machine cost per hour for the production sheet
    "startup_s",                # heating + homing + purge at the start of a file
    "split_max_g",              # max filament per output file
    "split_max_h",              # max duration per output file
)
LIMIT_KEYS = ("x_min", "x_max", "y_min", "y_max", "max_z")  # machine limits (mm)
OPTION_DEFAULTS = {**BOOL_OPTIONS, **{k: None for k in NUMBER_OPTIONS},
                   "limits": {k: None for k in LIMIT_KEYS}}


def _positive(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def load_options() -> dict:
    data = _read(settings_path())
    out = {**BOOL_OPTIONS, **{k: None for k in NUMBER_OPTIONS}}
    for key in BOOL_OPTIONS:
        if isinstance(data.get(key), bool):
            out[key] = data[key]
    for key in NUMBER_OPTIONS:
        if _positive(data.get(key)):
            out[key] = float(data[key])
    raw = data.get("limits") if isinstance(data.get("limits"), dict) else {}
    limits = {k: float(raw[k]) if _number(raw.get(k)) else None for k in LIMIT_KEYS}
    if limits["max_z"] is not None and limits["max_z"] <= 0:
        limits["max_z"] = None
    out["limits"] = limits
    return out


def save_options(**values) -> None:
    unknown = set(values) - set(OPTION_DEFAULTS)
    if unknown:
        raise ValueError(f"unknown options: {sorted(unknown)}")
    for key in BOOL_OPTIONS:
        if key in values and not isinstance(values[key], bool):
            raise ValueError(f"{key} must be true or false")
    for key in NUMBER_OPTIONS:
        if key in values and values[key] is not None and not _positive(values[key]):
            raise ValueError(f"{key} must be a positive number or empty")
    if "limits" in values:
        limits = values["limits"] or {}
        if set(limits) - set(LIMIT_KEYS):
            raise ValueError("unknown machine limit")
        for k, v in limits.items():
            if v is not None and not _number(v):
                raise ValueError(f"{k} must be a number or empty")
        lo_hi = (("x_min", "x_max"), ("y_min", "y_max"))
        for lo, hi in lo_hi:
            if limits.get(lo) is not None and limits.get(hi) is not None and limits[lo] >= limits[hi]:
                raise ValueError(f"{lo} must be lower than {hi}")
        values = {**values, "limits": {k: limits.get(k) for k in LIMIT_KEYS}}
    _write(values)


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

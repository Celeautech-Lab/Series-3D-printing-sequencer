"""Read slicer metadata and machine state from a tagged G-code file.

Everything here is read from the file itself; nothing is guessed. A value the
file does not state is ``None`` and is reported as unknown.

Recognized comments (searched anywhere in the file):

* print time:   ``; total estimated time: 1h 2m 3s`` (Bambu Studio, OrcaSlicer),
                ``; estimated printing time (normal mode) = 1h 2m 3s`` (PrusaSlicer),
                ``;TIME:3723`` / ``;PRINT.TIME:3723`` (Cura, seconds)
* filament:     ``; filament used [g] = 12.3`` / ``; total filament weight [g] : 12.3``,
                ``; filament used [mm] = 4000`` (PrusaSlicer, OrcaSlicer),
                ``;Filament used: 4.0m`` (Cura, meters); the weight is derived from the
                length only when the file states ``filament_density`` and
                ``filament_diameter``
* nozzle:       ``; nozzle_diameter = 0.4``, ``;EXTRUDER_TRAIN.0.NOZZLE.DIAMETER:0.4``
* filament:     ``; filament_type = PLA``

Temperatures come from the commands of the header (``M104``/``M109``,
``M140``/``M190``, or ``EXTRUDER=``/``BED=`` parameters of a start macro such as
Klipper's ``PRINT_START``), falling back to the slicer configuration comments.
Positioning (``G90``/``G91``) and extrusion (``M82``/``M83``) modes are the ones
in effect where the body starts.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

try:
    from .validator import BODYEND_TAG, BODYSTART_TAG
except ImportError:
    from validator import BODYEND_TAG, BODYSTART_TAG

_NUM = r"(-?\d+(?:\.\d+)?)"
_NUM_LIST = r"(\d+(?:\.\d+)?(?:\s*,\s*\d+(?:\.\d+)?)*)"

_TIME_TOTAL = re.compile(r"total estimated time\s*[:=]\s*([0-9dhms .]+)", re.I)
_TIME_PRUSA = re.compile(r"^;\s*estimated printing time\s*(?:\(normal mode\))?\s*=\s*([0-9dhms .]+)", re.I)
_TIME_CURA = re.compile(r"^;(?:PRINT\.)?TIME:\s*" + _NUM + r"\s*$", re.I)
_DURATION_PART = re.compile(r"(\d+(?:\.\d+)?)\s*([dhms])", re.I)

_FIL_G = re.compile(r"^;\s*(?:total\s+)?filament (?:used|weight) \[g\]\s*[:=]\s*" + _NUM_LIST, re.I)
_FIL_G_TOTAL = re.compile(r"^;\s*total filament (?:used|weight) \[g\]\s*[:=]\s*" + _NUM_LIST, re.I)
_FIL_MM = re.compile(r"^;\s*(?:total\s+)?filament used \[mm\]\s*[:=]\s*" + _NUM_LIST, re.I)
_FIL_CURA_M = re.compile(r"^;Filament used:\s*" + r"(\d+(?:\.\d+)?)m?((?:\s*,\s*\d+(?:\.\d+)?m?)*)\s*$", re.I)
_DENSITY = re.compile(r"^;\s*filament_density\s*[:=]\s*" + _NUM, re.I)
_FIL_DIAM = re.compile(r"^;\s*filament_diameter\s*[:=]\s*" + _NUM, re.I)

_NOZZLE = re.compile(r"^;\s*nozzle_diameter\s*[:=]\s*" + _NUM, re.I)
_NOZZLE_CURA = re.compile(r"^;EXTRUDER_TRAIN\.0\.NOZZLE\.DIAMETER:\s*" + _NUM, re.I)
_FIL_TYPE = re.compile(r"^;\s*filament_type\s*[:=]\s*([^,;\s]+)", re.I)

_CFG_HOTEND = re.compile(
    r"^;\s*(?:first_layer_temperature|nozzle_temperature_initial_layer)\s*[:=]\s*" + _NUM, re.I)
_CFG_HOTEND_CURA = re.compile(r"^;EXTRUDER_TRAIN\.0\.INITIAL_TEMPERATURE:\s*" + _NUM, re.I)
_CFG_BED = re.compile(
    r"^;\s*(?:first_layer_bed_temperature|bed_temperature_initial_layer_single|"
    r"hot_plate_temp_initial_layer)\s*[:=]\s*" + _NUM, re.I)

_CMD_HOTEND = re.compile(r"^M10[49]\b.*?\bS" + _NUM)
_CMD_BED = re.compile(r"^M1[49]0\b.*?\bS" + _NUM)
_MACRO_HOTEND = re.compile(r"\b(?:EXTRUDER|EXTRUDER_TEMP|HOTEND|HOTEND_TEMP|NOZZLE|NOZZLE_TEMP)=" + _NUM)
_MACRO_BED = re.compile(r"\b(?:BED|BED_TEMP)=" + _NUM)
_KLIPPER_HEATER = re.compile(r"^SET_HEATER_TEMPERATURE\b.*\bHEATER=(\w+).*\bTARGET=" + _NUM)

_EXTRUDING_MOVE = re.compile(r"^G[01]\b.*\bE")
_E_RESET = re.compile(r"^G92\b.*\bE")
_AXIS = re.compile(r"\b([XYZ])\s*(-?\d+(?:\.\d+)?|-?\.\d+)")
_S_VALUE = re.compile(r"\bS\s*(-?\d+(?:\.\d+)?)")
_TARGET_ZERO = re.compile(r"\bTARGET=0+(?:\.0+)?\b")
PLACEHOLDER = re.compile(r"<SET_[A-Z0-9_]+>")

# Commands that must not run between two parts of a series (inside a body).
HAZARD_TITLES = {
    "motors": "Motors disabled inside a body",
    "heaters": "Heaters turned off inside a body",
    "end": "End-of-print macro inside a body",
    "pause": "Pause or filament change inside a body",
    "homing": "Homing (G28) inside a body",
}
HAZARD_DETAILS = {
    "motors": "M84/M18 releases the motors: the following parts would print with lost positions.",
    "heaters": "A heater is set to 0 °C: the following parts would print cold.",
    "end": "The end macro of the slicer runs after this part, before the next one.",
    "pause": "The series stops and waits for someone (M0/M1/M25/M226/M600/PAUSE).",
    "homing": "Every part re-homes. Harmless if intended, but usually a misplaced BODYSTART.",
}


def body_hazard(cmd: str) -> str | None:
    """Category of a body command that would break a series, if any."""
    word = cmd.split(" ", 1)[0]
    if word in ("M84", "M18"):
        return "motors"
    if word in ("M104", "M109", "M140", "M190"):
        m = _S_VALUE.search(cmd)
        if m and float(m.group(1)) == 0:
            return "heaters"
    if word == "TURN_OFF_HEATERS" or (word == "SET_HEATER_TEMPERATURE" and _TARGET_ZERO.search(cmd)):
        return "heaters"
    if word in ("PRINT_END", "END_PRINT"):
        return "end"
    if word in ("M0", "M1", "M25", "M226", "M600", "PAUSE"):
        return "pause"
    if word == "G28":
        return "homing"
    return None


@dataclass
class FileMeta:
    path: Path
    time_s: float | None = None
    filament_g: float | None = None
    filament_g_derived: bool = False
    filament_mm: float | None = None
    nozzle: float | None = None
    filament_type: str | None = None
    hotend_temp: float | None = None
    bed_temp: float | None = None
    positioning: str | None = None      # "absolute" / "relative" at the first extrusion
    extrusion: str | None = None        # "absolute" / "relative" at the first extrusion
    body_resets_e: bool = False         # G92 E… before the first extruding move
    # {category: [(line number, command), ...]} for commands listed by body_hazard()
    hazards: dict[str, list[tuple[int, str]]] = field(default_factory=dict)
    # Nozzle extents of the absolute-coordinate moves of the body (mm), or None.
    x_range: tuple[float, float] | None = None
    y_range: tuple[float, float] | None = None
    z_max: float | None = None
    extents_partial: bool = False       # relative moves or G92 X/Y/Z were skipped


def parse_duration(text: str) -> float | None:
    parts = _DURATION_PART.findall(text)
    if not parts:
        return None
    factor = {"d": 86400, "h": 3600, "m": 60, "s": 1}
    return sum(float(v) * factor[u.lower()] for v, u in parts)


def _sum_list(text: str) -> float:
    return sum(float(v) for v in re.findall(r"\d+(?:\.\d+)?", text))


def _command(line: str) -> str:
    """Upper-cased command part of a line, without its comment."""
    return line.split(";", 1)[0].strip().upper()


def mode_changes(lines) -> tuple[str | None, str | None]:
    """Last positioning and extrusion modes set by ``lines`` (None = unchanged)."""
    positioning = extrusion = None
    for raw in lines:
        cmd = _command(raw)
        word = cmd.split(" ", 1)[0] if cmd else ""
        if word == "G90":
            positioning = "absolute"
        elif word == "G91":
            positioning = "relative"
        elif word == "M82":
            extrusion = "absolute"
        elif word == "M83":
            extrusion = "relative"
    return positioning, extrusion


def has_e_reset(lines) -> bool:
    return any(_E_RESET.match(_command(line)) for line in lines)


def analyze(path: Path) -> FileMeta:
    """Read ``path`` once and return what it states (see module docstring)."""
    meta = FileMeta(path=path)
    time_total = time_prusa = time_cura = None
    fil_g = fil_g_total = fil_mm = fil_cura_m = None
    density = fil_diam = None
    cfg_hotend = cfg_bed = None
    cmd_hotend = cmd_bed = None
    region = "header"
    seen_extrusion_in_body = False
    xs: list[float] = []
    ys: list[float] = []
    zs: list[float] = []
    absolute_xyz = True

    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        for number, raw in enumerate(handle, start=1):
            line = raw.strip()
            if not line:
                continue
            if line == BODYSTART_TAG:
                region = "body"
                continue
            if line == BODYEND_TAG:
                region = "footer"
                continue

            if line.startswith(";"):
                if time_total is None and (m := _TIME_TOTAL.search(line)):
                    time_total = parse_duration(m.group(1))
                elif time_prusa is None and (m := _TIME_PRUSA.match(line)):
                    time_prusa = parse_duration(m.group(1))
                elif time_cura is None and (m := _TIME_CURA.match(line)):
                    time_cura = float(m.group(1))
                elif fil_g_total is None and (m := _FIL_G_TOTAL.match(line)):
                    fil_g_total = _sum_list(m.group(1))
                elif fil_g is None and (m := _FIL_G.match(line)):
                    fil_g = _sum_list(m.group(1))
                elif fil_mm is None and (m := _FIL_MM.match(line)):
                    fil_mm = _sum_list(m.group(1))
                elif fil_cura_m is None and (m := _FIL_CURA_M.match(line)):
                    fil_cura_m = _sum_list(m.group(1) + m.group(2))
                elif density is None and (m := _DENSITY.match(line)):
                    density = float(m.group(1))
                elif fil_diam is None and (m := _FIL_DIAM.match(line)):
                    fil_diam = float(m.group(1))
                elif meta.nozzle is None and (m := _NOZZLE.match(line) or _NOZZLE_CURA.match(line)):
                    meta.nozzle = float(m.group(1))
                elif meta.filament_type is None and (m := _FIL_TYPE.match(line)):
                    meta.filament_type = m.group(1).strip().upper()
                elif cfg_hotend is None and (m := _CFG_HOTEND.match(line) or _CFG_HOTEND_CURA.match(line)):
                    cfg_hotend = float(m.group(1))
                elif cfg_bed is None and (m := _CFG_BED.match(line)):
                    cfg_bed = float(m.group(1))
                continue

            cmd = _command(line)
            if not cmd:
                continue
            word = cmd.split(" ", 1)[0]
            if word == "G90":
                absolute_xyz = True
            elif word == "G91":
                absolute_xyz = False
            if region == "header" or (region == "body" and not seen_extrusion_in_body):
                # Modes in effect where the body really starts printing: the
                # header, plus what a slicer adds right after the start G-code.
                if word == "G90":
                    meta.positioning = "absolute"
                elif word == "G91":
                    meta.positioning = "relative"
                elif word == "M82":
                    meta.extrusion = "absolute"
                elif word == "M83":
                    meta.extrusion = "relative"
            if region == "header":
                if (k := _KLIPPER_HEATER.match(cmd)) and float(k.group(2)) > 0:
                    if k.group(1) == "EXTRUDER" and cmd_hotend is None:
                        cmd_hotend = float(k.group(2))
                    elif k.group(1) == "HEATER_BED" and cmd_bed is None:
                        cmd_bed = float(k.group(2))
                if cmd_hotend is None:
                    m = _CMD_HOTEND.match(cmd) or _MACRO_HOTEND.search(cmd)
                    if m and float(m.group(1)) > 0:
                        cmd_hotend = float(m.group(1))
                if cmd_bed is None:
                    m = _CMD_BED.match(cmd) or _MACRO_BED.search(cmd)
                    if m and float(m.group(1)) > 0:
                        cmd_bed = float(m.group(1))
            elif region == "body":
                if not seen_extrusion_in_body:
                    if _E_RESET.match(cmd):
                        meta.body_resets_e = True
                    elif _EXTRUDING_MOVE.match(cmd):
                        seen_extrusion_in_body = True
                category = body_hazard(cmd)
                if category:
                    meta.hazards.setdefault(category, []).append((number, line))
                if word in ("G0", "G1", "G2", "G3"):
                    axes = _AXIS.findall(cmd)
                    if axes and not absolute_xyz:
                        meta.extents_partial = True
                    elif axes:
                        for axis, value in axes:
                            (xs if axis == "X" else ys if axis == "Y" else zs).append(float(value))
                elif word == "G92" and _AXIS.search(cmd):
                    meta.extents_partial = True

    meta.time_s = next((t for t in (time_total, time_prusa, time_cura) if t is not None), None)
    meta.filament_mm = fil_mm if fil_mm is not None else (
        fil_cura_m * 1000 if fil_cura_m is not None else None)
    grams = fil_g_total if fil_g_total is not None else fil_g
    if grams is None and meta.filament_mm and density and fil_diam:
        volume_cm3 = meta.filament_mm * math.pi * (fil_diam / 2) ** 2 / 1000
        grams = volume_cm3 * density
        meta.filament_g_derived = True
    meta.filament_g = grams
    meta.hotend_temp = cmd_hotend if cmd_hotend is not None else cfg_hotend
    meta.bed_temp = cmd_bed if cmd_bed is not None else cfg_bed
    meta.x_range = (min(xs), max(xs)) if xs else None
    meta.y_range = (min(ys), max(ys)) if ys else None
    meta.z_max = max(zs) if zs else None
    return meta


# ----------------------------------------------------------------------------
# Compatibility between the files of a series
# ----------------------------------------------------------------------------

@dataclass
class CompatWarning:
    title: str
    detail: str


def _fmt(value) -> str:
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


_COMPARED = (
    ("nozzle", "Different nozzle diameters", " mm"),
    ("filament_type", "Different filament types", ""),
    ("hotend_temp", "Different nozzle temperatures", " °C"),
    ("bed_temp", "Different bed temperatures", " °C"),
    ("positioning", "Different positioning modes (G90/G91)", ""),
    ("extrusion", "Different extrusion modes (M82/M83)", ""),
)


def check_compatibility(metas: list[FileMeta], transition: str) -> list[CompatWarning]:
    """Problems that would make a body run with the wrong machine state.

    Only the header of the first part is kept, so every body runs with the
    temperatures and modes of that header, and an absolute E axis is never
    reset between parts unless something does it.
    """
    warnings: list[CompatWarning] = []
    for attr, title, unit in _COMPARED:
        groups: dict[object, list[str]] = {}
        for meta in metas:
            value = getattr(meta, attr)
            if value is not None:
                groups.setdefault(value, []).append(meta.path.name)
        if len(groups) > 1:
            detail = "; ".join(f"{_fmt(v)}{unit}: {', '.join(names)}" for v, names in groups.items())
            warnings.append(CompatWarning(
                title, detail + ". Only the header of the first part is used for the whole series."))

    lines = transition.splitlines()
    trans_pos, trans_ext = mode_changes(lines)
    if trans_pos == "relative":
        warnings.append(CompatWarning(
            "Transition leaves relative positioning (G91)",
            "The last positioning command of the transition is G91; the next body "
            "expects absolute coordinates. End the transition with G90."))
    body_modes = {m.extrusion for m in metas if m.extrusion}
    if trans_ext and body_modes and trans_ext not in body_modes:
        warnings.append(CompatWarning(
            "Transition changes the extrusion mode",
            f"The transition sets {'M82' if trans_ext == 'absolute' else 'M83'} but the "
            f"bodies use {', '.join('M82' if b == 'absolute' else 'M83' for b in sorted(body_modes))}."))

    if not has_e_reset(lines):
        unsafe = [m.path.name for m in metas
                  if m.extrusion == "absolute" and not m.body_resets_e]
        if unsafe:
            warnings.append(CompatWarning(
                "Absolute extrusion without E reset",
                f"{', '.join(unsafe)} {'uses' if len(unsafe) == 1 else 'use'} absolute "
                f"extrusion (M82) and {'its body does' if len(unsafe) == 1 else 'their bodies do'} "
                "not start with G92 E0. After the first part, the extruder would move by the "
                "difference between the last E of the previous part and the first E of "
                "the next one. Add G92 E0 to the transition."))
    return warnings


def check_bodies(metas: list[FileMeta]) -> list[CompatWarning]:
    """Commands inside a body that would break the following parts."""
    warnings = []
    for category, title in HAZARD_TITLES.items():
        found = []
        for meta in metas:
            hits = meta.hazards.get(category)
            if hits:
                shown = ", ".join(f"line {n}: {text}" for n, text in hits[:2])
                more = f" (+{len(hits) - 2} more)" if len(hits) > 2 else ""
                found.append(f"{meta.path.name} — {shown}{more}")
        if found:
            warnings.append(CompatWarning(
                title, HAZARD_DETAILS[category] + " " + "; ".join(found)
                + ". Check where ; BODYEND / ; BODYSTART are placed."))
    return warnings


LIMIT_KEYS = ("x_min", "x_max", "y_min", "y_max", "max_z")
_TOL = 0.01


def check_envelope(metas: list[FileMeta], limits: dict) -> list[CompatWarning]:
    """Body moves outside the machine limits set in the settings (if any)."""
    warnings = []
    out_xy, too_tall, partial = [], [], []
    for meta in metas:
        for axis, rng in (("X", meta.x_range), ("Y", meta.y_range)):
            lo, hi = limits.get(f"{axis.lower()}_min"), limits.get(f"{axis.lower()}_max")
            if rng is None:
                continue
            if (lo is not None and rng[0] < lo - _TOL) or (hi is not None and rng[1] > hi + _TOL):
                out_xy.append(f"{meta.path.name}: {axis} {rng[0]:g}…{rng[1]:g} mm "
                              f"(allowed {_fmt_limit(lo)}…{_fmt_limit(hi)})")
        max_z = limits.get("max_z")
        if max_z is not None and meta.z_max is not None and meta.z_max > max_z + _TOL:
            too_tall.append(f"{meta.path.name}: {meta.z_max:g} mm (max {max_z:g} mm)")
        if meta.extents_partial and any(limits.get(k) is not None for k in LIMIT_KEYS):
            partial.append(meta.path.name)
    if out_xy:
        warnings.append(CompatWarning(
            "Moves outside the bed limits",
            "; ".join(out_xy) + ". The part may be sliced for another machine or placed "
            "off the plate."))
    if too_tall:
        warnings.append(CompatWarning(
            "Part too tall for the ejection limit", "; ".join(too_tall) + "."))
    if partial:
        warnings.append(CompatWarning(
            "Extents only partly checked",
            ", ".join(partial) + " use relative moves or G92 X/Y/Z in the body; those "
            "moves were not checked against the machine limits."))
    return warnings


def _fmt_limit(value) -> str:
    return "—" if value is None else f"{value:g}"


def check_placeholders(transition: str) -> list[CompatWarning]:
    found = sorted(set(PLACEHOLDER.findall(transition)))
    if not found:
        return []
    return [CompatWarning(
        "Transition has values to fill in",
        f"Replace {', '.join(found)} with values for your machine. Left as is, the "
        "firmware would reject the line and stop the series.")]


def check_all(metas: list[FileMeta], transition: str, limits: dict | None = None) -> list[CompatWarning]:
    """Every check of the files used by a series (interface and command line)."""
    return (check_compatibility(metas, transition) + check_bodies(metas)
            + check_envelope(metas, limits or {}) + check_placeholders(transition))


# ----------------------------------------------------------------------------
# Formatting helpers shared by the interface and the command line
# ----------------------------------------------------------------------------

def format_duration(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    minutes = int(round(seconds / 60))
    days, rem = divmod(minutes, 1440)
    hours, mins = divmod(rem, 60)
    if days:
        return f"{days}d {hours}h {mins:02d}m"
    if hours:
        return f"{hours}h {mins:02d}m"
    return f"{mins} min"


def format_seconds(seconds: float | None) -> str:
    """Short durations to the second (transition, startup): '1 min 15 s'."""
    if seconds is None:
        return "—"
    if seconds >= 3600:
        return format_duration(seconds)
    minutes, secs = divmod(int(round(seconds)), 60)
    if not minutes:
        return f"{secs} s"
    return f"{minutes} min" + (f" {secs} s" if secs else "")


def format_mass(grams: float | None) -> str:
    if grams is None:
        return "—"
    if grams >= 1000:
        return f"{grams / 1000:.2f} kg"
    return f"{grams:.0f} g" if grams >= 10 else f"{grams:.1f} g"


def format_cost(grams: float | None, price_per_kg: float | None) -> str | None:
    """Approximate material cost, or None when the weight or the price is unknown."""
    if grams is None or not price_per_kg:
        return None
    return f"≈ {grams / 1000 * price_per_kg:.2f} € at {price_per_kg:g} €/kg"


@dataclass
class SeriesTotals:
    parts: int
    time_s: float | None
    filament_g: float | None
    filament_mm: float | None
    missing_time: list[str]
    missing_filament: list[str]
    derived_filament: bool


def totals(rows: list[tuple[FileMeta, int]], cycles: int) -> SeriesTotals:
    """Sum the slicer estimates of ``count × cycles`` parts per file.

    Estimates are the slicer's for one whole file (its start and end sequences
    included); transitions, heating and ejection are not included. A total is
    ``None`` as soon as one used file has no estimate.
    """
    used = [(m, c) for m, c in rows if c > 0]
    parts = sum(c for _, c in used) * cycles
    missing_t = [m.path.name for m, _ in used if m.time_s is None]
    missing_f = [m.path.name for m, _ in used if m.filament_g is None]
    time_s = None if missing_t or not used else sum(m.time_s * c for m, c in used) * cycles
    grams = None if missing_f or not used else sum(m.filament_g * c for m, c in used) * cycles
    have_mm = used and all(m.filament_mm is not None for m, _ in used)
    mm = sum(m.filament_mm * c for m, c in used) * cycles if have_mm else None
    return SeriesTotals(parts, time_s, grams, mm, missing_t, missing_f,
                        any(m.filament_g_derived for m, _ in used))

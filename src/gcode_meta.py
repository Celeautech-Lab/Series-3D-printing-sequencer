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
from dataclasses import dataclass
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
    positioning: str | None = None      # "absolute" / "relative" at body start
    extrusion: str | None = None        # "absolute" / "relative" at body start
    body_resets_e: bool = False         # G92 E… before the first extruding move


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

    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        for raw in handle:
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
            if region == "header":
                word = cmd.split(" ", 1)[0]
                if word == "G90":
                    meta.positioning = "absolute"
                elif word == "G91":
                    meta.positioning = "relative"
                elif word == "M82":
                    meta.extrusion = "absolute"
                elif word == "M83":
                    meta.extrusion = "relative"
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
            elif region == "body" and not seen_extrusion_in_body:
                if _E_RESET.match(cmd):
                    meta.body_resets_e = True
                elif _EXTRUDING_MOVE.match(cmd):
                    seen_extrusion_in_body = True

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

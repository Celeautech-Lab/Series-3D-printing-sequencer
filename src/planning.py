"""Timeline of a series and its split into several output files.

Time model, for every output file::

    startup + Σ (slicer estimate of the part + transition duration)

* the slicer estimate covers one whole source file (its own start and end
  sequences included, heating waits usually not);
* the transition duration is the one measured by the user for the preset;
* the startup (heating, homing, purge) is set by the user in the settings.

Unknown values are never guessed: a part without estimate makes every time
after it unknown. Splitting groups consecutive parts so that each file stays
under the filament and/or duration limit; a part is never cut, so a single
part above the limit gets a file of its own and is reported.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

try:
    from .gcode_meta import FileMeta
except ImportError:
    from gcode_meta import FileMeta


@dataclass
class Slot:
    number: int                 # 1-based index in the whole series
    path: Path
    cycle: int
    part_s: float | None
    grams: float | None
    file_index: int             # 1-based output file
    start_s: float | None = None  # from the start of the first output file
    end_s: float | None = None


@dataclass
class OutputFile:
    index: int
    first: int                  # first part number
    last: int
    time_s: float | None
    grams: float | None
    over_limit: bool = False    # a single part above the limit


@dataclass
class Schedule:
    slots: list[Slot]
    files: list[OutputFile]
    total_s: float | None
    total_g: float | None
    transition_s: float | None
    startup_s: float | None
    errors: list[str] = field(default_factory=list)   # split impossible, etc.

    def eta(self, start: datetime, slot: Slot) -> datetime | None:
        return None if slot.end_s is None else start + timedelta(seconds=slot.end_s)


def _sum(values) -> float | None:
    values = list(values)
    return None if any(v is None for v in values) else sum(values)


def build(parts: list[tuple[FileMeta, int]], transition_s: float | None,
          startup_s: float | None, start_part: int = 1,
          max_g: float | None = None, max_s: float | None = None) -> Schedule:
    """``parts``: (meta, cycle) for every part of the series, in print order."""
    total = len(parts)
    if not 1 <= start_part <= max(total, 1):
        raise ValueError(f"start part must be between 1 and {total}")
    errors: list[str] = []
    selected = list(enumerate(parts, start=1))[start_part - 1:]
    trans = transition_s or 0.0
    boot = startup_s or 0.0

    def part_time(meta: FileMeta) -> float | None:
        return None if meta.time_s is None else meta.time_s + trans

    if max_g is not None and any(m.filament_g is None for _, (m, _c) in selected):
        errors.append("Split by filament is impossible: some files state no filament weight.")
        max_g = None
    if max_s is not None and any(m.time_s is None for _, (m, _c) in selected):
        errors.append("Split by duration is impossible: some files state no time estimate.")
        max_s = None

    # Greedy grouping of consecutive parts.
    groups: list[list[tuple[int, FileMeta, int]]] = []
    current: list[tuple[int, FileMeta, int]] = []
    cur_g = cur_s = 0.0
    for number, (meta, cycle) in selected:
        g = meta.filament_g or 0.0
        t = part_time(meta) or 0.0
        over = ((max_g is not None and cur_g + g > max_g)
                or (max_s is not None and boot + cur_s + t > max_s))
        if current and over:
            groups.append(current)
            current, cur_g, cur_s = [], 0.0, 0.0
        current.append((number, meta, cycle))
        cur_g += g
        cur_s += t
    if current:
        groups.append(current)

    slots: list[Slot] = []
    files: list[OutputFile] = []
    clock: float | None = 0.0
    for index, group in enumerate(groups, start=1):
        if clock is not None:
            clock += boot
        for number, meta, cycle in group:
            pt = part_time(meta)
            slot = Slot(number, meta.path, cycle, pt, meta.filament_g, index)
            if clock is not None and pt is not None:
                slot.start_s = clock
                clock += pt
                slot.end_s = clock
            else:
                clock = None
            slots.append(slot)
        file_time = _sum(part_time(m) for _, m, _c in group)
        file_g = _sum(m.filament_g for _, m, _c in group)
        if file_time is not None:
            file_time += boot
        over = len(group) == 1 and (
            (max_g is not None and (file_g or 0) > max_g)
            or (max_s is not None and (file_time or 0) > max_s))
        files.append(OutputFile(index, group[0][0], group[-1][0], file_time, file_g, over))
    for f in files:
        if f.over_limit:
            errors.append(f"Part {f.first} alone exceeds the limit: it gets a file of its own.")

    return Schedule(
        slots=slots, files=files,
        total_s=_sum(f.time_s for f in files) if files else None,
        total_g=_sum(f.grams for f in files) if files else None,
        transition_s=transition_s, startup_s=startup_s, errors=errors)


def split_names(target: Path, count: int) -> list[Path]:
    """``serie.gcode`` → ``serie_1of3.gcode`` … (unchanged when count == 1)."""
    if count <= 1:
        return [target]
    return [target.with_name(f"{target.stem}_{i}of{count}{target.suffix}")
            for i in range(1, count + 1)]

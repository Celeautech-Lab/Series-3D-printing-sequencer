"""Propose BODYSTART / BODYEND positions for an untagged slicer file.

This is a heuristic, always shown to the user before anything is written:

* ``; BODYSTART`` goes right before the first layer marker written by the
  slicer (``;LAYER_CHANGE`` PrusaSlicer/OrcaSlicer, ``;LAYER:n`` Cura (the first one, raft included),
  ``; CHANGE_LAYER`` Bambu Studio). What comes before (start G-code, unit
  and mode lines, purge) stays in the header.
* ``; BODYEND`` goes right after the last move that pushes filament
  (positive E in relative mode, increasing E in absolute mode). The final
  retraction, lift and end G-code stay in the footer, so they run only once,
  after the last part: the transition must lift and clear the part itself.

The source file is never modified: a tagged copy is written elsewhere.
The recommended way remains to add the tags in the slicer (see
``SLICER_SETUP``), which needs no guess.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

try:
    from .validator import BODYEND_TAG, BODYSTART_TAG
except ImportError:
    from validator import BODYEND_TAG, BODYSTART_TAG

LAYER_MARKERS = (";LAYER_CHANGE", ";LAYER:<n>", "; CHANGE_LAYER")
_CURA_LAYER = re.compile(r"^;LAYER:-?\d+$")  # the first one may be negative (raft)
_E_VALUE = re.compile(r"\bE\s*(-?\d+(?:\.\d+)?|-?\.\d+)")
CONTEXT = 3

SLICER_SETUP = [
    ("PrusaSlicer", "Printer Settings → Custom G-code",
     "Last line of Start G-code", "First line of End G-code"),
    ("OrcaSlicer / Bambu Studio", "Printer settings → Machine G-code",
     "Last line of Machine start G-code", "First line of Machine end G-code"),
    ("Cura", "Settings → Printer → Manage Printers → Machine Settings",
     "Last line of Start G-code", "First line of End G-code"),
]


@dataclass
class Proposal:
    path: Path
    start_line: int            # 0-based index: BODYSTART is inserted before it
    end_line: int              # 0-based index: BODYEND is inserted after it
    marker: str
    start_context: list[str]
    end_context: list[str]


def _command(line: str) -> str:
    return line.split(";", 1)[0].strip().upper()


def propose(path: Path) -> Proposal | None:
    """Return the proposed positions, or None when no safe guess exists."""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if any(line.strip() in (BODYSTART_TAG, BODYEND_TAG) for line in lines):
        return None  # Already (partly) tagged: fix it by hand.
    start = marker = None
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped in (";LAYER_CHANGE", "; CHANGE_LAYER") or _CURA_LAYER.match(stripped):
            start, marker = i, stripped
            break
    if start is None:
        return None

    relative = False
    last_e = 0.0
    end = None
    for i, line in enumerate(lines):
        cmd = _command(line)
        word = cmd.split(" ", 1)[0] if cmd else ""
        if word == "M83":
            relative = True
        elif word == "M82":
            relative = False
        elif word == "G92":
            m = _E_VALUE.search(cmd)
            if m:
                last_e = float(m.group(1))
        elif word in ("G0", "G1", "G2", "G3"):
            m = _E_VALUE.search(cmd)
            if m:
                e = float(m.group(1))
                pushes = e > 0 if relative else e > last_e
                if not relative:
                    last_e = e
                if pushes and i > start:
                    end = i
    if end is None:
        return None
    return Proposal(
        path=path, start_line=start, end_line=end, marker=marker,
        start_context=lines[max(0, start - CONTEXT):start + CONTEXT],
        end_context=lines[max(0, end - CONTEXT + 1):end + CONTEXT + 1])


def write_tagged(proposal: Proposal, target_dir: Path) -> Path:
    """Write a tagged copy of the source in ``target_dir``; never overwrite."""
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / proposal.path.name
    if target.exists():
        raise FileExistsError(f"{target} already exists")
    lines = proposal.path.read_text(encoding="utf-8", errors="replace").splitlines()
    out = (lines[:proposal.start_line] + [BODYSTART_TAG]
           + lines[proposal.start_line:proposal.end_line + 1] + [BODYEND_TAG]
           + lines[proposal.end_line + 1:])
    target.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    return target

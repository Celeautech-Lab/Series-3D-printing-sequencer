# sequencer.py — Compose the final G-code from an execution plan.

"""
Rules:
  - Header  = everything before the BODYSTART tag of the first composed part.
  - Body    = everything strictly between BODYSTART and BODYEND (exclusive of tags).
  - Footer  = everything after the BODYEND tag of the LAST file.
  - The transition block is inserted after every body, including the final body, before BODYEND.
  - Single-material machine: temperatures/speeds come from the first file.
  - BODYSTART and BODYEND tags are added once, surrounding all bodies.

Options (all off by default, which gives exactly the output of version 1.x
for a transition without variables):
  - start_part:     resume a series at part N (1-based); the header is taken
                    from the file of part N.
  - end_part:       stop after part M (used to split a series into several
                    files); the footer is taken from the file of part M.
  - comments:       comment lines written before the header (traceability).
  - part_markers:   a comment ``; PART i/N - name - cycle c/C`` before each body.
  - progress_m117:  an ``M117 Part i/N`` display message before each body.

Transition variables, replaced for the part that was just printed:
  {PART_INDEX} {PART_COUNT} {PART_NAME} {CYCLE} {CYCLE_COUNT}
Any other text between braces is left untouched.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

try:
    from .validator import BODYEND_TAG, BODYSTART_TAG
except ImportError:  # Supports direct execution from the src directory.
    from validator import BODYEND_TAG, BODYSTART_TAG

TRANSITION_VARIABLES = ("PART_INDEX", "PART_COUNT", "PART_NAME", "CYCLE", "CYCLE_COUNT")


@dataclass
class GcodeParts:
    header: list[str]
    body: list[str]
    footer: list[str]


@dataclass
class ComposeOptions:
    start_part: int = 1
    end_part: int | None = None
    part_markers: bool = False
    progress_m117: bool = False
    comments: list[str] | None = None


class Cancelled(Exception):
    """Raised when a progress callback asks to stop writing."""


def _find_tag(lines: list[str], tag: str) -> int:
    """Find the line index of a tag."""
    for i, line in enumerate(lines):
        if line.strip() == tag:
            return i
    raise ValueError(f"tag '{tag}' not found")


def split_gcode(path: Path) -> GcodeParts:
    """
    Split a G-code file into header / body / footer.

    Header: lines before ; BODYSTART (exclusive)
    Body: lines between ; BODYSTART and ; BODYEND (exclusive of both tags)
    Footer: lines after ; BODYEND (exclusive)
    """
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()

    start_idx = _find_tag(lines, BODYSTART_TAG)
    end_idx = _find_tag(lines, BODYEND_TAG)

    return GcodeParts(
        header=lines[:start_idx],
        body=lines[start_idx + 1:end_idx],
        footer=lines[end_idx + 1:],
    )


def expand(plan) -> list[tuple[Path, int]]:
    """Every part of the plan in print order, as (file, cycle number)."""
    parts = []
    for cycle in range(1, plan.repetitions + 1):
        for item in plan.items:
            parts.extend((item.path, cycle) for _ in range(item.count))
    return parts


def count_parts(plan) -> int:
    """Total number of parts produced by the plan."""
    per_cycle = sum(item.count for item in plan.items)
    return per_cycle * plan.repetitions


def render_transition(template: str, **values) -> str:
    """Replace the known ``{VARIABLE}`` tokens; leave anything else as is."""
    out = template
    for name in TRANSITION_VARIABLES:
        token = "{" + name + "}"
        if token in out:
            out = out.replace(token, str(values[name]))
    return out


def iter_lines(plan, transition: str, options: ComposeOptions | None = None,
               on_part: Callable[[int, int], None] | None = None) -> Iterator[str]:
    """Yield the output lines one by one (no newline characters)."""
    options = options or ComposeOptions()
    if not plan.items:
        raise ValueError("empty plan: no items to print")
    parts = expand(plan)
    if not parts:
        raise ValueError("no parts in plan: all occurrence counts are zero")
    total = len(parts)
    if not 1 <= options.start_part <= total:
        raise ValueError(f"start part must be between 1 and {total}")
    last = total if options.end_part is None else options.end_part
    if not options.start_part <= last <= total:
        raise ValueError(f"end part must be between {options.start_part} and {total}")
    first = options.start_part - 1

    # Bodies of each distinct file are read once.
    bodies: dict[Path, list[str]] = {}
    for item in plan.items:
        if item.count > 0 and item.path not in bodies:
            bodies[item.path] = split_gcode(item.path).body
    header = split_gcode(parts[first][0]).header
    footer = split_gcode(parts[last - 1][0]).footer
    has_variables = any("{" + v + "}" in transition for v in TRANSITION_VARIABLES)
    static_transition = transition.splitlines()

    for comment in options.comments or ():
        yield comment if comment.startswith(";") else "; " + comment
    yield from header
    yield BODYSTART_TAG
    for index in range(first, last):
        path, cycle = parts[index]
        number = index + 1
        if options.part_markers:
            yield (f"; PART {number}/{total} - {path.name} - "
                   f"cycle {cycle}/{plan.repetitions}")
        if options.progress_m117:
            yield f"M117 Part {number}/{total}"
        yield from bodies[path]
        if has_variables:
            yield from render_transition(
                transition, PART_INDEX=number, PART_COUNT=total, PART_NAME=path.name,
                CYCLE=cycle, CYCLE_COUNT=plan.repetitions).splitlines()
        else:
            yield from static_transition
        if on_part is not None:
            on_part(number - first, last - first)
    yield BODYEND_TAG
    yield from footer


def compose(plan, transition: str, options: ComposeOptions | None = None) -> str:
    """Build the full G-code string (kept for small series and tests)."""
    return "\n".join(iter_lines(plan, transition, options)) + "\n"


def write_gcode(target: Path, plan, transition: str,
                options: ComposeOptions | None = None,
                progress: Callable[[int, int], bool | None] | None = None) -> int:
    """Stream the composed G-code to ``target``; return the number of parts.

    The file is written to a temporary file in the same folder and renamed at
    the end, so ``target`` is never left half written. ``progress(done,
    total)`` is called after every part; returning False cancels (raises
    ``Cancelled``) and removes the temporary file.
    """
    target = Path(target)
    written = 0

    def on_part(done: int, total: int) -> None:
        nonlocal written
        written = done
        if progress is not None and progress(done, total) is False:
            raise Cancelled()

    fd, tmp = tempfile.mkstemp(prefix=".psg-", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            buffer: list[str] = []
            for line in iter_lines(plan, transition, options, on_part):
                buffer.append(line)
                if len(buffer) >= 4096:
                    handle.write("\n".join(buffer) + "\n")
                    buffer.clear()
            if buffer:
                handle.write("\n".join(buffer) + "\n")
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return written


def write_series(targets: list[Path], ranges: list[tuple[int, int]], plan, transition: str,
                 base: ComposeOptions,
                 comments_for: Callable[[int, int, ComposeOptions], list[str]] | None = None,
                 progress: Callable[[int, int], bool | None] | None = None) -> list[Path]:
    """Write one file per (first, last) part range, all or nothing.

    Every file is written to a temporary name first; the targets are only
    replaced once all of them are complete, so a cancel or an error leaves
    the folder as it was. ``progress(done, total)`` counts parts over all files.
    """
    if len(targets) != len(ranges) or not targets:
        raise ValueError("one target per part range is required")
    total = sum(last - first + 1 for first, last in ranges)
    done_before = 0
    temps: list[tuple[str, Path]] = []
    try:
        for index, ((first, last), target) in enumerate(zip(ranges, targets), start=1):
            opts = ComposeOptions(start_part=first, end_part=last,
                                  part_markers=base.part_markers,
                                  progress_m117=base.progress_m117)
            if comments_for is not None:
                opts.comments = comments_for(index, len(targets), opts)

            def on_part(done: int, _count: int, offset=done_before) -> None:
                if progress is not None and progress(offset + done, total) is False:
                    raise Cancelled()

            fd, tmp = tempfile.mkstemp(prefix=".psg-", suffix=".tmp", dir=Path(target).parent)
            temps.append((tmp, Path(target)))
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                buffer: list[str] = []
                for line in iter_lines(plan, transition, opts, on_part):
                    buffer.append(line)
                    if len(buffer) >= 4096:
                        handle.write("\n".join(buffer) + "\n")
                        buffer.clear()
                if buffer:
                    handle.write("\n".join(buffer) + "\n")
            done_before += last - first + 1
        for tmp, target in temps:
            os.replace(tmp, target)
    except BaseException:
        for tmp, _target in temps:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        raise
    return [t for _tmp, t in temps]


def file_digest(path: Path) -> str:
    """First 16 hex digits of the SHA-256 of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def traceability_lines(plan, transition: str, preset: str, options: ComposeOptions,
                       version: str, file_index: int = 1, file_count: int = 1,
                       generated: str | None = None) -> list[str]:
    """Comment block describing how a file was produced.

    File names and SHA-256 digests only: no folder path, no user data.
    """
    total = count_parts(plan)
    last = options.end_part or total
    lines = [
        f"; Print Series Generator {version}",
        f"; generated: {generated}" if generated else None,
        f"; output file: {file_index}/{file_count}, parts {options.start_part}-{last} of {total}",
        f"; cycles: {plan.repetitions}",
        f"; transition preset: {preset} (sha256 "
        f"{hashlib.sha256(transition.encode('utf-8')).hexdigest()[:16]})",
        f"; options: part_markers={options.part_markers} progress_m117={options.progress_m117}",
    ]
    seen = set()
    for item in plan.items:
        if item.count > 0 and item.path not in seen:
            seen.add(item.path)
            lines.append(f"; source: {item.path.name} x{item.count} per cycle "
                         f"sha256 {file_digest(item.path)}")
    lines.append("; ----")
    return [line for line in lines if line]

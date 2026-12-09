"""Command line: check a folder or generate a series without the interface.

    print-series check FOLDER [--preset NAME | --transition-file FILE]
    print-series generate FOLDER -o OUT [--cycles N] [--start-part N]
                 [--no-markers] [--m117] [--preset NAME | --transition-file FILE]
                 [--force] [--overwrite]

The order and occurrences come from ``serie.csv`` in FOLDER (required by
``generate``). The transition is the selected preset of the interface unless
``--preset`` or ``--transition-file`` is given. Settings are only read.

Exit codes: 0 success, 1 error, 2 compatibility warnings (``generate`` without
``--force``), 3 nothing written because the output exists (no ``--overwrite``).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

try:
    from . import app_info, gcode_meta, sequencer, series, settings
    from .plan import ExecutionPlan, PlanItem
except ImportError:
    import app_info
    import gcode_meta
    import sequencer
    import series
    import settings
    from plan import ExecutionPlan, PlanItem

EXIT_OK, EXIT_ERROR, EXIT_WARNINGS, EXIT_EXISTS = 0, 1, 2, 3


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="print-series",
        description=f"{app_info.NAME} {app_info.VERSION} — command line.")
    sub = parser.add_subparsers(dest="command", required=True)

    def transition_args(p: argparse.ArgumentParser) -> None:
        group = p.add_mutually_exclusive_group()
        group.add_argument("--preset", help="transition preset name (default: selected preset)")
        group.add_argument("--transition-file", type=Path,
                           help="read the transition G-code from this file")

    check = sub.add_parser("check", help="validate a folder and print estimates and warnings")
    check.add_argument("folder", type=Path)
    transition_args(check)

    gen = sub.add_parser("generate", help="compose the series described by serie.csv")
    gen.add_argument("folder", type=Path)
    gen.add_argument("-o", "--output", type=Path, required=True)
    gen.add_argument("--cycles", type=int, help="override the cycles of serie.csv")
    gen.add_argument("--start-part", type=int, default=1, help="resume at part N (1-based)")
    gen.add_argument("--no-markers", action="store_true", help="no '; PART i/N' comments")
    gen.add_argument("--m117", action="store_true", help="add 'M117 Part i/N' before each part")
    gen.add_argument("--force", action="store_true", help="generate despite compatibility warnings")
    gen.add_argument("--overwrite", action="store_true", help="replace an existing output file")
    transition_args(gen)
    return parser


def _transition(args) -> tuple[str, str]:
    if args.transition_file:
        return str(args.transition_file), args.transition_file.read_text(encoding="utf-8")
    presets, active = settings.load_presets()
    name = args.preset or active
    gcode = dict(presets).get(name)
    if gcode is None:
        raise SystemExit(f"error: unknown preset {name!r} "
                         f"(available: {', '.join(n for n, _ in presets)})")
    return name, gcode


def _print_loaded(loaded: series.LoadedFolder) -> None:
    print(f"Folder: {loaded.folder}")
    total = len(loaded.valid_files) + len(loaded.invalid_files)
    print(f"Files: {len(loaded.valid_files)}/{total} valid")
    for issue in loaded.issues:
        print(f"  excluded  {issue.path.name}: {issue.reason}")
    for kind, items in loaded.csv_errors:
        for item in items:
            print(f"  serie.csv {kind}: {item}")


def _rows(loaded: series.LoadedFolder) -> list[tuple[gcode_meta.FileMeta, int]]:
    return [(loaded.metas[p], c) for p, c in loaded.rows()]


def _print_estimates(rows, cycles: int) -> None:
    t = gcode_meta.totals(rows, cycles)
    print(f"Parts: {t.parts} ({cycles} cycle{'s' if cycles > 1 else ''})")
    print(f"Estimated time: {gcode_meta.format_duration(t.time_s)}"
          + (f" (no estimate in: {', '.join(t.missing_time)})" if t.missing_time else ""))
    print(f"Filament: {gcode_meta.format_mass(t.filament_g)}"
          + (f" (no weight in: {', '.join(t.missing_filament)})" if t.missing_filament else ""))
    price = settings.load_options()["filament_price_per_kg"]
    if price and t.filament_g is not None:
        print(f"Material cost: ≈ {t.filament_g / 1000 * price:.2f} € at {price:g} €/kg")


def _print_warnings(warnings) -> None:
    if not warnings:
        print("Compatibility: OK")
        return
    print(f"Compatibility: {len(warnings)} warning(s)")
    for w in warnings:
        print(f"  ! {w.title}: {w.detail}")


def run(argv: list[str]) -> int:
    args = _parser().parse_args(argv)
    folder = args.folder.expanduser()
    if not folder.is_dir():
        print(f"error: not a folder: {folder}", file=sys.stderr)
        return EXIT_ERROR
    loaded = series.load_folder(folder)
    if loaded is None:
        print(f"error: no .gcode, .gco or .g file in {folder}", file=sys.stderr)
        return EXIT_ERROR
    try:
        name, transition = _transition(args)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR

    _print_loaded(loaded)
    print(f"Transition: {name}")
    if loaded.csv_config is None and args.command == "generate":
        print("error: generate needs a valid serie.csv in the folder "
              "(order, occurrences and cycles)", file=sys.stderr)
        return EXIT_ERROR
    cycles = args.cycles if getattr(args, "cycles", None) is not None else (
        loaded.csv_config.cycles if loaded.csv_config else 1)
    if cycles < 1:
        print("error: --cycles must be >= 1", file=sys.stderr)
        return EXIT_ERROR

    rows = _rows(loaded)
    used = [m for m, c in rows if c > 0]
    warnings = gcode_meta.check_compatibility(used, transition) if used else []
    _print_estimates(rows, cycles)
    _print_warnings(warnings)

    if args.command == "check":
        return EXIT_WARNINGS if warnings else EXIT_OK

    items = [PlanItem(m.path, c) for m, c in rows if c > 0]
    if not items:
        print("error: all occurrences are 0", file=sys.stderr)
        return EXIT_ERROR
    if warnings and not args.force:
        print("Not generated: review the warnings, then use --force.", file=sys.stderr)
        return EXIT_WARNINGS
    output = args.output.expanduser()
    if output.exists() and not args.overwrite:
        print(f"Not generated: {output} exists (use --overwrite).", file=sys.stderr)
        return EXIT_EXISTS
    if not output.parent.is_dir():
        print(f"error: folder does not exist: {output.parent}", file=sys.stderr)
        return EXIT_ERROR

    plan = ExecutionPlan(mode="normal", repetitions=cycles, items=items)
    options = sequencer.ComposeOptions(start_part=args.start_part,
                                       part_markers=not args.no_markers,
                                       progress_m117=args.m117)
    try:
        written = sequencer.write_gcode(output, plan, transition, options)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    print(f"Written: {output} ({written} parts"
          + (f", from part {args.start_part}" if args.start_part > 1 else "") + ")")
    return EXIT_OK


def attach_windows_console() -> None:
    """Windowed Windows builds have no console: reuse the parent one, if any."""
    if sys.platform != "win32" or sys.stdout is not None:
        return
    try:
        import ctypes

        if ctypes.windll.kernel32.AttachConsole(-1):  # ATTACH_PARENT_PROCESS
            sys.stdout = open("CONOUT$", "w", encoding="utf-8", buffering=1)  # noqa: SIM115
            sys.stderr = open("CONOUT$", "w", encoding="utf-8", buffering=1)  # noqa: SIM115
    except (AttributeError, OSError):
        pass

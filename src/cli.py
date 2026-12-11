"""Command line: check, generate or describe a series without the interface.

    print-series check FOLDER [--preset NAME | --transition-file FILE]
    print-series generate FOLDER -o OUT [--cycles N] [--start-part N]
                 [--no-markers] [--m117] [--no-trace]
                 [--split-max-g G] [--split-max-h H]
                 [--preset NAME | --transition-file FILE] [--force] [--overwrite]
    print-series sheet FOLDER -o SHEET.csv|SHEET.html [--cycles N] [...]

The order and occurrences come from ``serie.csv`` in FOLDER (required by
``generate`` and ``sheet``). The transition, its measured duration, the
startup time, the machine limits and the costs come from the settings of the
interface (read only) unless given on the command line.

Exit codes: 0 success, 1 error, 2 warnings (``generate`` without ``--force``),
3 nothing written because an output exists (no ``--overwrite``).
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

try:
    from . import app_info, export, gcode_meta, planning, sequencer, series, settings
    from .plan import ExecutionPlan, PlanItem
except ImportError:
    import app_info
    import export
    import gcode_meta
    import planning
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

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("folder", type=Path)
        group = p.add_mutually_exclusive_group()
        group.add_argument("--preset", help="transition preset name (default: selected preset)")
        group.add_argument("--transition-file", type=Path,
                           help="read the transition G-code from this file")
        p.add_argument("--transition-s", type=float,
                       help="measured duration of one transition in seconds "
                            "(default: the preset's)")
        p.add_argument("--cycles", type=int, help="override the cycles of serie.csv")

    check = sub.add_parser("check", help="validate a folder; print estimates and warnings")
    common(check)

    gen = sub.add_parser("generate", help="compose the series described by serie.csv")
    common(gen)
    gen.add_argument("-o", "--output", type=Path, required=True)
    gen.add_argument("--start-part", type=int, default=1, help="resume at part N (1-based)")
    gen.add_argument("--no-markers", action="store_true", help="no '; PART i/N' comments")
    gen.add_argument("--m117", action="store_true", help="add 'M117 Part i/N' before each part")
    gen.add_argument("--no-trace", action="store_true", help="no traceability comment block")
    gen.add_argument("--split-max-g", type=float, help="max filament per output file (g)")
    gen.add_argument("--split-max-h", type=float, help="max duration per output file (h)")
    gen.add_argument("--force", action="store_true", help="generate despite warnings")
    gen.add_argument("--overwrite", action="store_true", help="replace existing output files")

    sheet = sub.add_parser("sheet", help="write a production sheet (.csv or .html)")
    common(sheet)
    sheet.add_argument("-o", "--output", type=Path, required=True)
    sheet.add_argument("--overwrite", action="store_true")
    return parser


def _transition(args) -> tuple[str, str, float | None]:
    if args.transition_file:
        name = args.transition_file.name
        gcode = args.transition_file.read_text(encoding="utf-8")
        duration = None
    else:
        presets, active = settings.load_presets()
        name = args.preset or active
        gcode = dict(presets).get(name)
        if gcode is None:
            raise SystemExit(f"error: unknown preset {name!r} "
                             f"(available: {', '.join(n for n, _ in presets)})")
        duration = settings.load_durations().get(name)
    if args.transition_s is not None:
        duration = args.transition_s if args.transition_s > 0 else None
    return name, gcode, duration


def _print_loaded(loaded: series.LoadedFolder) -> None:
    print(f"Folder: {loaded.folder.name}")
    total = len(loaded.valid_files) + len(loaded.invalid_files)
    print(f"Files: {len(loaded.valid_files)}/{total} valid")
    for issue in loaded.issues:
        print(f"  excluded  {issue.path.name}: {issue.reason}")
    for kind, items in loaded.csv_errors:
        for item in items:
            print(f"  serie.csv {kind}: {item}")


def _print_schedule(sched: planning.Schedule, rows, cycles: int, options: dict) -> None:
    t = gcode_meta.totals(rows, cycles)
    print(f"Parts: {t.parts} ({cycles} cycle{'s' if cycles > 1 else ''})")
    detail = [f"transitions {gcode_meta.format_seconds(sched.transition_s)} each"
              if sched.transition_s else "transition duration not set"]
    if sched.startup_s:
        detail.append(f"startup {gcode_meta.format_seconds(sched.startup_s)} per file")
    print(f"Estimated time: {gcode_meta.format_duration(sched.total_s)} ({', '.join(detail)})"
          + (f" — no estimate in: {', '.join(t.missing_time)}" if t.missing_time else ""))
    print(f"Filament: {gcode_meta.format_mass(sched.total_g)}"
          + (f" — no weight in: {', '.join(t.missing_filament)}" if t.missing_filament else ""))
    cost = gcode_meta.format_cost(sched.total_g, options["filament_price_per_kg"])
    if cost:
        print(f"Material cost: {cost}")
    if len(sched.files) > 1:
        print(f"Output files: {len(sched.files)}")
        for f in sched.files:
            print(f"  file {f.index}: parts {f.first}-{f.last}, "
                  f"{gcode_meta.format_duration(f.time_s)}, {gcode_meta.format_mass(f.grams)}")
    for error in sched.errors:
        print(f"  ! {error}")


def _print_warnings(warnings) -> None:
    if not warnings:
        print("Checks: OK")
        return
    print(f"Checks: {len(warnings)} warning(s)")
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
        preset, transition, transition_s = _transition(args)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    options = settings.load_options()

    _print_loaded(loaded)
    print(f"Transition: {preset}")
    if loaded.csv_config is None and args.command in ("generate", "sheet"):
        print(f"error: {args.command} needs a valid serie.csv in the folder "
              "(order, occurrences and cycles)", file=sys.stderr)
        return EXIT_ERROR
    cycles = args.cycles if args.cycles is not None else (
        loaded.csv_config.cycles if loaded.csv_config else 1)
    if cycles < 1:
        print("error: --cycles must be >= 1", file=sys.stderr)
        return EXIT_ERROR

    rows = [(loaded.metas[p], c) for p, c in loaded.rows()]
    used = [m for m, c in rows if c > 0]
    warnings = gcode_meta.check_all(used, transition, options["limits"]) if used else []
    items = [PlanItem(m.path, c) for m, c in rows if c > 0]
    plan = ExecutionPlan(mode="normal", repetitions=cycles, items=items)
    by_path = {m.path: m for m, _ in rows}
    parts = [(by_path[p], cyc) for p, cyc in sequencer.expand(plan)] if items else []

    max_g = max_s = None
    if args.command == "generate":
        max_g = args.split_max_g
        max_s = args.split_max_h * 3600 if args.split_max_h else None
    start_part = getattr(args, "start_part", 1)
    try:
        if parts:
            sched = planning.build(parts, transition_s, options["startup_s"], start_part,
                                   max_g, max_s)
        else:
            sched = planning.Schedule([], [], None, None, transition_s, options["startup_s"])
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    _print_schedule(sched, rows, cycles, options)
    _print_warnings(warnings)

    if args.command == "check":
        return EXIT_WARNINGS if warnings else EXIT_OK
    if not items:
        print("error: all occurrences are 0", file=sys.stderr)
        return EXIT_ERROR

    output = args.output.expanduser()
    if not output.parent.is_dir():
        print(f"error: folder does not exist: {output.parent}", file=sys.stderr)
        return EXIT_ERROR

    if args.command == "sheet":
        if output.exists() and not args.overwrite:
            print(f"Not written: {output} exists (use --overwrite).", file=sys.stderr)
            return EXIT_EXISTS
        suffix = output.suffix.lower()
        if suffix not in (".csv", ".html", ".htm"):
            print("error: the sheet must end with .csv or .html", file=sys.stderr)
            return EXIT_ERROR
        sheet = export.build_sheet(
            rows, cycles, sched, loaded.folder.name, preset,
            datetime.now().astimezone().isoformat(timespec="minutes"),
            options["filament_price_per_kg"], options["machine_rate_per_h"],
            [f"{w.title}: {w.detail}" for w in warnings])
        if suffix == ".csv":
            export.write_csv(sheet, output)
        else:
            output.write_text(export.to_html(sheet), encoding="utf-8")
        print(f"Written: {output}")
        return EXIT_OK

    if warnings and not args.force:
        print("Not generated: review the warnings, then use --force.", file=sys.stderr)
        return EXIT_WARNINGS
    targets = planning.split_names(output, len(sched.files))
    existing = [t for t in targets if t.exists()]
    if existing and not args.overwrite:
        print(f"Not generated: {', '.join(t.name for t in existing)} already exist(s) "
              "(use --overwrite).", file=sys.stderr)
        return EXIT_EXISTS

    base = sequencer.ComposeOptions(part_markers=not args.no_markers, progress_m117=args.m117)
    stamp = datetime.now().astimezone().isoformat(timespec="seconds")

    def comments(index: int, count: int, opts: sequencer.ComposeOptions) -> list[str]:
        if args.no_trace:
            return []
        return sequencer.traceability_lines(plan, transition, preset, opts, app_info.VERSION,
                                            index, count, stamp)

    try:
        written = sequencer.write_series(targets, [(f.first, f.last) for f in sched.files],
                                         plan, transition, base, comments)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    for path, f in zip(written, sched.files):
        print(f"Written: {path} (parts {f.first}-{f.last})")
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

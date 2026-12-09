"""Load a source folder: scan, tag validation, serie.csv, metadata.

Shared by the interface and the command line. The rules are the ones of
version 1.x: only the selected folder is scanned (no subfolders), files with
invalid markers are excluded, ``serie.csv`` gives the order, occurrences and
cycles of the files it lists, and the other valid files follow with 0.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

try:
    from . import csv_parser, gcode_meta
    from .validator import TagIssue, check_files
except ImportError:
    import csv_parser
    import gcode_meta
    from validator import TagIssue, check_files

GCODE_EXTENSIONS = {".gcode", ".gco", ".g"}
SERIE_CSV_NAME = "serie.csv"


@dataclass
class LoadedFolder:
    folder: Path
    valid_files: list[Path]
    invalid_files: list[Path]
    issues: list[TagIssue]
    csv_config: csv_parser.SerieConfig | None
    csv_errors: list[tuple[str, list[str]]]
    metas: dict[Path, gcode_meta.FileMeta] = field(default_factory=dict)

    def rows(self) -> list[tuple[Path, int]]:
        """Valid files in serie.csv order first, with their occurrences."""
        counts: dict[str, int] = {}
        ordered: list[Path] = []
        by_name = {f.name: f for f in self.valid_files}
        if self.csv_config:
            for item in self.csv_config.items:
                counts[item.filename] = item.occurrences
                path = by_name.get(item.filename)
                if path is not None and path not in ordered:
                    ordered.append(path)
        ordered += [f for f in self.valid_files if f not in ordered]
        return [(f, counts.get(f.name, 0)) for f in ordered]


def scan_gcode_files(folder: Path) -> list[Path]:
    return sorted(
        f for f in folder.glob("*")
        if f.is_file() and f.suffix.lower() in GCODE_EXTENSIONS
    )


def load_folder(folder: Path, analyze: bool = True) -> LoadedFolder | None:
    """Return the loaded folder, or None when it holds no G-code file."""
    gcode_files = scan_gcode_files(folder)
    if not gcode_files:
        return None
    issues = check_files(gcode_files)
    invalid_paths = {issue.path for issue in issues}
    valid = [f for f in gcode_files if f not in invalid_paths]
    invalid = [f for f in gcode_files if f in invalid_paths]

    csv_config = None
    csv_errors: list[tuple[str, list[str]]] = []
    csv_path = folder / SERIE_CSV_NAME
    if csv_path.exists():
        try:
            parsed = csv_parser.parse_serie_csv(csv_path)
            valid_names = {f.name for f in valid}
            invalid_names = {f.name for f in invalid}
            missing, excluded, kept = [], [], []
            for item in parsed.items:
                if item.filename in valid_names:
                    kept.append(item)
                elif item.filename in invalid_names:
                    excluded.append(item.filename)
                else:
                    missing.append(item.filename)
            csv_config = csv_parser.SerieConfig(cycles=parsed.cycles, items=kept)
            if missing:
                csv_errors.append(("Listed in serie.csv but not found", missing))
            if excluded:
                csv_errors.append(("Listed in serie.csv but tag-invalid", excluded))
        except csv_parser.CSVFormatError as exc:
            csv_errors.append(("serie.csv format error", [str(exc)]))

    loaded = LoadedFolder(folder, valid, invalid, issues, csv_config, csv_errors)
    if analyze:
        for path in valid:
            try:
                loaded.metas[path] = gcode_meta.analyze(path)
            except OSError:
                loaded.metas[path] = gcode_meta.FileMeta(path=path)
    return loaded

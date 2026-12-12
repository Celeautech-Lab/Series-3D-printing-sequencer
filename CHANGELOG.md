# Changelog

## 2.1.0 — 2026-12-12

First release since 1.0.0: it includes everything listed under 2.0.0 below.

### Packaging and licenses
- Folder builds on every system (PyInstaller onedir): `PrintSeriesGenerator-Windows-x64.zip`, `PrintSeriesGenerator-Linux-x64.tar.gz`, `PrintSeriesGenerator-macOS-AppleSilicon.zip`. The Qt libraries are separate, replaceable files (LGPL).
- Third-party notices and the full texts of the GNU LGPL 3.0, GNU GPL 3.0 and PSF license in `assets/licenses/`, in every archive and in **Settings › About › Licenses and third-party notices**. LICENSE aligned with CeleauCloud; README *License* and *Third-party licenses* sections; `SECURITY.md`.
- Releases carry `SHA256SUMS.txt`, build provenance attestations and release notes; each archive is extracted and started in CI before publishing (macOS signature verified).

### Safety checks
- Forbidden commands inside a body (motors off, heaters off, end macro, pause / filament change, homing) are reported with file and line.
- Machine limits (bed X/Y range, maximum part height for the ejection) in Settings; body moves outside them are reported. Relative moves are reported as not checkable.
- Unfilled `<SET_…>` values in the transition are reported.
- Positioning and extrusion modes are read up to the first extruding move of the body (PrusaSlicer writes them right after the start G-code).

### Planning and production
- Measured transition duration per preset and startup time per file; estimates include them when set.
- Planning page: total duration, expected end, end time of every part from a start time.
- Split the output into several files under a filament and/or duration limit (`serie_1of3.gcode`…); all files are written or none.
- Production sheet (PDF or CSV): quantities, time, filament, material and machine cost, output files, warnings.
- Traceability header in every output (version, date, options, preset and file SHA-256; no folder path).

### Convenience
- Tag files automatically: previewed BODYSTART / BODYEND positions, tagged copies in `tagged/`, originals untouched; slicer setup instructions with copy buttons in Settings.
- Snippet library for the transition (lift, reset E, park, bed cool-down wait, dwell, belt advance, progress, save last part), with `<SET_…>` placeholders.
- Automatic reload when files of the folder change, keeping order, occurrences and cycles.
- Undo / redo of order, occurrences and cycles (Ctrl+Z, Ctrl+Shift+Z / Ctrl+Y).
- Command line: `sheet` command; `--split-max-g`, `--split-max-h`, `--no-trace`, `--transition-s`; all checks.

### Tests
- Test campaign extended to 41 scenarios (body commands, limits, placeholders, untagged files, split and planning) plus undo/redo, production sheet and auto-reload checks in the real interface.

## 2.0.0 — not published separately (included in 2.1.0)

### Interface
- New PySide6 (Qt) interface replacing Tkinter, in the CeleauTech design system shared with CeleauCloud: strict black and white, light and dark themes (system, light or dark), navigation rail that collapses to icons on narrow windows, bordered cards, CeleauTech logo.
- Sequence page: source folder card with validation status, print-order table with drag handles and inline occurrence editor (double-click, Enter, `+` / `−`), cycles stepper, totals tiles.
- Transition page: monospace editor with saved / unsaved state, discard and restore default; a prompt when generating with unsaved changes.
- Settings page: theme, location of the settings file, about and license.
- The window stays open after an export (confirmation with *Show in folder*).
- Keyboard shortcuts: Ctrl/Cmd+O (select folder), Ctrl/Cmd+S (save series or transition), Ctrl/Cmd+G (generate), Ctrl/Cmd+1..3 (pages).

### New features
- Slicer estimates per file (print time, filament) and series totals, with an optional material cost (price per kg in Settings). PrusaSlicer, OrcaSlicer, Bambu Studio and Cura comments are recognized; missing values are shown as unknown, never guessed.
- Compatibility checks of the selected files: nozzle, filament type, temperatures, positioning and extrusion modes, absolute extrusion without `G92 E0`, transition leaving `G91` or changing the extrusion mode.
- Generation dialog: summary, warnings, resume at part N, part markers (`; PART i/N …`, on by default), optional `M117 Part i/N`.
- Transition presets (one per machine or setup) and variables `{PART_INDEX}`, `{PART_COUNT}`, `{PART_NAME}`, `{CYCLE}`, `{CYCLE_COUNT}`.
- Streamed writing: constant memory, progress bar with cancel, atomic replace of the output file. Output line endings are LF on every OS (1.x wrote CRLF on Windows).
- Command line: `check` and `generate` (also in the packaged binaries).
- Drop a folder or files on the window to load it.

### Behaviour kept from 1.x
- Folder scan, BODYSTART / BODYEND validation, `serie.csv` import and export and composition rules are unchanged. With markers and M117 off and a transition without variables, the output is identical to 1.x.

### Settings and privacy
- `settings.json` moves to the per-user configuration folder of the OS (it was written beside the executable, which fails inside a macOS `.app` or `Program Files`). A 1.x file is read once as a fallback.
- Transition presets, theme, generation options and the filament price are stored in the same file. No network access, no telemetry.

### Tests
- Test campaign: `tools/make_test_campaign.py` builds 31 source folders, one per error or warning, with the expected messages; `tests/test_campaign.py` checks them on the core and the command line, `tools/ui_campaign.py` in the real interface off screen (messages, dialogs, layout, generation, resume), with a screenshot per scenario.

### Build
- Runtime dependency: `PySide6-Essentials`. Build dependencies in `requirements-build.txt`.
- Single CI workflow: tests, UI test campaign, Windows / Linux / macOS builds with a self-test of each binary. A release is created only for a pushed `v*` tag; the previous workflow could also publish a `manual-N` release from a manual run. Third-party actions are pinned to commit SHAs.

## 1.0.0
- First release (Tkinter interface).

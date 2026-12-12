**Print Series Generator 2.1.0** replaces the Tkinter window of 1.0.0 with a new interface and adds safety checks, planning and production tools. The composition rules are unchanged: with the new options off, the output is the same as 1.0.0.

## What's new since 1.0.0

- **New interface** (Qt for Python) in the CeleauTech design system: light or dark, navigation rail, inline occurrence editor, drag-and-drop order, undo / redo, automatic reload when a file of the folder changes.
- **Checks before generating**: different nozzle, filament, temperatures or modes between files; absolute extrusion without `G92 E0`; commands inside a body that would break the next parts (`M84`, heaters off, end macro, pause, `G28`); moves outside the machine limits you set; unfilled `<SET_…>` snippet values.
- **Estimates and planning**: slicer time and filament per file, measured transition duration and startup time, end time of every part, material and machine cost.
- **Split** a series into several files under a filament or duration limit, **resume** at part N, **part markers** and optional `M117` progress, **traceability header** (version, options, SHA-256 of every source file; no folder path).
- **Transition presets** with variables (`{PART_INDEX}`, `{PART_COUNT}`, …) and a snippet library.
- **Tag files automatically** (previewed, tagged copies in `tagged/`), slicer setup instructions.
- **Production sheet** (PDF / CSV) and a **command line** (`check`, `generate`, `sheet`).
- Settings move to your user configuration folder; a 1.0.0 transition is kept.

The full list is in the [CHANGELOG](https://github.com/Celeautech-Lab/Series-3D-printing-sequencer/blob/main/CHANGELOG.md).

## Downloads

| System | File |
|---|---|
| Windows 10/11 x64 | `PrintSeriesGenerator-Windows-x64.zip` |
| Linux x64 (glibc 2.39 or newer, e.g. Ubuntu 24.04+) | `PrintSeriesGenerator-Linux-x64.tar.gz` |
| macOS, Apple Silicon | `PrintSeriesGenerator-macOS-AppleSilicon.zip` |
| Checksums | `SHA256SUMS.txt` |

Extract the archive and keep the folder together (the executable needs `_internal`). None of the binaries are signed by Apple or Microsoft: your system may warn you. Every file has a SHA-256 sum and a build provenance attestation: see [Verify your download](https://github.com/Celeautech-Lab/Series-3D-printing-sequencer#verify-your-download).

> **What has been tested.** Every archive is extracted and started by the CI pipeline on Windows, Linux and macOS, and the interface is checked off screen by an automated campaign (41 scenarios). Mouse interactions (drag and drop, menus, native file dialogs) have not been tested on a real machine by the CI. The checks read the G-code; they do not simulate it: review the output and test a transition without a part before a production series.

## License

Print Series Generator is under the PolyForm Noncommercial License 1.0.0 (commercial use requires a written agreement: celeautech.contact@gmail.com). The bundled libraries keep their own licenses: Qt for Python and Qt under the LGPL 3.0 (separate, replaceable libraries), Python under the PSF license. Notices and full texts: `licenses/` folder of each archive and **Settings › About › Licenses and third-party notices**.

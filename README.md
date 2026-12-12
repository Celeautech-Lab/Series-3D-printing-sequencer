# Print Series Generator

A Python desktop application (PySide6 / Qt) for composing a repeatable 3D-printing series from tagged G-code files. It validates the body boundaries, lets you define an ordered plan with per-cycle occurrences, inserts a configurable inter-part transition, and exports one compiled G-code file.

> **Repository:** [Celeautech-Lab/Series-3D-printing-sequencer](https://github.com/Celeautech-Lab/Series-3D-printing-sequencer)

The application prepares text; it does not validate that a generated file is safe for a particular printer. The transition block, firmware state, motion limits, temperatures, and ejection hardware remain the operator's responsibility.

## Contents

- [Download a release](#download-a-release)
- [Run from source](#run-from-source)
- [Quick start](#quick-start)
- [How composition works](#how-composition-works)
- [Prepare source G-code](#prepare-source-g-code)
- [`serie.csv` format](#seriecsv-format)
- [Transition G-code and machine safety](#transition-g-code-and-machine-safety)
- [Estimates and compatibility checks](#estimates-and-compatibility-checks)
- [Generation options: markers, resume, progress](#generation-options-markers-resume-progress)
- [Planning, split and production sheet](#planning-split-and-production-sheet)
- [Tag files automatically](#tag-files-automatically)
- [Command line](#command-line)
- [Settings, data and privacy](#settings-data-and-privacy)
- [Validation, errors, and limitations](#validation-errors-and-limitations)
- [Build from source (optional)](#build-from-source-optional)
- [License](#license)

## Download a release

Download the archive of your system from the [latest release](https://github.com/Celeautech-Lab/Series-3D-printing-sequencer/releases/latest):

| System | File | Start |
| --- | --- | --- |
| Windows 10/11 x64 | `PrintSeriesGenerator-Windows-x64.zip` | extract, then run `PrintSeriesGenerator\PrintSeriesGenerator.exe` |
| Linux x64 (built on Ubuntu 24.04; needs glibc 2.39 or newer) | `PrintSeriesGenerator-Linux-x64.tar.gz` | `tar -xzf PrintSeriesGenerator-Linux-x64.tar.gz && ./PrintSeriesGenerator/PrintSeriesGenerator` |
| macOS, Apple Silicon | `PrintSeriesGenerator-macOS-AppleSilicon.zip` | extract, then open `PrintSeriesGenerator.app` |

Keep the extracted folder together: the executable needs the `_internal` folder next to it. The archives also contain `LICENSE.txt` and the `licenses/` folder (third-party notices).

None of the binaries are signed by Apple or Microsoft: Windows SmartScreen may warn, and macOS may ask for an approval in **System Settings → Privacy & Security**. The macOS build targets Apple Silicon only. The Windows and Linux builds are produced and started by the automated CI pipeline; check the release notes for what has been tested on real machines.

### Verify your download

Every release has a `SHA256SUMS.txt` and a GitHub build provenance attestation for each file.

Windows (PowerShell, in the download folder):

```powershell
$file = "PrintSeriesGenerator-Windows-x64.zip"
$expected = (Select-String -Path SHA256SUMS.txt -SimpleMatch "  $file").Line.Split(" ")[0]
(Get-FileHash $file -Algorithm SHA256).Hash -eq $expected
```

Linux and macOS:

```bash
sha256sum -c SHA256SUMS.txt --ignore-missing    # macOS: shasum -a 256 -c SHA256SUMS.txt --ignore-missing
```

With the GitHub CLI, the attestation proves that the file was built by this repository's workflow:

```bash
gh attestation verify PrintSeriesGenerator-Linux-x64.tar.gz --repo Celeautech-Lab/Series-3D-printing-sequencer
```

Version 1.0.0 shipped single-file executables (`PrintSeriesGenerator-Windows.exe`, `PrintSeriesGenerator-Linux`); they remain on the [v1.0.0 release](https://github.com/Celeautech-Lab/Series-3D-printing-sequencer/releases/tag/v1.0.0).

## Run from source

The repository source layout uses `src/` and the entry point is `src/main.py`. Python 3.10 or newer is required; the only runtime dependency is PySide6 (Qt for Python, essential modules only):

```bash
git clone https://github.com/Celeautech-Lab/Series-3D-printing-sequencer.git
cd Series-3D-printing-sequencer
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
python src/main.py
```

A graphical desktop session is required. On a minimal Linux installation, Qt may also need the system packages `libxcb-cursor0` and `libxkbcommon-x11-0` (Debian/Ubuntu names).

`python src/main.py --version` prints the version. `python -m unittest discover -s tests` runs the tests of the composition logic and of the settings storage (no display needed).

## Quick start

1. Launch the release binary or run `python src/main.py`.
2. On the **Sequence** page, click **Select folder** (or press Ctrl+O / Cmd+O, or drop the folder or one of its files on the window) and choose the folder that directly contains the source G-code files. Subfolders are not scanned.
3. The application recognizes `.gcode`, `.gco`, and `.g` files, case-insensitively. Other extensions are ignored.
4. Review the validation report. Files with invalid markers are excluded; valid files are loaded into the print order. The report can be reopened with **View report** on the *Source folder* card.
5. If the folder contains `serie.csv`, review its imported cycles, order, and occurrences.
6. Drag rows to change their order (Ctrl+Z / Ctrl+Shift+Z undo and redo order, occurrence and cycle changes). Double-click an occurrence (or select a row and press Enter) to type a value from `0` to `999`; `+` and `−` change it by one.
7. Set **Cycles**. The tiles show the total parts, the estimated print time and the filament (with an approximate cost if a price is set in **Settings**). The table shows the slicer estimates of each file.
8. Open the **Transition** page, select or create the preset of the target machine, review its G-code and click **Save**.
9. Click **Generate G-code** (Ctrl+G / Cmd+G). Review the summary and any compatibility warning, choose the options (start part, markers, M117), then an output path, and inspect the saved file before sending it to a printer. The window stays open, so another series can be generated; **Show in folder** opens the output folder.

![Print sequence overview](media/print-sequence-overview.png)

*Review the print order, occurrences, cycle count, and generated totals before composing the series.*

The **Save series** button (Ctrl+S / Cmd+S on the Sequence page) creates or overwrites `serie.csv` in the selected folder. If no folder is selected, it asks for a destination folder.

The interface follows the CeleauTech design system shared with CeleauCloud: black and white, light or dark. The **Settings** page selects *System*, *Light* or *Dark*; below about 960 px wide, the navigation rail shows icons only.

| Dark theme | Narrow window |
| --- | --- |
| ![Dark theme](media/print-sequence-dark.png) | ![Narrow window](media/print-sequence-compact.png) |

## How composition works

### Header, Body, and Footer

Each source file must contain exactly one of each marker, in this order, with at least one line between them:

```gcode
; BODYSTART
; part-specific printing commands
; BODYEND
```

The composer splits every source file as follows:

- **Header:** all lines before `; BODYSTART`;
- **Body:** all lines strictly between `; BODYSTART` and `; BODYEND`;
- **Footer:** all lines after `; BODYEND`.

For the final file, the composer writes:

```text
Header of the first expanded file
; BODYSTART
Body 1
transition
Body 2
...
Body N
transition after Body N
; BODYEND
Footer of the last expanded file
```

The source marker lines are not copied for every part. One shared `; BODYSTART` and one shared `; BODYEND` are written around the combined bodies. The transition is inserted **after every body, including the final body**, so the final transition appears before the last footer.

The expanded order is produced by repeating the selected table order for each cycle. Within one cycle, a row is repeated by its occurrence count before moving to the next row. A row with `0` occurrences contributes no body. Generation is refused when all occurrence counts are zero.

### Example: seven cycles

```csv
Cycles,7
Rank,Filename,Occurrences
1,PART_1.gcode,4
2,PART_2.gcode,5
3,PART_3.gcode,6
```

One cycle contains `4 + 5 + 6 = 15` parts. Seven cycles produce 105 parts and 105 transitions. The sequence is seven repetitions of:

```text
PART_1.gcode × 4, then PART_2.gcode × 5, then PART_3.gcode × 6
```

The first file in the fully expanded order supplies the single output header; the last file in that order supplies the single output footer.

## Prepare source G-code

The validator reads each file as UTF-8 with replacement for decoding errors and compares each line after `strip()`. A marker is accepted only when the complete stripped line is exactly the marker. For example, `; BODYSTART extra text` is **not** accepted.

Every file intended for the sequence must have:

1. exactly one `; BODYSTART`;
2. exactly one `; BODYEND`;
3. `BODYSTART` before `BODYEND`;
4. at least one line between the markers.

The markers are comments: they do not move the printer. Place them around the part-specific commands you want to repeat. Commands before `; BODYSTART` become the first file's header; commands after `; BODYEND` become the last file's footer. Inspect each exported file rather than relying only on slicer menu labels.

The simplest is to add the tags once in the slicer's printer profile: `; BODYSTART` as the **last line of the start G-code**, `; BODYEND` as the **first line of the end G-code**. Locations (also listed on the **Settings** page, with copy buttons):

| Slicer | Where |
| --- | --- |
| PrusaSlicer | Printer Settings → Custom G-code → Start G-code / End G-code |
| OrcaSlicer, Bambu Studio | Printer settings → Machine G-code → Machine start G-code / Machine end G-code |
| Cura | Settings → Printer → Manage Printers → Machine Settings → Start G-code / End G-code |

Exact menu names vary by version and profile; the exported G-code is authoritative. Some slicers add lines of their own right after the start G-code (PrusaSlicer writes `G21`, `G90`, `M83`): they then belong to the body, which is fine, and the checks take them into account. Files exported without tags can be tagged afterwards: see [Tag files automatically](#tag-files-automatically).

## `serie.csv` format

The repository includes an example at [`examples/serie.csv`](https://github.com/Celeautech-Lab/Series-3D-printing-sequencer/blob/main/examples/serie.csv). The file name loaded by the application must be exactly `serie.csv` and must be in the selected folder.

Required layout:

```csv
Cycles,7
Rank,Filename,Occurrences
1,PART_1.gcode,4
2,PART_2.gcode,5
3,PART_3.gcode,6
```

The parser requires:

- row 1 to start with `Cycles` (case-insensitive), with an integer of at least `1` in column 2;
- row 2's first three columns to be `Rank,Filename,Occurrences` (case-insensitive; surrounding whitespace is ignored);
- each non-empty data row to have at least three columns;
- a non-empty filename, an integer rank of at least `1`, and a non-negative integer occurrence count;
- unique rank values.

It accepts a UTF-8 BOM, ignores completely empty rows, sorts rows by rank, and ignores columns after the first three. Filenames are matched by exact filename against valid files in the selected folder. Missing names and tag-invalid names are reported. Files not listed in a usable CSV row remain available in the table with `0` occurrences. A malformed CSV is reported and the application can continue with the valid files it found.

The GUI's inline occurrence editor is limited to `0`–`999`; the CSV parser itself accepts any non-negative integer. **Save series** writes UTF-8 with a BOM and a first row that includes a trailing empty field (`Cycles,7,`), which the parser accepts.

## Transition G-code and machine safety

The transition is editable on the **Transition** page and persisted under the `transition_gcode` key of the user `settings.json` (see [Settings, data and privacy](#settings-data-and-privacy)). If the editor has unsaved changes when you generate, the application asks whether to save them or to use the saved version. Several transitions can be kept as named **presets** (one per machine or setup); the selected preset is used for generation and by the command line.

The transition can use these variables, replaced for the part that was **just printed**; any other text between braces is left as is:

| Variable | Value |
| --- | --- |
| `{PART_INDEX}` | number of the part in the series (1…N) |
| `{PART_COUNT}` | number of parts in the series (N) |
| `{PART_NAME}` | file name of the part |
| `{CYCLE}` | current cycle (1…C) |
| `{CYCLE_COUNT}` | number of cycles (C) |

For example `M117 Done {PART_INDEX}/{PART_COUNT}`. A transition without variables is inserted exactly as written.

Each preset also stores the **measured duration** of one transition (lift, ejection, homing as timed on the machine); it is used by the estimates and the planning.

**Insert snippet** adds ready-made blocks: lift the nozzle, reset the extruder, park the head, wait for the bed to cool before ejection (Klipper `TEMPERATURE_WAIT SENSOR=heater_bed MAXIMUM=…`), dwell, advance the belt (Klipper `MANUAL_STEPPER`), show progress, and remember the last finished part (Klipper `SAVE_VARIABLE`, needs a `[save_variables]` section). Every value that depends on the machine, the filament or the plate is left as a `<SET_…>` placeholder: the application warns while one remains, and a firmware would reject the line, so a snippet never runs with a made-up value.

The supplied default is:

```gcode
; --- BELT TRANSITION ---
G91
G1 Z15 F600
G90
G28 X Y
MANUAL_STEPPER STEPPER=convoyeur MOVE=400 SPEED=50 STOP_ON_ENDSTOP=1
G28
; --- END BELT TRANSITION ---
```

![Inter-part transition settings](media/inter-part-transition-settings.png)

*The inter-part transition is editable and persistent; it must be adapted to the target printer and firmware.*

This block is an example, not a universal or machine-ready ejection routine. `MANUAL_STEPPER`, the `convoyeur` name, distances, speeds, endstops, axes, positions, and temperature behavior depend on the firmware, electronics, mechanics, and configuration. The application inserts the current text as-is after every body and does not semantically validate G-code.

Before a production series:

- test the transition without a part where possible, with the nozzle clear, at reduced speed, and with an emergency stop accessible;
- verify the belt or pusher direction, travel distance, speed, endstops, limits, pinch points, cables, clips, probe, nozzle, and actual part position;
- ensure the transition restores the positioning and extrusion state expected by the next body;
- check `G90`/`G91`, `M82`/`M83`, and `G92 E0` behavior against the slicer's output;
- inspect heating, cooling, waits, and the final transition before the footer;
- do not assume a Klipper command works on Marlin or RepRapFirmware/Duet. Configure and test firmware-specific macros or axes separately;
- avoid `M84` or `M18` in a transition unless a documented machine-specific procedure explicitly requires it, because disabling motors can lose position.

G-code is executable machine instruction, not harmless document data. Treat source G-code, `serie.csv`, transition settings, and downloaded binaries as untrusted until reviewed. The software does not check for collisions, unsafe temperatures, firmware compatibility, kinematics, travel limits, pin assignments, or physical safety.

## Estimates and compatibility checks

When a folder is loaded, each valid file is read once for the values its slicer wrote in comments. Nothing is guessed: a value the file does not state is shown as `—`.

| Value | Recognized comments |
| --- | --- |
| Print time | `; total estimated time: …` (Bambu Studio, OrcaSlicer), `; estimated printing time (normal mode) = …` (PrusaSlicer), `;TIME:` / `;PRINT.TIME:` (Cura, seconds) |
| Filament weight | `; filament used [g] = …`, `; total filament used [g] = …`, `; total filament weight [g] : …`; otherwise derived from the length (`; filament used [mm]`, Cura `;Filament used: …m`) **only** when the file states `filament_density` and `filament_diameter` |
| Nozzle, filament | `; nozzle_diameter`, Cura `;EXTRUDER_TRAIN.0.NOZZLE.DIAMETER`, `; filament_type` |
| Temperatures | header commands `M104`/`M109`, `M140`/`M190`, `SET_HEATER_TEMPERATURE`, `EXTRUDER=`/`BED=` parameters of a start macro; otherwise the slicer configuration comments |
| Modes | the last `G90`/`G91` and `M82`/`M83` before the first extruding move of the body (header, then the start of the body) |
| Extents | X/Y range and maximum Z of the absolute-coordinate moves of the body |

The series totals add the estimate of every part. Each estimate is the slicer's for one whole file (its start and end sequences included). The measured transition duration (Transition page) and the startup time (Settings) are added when they are set; otherwise the tile says *Transitions not included*. A total is shown as `—` as soon as one used file has no estimate.

Because only the header of the first part is kept, every body runs with that header's temperatures and modes. For the files with at least one occurrence, the application warns when:

- nozzle diameters, filament types, nozzle or bed temperatures, positioning (`G90`/`G91`) or extrusion (`M82`/`M83`) modes differ between files;
- a file uses absolute extrusion (`M82`) and neither its body nor the transition resets the E axis (`G92 E0`): after the first part, the extruder would move by the difference between the last E of the previous part and the first E of the next one;
- the transition ends in relative positioning (`G91`) or sets a different extrusion mode than the bodies;
- a body contains a command that would break the following parts: motors released (`M84`, `M18`), a heater set to 0 (`M104 S0`, `M140 S0`, `TURN_OFF_HEATERS`, `SET_HEATER_TEMPERATURE … TARGET=0`), an end macro (`PRINT_END`, `END_PRINT`), a pause or filament change (`M0`, `M1`, `M25`, `M226`, `M600`, `PAUSE`) or a homing (`G28`, harmless if intended). This usually means a misplaced `; BODYEND`;
- with **machine limits** set in Settings (bed X/Y range, maximum part height for the ejection), a body moves outside the bed or above the height limit. Moves in relative coordinates or after `G92 X/Y/Z` cannot be checked and are reported as such;
- the transition still contains a `<SET_…>` value from a snippet (see below).

Warnings appear on the *Source folder* card, in the report and in the generation dialog. They do not block generation from the interface (the button becomes **Generate anyway**). These checks read comments and a few commands; they are not a G-code simulation.

## Generation options: markers, resume, progress

![Generation dialog](media/generate-dialog.png)

*Summary, compatibility warnings and options before the output file is chosen.*

The generation dialog offers:

- **Start at part N** — resume an interrupted series. The output starts with the header of the file of part N, then parts N…end with their transitions, then the footer of the last part. The suggested file name is `serie_from_part_N.gcode`.
- **Part markers** (on by default) — a comment `; PART i/N - file - cycle c/C` before each body. Comments have no machine effect and make it easy to find where a series stopped.
- **Progress message (M117)** (off by default) — `M117 Part i/N` before each body. The firmware must support `M117` (on Klipper, `[display_status]`).

- **Traceability header** (on by default) — a comment block at the top of every output: application version, date, output file number, part range, cycles, transition preset (with the SHA-256 of its G-code), options, and the name and SHA-256 of each source file. File names only, never folder paths.

The dialog also shows the output files when the series is split (see below). The choices are remembered. With markers, M117 and traceability off and a transition without variables, the output is identical to version 1.x. The file is written progressively (constant memory, with a progress bar that can cancel) to a temporary file renamed at the end, so an existing file is never left half written. Line endings are LF on every OS.

## Planning, split and production sheet

![Planning](media/planning.png)

*Planning of a series split into two files, with a measured transition and a startup time.*

The **Planning** page shows the total duration, the expected end and the end time of every part from a chosen start time. Duration of an output file = startup + Σ (slicer estimate of the part + measured transition). The planning assumes each file is started right after the previous one; heating waits that the slicer does not estimate are not included.

**Split the output** groups consecutive parts into several files, each under a maximum filament weight (a spool) and/or a maximum duration (a night, a shift). Files are named `serie_1of3.gcode`, `serie_2of3.gcode`… Each file has the header of its first part and the footer of its last part, like a resume. A part is never cut: a single part above the limit gets a file of its own and is reported. Splitting needs the estimates of every file.

**Export sheet** writes a production sheet as PDF or CSV: quantities per file, time and filament per part, totals, material cost (filament price) and machine cost (machine rate per hour, Settings), output files and warnings. It is an internal estimate built from slicer values, not a commercial quote. CSV uses commas and dot decimals.

## Tag files automatically

When the report lists files without tags, **Tag files…** proposes positions and shows them before anything is written:

- `; BODYSTART` right before the first layer marker of the slicer (`;LAYER_CHANGE` PrusaSlicer / OrcaSlicer, `;LAYER:n` Cura, raft included, `; CHANGE_LAYER`);
- `; BODYEND` right after the last move that pushes filament. The final retraction and lift stay in the footer, so they run only after the last part: the transition must lift and clear the part itself.

Tagged **copies** are written to a `tagged/` subfolder; the originals are never modified and an existing copy is never overwritten. Files without a layer marker or an extruding move, or already partly tagged, are left to be tagged by hand. This is a heuristic: check the previews, and prefer the slicer setup above for production.

## Command line

The same features are available without the interface:

```bash
python src/main.py check FOLDER
python src/main.py generate FOLDER -o serie.gcode [--cycles N] [--start-part N] \
    [--no-markers] [--m117] [--no-trace] [--split-max-g G] [--split-max-h H] \
    [--preset NAME | --transition-file FILE] [--transition-s S] [--force] [--overwrite]
python src/main.py sheet FOLDER -o sheet.csv|sheet.html
```

`generate` and `sheet` take the order, occurrences and cycles from `serie.csv` (required). The transition (and its measured duration), the startup time, the machine limits and the costs come from the settings of the interface unless given on the command line. `generate` refuses to generate when there are warnings (unless `--force`) and never overwrites a file (unless `--overwrite`). Exit codes: `0` success, `1` error, `2` warnings, `3` output exists. The packaged binaries accept the same arguments (`PrintSeriesGenerator-Linux check FOLDER`, …); the Windows executable prints to the console it was started from.

## Settings, data and privacy

The application stores its preferences — transition presets with their measured duration, theme, generation and split options, startup time, filament price, machine rate and machine limits — in a `settings.json` file of the per-user configuration folder:

| OS | Location |
| --- | --- |
| Windows | `%APPDATA%\CeleauTech\PrintSeriesGenerator\settings.json` |
| macOS | `~/Library/Application Support/CeleauTech/PrintSeriesGenerator/settings.json` |
| Linux | `$XDG_CONFIG_HOME/celeautech/print-series-generator/settings.json` (default `~/.config/…`) |

The exact path is shown on the **Settings** page, with a button that opens the folder. Writes are atomic (temporary file, then replace). Version 1.x kept `settings.json` beside the executable (or in `src/` from source); that file is read once as a fallback so a custom transition is kept, and the next save writes to the new location. The old file is never modified.

The application has no network code, no telemetry, no account and no API key. It only reads the folder you select (and watches it for changes while it is open), writes the files you choose (`serie.csv`, the compiled G-code, the production sheet, tagged copies in `tagged/`) and its own `settings.json`. The documentation and license buttons open your web browser. Nothing in the repository or in the binaries is specific to a user, host or machine.

## Validation, errors, and limitations

![G-code validation report](media/gcode-validation-report.png)

*Files with invalid body markers are reported and excluded from the sequence.*

The validation report can contain these code-defined conditions:

- `BODYSTART and BODYEND tags missing`;
- `BODYSTART tag missing` or `BODYEND tag missing`;
- `BODYSTART tag duplicated` or `BODYEND tag duplicated`;
- `tag order reversed (BODYEND before BODYSTART)`;
- `empty body between BODYSTART and BODYEND`;
- a file read failure;
- a malformed `serie.csv`;
- a CSV filename that is missing or tag-invalid.

Invalid G-code files are excluded from the table. A folder must contain at least one supported G-code file to be accepted. Generation then refuses or reports an error when no valid file is available, cycles are invalid, or all occurrences are zero. Composition can still fail if a file cannot be read or split at generation time; inspect the displayed error and the source files.

The validator is deliberately limited: it checks readability and marker structure only. It does not parse or simulate G-code. It does not prove that bodies share compatible coordinates, temperatures, tool state, extrusion mode, homing assumptions, or firmware syntax. Review the complete generated file—header, every body, every transition, the final `; BODYEND`, and footer—before machine use.

## Build from source (optional)

Most users should use a published release or run from source. Every push to the repository builds the three binaries in GitHub Actions (`.github/workflows/build.yml`) and keeps them as workflow artifacts; a GitHub release is created only when a `v*` tag is pushed. For a local build:

```bash
python -m pip install -r requirements.txt -r requirements-build.txt
python build_exe.py
```

`build_exe.py` bundles `src/settings.json` (read-only default) and `assets/` (logo, icon) and selects the platform-specific mode:

- Windows: `dist/PrintSeriesGenerator-Windows-x64.zip` (folder with `PrintSeriesGenerator.exe` and `_internal/`);
- Linux: `dist/PrintSeriesGenerator-Linux-x64.tar.gz` (folder with `PrintSeriesGenerator` and `_internal/`);
- macOS: `dist/PrintSeriesGenerator-macOS-AppleSilicon.zip` (`PrintSeriesGenerator.app`, archived with `ditto`).

Every build is a folder build (PyInstaller *onedir*), not a single self-extracting file, so the Qt libraries stay separate, replaceable files (see [Third-party licenses](#third-party-licenses)). `--asset NAME` overrides the archive name. Build on the target operating system; this is not a cross-compilation procedure. The script removes previous `build/` and `dist/` directories before building. In CI each archive is extracted and started with `--self-test` (window built off screen, then closed) to check that Qt, the assets and the license files are there; on macOS the bundle signature is verified too. A build completing is not a hardware-safety or cross-platform compatibility test.

## Test campaign

`python tools/make_test_campaign.py OUTPUT_DIR` writes a folder of 41 scenarios, one subfolder per problem the application must report: every tag error, `serie.csv` files listing missing or invalid parts, the 14 `serie.csv` format errors, every compatibility warning (alone, then all together), unused incompatible files, every forbidden command inside a body, moves outside the machine limits, an unfilled snippet value, files exported without tags, missing slicer estimates, a split series with its planning, a folder without G-code, and a clean reference series. Each subfolder has an `EXPECTED.md` with what must appear; the files are synthetic and must not be printed.

The same scenarios are checked automatically:

- `python -m unittest discover -s tests` — loading, validation, compatibility, estimates and command-line exit codes (no display needed);
- `python tools/ui_campaign.py OUTPUT_DIR [--media media]` — each folder is opened in the real interface off screen; badges, validation report, warnings, print order, table columns, tiles, error dialogs, layout (no overlapping or truncated element), end-to-end generation (resume, split files, traceability header), tagging, planning, production sheet export, undo/redo and the automatic reload are compared with the expectations. It writes a screenshot per scenario and `campaign-report.md`; `--media` renders the images of this README.

CI runs both on every push; the report appears in the run summary and the campaign folder is kept as the `test-campaign-folder` artifact. A release is published only for a pushed `v*` tag, with `SHA256SUMS.txt`, build provenance attestations and the matching `RELEASE_NOTES_v*.md`.

## License

Print Series Generator is **source-available** under the **[PolyForm Noncommercial License 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0)** (see [LICENSE](LICENSE)). It is not an open-source license in the OSI sense: commercial use is reserved.

```
Required Notice: Copyright (c) 2026 Antoine Navarro EI
```

**You can**:

- use it for yourself: personal use, study, hobby projects and testing;
- use it in a noncommercial organization (charity, school, public research, government);
- modify the code and share it for those purposes, as long as the license terms and the `Required Notice` line travel with every copy.

**You cannot, without written agreement**:

- make any commercial use of it;
- distribute or resell it commercially;
- integrate it into a commercial product or service.

The license text in [LICENSE](LICENSE) prevails over this summary. The CeleauTech name and logos are the property of their owner and are not covered by the PolyForm license.

**Commercial licensing or partnerships**: Antoine Navarro EI (CeleauTech), [celeautech.contact@gmail.com](mailto:celeautech.contact@gmail.com)

## Third-party licenses

Print Series Generator's own code is under the PolyForm Noncommercial License; the software bundled in the release builds keeps its own license, which only adds notice obligations:

| Component | License | Notes |
| --- | --- | --- |
| Qt for Python (PySide6-Essentials, Shiboken6) 6.12.1 | LGPL-3.0-only (also offered under GPL-2.0 / GPL-3.0; the LGPL option is used) | Bundled. |
| Qt 6.12.1 libraries and plugins (Core, Gui, Widgets…) | LGPL-3.0-only; Qt's own third-party code under permissive licenses ([list](https://doc.qt.io/qt-6/licenses-used-in-qt.html)) | Bundled as separate shared libraries: you can replace them with your own build. Sources: [Qt for Python](https://download.qt.io/official_releases/QtForPython/pyside6/), [Qt 6.12.1](https://download.qt.io/official_releases/qt/6.12/6.12.1/). |
| Python 3.12 runtime and standard library | PSF-2.0 (+ [included software](https://docs.python.org/3.12/license.html)) | Bundled by PyInstaller. |
| PyInstaller bootloader | GPL-2.0-or-later with the bootloader exception | The exception allows it in applications under other licenses. |
| PyInstaller, Pillow | GPL-2.0-or-later with exception, MIT-CMU | Build tools only, not bundled. |

No library bundled in the release builds is under a strong copyleft license applied to the application (GPL / AGPL). The application's source, its build script and the exact dependency versions are public, so it can be rebuilt with a modified Qt. The notices and the full texts of the GNU LGPL 3.0, GNU GPL 3.0 and the PSF license are in [`assets/licenses/`](assets/licenses/), in every release archive (`licenses/` folder), and in the app: **Settings › About › Licenses and third-party notices**.

## Security

The application has no network code: see [SECURITY.md](SECURITY.md) for what it reads and writes and how to report a problem.

# Changelog

## 2.0.0 — unreleased

### Interface
- New PySide6 (Qt) interface replacing Tkinter, in the CeleauTech design system shared with CeleauCloud: strict black and white, light and dark themes (system, light or dark), navigation rail that collapses to icons on narrow windows, bordered cards, CeleauTech logo.
- Sequence page: source folder card with validation status, print-order table with drag handles and inline occurrence editor (double-click, Enter, `+` / `−`), cycles stepper, totals tiles.
- Transition page: monospace editor with saved / unsaved state, discard and restore default; a prompt when generating with unsaved changes.
- Settings page: theme, location of the settings file, about and license.
- The window stays open after an export (confirmation with *Show in folder*).
- Keyboard shortcuts: Ctrl/Cmd+O (select folder), Ctrl/Cmd+S (save series or transition), Ctrl/Cmd+1..3 (pages).

### Behaviour kept from 1.x
- Folder scan, BODYSTART / BODYEND validation, `serie.csv` import and export, composition rules and output format are unchanged.

### Settings and privacy
- `settings.json` moves to the per-user configuration folder of the OS (it was written beside the executable, which fails inside a macOS `.app` or `Program Files`). A 1.x file is read once as a fallback.
- The theme preference is stored in the same file. No network access, no telemetry.

### Build
- Runtime dependency: `PySide6-Essentials`. Build dependencies in `requirements-build.txt`.
- Single CI workflow: tests, off-screen screenshots, Windows / Linux / macOS builds with a self-test of each binary. A release is created only for a pushed `v*` tag; the previous workflow could also publish a `manual-N` release from a manual run. Third-party actions are pinned to commit SHAs.

## 1.0.0
- First release (Tkinter interface).

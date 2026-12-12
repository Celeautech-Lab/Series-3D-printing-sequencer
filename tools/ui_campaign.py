"""Run the test campaign in the real interface, off screen.

    python tools/ui_campaign.py OUTPUT_DIR [--media MEDIA_DIR]

For every scenario of tools/make_test_campaign.py, the folder is loaded in the
main window exactly as a user would (blocking dialogs are intercepted and
recorded instead of waiting for a click), and what the user would see is
compared with the expectations: badges, validation report, warnings, print
order, table columns, tiles, error dialogs, generation. A screenshot of every
scenario is saved, with a Markdown report (``campaign-report.md``).

``--media`` also writes the README images. Settings go to a temporary folder:
no user file or setting is read or written. Exit code 1 if a check fails.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

import settings  # noqa: E402
from make_test_campaign import CAMPAIGN_LIMITS, NEUTRAL_TRANSITION, SCENARIOS, build  # noqa: E402
import time  # noqa: E402
from datetime import datetime  # noqa: E402

PRICE = 25.0


class Recorder:
    def __init__(self):
        self.results: list[tuple[str, str, bool, str]] = []
        self.scenario = ""

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        self.results.append((self.scenario, name, bool(ok), detail))

    def equal(self, name: str, actual, expected) -> None:
        self.check(name, actual == expected, f"expected {expected!r}, got {actual!r}")

    @property
    def failures(self):
        return [r for r in self.results if not r[2]]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--media", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    shots = out / "scenarios"
    shots.mkdir(parents=True, exist_ok=True)

    work = Path(tempfile.mkdtemp(prefix="psg-campaign-"))
    settings.user_config_dir = lambda: work / "config"  # type: ignore[assignment]
    settings.save_presets([("Campaign", NEUTRAL_TRANSITION)], "Campaign")
    settings.save_options(filament_price_per_kg=PRICE, part_markers=True, progress_m117=False,
                          limits=CAMPAIGN_LIMITS, split_enabled=False, traceability=True)
    # Stable, readable path in the screenshots (the folder is rebuilt each run).
    campaign = build(Path(tempfile.gettempdir()) / "test-campaign")

    from PySide6.QtWidgets import QAbstractScrollArea, QLabel, QWidget

    import gui
    from PySide6.QtCore import QDateTime, Qt
    from PySide6.QtWidgets import QPushButton

    from ui import dialogs, generate_dialog, tagging_dialog, theme
    from ui import planning_page as planning_page_module
    from ui import sequence_page as sequence_page_module
    from ui.sequence_table import COL_COUNT, COL_FIL, COL_TIME

    app, window = gui.create_app([sys.argv[0]])
    theme.manager().set_mode("light", persist=False)
    window.resize(1280, 860)
    window.show()
    page = window.sequence_page
    tpage = window.transition_page
    ppage = window.planning_page
    spage = window.settings_page
    rec = Recorder()

    def settle() -> None:
        for _ in range(4):
            app.processEvents()

    # ---------------------------------------------------------- interception
    captured: dict[str, list] = {"errors": [], "reports": [], "asks": [], "messages": [],
                                 "generate": [], "report_buttons": [], "tagging": []}
    shot_name: dict[str, str | None] = {"report": None, "generate": None}

    def fake_error(_parent, title, text):
        captured["errors"].append((title, text))

    def fake_ask(_parent, title, text, buttons, icon_name=None):
        captured["asks"].append((title, text))
        keys = [k for k, _t, _v in buttons]
        return "done" if "done" in keys else keys[-1]

    def labels_of(widget) -> list[str]:
        return [w.text() for w in widget.findChildren(QLabel) if w.text()]

    def layout_problems(widget) -> list[str]:
        """Overlapping sibling widgets and truncated wrapped texts."""
        problems = []
        containers = [widget] + widget.findChildren(QWidget)
        for parent in containers:
            if not parent.isVisibleTo(widget) and parent is not widget:
                continue
            if isinstance(parent, QAbstractScrollArea) or parent.objectName().startswith("qt_"):
                continue  # Scroll internals (viewport, bars) are laid out by Qt itself.
            kids = [c for c in parent.children()
                    if isinstance(c, QWidget) and c.isVisibleTo(widget) and not c.isWindow()
                    and c.objectName() != "Snackbar" and c.width() > 0 and c.height() > 0]
            for i, a in enumerate(kids):
                for b in kids[i + 1:]:
                    inter = a.geometry().intersected(b.geometry())
                    if inter.width() > 1 and inter.height() > 1:
                        problems.append(f"{type(a).__name__}({a.objectName() or a.property('text') or ''}) "
                                        f"overlaps {type(b).__name__}({b.objectName() or b.property('text') or ''})")
        for lab in widget.findChildren(QLabel):
            if lab.isVisibleTo(widget) and lab.wordWrap() and lab.text():
                need = lab.heightForWidth(lab.width())
                if need > 0 and lab.height() + 2 < need:
                    problems.append(f"text cut: {lab.text()[:40]!r} {lab.height()} < {need}")
        return problems

    def fake_report_exec(self):
        self.show()
        settle()
        captured["reports"].append(labels_of(self))
        captured["report_buttons"].append([b.text() for b in self.findChildren(QPushButton)])
        rec.equal("report layout", layout_problems(self), [])
        if shot_name["report"]:
            self.grab().save(str(shots / f"{shot_name['report']}.png"))
        self.close()
        return 0

    start_part = {"value": 1}

    def fake_generate_exec(self):
        self.start.setValue(start_part["value"])
        self.show()
        settle()
        captured["generate"].append(labels_of(self))
        rec.equal("generation dialog layout", layout_problems(self), [])
        if shot_name["generate"]:
            self.grab().save(str(shots / f"{shot_name['generate']}.png"))
        self.result_key = "generate"
        self.close()
        return 0

    def fake_tag_exec(self):
        self.show()
        settle()
        captured["tagging"].append(labels_of(self))
        rec.equal("tagging dialog layout", layout_problems(self), [])
        self.grab().save(str(shots / f"{rec.scenario}-tagging.png"))
        self._write()
        self.close()
        return 0

    save_target = {"path": ""}

    class FakeFileDialog:
        @staticmethod
        def getSaveFileName(*_a, **_k):  # noqa: N802
            return save_target["path"], ""

        @staticmethod
        def getExistingDirectory(*_a, **_k):  # noqa: N802
            return ""

    dialogs.error = fake_error
    dialogs.info = fake_error
    dialogs.ask = fake_ask
    tagging_dialog.TaggingDialog.exec = fake_tag_exec
    planning_page_module.QFileDialog = FakeFileDialog
    dialogs.ValidationReportDialog.exec = fake_report_exec
    generate_dialog.GenerateDialog.exec = fake_generate_exec
    sequence_page_module.QFileDialog = FakeFileDialog
    page.message.connect(lambda m: captured["messages"].append(m))
    window.snackbar.show_message = lambda m, *_: captured["messages"].append(m)

    def set_transition(text: str) -> None:
        tpage.editor.setPlainText(text)
        if tpage.is_dirty():
            tpage.save()
        settle()

    # ------------------------------------------------------------ scenarios
    def check_split(s, target: Path) -> None:
        sp = s.split
        n = len(sp["files"])
        rec.equal("planning: output files tile", ppage.files_tile.value.text(), str(n))
        rec.equal("planning: total", ppage.total_tile.value.text(), sp["total"])
        rec.equal("planning: expected end", ppage.end_tile.value.text(), sp["end"])
        rec.equal("planning: end day", ppage.end_tile.detail.text(), sp["end_day"])
        rec.equal("planning: timeline rows", ppage.table.rowCount(), sum(b - a + 1 for a, b in sp["files"]))
        rec.equal("planning: part 1 end", ppage.table.item(0, 5).text(), sp["first_end"])
        rec.equal("planning: part 1 output", ppage.table.item(0, 3).text(), f"1/{n}")
        last_first = sp["files"][-1][0]
        rec.equal("planning: last file", ppage.table.item(last_first - 1, 3).text(), f"{n}/{n}")
        rec.equal("sequence time tile", page.time_tile.value.text(), sp["total"])
        texts = captured["generate"][0] if captured["generate"] else []
        rec.check("generation dialog: split shown", f"Output: {n} files (split)" in texts, str(texts))
        ppage.refresh()
        window.show_page(1)
        settle()
        rec.equal("planning layout", layout_problems(window), [])
        window.grab().save(str(shots / f"{s.folder}-planning.png"))
        window.show_page(0)
        for i, (a, b) in enumerate(sp["files"], start=1):
            out = target.with_name(f"{target.stem}_{i}of{n}{target.suffix}")
            rec.check(f"split file {i} written", out.is_file())
            if out.is_file():
                text = out.read_text(encoding="utf-8")
                rec.check(f"file {i} traceability",
                          f"; output file: {i}/{n}, parts {a}-{b} of {sp['files'][-1][1]}" in text)
                rec.equal(f"file {i} markers", text.count("; PART "), b - a + 1)
                rec.equal(f"file {i} one BODYSTART", text.count("; BODYSTART"), 1)
                rec.check(f"file {i} no folder path", str(target.parent) not in text)

    def check_tagging(s, folder: Path) -> None:
        originals = {n: (folder / n).read_text(encoding="utf-8") for n in s.issues}
        page.tag_files()
        settle()
        texts = captured["tagging"][0] if captured["tagging"] else []
        rec.check("tagging dialog opened", bool(captured["tagging"]))
        for name in s.tagging["no_guess"]:
            rec.check(f"no safe guess for {name}", any(name in t for t in texts), name)
        tagged = folder / "tagged"
        copies = sorted(p.name for p in tagged.glob("*.gcode")) if tagged.is_dir() else []
        rec.equal("tagged copies", len(copies), s.tagging["copies"])
        for name, text in originals.items():
            rec.equal(f"original {name} untouched", (folder / name).read_text(encoding="utf-8"), text)
        rec.equal("tagged folder opened", page.selected_folder, tagged)
        rec.equal("tagged folder status", page.status_pill.text(), f"{s.tagging['copies']} valid")

    def configure_split(sp: dict | None) -> None:
        """Transition duration, startup, split and start time (scenario 12 only)."""
        tpage.duration.setValue(sp["transition_s"] if sp else 0)
        tpage._save_duration()
        spage.startup.setText(str(sp["startup_s"] // 60) if sp else "")
        spage._save_costs()
        ppage.max_g.setText(str(sp["max_g"]) if sp else "")
        ppage.split_switch.switch.setChecked(bool(sp))
        ppage._save_split()
        if sp:
            ppage.start_edit.setDateTime(QDateTime(datetime.strptime(sp["start"], "%Y-%m-%d %H:%M")))
        settle()

    for s in SCENARIOS:
        rec.scenario = s.folder
        for v in captured.values():
            v.clear()
        set_transition(s.transition or NEUTRAL_TRANSITION)
        configure_split(s.split)
        folder = campaign / s.folder
        previous = page.selected_folder
        shot_name["report"] = f"{s.folder}-report"
        ok = page.load_folder(folder)
        settle()

        if s.error_dialog:
            rec.equal("load refused", ok, False)
            rec.equal("error dialog", [t for t, _ in captured["errors"]], [s.error_dialog])
            rec.equal("previous folder kept", page.selected_folder, previous)
            window.grab().save(str(shots / f"{s.folder}.png"))
            continue

        rec.equal("loaded", ok, True)
        rec.equal("no error dialog", captured["errors"], [])
        rec.equal("folder card subtitle", page.folder_card.subtitle_label.text(), str(folder))
        rec.check("status badge visible", page.status_pill.isVisible())
        rec.equal("status badge", page.status_pill.text(), s.status)

        # Validation report shown automatically when files or serie.csv have problems.
        auto_report = bool(s.issues or s.csv_errors)
        rec.equal("report opened on load", len(captured["reports"]), 1 if auto_report else 0)
        if auto_report:
            texts = captured["reports"][0]
            for name, reason in s.issues.items():
                rec.check(f"report lists {name}", name in texts, "missing in report")
                rec.check(f"report reason for {name}", reason in texts, reason)
            for kind, items in s.csv_errors.items():
                rec.check(f"report section '{kind}'", kind.upper() in texts, kind)
                for item in items:
                    rec.check(f"report item {item}", item in texts, item)
            buttons = captured["report_buttons"][0] if captured["report_buttons"] else []
            rec.equal("'Tag files…' offered", "Tag files…" in buttons, bool(s.issues))

        # Compatibility warnings.
        n = len(s.warnings)
        rec.equal("warning badge visible", page.warning_pill.isVisible(), n > 0)
        if n:
            rec.equal("warning badge", page.warning_pill.text(), f"{n} warning(s)")
        rec.equal("warning titles", sorted(w.title for w in page.compat), sorted(s.warnings))
        problems = bool(s.issues or s.csv_errors or s.warnings)
        rec.equal("'View report' button", page.report_btn.isVisible(), problems)
        if s.warnings:
            captured["reports"].clear()
            shot_name["report"] = f"{s.folder}-report"
            page.report_btn.click()
            settle()
            texts = captured["reports"][0] if captured["reports"] else []
            rec.check("report section 'compatibility'",
                      "COMPATIBILITY OF THE SELECTED PARTS" in texts)
            for title in s.warnings:
                rec.check(f"report shows '{title}'", title in texts, title)

        # Print order, columns, cycles, tiles.
        rec.equal("print order", [(p.name, c) for p, c in page.table.rows()], s.rows)
        if s.cycles:
            rec.equal("cycles", page.cycles.value(), s.cycles)
        items = {page.table.topLevelItem(i).text(1): page.table.topLevelItem(i)
                 for i in range(page.table.topLevelItemCount())}
        for name, (t, f) in s.columns.items():
            rec.equal(f"Time column {name}", items[name].text(COL_TIME), t)
            rec.equal(f"Filament column {name}", items[name].text(COL_FIL), f)
        tiles = {"parts": page.parts_tile, "time": page.time_tile, "filament": page.fil_tile}
        for key, (value, detail) in s.tiles.items():
            tile = tiles[key]
            rec.equal(f"tile {key}", tile.value.text(), value)
            shown = (tile.detail.text().replace("\u00a0", " ").replace("\u2060", "")
                     if tile.detail.isVisibleTo(tile) else None)
            rec.equal(f"tile {key} detail", shown, detail)
        parts = sum(c for _, c in s.rows) * (s.cycles or 1)
        rec.equal("Generate enabled", page.generate_btn.isEnabled(), parts > 0)

        rec.equal("window layout", layout_problems(window), [])
        window.grab().save(str(shots / f"{s.folder}.png"))

        # Generation dialog content (warnings + button), for every printable scenario.
        if parts > 0:
            for v in ("generate", "asks", "errors"):
                captured[v].clear()
            shot_name["generate"] = f"{s.folder}-generate"
            target = work / "out" / f"{s.folder}.gcode"
            target.parent.mkdir(exist_ok=True)
            save_target["path"] = str(target)
            start_part["value"] = 1
            page.generate_gcode()
            settle()
            if s.split:
                check_split(s, target)
                shot_name["generate"] = None
                continue
            texts = captured["generate"][0] if captured["generate"] else []
            rec.check("generation dialog opened", bool(captured["generate"]))
            for title in s.warnings:
                rec.check(f"generation dialog shows '{title}'", title in texts, title)
            if s.tiles:
                rec.check("generation dialog parts", s.tiles["parts"][0] in texts)
                rec.check("generation dialog time", s.tiles["time"][0] in texts)
            rec.equal("generation errors", captured["errors"], [])
            rec.check("output written", target.is_file())
            if target.is_file():
                head = target.read_text(encoding="utf-8").splitlines()[:3]
                rec.check("traceability header", head and head[0].startswith("; Print Series Generator"))
            if s.generate and target.is_file():
                text = target.read_text(encoding="utf-8")
                rec.equal("part markers", text.count("; PART "), parts)
                rec.equal("one BODYSTART", text.count("; BODYSTART"), 1)
                rec.equal("one BODYEND", text.count("; BODYEND"), 1)
                rec.check("header of first part (PART_2)",
                          text.index("body of PART_2") < text.index("body of PART_1"))
                rec.check("success dialog", any(t == "G-code generated" for t, _ in captured["asks"]))
                # Resume at part 6.
                captured["generate"].clear()
                resume = work / "out" / "resume.gcode"
                save_target["path"] = str(resume)
                start_part["value"] = 6
                shot_name["generate"] = None
                page.generate_gcode()
                settle()
                rtext = resume.read_text(encoding="utf-8") if resume.is_file() else ""
                rec.equal("resume: part markers", rtext.count("; PART "), 3)
                rec.check("resume: starts at part 6", "; PART 6/8 - PART_1.gcode - cycle 2/2" in rtext)
                rec.check("resume: no part 5", "; PART 5/8" not in rtext)
            shot_name["generate"] = None

        if s.tagging:
            check_tagging(s, folder)

    configure_split(None)

    # ------------------------------------------------------ drag and drop
    rec.scenario = "drag-and-drop"
    captured["messages"].clear()
    clean = campaign / "06_clean_series"
    window.open_paths([clean / "PART_1.gcode"])
    settle()
    rec.equal("dropped file opens its folder", page.selected_folder, clean)
    window.open_paths([campaign / "04a_nozzle", campaign / "04b_filament_type"])
    settle()
    rec.check("two folders refused", any("single folder" in m for m in captured["messages"]))
    rec.equal("folder unchanged", page.selected_folder, clean)

    # ------------------------------------------------------- undo / redo
    rec.scenario = "undo-redo"
    page.load_folder(clean)
    settle()
    first = page.table.topLevelItem(0)
    original = page.table.rows()
    first.setData(COL_COUNT, Qt.ItemDataRole.DisplayRole, 5)
    settle()
    rec.equal("edit applied", page.table.rows()[0][1], 5)
    rec.check("undo enabled", page.undo_btn.isEnabled())
    page.undo()
    rec.equal("undo restores", page.table.rows(), original)
    page.redo()
    rec.equal("redo re-applies", page.table.rows()[0][1], 5)
    page.cycles.setValue(3)
    page.undo()
    rec.equal("undo cycles", page.cycles.value(), 2)
    page.undo()
    rec.equal("undo twice", page.table.rows(), original)
    rec.check("redo enabled", page.redo_btn.isEnabled())

    # ------------------------------------------------- production sheet
    rec.scenario = "production-sheet"
    captured["errors"].clear()
    for kind in ("pdf", "csv"):
        target = work / f"sheet.{kind}"
        save_target["path"] = str(target)
        ppage.export(kind)
        settle()
        rec.check(f"{kind} written", target.is_file())
        if target.is_file():
            data = target.read_bytes()
            if kind == "pdf":
                rec.check("PDF signature", data.startswith(b"%PDF"))
                rec.check("PDF not empty", len(data) > 2000, f"{len(data)} bytes")
            else:
                text = data.decode("utf-8")
                rec.check("CSV lists the parts", "PART_1.gcode" in text and "PART_3.gcode" in text)
                rec.check("CSV has no folder path", str(clean) not in text)
    rec.equal("export errors", captured["errors"], [])

    # ------------------------------------------------- folder watcher
    rec.scenario = "auto-reload"
    watch = work / "watch"
    shutil.copytree(clean, watch)
    page.load_folder(watch)
    settle()
    first = page.table.topLevelItem(1)
    first.setData(COL_COUNT, Qt.ItemDataRole.DisplayRole, 7)
    settle()
    captured["messages"].clear()
    (watch / "NEW_PART.gcode").write_text((watch / "PART_1.gcode").read_text(encoding="utf-8"),
                                          encoding="utf-8")
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline and not any("reloaded" in m for m in captured["messages"]):
        app.processEvents()
        time.sleep(0.05)
    rec.check("reload announced", any("reloaded" in m for m in captured["messages"]),
              str(captured["messages"]))
    names = {p.name: c for p, c in page.table.rows()}
    rec.equal("new file added with 0", names.get("NEW_PART.gcode"), 0)
    rec.equal("edited occurrence kept", names.get("PART_1.gcode"), 7)

    # ---------------------------------------------------------- licenses
    rec.scenario = "licenses"
    from ui.licenses_dialog import DOCUMENTS, LicensesDialog
    dlg = LicensesDialog(window)
    dlg.show()
    settle()
    rec.equal("licenses: documents", len(dlg.chips), len(DOCUMENTS))
    rec.check("licenses: notices shown first",
              dlg.text.toPlainText().startswith("Third-party software in Print Series Generator"))
    for title, needle in (("This application", "PolyForm Noncommercial License 1.0.0"),
                          ("GNU LGPL 3.0", "GNU LESSER GENERAL PUBLIC LICENSE"),
                          ("GNU GPL 3.0", "GNU GENERAL PUBLIC LICENSE"),
                          ("Python (PSF)", "PYTHON SOFTWARE FOUNDATION LICENSE")):
        dlg.chips[title].click()
        settle()
        rec.check(f"licenses: {title}", needle in dlg.text.toPlainText(), title)
    rec.equal("licenses dialog layout", layout_problems(dlg), [])
    dlg.grab().save(str(shots / "licenses.png"))
    dlg.close()

    # ---------------------------------------------------------------- media
    if args.media:
        make_media(args.media.resolve(), app, window, campaign, settle, shot_name, shots,
                   start_part, save_target, work)

    # --------------------------------------------------------------- report
    write_report(out, rec)
    shutil.rmtree(work, ignore_errors=True)
    shutil.rmtree(campaign, ignore_errors=True)
    failed = rec.failures
    total = len(rec.results)
    print(f"{total - len(failed)}/{total} checks passed in {len(SCENARIOS)} scenarios")
    for scenario, name, _ok, detail in failed:
        print(f"FAIL {scenario}: {name} — {detail}")
    return 1 if failed else 0


def make_media(media: Path, app, window, campaign: Path, settle, shot_name, shots,
               start_part, save_target, work) -> None:
    """README images, rendered from the campaign folders."""
    from PySide6.QtCore import QDateTime

    from ui import theme

    media.mkdir(parents=True, exist_ok=True)
    page, tpage = window.sequence_page, window.transition_page
    settings.save_presets([
        ("Belt CoreXY", settings.DEFAULT_TRANSITION + "\nM117 Done {PART_INDEX}/{PART_COUNT}"),
        ("Test bench", "G28\nG92 E0"),
    ], "Belt CoreXY")
    tpage.presets, tpage.active = settings.load_presets()
    tpage._rebuild_chips()
    tpage.editor.setPlainText(tpage.saved_text)
    tpage._update_state()
    tpage.duration.setValue(75)
    tpage._save_duration()
    window.resize(1280, 820)

    for mode in ("light", "dark"):
        theme.manager().set_mode(mode, persist=False)
        page.load_folder(campaign / "06_clean_series")
        page.table.setCurrentItem(page.table.topLevelItem(1))
        window.show_page(0)
        settle()
        window.grab().save(str(media / f"{mode}-print-sequence.png"))
        window.show_page(2)
        settle()
        window.grab().save(str(media / f"{mode}-transition.png"))
        window.show_page(3)
        settle()
        window.grab().save(str(media / f"{mode}-settings.png"))
        window.show_page(0)
        shot_name["report"] = None

    theme.manager().set_mode("light", persist=False)
    # Validation report: tag error and serie.csv problems together.
    shot_name["report"] = "media-report"
    page.load_folder(campaign / "02_csv_references")
    settle()
    shutil.copy(shots / "media-report.png", media / "validation-report.png")
    shot_name["report"] = None

    # Planning page: split series with a measured transition and a startup time.
    ppage, spage = window.planning_page, window.settings_page
    spage.startup.setText("6")
    spage._save_costs()
    ppage.max_g.setText("650")
    ppage.split_switch.switch.setChecked(True)
    ppage._save_split()
    ppage.start_edit.setDateTime(QDateTime(datetime(2026, 12, 11, 22, 0)))
    page.load_folder(campaign / "12_split_and_planning")
    window.show_page(1)
    settle()
    window.grab().save(str(media / "light-planning.png"))
    ppage.split_switch.switch.setChecked(False)
    ppage._save_split()
    window.show_page(0)

    # Narrow window: navigation rail collapsed to icons.
    page.load_folder(campaign / "06_clean_series")
    window.resize(820, 700)
    settle()
    window.grab().save(str(media / "light-compact.png"))
    window.resize(1280, 820)

    # Generation dialog with warnings.
    page.load_folder(campaign / "04k_everything_at_once")
    tpage.editor.setPlainText("; campaign transition\nG91\nG1 Z10 F600")
    tpage.save()
    settle()
    shot_name["generate"] = "media-generate"
    save_target["path"] = str(work / "out" / "media.gcode")
    start_part["value"] = 1
    page.generate_gcode()
    settle()
    shutil.copy(shots / "media-generate.png", media / "generate-dialog.png")
    shot_name["generate"] = None


def write_report(out: Path, rec: Recorder) -> None:
    lines = ["# UI test campaign report", "",
             f"{sum(r[2] for r in rec.results)}/{len(rec.results)} checks passed.", "",
             "| Scenario | Checks | Result |", "| --- | --- | --- |"]
    by_scenario: dict[str, list] = {}
    for r in rec.results:
        by_scenario.setdefault(r[0], []).append(r)
    for scenario, results in by_scenario.items():
        bad = [r for r in results if not r[2]]
        status = "OK" if not bad else "FAIL: " + "; ".join(f"{r[1]} ({r[3]})" for r in bad)
        lines.append(f"| `{scenario}` | {len(results)} | {status} |")
    lines += ["", "## All checks", ""]
    lines += [f"- {'✔' if ok else '✘'} `{s}` — {n}" + ("" if ok else f" — {d}")
              for s, n, ok, d in rec.results]
    (out / "campaign-report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())

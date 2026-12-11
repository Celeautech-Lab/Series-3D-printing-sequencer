"""2.1: body hazards, machine limits, placeholders, planning and split,
end part and traceability, tagging, production sheet, settings."""

from __future__ import annotations

import csv
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import export  # noqa: E402
import gcode_meta  # noqa: E402
import planning  # noqa: E402
import sequencer  # noqa: E402
import settings  # noqa: E402
import tagging  # noqa: E402
from plan import ExecutionPlan, PlanItem  # noqa: E402


def part(body="G1 X10 Y10 Z0.2 E1\nG1 X20 Y30 E2", time="10m 0s", grams="5.00", head="G90\nM83"):
    return (f"M104 S215\nM140 S60\n{head}\n; BODYSTART\n{body}\n; BODYEND\nM84\n"
            f"; filament used [g] = {grams}\n; estimated printing time (normal mode) = {time}\n")


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def meta(self, name, text):
        p = self.dir / name
        p.write_text(text, encoding="utf-8")
        return gcode_meta.analyze(p)


class HazardTest(Base):
    def test_each_category(self):
        cases = {
            "motors": "M84", "heaters": "M104 S0", "end": "PRINT_END", "pause": "M600",
            "homing": "G28",
        }
        for category, cmd in cases.items():
            m = self.meta(f"{category}.gcode", part(body=f"G1 X1 E1\n{cmd}"))
            self.assertIn(category, m.hazards, category)
            titles = [w.title for w in gcode_meta.check_bodies([m])]
            self.assertEqual(titles, [gcode_meta.HAZARD_TITLES[category]])

    def test_klipper_heater_off_and_no_false_positive(self):
        m = self.meta("k.gcode", part(body="G1 X1 E1\nSET_HEATER_TEMPERATURE HEATER=extruder TARGET=0"))
        self.assertIn("heaters", m.hazards)
        ok = self.meta("ok.gcode", part(body="G1 X1 E1\nM104 S210\nM106 S255\nM107\nM117 hi"))
        self.assertEqual(ok.hazards, {})
        # Footer commands (M84 after BODYEND) are not hazards.
        self.assertEqual(gcode_meta.check_bodies([ok]), [])

    def test_modes_set_after_bodystart_are_seen(self):
        m = self.meta("p.gcode", part(head="M104 S215", body="G21\nG90\nM83\nG1 X1 E1"))
        self.assertEqual((m.positioning, m.extrusion), ("absolute", "relative"))


class EnvelopeTest(Base):
    def test_extents_and_limits(self):
        m = self.meta("a.gcode", part(body="G1 X5 Y10 Z0.2 E1\nG1 X260 Y200 Z42.5 E1"))
        self.assertEqual((m.x_range, m.y_range, m.z_max), ((5, 260), (10, 200), 42.5))
        limits = {"x_min": 0, "x_max": 250, "y_min": 0, "y_max": 250, "max_z": 40}
        titles = [w.title for w in gcode_meta.check_envelope([m], limits)]
        self.assertEqual(titles, ["Moves outside the bed limits", "Part too tall for the ejection limit"])
        self.assertEqual(gcode_meta.check_envelope([m], {}), [])

    def test_relative_moves_reported_as_partial(self):
        m = self.meta("r.gcode", part(body="G1 X10 Y10 E1\nG91\nG1 Z5\nG90"))
        self.assertTrue(m.extents_partial)
        titles = [w.title for w in gcode_meta.check_envelope([m], {"max_z": 100})]
        self.assertEqual(titles, ["Extents only partly checked"])

    def test_format_seconds(self):
        self.assertEqual(gcode_meta.format_seconds(45), "45 s")
        self.assertEqual(gcode_meta.format_seconds(75), "1 min 15 s")
        self.assertEqual(gcode_meta.format_seconds(300), "5 min")
        self.assertEqual(gcode_meta.format_seconds(3900), "1h 05m")

    def test_placeholders(self):
        self.assertEqual(gcode_meta.check_placeholders("G28"), [])
        w = gcode_meta.check_placeholders("G1 Z<SET_LIFT_MM>\nG4 P<SET_MS>")
        self.assertIn("<SET_LIFT_MM>", w[0].detail)


class PlanningTest(Base):
    def parts(self, specs):
        metas = [self.meta(f"P{i}.gcode", part(time=t, grams=g)) for i, (t, g) in enumerate(specs)]
        return [(m, 1) for m in metas]

    def test_timeline_and_totals(self):
        parts = self.parts([("10m 0s", "5"), ("20m 0s", "10")])
        s = planning.build(parts, transition_s=60, startup_s=300)
        self.assertEqual([(x.start_s, x.end_s) for x in s.slots], [(300, 960), (960, 2220)])
        self.assertEqual(s.total_s, 2220)
        self.assertEqual(s.total_g, 15)
        start = datetime(2026, 12, 11, 22, 0)
        self.assertEqual(s.eta(start, s.slots[-1]), datetime(2026, 12, 11, 22, 37))

    def test_split_by_grams_and_time(self):
        parts = self.parts([("10m 0s", "40")] * 5)
        s = planning.build(parts, None, None, max_g=100)
        self.assertEqual([(f.first, f.last) for f in s.files], [(1, 2), (3, 4), (5, 5)])
        s = planning.build(parts, 0, 120, max_s=2 * 600 + 120)
        self.assertEqual([(f.first, f.last) for f in s.files], [(1, 2), (3, 4), (5, 5)])
        self.assertEqual(s.total_s, 5 * 600 + 3 * 120)

    def test_split_needs_estimates_and_oversize(self):
        parts = self.parts([("10m 0s", "40")])
        parts.append((self.meta("X.gcode", "; BODYSTART\nG1 X1\n; BODYEND\n"), 1))
        s = planning.build(parts, None, None, max_g=100)
        self.assertEqual(len(s.files), 1)
        self.assertTrue(s.errors)
        big = self.parts([("10m 0s", "500")])
        s = planning.build(big, None, None, max_g=100)
        self.assertTrue(s.files[0].over_limit)

    def test_resume_and_names(self):
        parts = self.parts([("10m 0s", "5")] * 4)
        s = planning.build(parts, None, None, start_part=3)
        self.assertEqual([x.number for x in s.slots], [3, 4])
        self.assertEqual([p.name for p in planning.split_names(Path("a/serie.gcode"), 3)],
                         ["serie_1of3.gcode", "serie_2of3.gcode", "serie_3of3.gcode"])


class SequencerTest(Base):
    def test_end_part_and_traceability(self):
        a = self.dir / "A.gcode"
        b = self.dir / "B.gcode"
        a.write_text("HA\n; BODYSTART\nBA\n; BODYEND\nFA\n")
        b.write_text("HB\n; BODYSTART\nBB\n; BODYEND\nFB\n")
        plan = ExecutionPlan("normal", 1, [PlanItem(a, 1), PlanItem(b, 2)])
        opts = sequencer.ComposeOptions(start_part=1, end_part=2)
        out = sequencer.compose(plan, "T", opts)
        self.assertEqual(out, "HA\n; BODYSTART\nBA\nT\nBB\nT\n; BODYEND\nFB\n")
        lines = sequencer.traceability_lines(plan, "T", "Belt", opts, "2.1.0", 1, 2, "2026-12-11")
        text = "\n".join(lines)
        self.assertIn("; output file: 1/2, parts 1-2 of 3", text)
        self.assertIn("; source: A.gcode x1 per cycle sha256 ", text)
        self.assertNotIn(str(self.dir), text)
        opts.comments = lines
        self.assertTrue(sequencer.compose(plan, "T", opts).startswith("; Print Series Generator 2.1.0"))


class TaggingTest(Base):
    PRUSA = ("; generated by PrusaSlicer\nM104 S215\nG28\nG21\nG90\nM83\n;LAYER_CHANGE\n;Z:0.2\n"
             "G1 Z0.2\nG1 X1 Y1 E0.5\nG1 X2 E0.4\n;LAYER_CHANGE\nG1 X3 E0.3\nG1 E-0.8\nG1 Z5\nM104 S0\nM84\n")
    CURA = (";FLAVOR:Marlin\nM82\nG92 E0\n;LAYER:-2\nG1 X1 E1.0\n;LAYER:0\nG1 X2 E2.5\nG1 E1.0\n"
            "G92 E0\nM84\n")

    def test_prusa_relative(self):
        src = self.dir / "p.gcode"
        src.write_text(self.PRUSA)
        prop = tagging.propose(src)
        self.assertEqual(prop.marker, ";LAYER_CHANGE")
        out = tagging.write_tagged(prop, self.dir / "tagged")
        lines = out.read_text().splitlines()
        self.assertEqual(lines[lines.index("; BODYSTART") + 1], ";LAYER_CHANGE")
        self.assertEqual(lines[lines.index("; BODYEND") - 1], "G1 X3 E0.3")
        self.assertEqual(src.read_text(), self.PRUSA)  # source untouched
        with self.assertRaises(FileExistsError):
            tagging.write_tagged(prop, self.dir / "tagged")

    def test_cura_absolute_with_raft(self):
        src = self.dir / "c.gcode"
        src.write_text(self.CURA)
        prop = tagging.propose(src)
        self.assertEqual(prop.marker, ";LAYER:-2")
        lines = tagging.write_tagged(prop, self.dir / "t").read_text().splitlines()
        self.assertEqual(lines[lines.index("; BODYEND") - 1], "G1 X2 E2.5")

    def test_no_guess(self):
        src = self.dir / "n.gcode"
        src.write_text("G28\nG1 X1 E1\n")
        self.assertIsNone(tagging.propose(src))
        src.write_text("; BODYSTART\n;LAYER_CHANGE\nG1 X1 E1\n")
        self.assertIsNone(tagging.propose(src))


class SheetTest(Base):
    def test_csv_and_html(self):
        m = self.meta("A.gcode", part(time="30m 0s", grams="10"))
        sched = planning.build([(m, 1)] * 4, 60, 300)
        sheet = export.build_sheet([(m, 2)], 2, sched, "series", "Belt", "2026-12-11",
                                   25.0, 3.0, ["W1"])
        self.assertAlmostEqual(sheet.material_cost, 1.0)
        self.assertAlmostEqual(sheet.machine_cost, (4 * 1860 + 300) / 3600 * 3)
        path = export.write_csv(sheet, self.dir / "sheet.csv")
        with path.open(encoding="utf-8") as handle:
            rows = list(csv.reader(handle))
        self.assertEqual(rows[1][:3], ["A.gcode", "2", "4"])
        html = export.to_html(sheet)
        self.assertIn("Internal estimate, not a commercial quote.", html)
        self.assertIn("W1", html)
        self.assertNotIn(str(self.dir), html)


class SettingsV21Test(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        for p in (mock.patch.object(settings, "user_config_dir", lambda: tmp / "c"),
                  mock.patch.object(settings, "_legacy_paths", lambda: [tmp / "l.json"]),
                  mock.patch.object(settings, "_bundled_default_paths", lambda: [tmp / "b.json"])):
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        self._tmp.cleanup()

    def test_durations_survive_preset_saves(self):
        settings.save_presets([("Belt", "B"), ("Bench", "X")], "Belt")
        settings.save_duration("Belt", 95)
        settings.save_transition("B2")
        self.assertEqual(settings.load_durations(), {"Belt": 95.0})
        settings.save_duration("Belt", None)
        self.assertEqual(settings.load_durations(), {})

    def test_option_validation(self):
        settings.save_options(startup_s=420, split_enabled=True, split_max_g=900,
                              limits={"x_min": 0, "x_max": 250, "max_z": 60})
        o = settings.load_options()
        self.assertEqual((o["startup_s"], o["split_enabled"], o["split_max_g"]), (420.0, True, 900.0))
        self.assertEqual(o["limits"]["x_max"], 250.0)
        self.assertIsNone(o["limits"]["y_max"])
        with self.assertRaises(ValueError):
            settings.save_options(limits={"x_min": 10, "x_max": 5})
        with self.assertRaises(ValueError):
            settings.save_options(startup_s=-1)
        with self.assertRaises(ValueError):
            settings.save_options(traceability="yes")


if __name__ == "__main__":
    unittest.main()

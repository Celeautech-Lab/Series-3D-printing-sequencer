"""Test campaign, core and command line (no display needed).

Builds the folders of tools/make_test_campaign.py and checks every
expectation against the loading, validation, compatibility and estimate code
that the interface uses. tools/ui_campaign.py checks the same expectations in
the real interface.
"""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

import cli  # noqa: E402
import gcode_meta  # noqa: E402
import series  # noqa: E402
import settings  # noqa: E402
from make_test_campaign import CAMPAIGN_LIMITS, NEUTRAL_TRANSITION, SCENARIOS, build  # noqa: E402


class CampaignTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = build(Path(cls._tmp.name) / "campaign")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_every_scenario(self):
        for s in SCENARIOS:
            with self.subTest(s.folder):
                self._check(s)

    def _check(self, s):
        folder = self.root / s.folder
        loaded = series.load_folder(folder)
        if s.error_dialog:
            self.assertIsNone(loaded)
            return
        self.assertIsNotNone(loaded)
        self.assertEqual({i.path.name: i.reason for i in loaded.issues}, s.issues)
        self.assertEqual(dict(loaded.csv_errors), s.csv_errors)
        self.assertEqual([(p.name, c) for p, c in loaded.rows()], s.rows)
        if s.cycles:
            self.assertEqual(loaded.csv_config.cycles, s.cycles)

        transition = s.transition or NEUTRAL_TRANSITION
        used = [loaded.metas[p] for p, c in loaded.rows() if c > 0]
        warnings = gcode_meta.check_all(used, transition, CAMPAIGN_LIMITS) if used else []
        self.assertCountEqual([w.title for w in warnings], s.warnings)

        by_name = {p.name: m for p, m in loaded.metas.items()}
        for name, (time_text, fil_text) in s.columns.items():
            meta = by_name[name]
            self.assertEqual(gcode_meta.format_duration(meta.time_s), time_text, name)
            self.assertEqual(gcode_meta.format_mass(meta.filament_g), fil_text, name)

        if s.tiles:
            rows = [(loaded.metas[p], c) for p, c in loaded.rows()]
            t = gcode_meta.totals(rows, s.cycles or 1)
            per_cycle = sum(c for _, c in rows)
            self.assertEqual(s.tiles["parts"][0], str(t.parts))
            if t.parts:
                self.assertEqual(s.tiles["parts"][1], f"{per_cycle} per cycle")
                self.assertEqual(s.tiles["time"][0], gcode_meta.format_duration(t.time_s))
                self.assertEqual(s.tiles["filament"][0], gcode_meta.format_mass(t.filament_g))
                if t.missing_time:
                    self.assertEqual(s.tiles["time"][1], f"No estimate in {len(t.missing_time)} file(s)")
                else:
                    self.assertEqual(s.tiles["time"][1], "Transitions not included")
                if t.missing_filament:
                    self.assertEqual(s.tiles["filament"][1],
                                     f"No weight in {len(t.missing_filament)} file(s)")
                elif s.tiles["filament"][1]:
                    self.assertEqual(s.tiles["filament"][1], gcode_meta.format_cost(t.filament_g, 25.0))

    def test_tagging_and_split_scenarios(self):
        import planning
        import sequencer
        import tagging
        for s in SCENARIOS:
            if s.tagging:
                folder = self.root / s.folder
                loaded = series.load_folder(folder)
                props = {i.path.name: tagging.propose(i.path) for i in loaded.issues}
                self.assertEqual(sorted(n for n, p in props.items() if p is None),
                                 s.tagging["no_guess"])
                self.assertEqual(sum(p is not None for p in props.values()), s.tagging["copies"])
            if s.split:
                loaded = series.load_folder(self.root / s.folder)
                from plan import ExecutionPlan, PlanItem
                plan = ExecutionPlan("normal", s.cycles,
                                     [PlanItem(p, c) for p, c in loaded.rows() if c])
                parts = [(loaded.metas[p], cyc) for p, cyc in sequencer.expand(plan)]
                sp = s.split
                sched = planning.build(parts, sp["transition_s"], sp["startup_s"], 1, sp["max_g"])
                self.assertEqual([(f.first, f.last) for f in sched.files], sp["files"])
                self.assertEqual(gcode_meta.format_duration(sched.total_s), sp["total"])

    def test_cli_exit_codes(self):
        config = Path(self._tmp.name) / "config"
        patches = [mock.patch.object(settings, "user_config_dir", lambda: config)]
        settings_limits = CAMPAIGN_LIMITS
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        settings.save_presets([("Campaign", NEUTRAL_TRANSITION)], "Campaign")
        settings.save_options(limits=settings_limits)
        for s in SCENARIOS:
            with self.subTest(s.folder):
                args = ["check", str(self.root / s.folder)]
                if s.transition:
                    args += ["--transition-file", str(self.root / s.folder / "transition.txt")]
                out = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    code = cli.run(args)
                expected = cli.EXIT_ERROR if s.error_dialog else (
                    cli.EXIT_WARNINGS if s.warnings else cli.EXIT_OK)
                self.assertEqual(code, expected, out.getvalue())
                for title in s.warnings:
                    self.assertIn(title, out.getvalue())


if __name__ == "__main__":
    unittest.main()

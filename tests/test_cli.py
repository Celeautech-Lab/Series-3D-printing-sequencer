"""Command line end to end (no Qt needed)."""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import cli  # noqa: E402
import settings  # noqa: E402

PART = """M140 S60
M104 S215
G90
M83
; BODYSTART
G1 X1 E1
; BODYEND
M104 S0
; filament used [g] = 2.5
; estimated printing time (normal mode) = 10m 0s
"""


class CliTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.src = self.dir / "src"
        self.src.mkdir()
        for name in ("A.gcode", "B.gcode"):
            (self.src / name).write_text(PART, encoding="utf-8")
        (self.src / "serie.csv").write_text(
            "Cycles,2\nRank,Filename,Occurrences\n1,A.gcode,2\n2,B.gcode,1\n", encoding="utf-8")
        config = self.dir / "config"
        for p in (mock.patch.object(settings, "user_config_dir", lambda: config),
                  mock.patch.object(settings, "_legacy_paths", lambda: [self.dir / "x.json"]),
                  mock.patch.object(settings, "_bundled_default_paths", lambda: [self.dir / "y.json"])):
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        self._tmp.cleanup()

    def run_cli(self, *argv) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cli.run(list(argv))
        return code, out.getvalue()

    def test_check(self):
        code, out = self.run_cli("check", str(self.src))
        self.assertEqual(code, 0, out)
        self.assertIn("Parts: 6 (2 cycles)", out)
        self.assertIn("Estimated time: 1h 00m", out)
        self.assertIn("Filament: 15 g", out)
        self.assertIn("Checks: OK", out)

    def test_generate_and_overwrite_guard(self):
        target = self.dir / "out.gcode"
        code, out = self.run_cli("generate", str(self.src), "-o", str(target), "--start-part", "5")
        self.assertEqual(code, 0, out)
        text = target.read_text(encoding="utf-8")
        self.assertIn("; PART 5/6 - A.gcode - cycle 2/2", text)
        self.assertNotIn("; PART 4/6", text)
        code, _ = self.run_cli("generate", str(self.src), "-o", str(target))
        self.assertEqual(code, cli.EXIT_EXISTS)

    def test_warnings_block_generation(self):
        transition = self.dir / "t.gcode"
        transition.write_text("G91\nG1 Z5\n", encoding="utf-8")
        target = self.dir / "w.gcode"
        args = ["generate", str(self.src), "-o", str(target), "--transition-file", str(transition)]
        code, out = self.run_cli(*args)
        self.assertEqual(code, cli.EXIT_WARNINGS, out)
        self.assertFalse(target.exists())
        code, _ = self.run_cli(*args, "--force", "--no-markers")
        self.assertEqual(code, 0)
        self.assertNotIn("; PART", target.read_text(encoding="utf-8"))

    def test_split_trace_and_sheet(self):
        settings.save_presets([("Belt", "G28")], "Belt")
        settings.save_duration("Belt", 60)
        settings.save_options(startup_s=300, filament_price_per_kg=20.0)
        target = self.dir / "s.gcode"
        code, out = self.run_cli("generate", str(self.src), "-o", str(target), "--split-max-g", "10")
        self.assertEqual(code, 0, out)
        files = sorted(p.name for p in self.dir.glob("s_*of*.gcode"))
        self.assertEqual(files, ["s_1of2.gcode", "s_2of2.gcode"])
        first = (self.dir / "s_1of2.gcode").read_text(encoding="utf-8")
        self.assertTrue(first.startswith("; Print Series Generator "))
        self.assertIn("; output file: 1/2, parts 1-4 of 6", first)
        self.assertNotIn(str(self.dir), first)
        self.assertIn("Estimated time: 1h 16m", out)  # 6 × (10 min + 1 min) + 2 × 5 min
        code, out = self.run_cli("generate", str(self.src), "-o", str(target), "--split-max-g", "10")
        self.assertEqual(code, cli.EXIT_EXISTS)
        sheet = self.dir / "sheet.csv"
        code, out = self.run_cli("sheet", str(self.src), "-o", str(sheet))
        self.assertEqual(code, 0, out)
        self.assertIn("A.gcode", sheet.read_text(encoding="utf-8"))
        code, _ = self.run_cli("sheet", str(self.src), "-o", str(self.dir / "x.pdf"))
        self.assertEqual(code, cli.EXIT_ERROR)

    def test_generate_requires_csv(self):
        (self.src / "serie.csv").unlink()
        code, out = self.run_cli("generate", str(self.src), "-o", str(self.dir / "o.gcode"))
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("serie.csv", out)


if __name__ == "__main__":
    unittest.main()

"""Non-regression tests of the unchanged composition logic."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import csv_parser  # noqa: E402
import sequencer  # noqa: E402
from plan import ExecutionPlan, PlanItem  # noqa: E402
from validator import check_file  # noqa: E402


def _gcode(name: str) -> str:
    return f"; header {name}\nG28\n; BODYSTART\nG1 X{name}\n; BODYEND\nM104 S0 ; footer {name}\n"


class CoreTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _file(self, name: str, text: str) -> Path:
        path = self.dir / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_validator_conditions(self):
        ok = self._file("ok.gcode", _gcode("1"))
        self.assertIsNone(check_file(ok))
        cases = {
            "none.gcode": ("G28\n", "BODYSTART and BODYEND tags missing"),
            "rev.gcode": ("; BODYEND\nG1\n; BODYSTART\n", "tag order reversed"),
            "empty.gcode": ("; BODYSTART\n; BODYEND\n", "empty body"),
            "dup.gcode": ("; BODYSTART\n; BODYSTART\nG1\n; BODYEND\n", "BODYSTART tag duplicated"),
        }
        for name, (text, reason) in cases.items():
            issue = check_file(self._file(name, text))
            self.assertIsNotNone(issue, name)
            self.assertIn(reason, issue.reason)

    def test_compose_order_and_transitions(self):
        a = self._file("A.gcode", _gcode("A"))
        b = self._file("B.gcode", _gcode("B"))
        plan = ExecutionPlan("normal", 2, [PlanItem(a, 2), PlanItem(b, 1)])
        out = sequencer.compose(plan, "T").splitlines()
        self.assertEqual(out[0], "; header A")
        self.assertEqual(out.count("; BODYSTART"), 1)
        self.assertEqual(out.count("; BODYEND"), 1)
        bodies = [line for line in out if line.startswith("G1 X")]
        self.assertEqual(bodies, ["G1 XA", "G1 XA", "G1 XB"] * 2)
        self.assertEqual(out.count("T"), 6)
        self.assertEqual(out[-2:], ["; BODYEND", "M104 S0 ; footer B"])
        self.assertEqual(sequencer.count_parts(plan), 6)

    def test_csv_roundtrip(self):
        config = csv_parser.SerieConfig(
            cycles=7,
            items=[csv_parser.SerieItem(1, "PART_1.gcode", 4), csv_parser.SerieItem(2, "PART_2.gcode", 0)],
        )
        path = csv_parser.write_serie_csv(self.dir / "serie.csv", config)
        parsed = csv_parser.parse_serie_csv(path)
        self.assertEqual(parsed.cycles, 7)
        self.assertEqual([(i.rank, i.filename, i.occurrences) for i in parsed.items],
                         [(1, "PART_1.gcode", 4), (2, "PART_2.gcode", 0)])

    def test_example_csv_parses(self):
        example = Path(__file__).resolve().parents[1] / "examples" / "serie.csv"
        parsed = csv_parser.parse_serie_csv(example)
        self.assertEqual(parsed.cycles, 7)
        self.assertEqual(sum(i.occurrences for i in parsed.items), 15)


if __name__ == "__main__":
    unittest.main()

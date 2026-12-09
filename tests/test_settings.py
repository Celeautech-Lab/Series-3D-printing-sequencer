"""Settings storage: OS config folder, 1.x migration fallback, theme."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import settings  # noqa: E402


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.config = self.tmp / "config"
        self.legacy = self.tmp / "legacy" / "settings.json"
        self.bundled = self.tmp / "bundled" / "settings.json"
        patches = [
            mock.patch.object(settings, "user_config_dir", lambda: self.config),
            mock.patch.object(settings, "_legacy_paths", lambda: [self.legacy]),
            mock.patch.object(settings, "_bundled_default_paths", lambda: [self.bundled]),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        self._tmp.cleanup()

    @staticmethod
    def _put(path: Path, data: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_builtin_default_when_nothing_exists(self):
        self.assertEqual(settings.load_transition(), settings.DEFAULT_TRANSITION)
        self.assertEqual(settings.load_theme(), "system")

    def test_bundled_default_used(self):
        self._put(self.bundled, {"transition_gcode": "G28"})
        self.assertEqual(settings.load_transition(), "G28")

    def test_legacy_file_is_migrated_on_read(self):
        self._put(self.bundled, {"transition_gcode": "DEFAULT"})
        self._put(self.legacy, {"transition_gcode": "LEGACY"})
        self.assertEqual(settings.load_transition(), "LEGACY")

    def test_user_file_wins_and_save_goes_to_config_dir(self):
        self._put(self.legacy, {"transition_gcode": "LEGACY"})
        settings.save_transition("USER")
        self.assertEqual(settings.load_transition(), "USER")
        self.assertTrue((self.config / "settings.json").is_file())
        # The 1.x file is never modified.
        self.assertEqual(json.loads(self.legacy.read_text())["transition_gcode"], "LEGACY")

    def test_reset_persists_bundled_default(self):
        self._put(self.bundled, {"transition_gcode": "DEFAULT"})
        settings.save_transition("USER")
        self.assertEqual(settings.reset_transition(), "DEFAULT")
        self.assertEqual(settings.load_transition(), "DEFAULT")

    def test_theme_roundtrip_keeps_transition(self):
        settings.save_transition("USER")
        settings.save_theme("dark")
        self.assertEqual(settings.load_theme(), "dark")
        self.assertEqual(settings.load_transition(), "USER")
        with self.assertRaises(ValueError):
            settings.save_theme("blue")

    def test_corrupt_file_is_ignored(self):
        self.config.mkdir(parents=True)
        (self.config / "settings.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(settings.load_transition(), settings.DEFAULT_TRANSITION)
        self.assertEqual(settings.load_theme(), "system")
        settings.save_theme("light")
        self.assertEqual(settings.load_theme(), "light")

    def test_no_temp_file_left_behind(self):
        settings.save_transition("A")
        settings.save_theme("dark")
        self.assertEqual(sorted(p.name for p in self.config.iterdir()), ["settings.json"])


class ConfigDirTest(unittest.TestCase):
    def test_config_dir_is_per_user_and_outside_repo(self):
        path = settings.user_config_dir()
        self.assertTrue(path.is_absolute())
        repo = Path(__file__).resolve().parents[1]
        self.assertNotIn(repo, path.parents)


if __name__ == "__main__":
    unittest.main()

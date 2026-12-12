"""License files stay consistent with the code and the pinned dependencies."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import app_info  # noqa: E402

LICENSES = ROOT / "assets" / "licenses"
TEXT_SUFFIXES = {".py", ".md", ".txt", ".yml", ".yaml", ".json", ".csv", ""}


class LicenseTest(unittest.TestCase):
    def test_bundled_texts_exist(self):
        for name in ("THIRD_PARTY_NOTICES.txt", "LGPL-3.0.txt", "GPL-3.0.txt", "Python-PSF-2.0.txt"):
            self.assertTrue((LICENSES / name).is_file(), name)
        self.assertIn("GNU LESSER GENERAL PUBLIC LICENSE", (LICENSES / "LGPL-3.0.txt").read_text())
        self.assertIn("Version 3, 29 June 2007", (LICENSES / "GPL-3.0.txt").read_text())
        self.assertIn("PYTHON SOFTWARE FOUNDATION LICENSE VERSION 2",
                      (LICENSES / "Python-PSF-2.0.txt").read_text())

    def test_notices_match_pinned_versions(self):
        req = (ROOT / "requirements.txt").read_text()
        pyside = re.search(r"PySide6-Essentials==([\d.]+)", req).group(1)
        notices = (LICENSES / "THIRD_PARTY_NOTICES.txt").read_text()
        self.assertIn(f"Shiboken6 {pyside}", notices)
        self.assertIn(f"Qt for Python {pyside}", notices)
        workflow = (ROOT / ".github" / "workflows" / "build.yml").read_text()
        python = re.search(r"PYTHON_VERSION: '([\d.]+)'", workflow).group(1)
        self.assertIn(f"Python {python}", notices)

    def test_license_and_contact_are_consistent(self):
        license_text = (ROOT / "LICENSE").read_text()
        self.assertIn("PolyForm Noncommercial License 1.0.0", license_text)
        self.assertIn(f"Required Notice: {app_info.COPYRIGHT}", license_text)
        self.assertIn(app_info.COMMERCIAL_CONTACT, license_text)
        readme = (ROOT / "README.md").read_text()
        self.assertIn(app_info.COPYRIGHT, readme)
        self.assertIn(app_info.COMMERCIAL_CONTACT.split("— ")[1], readme)

    def test_no_personal_address_in_files(self):
        allowed = {app_info.COMMERCIAL_CONTACT.split("— ")[1], "noreply@anthropic.com"}
        pattern = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
        for path in ROOT.rglob("*"):
            if ".git" in path.parts or not path.is_file() or path.suffix not in TEXT_SUFFIXES:
                continue
            if path.parent == LICENSES:
                continue  # Upstream license texts (FSF, PSF addresses).
            for address in pattern.findall(path.read_text(encoding="utf-8", errors="ignore")):
                if address.endswith((".gcode", ".png", ".py")) or address in allowed:
                    continue
                self.fail(f"unexpected e-mail address in {path.relative_to(ROOT)}: {address}")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Build the application with PyInstaller on Windows, Linux, or macOS.

Run from the repository root after installing the dependencies::

    python -m pip install -r requirements.txt -r requirements-build.txt
    python build_exe.py

Every platform gets a folder build (PyInstaller "onedir"), not a single
self-extracting file: the Qt libraries stay separate files that a user can
replace with a modified build, as the LGPL expects (see
assets/licenses/THIRD_PARTY_NOTICES.txt). The folder is then archived:

* Windows: dist/PrintSeriesGenerator-Windows-x64.zip
  (PrintSeriesGenerator/PrintSeriesGenerator.exe + _internal/)
* Linux:   dist/PrintSeriesGenerator-Linux-x64.tar.gz
  (PrintSeriesGenerator/PrintSeriesGenerator + _internal/)
* macOS:   dist/PrintSeriesGenerator-macOS-AppleSilicon.zip
  (PrintSeriesGenerator.app, archived with ditto to keep its symbolic links)

The license, the third-party notices and their full texts are inside every
build (shown in Settings > About) and, on Windows and Linux, also copied next
to the executable. Build on the target OS: this is not a cross-compiler.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
ENTRY_POINT = SRC / "main.py"
SETTINGS = SRC / "settings.json"
ASSETS = ROOT / "assets"
LICENSES = ASSETS / "licenses"
LICENSE = ROOT / "LICENSE"
APP_ICON = ASSETS / "icon" / "app_icon.png"
DIST = ROOT / "dist"
BUILD = ROOT / "build"
APP_NAME = "PrintSeriesGenerator"
BUNDLE_ID = "com.celeautech.printseriesgenerator"


def default_asset() -> str:
    if sys.platform == "win32":
        return "PrintSeriesGenerator-Windows-x64.zip"
    if sys.platform == "darwin":
        return "PrintSeriesGenerator-macOS-AppleSilicon.zip"
    return "PrintSeriesGenerator-Linux-x64.tar.gz"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--asset", default=default_asset(),
                        help="Archive name (defaults to the current platform's).")
    return parser.parse_args()


def _copy_notices(folder: Path) -> None:
    """LICENSE and third-party notices next to the executable."""
    shutil.copy2(LICENSE, folder / "LICENSE.txt")
    target = folder / "licenses"
    target.mkdir(exist_ok=True)
    for path in LICENSES.glob("*.txt"):
        shutil.copy2(path, target / path.name)


def _zip_folder(folder: Path, archive: Path) -> None:
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(folder.rglob("*")):
            zf.write(path, path.relative_to(folder.parent))


def build(asset: str) -> Path:
    for required in (ENTRY_POINT, SETTINGS, APP_ICON, LICENSE, LICENSES / "THIRD_PARTY_NOTICES.txt"):
        if not required.is_file():
            raise FileNotFoundError(f"Missing file: {required}")

    is_macos = sys.platform == "darwin"
    is_windows = sys.platform == "win32"
    sep = os.pathsep  # ';' on Windows, ':' elsewhere.

    command = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--windowed", "--onedir",
        "--name", APP_NAME,
        "--paths", str(SRC),
        "--add-data", f"{SETTINGS}{sep}.",
        "--add-data", f"{ASSETS}{sep}assets",
        "--add-data", f"{LICENSE}{sep}.",
        "--exclude-module", "tkinter",
    ]
    if is_windows or is_macos:
        command += ["--icon", str(APP_ICON)]  # Converted by Pillow.
    if is_macos:
        command += ["--osx-bundle-identifier", BUNDLE_ID]
    command.append(str(ENTRY_POINT))
    subprocess.run(command, cwd=ROOT, check=True)

    archive = DIST / asset
    if is_macos:
        app_bundle = DIST / f"{APP_NAME}.app"
        if not app_bundle.is_dir():
            raise FileNotFoundError(f"PyInstaller did not create {app_bundle}")
        # No file is added after PyInstaller: that would break the bundle's
        # signature. The license texts are inside it (--add-data above).
        subprocess.run(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent",
                        str(app_bundle), str(archive)], check=True)
        return archive

    folder = DIST / APP_NAME
    executable = folder / (f"{APP_NAME}.exe" if is_windows else APP_NAME)
    if not executable.is_file():
        raise FileNotFoundError(f"PyInstaller did not create {executable}")
    _copy_notices(folder)
    if asset.endswith(".zip"):
        _zip_folder(folder, archive)
    else:
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(folder, arcname=folder.name)
    return archive


def main() -> int:
    args = parse_args()
    shutil.rmtree(BUILD, ignore_errors=True)
    shutil.rmtree(DIST, ignore_errors=True)
    try:
        output = build(args.asset)
        print(f"Created {output.relative_to(ROOT)}")
        return 0
    finally:
        shutil.rmtree(BUILD, ignore_errors=True)  # Intermediate files only.


if __name__ == "__main__":
    raise SystemExit(main())

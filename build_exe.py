#!/usr/bin/env python3
"""Build the application with PyInstaller on Windows, Linux, or macOS.

Run from the repository root after installing the dependencies::

    python -m pip install -r requirements.txt -r requirements-build.txt
    python build_exe.py --asset PrintSeriesGenerator-Linux

The asset name defaults to the CI name of the host platform. Windows and
Linux produce a single executable; macOS produces a ``.app`` bundle inside a
``.tar.gz`` archive. Build on the target OS: this is not a cross-compiler.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
ENTRY_POINT = SRC / "main.py"
SETTINGS = SRC / "settings.json"
ASSETS = ROOT / "assets"
APP_ICON = ASSETS / "icon" / "app_icon.png"
DIST = ROOT / "dist"
BUILD = ROOT / "build"
MAC_APP_NAME = "PrintSeriesGenerator"
BUNDLE_ID = "com.celeautech.printseriesgenerator"


def default_asset() -> str:
    if sys.platform == "win32":
        return "PrintSeriesGenerator-Windows.exe"
    if sys.platform == "darwin":
        return "PrintSeriesGenerator-macOS-AppleSilicon"
    return "PrintSeriesGenerator-Linux"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset", default=default_asset(),
                        help="Output asset name (defaults to the current platform).")
    return parser.parse_args()


def build(asset: str) -> Path:
    for required in (ENTRY_POINT, SETTINGS, APP_ICON):
        if not required.is_file():
            raise FileNotFoundError(f"Missing file: {required}")

    is_macos = sys.platform == "darwin"
    is_windows = sys.platform == "win32"
    name = MAC_APP_NAME if is_macos else (Path(asset).stem if is_windows else asset)
    sep = os.pathsep  # ';' on Windows, ':' elsewhere.

    command = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--windowed",
        "--onedir" if is_macos else "--onefile",
        "--name", name,
        "--paths", str(SRC),
        "--add-data", f"{SETTINGS}{sep}.",
        "--add-data", f"{ASSETS}{sep}assets",
        "--exclude-module", "tkinter",
    ]
    if is_windows or is_macos:
        command += ["--icon", str(APP_ICON)]  # Converted by Pillow.
    if is_macos:
        command += ["--osx-bundle-identifier", BUNDLE_ID]
    command.append(str(ENTRY_POINT))
    subprocess.run(command, cwd=ROOT, check=True)

    if is_macos:
        app_bundle = DIST / f"{name}.app"
        if not app_bundle.is_dir():
            raise FileNotFoundError(f"PyInstaller did not create {app_bundle}")
        archive = DIST / f"{asset}.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(app_bundle, arcname=app_bundle.name)
        return archive

    executable = DIST / (f"{name}.exe" if is_windows else name)
    if not executable.is_file():
        raise FileNotFoundError(f"PyInstaller did not create {executable}")
    return executable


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

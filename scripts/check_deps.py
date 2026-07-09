#!/usr/bin/env python3
"""Pre-flight dependency check for Atlas.

Verifies the Python version and the external system tools the app needs before
first run. Standard library only, so it runs *before* anything is installed
(the install script calls it, but you can also run it standalone):

    python scripts/check_deps.py            # report and exit
    python scripts/check_deps.py --strict   # also fail on warnings (CI/install)

Exit codes: 0 = all good, 1 = a required check failed, 2 = --strict with warnings.
"""

from __future__ import annotations

import argparse
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass

OK, WARN, FAIL = "OK", "WARN", "FAIL"

REQUIRED_PY = (3, 13)  # matches requires-python = ">=3.13,<3.14"


@dataclass
class Result:
    status: str
    name: str
    detail: str
    fix: str = ""


def _tool_version(exe: str, *args: str) -> str:
    try:
        out = subprocess.run(
            [exe, *args], capture_output=True, text=True, timeout=8, check=False
        )
        text = out.stdout or out.stderr
        return text.splitlines()[0].strip() if text else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def check_python() -> Result:
    major, minor = sys.version_info[:2]
    found = platform.python_version()
    if (major, minor) == REQUIRED_PY:
        return Result(OK, "Python 3.13", f"found {found}")
    return Result(
        FAIL, "Python 3.13", f"found {found}",
        "Install Python 3.13.x from https://www.python.org/downloads/ "
        "(3.14+ is not supported yet). On Windows: winget install Python.Python.3.13",
    )


def check_ffmpeg() -> Result:
    exe = shutil.which("ffmpeg")
    if exe:
        return Result(OK, "ffmpeg", _tool_version("ffmpeg", "-version") or exe)
    return Result(
        WARN, "ffmpeg", "not found on PATH",
        "Required for voice + media (faster-whisper STT, yt-dlp). "
        "Install: winget install Gyan.FFmpeg   (or: choco install ffmpeg)",
    )


def check_git() -> Result:
    exe = shutil.which("git")
    if exe:
        return Result(OK, "git", _tool_version("git", "--version") or exe)
    return Result(
        WARN, "git", "not found on PATH",
        "Recommended for updates and the gh integration. "
        "Install: winget install Git.Git",
    )


def check_os() -> Result:
    system = platform.system()
    if system == "Windows":
        return Result(OK, "OS", f"Windows ({platform.release()})")
    return Result(
        WARN, "OS", f"{system} (Atlas targets Windows)",
        "The core runs cross-platform, but the automation, voice and desktop "
        "extras are Windows-only.",
    )


def check_venv() -> Result:
    in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
    if in_venv:
        return Result(OK, "virtualenv", f"active ({sys.prefix})")
    return Result(
        WARN, "virtualenv", "not active",
        "Install into a virtual environment (scripts/install.ps1 creates .venv) "
        "rather than the system Python.",
    )


CHECKS = [check_python, check_ffmpeg, check_git, check_os, check_venv]


def run(strict: bool = False) -> int:
    print("Atlas dependency check")
    print("=" * 60)
    results = [check() for check in CHECKS]
    width = max(len(r.name) for r in results)
    fails = warns = 0
    for r in results:
        print(f"[{r.status:<4}] {r.name:<{width}}  {r.detail}")
        if r.status != OK:
            print(f"        -> {r.fix}")
            if r.status == FAIL:
                fails += 1
            else:
                warns += 1
    print("=" * 60)

    if fails:
        print(f"{fails} required check(s) failed. Fix the above before first run.")
        return 1
    if warns and strict:
        print(f"{warns} warning(s) with --strict.")
        return 2
    if warns:
        print(f"Ready (with {warns} warning(s) - some features may be unavailable).")
    else:
        print("All checks passed.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Check Atlas system prerequisites.")
    parser.add_argument("--strict", action="store_true", help="fail (exit 2) on warnings too")
    args = parser.parse_args()
    return run(strict=args.strict)


if __name__ == "__main__":
    raise SystemExit(main())

"""Runs every check that a merge needs, several at a time.

uv run python scripts/check.py                 all checks
uv run python scripts/check.py --only tests    one of them
uv run python scripts/check.py --help          this text, without running anything
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
CI = "--ci" in sys.argv
PYTHON = sys.executable


def npm(script: str) -> list[str]:
    return [shutil.which("npm") or "npm", "run", "--silent", script]


def checks() -> dict[str, tuple[list[str], Path]]:
    skip = "not ollama and not speed" if CI else "not ollama"
    workers = str(max(2, min(6, (os.cpu_count() or 4) // 2)))
    found = {
        "format": ([PYTHON, "-m", "ruff", "format", "--check", "."], ROOT),
        "lint": ([PYTHON, "-m", "ruff", "check", "."], ROOT),
        "types": ([PYTHON, "-m", "pyright"], ROOT),
        "private": ([PYTHON, "scripts/check_private.py", *(["--ci"] if CI else [])], ROOT),
        "licenses": ([PYTHON, "scripts/check_licenses.py"], ROOT),
        "tests": ([PYTHON, "-m", "pytest", "-q", "-n", workers, "-m", skip], ROOT),
    }
    if sys.platform != "linux":  # GitHub runs on Linux, where other functions exist
        found["types-linux"] = ([PYTHON, "-m", "pyright", "--pythonplatform", "Linux"], ROOT)
    if (WEB / "package.json").exists():
        found |= {
            f"web-{name}": (npm(name), WEB) for name in ("lint", "typecheck", "test", "check-build")
        }
    return found


def run(name: str, command: list[str], folder: Path) -> tuple[str, int, float, str]:
    start = time.perf_counter()
    result = subprocess.run(
        command, cwd=folder, capture_output=True, encoding="utf-8", errors="replace", check=False
    )
    return name, result.returncode, time.perf_counter() - start, result.stdout + result.stderr


def main() -> int:
    wanted = checks()
    if {"-h", "--help"} & set(sys.argv[1:]):
        print(f"{(__doc__ or '').strip()}\n\nChecks: {', '.join(wanted)}")
        return 0
    if "--only" in sys.argv:
        name = sys.argv[sys.argv.index("--only") + 1]
        wanted = {name: wanted[name]}
    failed = 0
    with ThreadPoolExecutor(max_workers=3) as pool:
        for name, code, seconds, output in pool.map(
            lambda item: run(item[0], *item[1]), wanted.items()
        ):
            print(f"{'ok  ' if code == 0 else 'FAIL'} {name} ({seconds:.0f} s)", flush=True)
            if code:
                failed += 1
                print(output[-6000:])
    print("All checks passed." if not failed else f"{failed} of {len(wanted)} checks failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

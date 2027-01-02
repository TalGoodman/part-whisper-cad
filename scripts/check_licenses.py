"""Checks the license of every dependency and writes THIRD_PARTY_LICENSES.md.

python scripts/check_licenses.py           fail when a license is not allowed or the list is old
python scripts/check_licenses.py --write   write the list again
"""

from __future__ import annotations

import importlib.metadata
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "THIRD_PARTY_LICENSES.md"
FORBIDDEN = re.compile(
    r"(?<!L)(?<!Lesser )\bA?GPL|Affero|(?<!Lesser )General Public License|Proprietary|SSPL|BUSL",
    re.I,
)
# Packages whose own data does not name the license clearly. Each was read by hand in its files.
READ_BY_HAND = {"casadi": "LGPL-3.0-or-later"}
# Fonts that are files of this repository: name and version, license, source, and the license text.
# The font of the interface is a package, so it is in the list of web packages.
FONTS = [
    (
        "Noto Sans Hebrew Regular 3.001, shortened to the Hebrew letters",
        "OFL-1.1",
        "https://github.com/notofonts/notofonts.github.io",
        "src/part_whisper/export/drawing/fonts/OFL.txt",
    )
]
# Only used on Windows, macOS or Linux, so the list must not depend on the computer that writes it.
PLATFORM_ONLY = {
    "pywin32-ctypes", "colorama", "secretstorage", "jeepney", "cryptography", "cffi", "pycparser",
    "backports-tarfile", "uvloop",
}  # fmt: skip


def python_packages() -> dict[str, str]:
    found: dict[str, str] = {}
    for package in importlib.metadata.distributions():
        data = package.metadata
        name = re.sub(r"[-_.]+", "-", data["Name"]).lower()
        if name == "part-whisper":
            continue
        trove = [
            c.split("::")[-1].strip()
            for c in data.get_all("Classifier") or []
            if c.startswith("License ::")
        ]
        first_line = (data.get("License") or "").strip().splitlines()[:1]
        text = READ_BY_HAND.get(name) or data.get("License-Expression") or "; ".join(trove)
        found[name] = text or (first_line[0][:80] if first_line else "unknown")
    return found


def npm_packages(folder: str) -> dict[str, str]:
    lock = ROOT / folder / "package-lock.json"
    packages = json.loads(lock.read_text(encoding="utf-8"))["packages"]
    return {
        path.rsplit("node_modules/", 1)[-1]: str(entry.get("license", "unknown"))
        for path, entry in packages.items()
        if path and not entry.get("link")
    }


def main() -> int:
    groups = {
        "Python": python_packages(),
        "Web": npm_packages("web"),
        "Anonymous feedback service, only for development": npm_packages("feedback/service"),
    }
    bad = [
        f"{name}: {text}"
        for packages in groups.values()
        for name, text in packages.items()
        if text == "unknown" or (FORBIDDEN.search(text) and " OR " not in text)
    ]
    lines = [
        "# Third-party licenses",
        "",
        "Written by `scripts/check_licenses.py`. Each package keeps its own license.",
        "",
    ]
    for title, packages in groups.items():
        rows = {n: t for n, t in packages.items() if n not in PLATFORM_ONLY}
        if rows:
            lines += [f"## {title}", "", "| Package | License |", "| --- | --- |"]
            lines += [
                f"| {name} | {text.replace('|', '/')} |" for name, text in sorted(rows.items())
            ] + [""]
    lines += ["## Fonts in this repository", ""]
    lines += ["| Font | License | Source | License text |", "| --- | --- | --- | --- |"]
    for font, license_, source, license_text in FONTS:
        lines.append(f"| {font} | {license_} | <{source}> | [{license_text}]({license_text}) |")
        if not (ROOT / license_text).is_file():
            bad.append(f"{font}: the license text is missing ({license_text})")
    text = "\n".join([*lines, ""])
    if "--write" in sys.argv:
        TARGET.write_text(text, encoding="utf-8", newline="\n")
    elif TARGET.read_text(encoding="utf-8") != text:
        bad.append(
            "THIRD_PARTY_LICENSES.md is old. Run: uv run python scripts/check_licenses.py --write"
        )
    print("\n".join(bad) or f"All licenses allowed ({sum(map(len, groups.values()))} packages).")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

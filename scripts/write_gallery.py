"""Writes the list and the STL files of the gallery from the example parts.

uv run python scripts/write_gallery.py

Every fact in the list was measured on the finished part or comes from the checks.
"""

from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

GALLERY = Path(__file__).resolve().parents[1] / "docs" / "gallery"
LARGEST_FILE = 2_000_000
"""GitHub shows STL files of this size in 3D without waiting"""


def one_part(example_id: str) -> tuple[dict[str, Any], bytes]:
    """One entry of the list, and its STL file. Runs in a process of its own."""
    from part_whisper.checks import run_checks
    from part_whisper.contracts import CheckSettings
    from part_whisper.export import export_part
    from part_whisper.geometry import build_part, describe
    from part_whisper.server.store import load_examples

    example = load_examples()[example_id]
    part = build_part(example.recipe)
    made = describe(part)
    checks = run_checks(part, CheckSettings(), lambda *_: None)
    bad = [row.asked for row in (*made.rows, *checks.rows) if row.status in {"not_met", "warning"}]
    if bad or not made.ok or made.weight_g is None:
        raise SystemExit(f"{example_id} is not good enough to show: {', '.join(bad)}")
    facts = [
        f"{row.asked}: {row.got}"
        for row in (*made.rows, *checks.rows)
        if row.status == "met" and row.id != "one_solid"
    ]
    entry = {
        "id": example_id,
        "name": example.info.name,
        "description": example.info.description,
        "stl": f"parts/{example_id}.stl",
        "material": example.recipe.requirements.material,
        "weight_g": round(made.weight_g, 1),
        "facts": facts,
    }
    return entry, export_part(part, "stl")


def main() -> None:
    from part_whisper.server.store import load_examples

    folder = GALLERY / "parts"
    folder.mkdir(exist_ok=True)
    path = GALLERY / "parts.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["parts"] = []
    with ProcessPoolExecutor(max_workers=3) as pool:
        for entry, stl in pool.map(one_part, load_examples()):
            if len(stl) > LARGEST_FILE:
                raise SystemExit(f"{entry['id']}: the STL file is too large, {len(stl)} bytes")
            (GALLERY / entry["stl"]).write_bytes(stl)
            data["parts"].append(entry)
            print(f"{entry['id']}: {len(stl) // 1024} KB, {len(entry['facts'])} facts")
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", "utf-8", newline="\n")


if __name__ == "__main__":
    main()

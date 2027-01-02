"""Draws the pictures for docs/FEATURES.md, one per file in docs/features.

    uv run python -m tests.geometry.draw_features

Needs the packages in web/ and its browser.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from part_whisper.contracts import recipe_hash
from part_whisper.geometry import build_part, describe
from part_whisper.recipe.schema import Recipe

ROOT = Path(__file__).parents[2]
FEATURES = ROOT / "docs" / "features"
DRAWN = Path(__file__).with_name("drawn_features.json")
"""The recipe behind each picture, as a short hash, so that a test notices an old picture"""
FRONT_RIGHT = {
    "id": "only_for_the_picture",
    "type": "block",
    "operation": "cut",
    "size": [100, 100, 200],
    "at": [50, -50, -1],
}


def recipes() -> dict[str, str]:
    return {
        file.stem: recipe_hash(Recipe.model_validate_json(file.read_text(encoding="utf-8")))
        for file in sorted(FEATURES.glob("*.json"))
    }


def main() -> None:
    npm = shutil.which("npm")
    assert npm, "npm is needed"
    with tempfile.TemporaryDirectory() as folder:
        for file in sorted(FEATURES.glob("*.json")):
            recipe = Recipe.model_validate_json(file.read_text(encoding="utf-8"))
            if file.stem == "hollow_closed":  # its inside can only be seen when it is cut open
                data = recipe.model_dump()
                data["features"].append(FRONT_RIGHT)
                recipe = Recipe.model_validate(data)
            built = describe(build_part(recipe)).model_dump_json()
            Path(folder, f"{file.stem}.build.json").write_text(built, encoding="utf-8")
        command = [npm, "run", "-s", "pictures", "--", "--input", folder, "--output", folder]
        command += ["--width", "480", "--height", "360"]
        subprocess.run(command, cwd=ROOT / "web", check=True)
        for picture in Path(folder, "pictures").glob("*-main.webp"):
            name = picture.name.replace("-main", "")
            shutil.copyfile(picture, FEATURES / name)
    DRAWN.write_text(json.dumps(recipes(), indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()

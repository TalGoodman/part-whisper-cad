"""Joins the pictures of tools/record.ts to one animation, as .webp or .gif.

uv run python web/tools/make_animation.py web/output/frames docs/visual/partwhisper.webp --width 960
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--width", type=int, default=960)
    options = parser.parse_args()

    pictures: list[Image.Image] = []
    times: list[int] = []
    for frame in json.loads((options.frames / "frames.json").read_text(encoding="utf-8")):
        with Image.open(options.frames / frame["file"]) as picture:
            height = round(picture.height * options.width / picture.width)
            pictures.append(
                picture.convert("RGB").resize((options.width, height), Image.Resampling.LANCZOS)
            )
        times.append(frame["ms"])

    options.target.parent.mkdir(parents=True, exist_ok=True)
    rest = pictures[1:]
    if options.target.suffix == ".webp":
        pictures[0].save(
            options.target,
            save_all=True,
            append_images=rest,
            duration=times,
            loop=0,
            quality=82,
            method=6,
        )
    else:
        pictures[0].save(
            options.target, save_all=True, append_images=rest, duration=times, loop=0, optimize=True
        )
    size = options.target.stat().st_size / 1e6
    print(f"{options.target}: {len(pictures)} pictures, {size:.1f} MB")


if __name__ == "__main__":
    main()

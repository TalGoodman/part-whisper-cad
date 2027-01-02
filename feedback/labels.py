"""Creates the labels that a round needs, once.

    uv run python -m feedback.labels           print which labels are missing
    uv run python -m feedback.labels --apply   create them

Labels that exist already keep their color and description.
"""

from __future__ import annotations

import argparse
import sys

from feedback.github import LABELS, GitHub, GitHubError


def create_missing(github: GitHub, apply: bool) -> list[str]:
    existing = github.label_names()
    missing = [name for name in LABELS if name not in existing]
    if apply:
        for name in missing:
            github.create_label(name)
    return missing


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create the labels of the feedback round.")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--dry-run", action="store_true", help="change nothing (the default)")
    choice.add_argument("--apply", action="store_true", help="create them")
    options = parser.parse_args(arguments)
    try:
        missing = create_missing(GitHub(), options.apply)
    except GitHubError as error:
        print(f"Stopped: {error}")
        return 1
    print(f"{'Created' if options.apply else 'Missing'}: {', '.join(missing) or 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

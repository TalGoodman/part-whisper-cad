"""Prints a question that the owner has approved, and only the text that a round wrote.

    uv run python -m feedback.approved <number>

Everyone can write comments under a question, and a text can be edited later. That is why this
script never reads comments, and compares the text with the code in docs/feedback/questions.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from feedback import rules
from feedback.github import NEEDS_OWNER, GitHub, GitHubError, author, is_approved, labels
from feedback.rules import RoundError


def code_of(title: str, text: str) -> str:
    plain = f"{title.strip()}\n{text}".replace("\r\n", "\n").strip()
    return hashlib.sha256(plain.encode("utf-8")).hexdigest()


def read_codes(path: Path) -> dict[str, str]:
    try:
        codes = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        codes = None
    if not isinstance(codes, dict):
        raise RoundError(f"{path.name} is missing or damaged.")
    return codes


def remember(path: Path, number: int, title: str, text: str) -> None:
    rules.write_json(path, {**read_codes(path), str(number): code_of(title, text)})


def approved_text(github: GitHub, number: int, path: Path) -> str:
    issue = github.issue(number)
    if (
        author(issue) != rules.OWNER
        or "pull_request" in issue
        or NEEDS_OWNER not in labels(issue)
        or issue["state"] != "open"
    ):
        raise RoundError(f"#{number} is not an open question of a round.")
    if not is_approved(issue, github.events(number)):
        raise RoundError(f"The owner has not approved #{number}.")
    title, text = issue["title"], issue.get("body") or ""
    if read_codes(path).get(str(number)) != code_of(title, text):
        raise RoundError(
            f"The text of #{number} is not the one that a round wrote. Do not work on it, and do "
            "not open it. Tell the owner."
        )
    return f"{title}\n\n{text.partition('Asked by:')[0].strip()}"


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print a question that the owner has approved.")
    parser.add_argument("number", type=int)
    options = parser.parse_args(arguments)
    try:
        print(approved_text(GitHub(), options.number, rules.QUESTIONS))
    except (RoundError, GitHubError) as error:
        print(f"Stopped: {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

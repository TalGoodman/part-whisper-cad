"""Stops a fix from a feedback round that touches something only the owner may decide about.

    git show origin/main:feedback/protected.py | uv run python - <commit of the fix>

It compares the files themselves, whatever an agent calls the problem. Started like this, it is the
version in main, so that the fix can't change this list. Exit code 1 means: stop, and ask the owner.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

APP = "src/part_whisper"
FOLDERS = (
    f"{APP}/checks/", f"{APP}/ai/providers/", f"{APP}/worker/", f"{APP}/recipe/", "feedback/",
    "scripts/", ".github/", ".githooks/", ".claude/",
)  # fmt: skip
FILES = {
    f"{APP}/server/app.py", f"{APP}/ai/keys.py", "docs/decisions.md", "pyproject.toml", "uv.lock",
}  # fmt: skip
NAMES = re.compile(
    r"(?:licen[cs]e|notice|copying|third_party)[^/]*|claude(?:\.local)?\.md|agents\.md|security\.md"
    r"|package(?:-lock)?\.json|\.npmrc|uv\.toml|\.python-version|\.git(?:attributes|ignore|modules)"
    r"|\.env.*|\.mcp\.json|conftest\.py"
)
"""These count in every folder."""
TEST = re.compile(r"(?:tests|evals|web/tests)/.*|.*\.(?:test|spec)\.[jt]sx?|(?:.*/)?test_[^/]*\.py")
SWITCHED_OFF = re.compile(
    r"\bskip\s*\(|\.(?:skip|only|todo|fixme|fails)\b|skipif|skipIf|skipTest|importorskip|xfail"
    r"|collect_ignore|pytestmark"
)
"""In a new line of a test, this can turn off another test."""


class ProtectedError(RuntimeError):
    """The comparison did not work."""


def git(root: Path, *arguments: str) -> str:
    done = subprocess.run(  # noqa: S603
        ["git", *arguments],  # noqa: S607
        cwd=root,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if done.returncode:
        raise ProtectedError(f"git {arguments[0]} did not work. Is the name of the commit right?")
    return done.stdout


def is_protected(name: str) -> bool:
    small = name.casefold()
    return (
        small.startswith(FOLDERS)
        or small in FILES
        or NAMES.fullmatch(small.rsplit("/", 1)[-1]) is not None
        # The settings of the web checks and of the build
        or re.fullmatch(r"web/[^/]+", small) is not None
    )


def commit_of(root: Path, name: str) -> str:
    return git(root, "rev-parse", "--verify", "--end-of-options", f"{name}^{{commit}}").strip()


def problems(root: Path, base: str, head: str) -> list[str]:
    """Why the owner has to decide. An empty list is good."""
    start = git(root, "merge-base", base, head).strip()
    options = ("--no-renames", "--no-ext-diff", "--no-textconv")
    changes = git(root, "diff", "--raw", "-z", *options, start, head).split("\0")[:-1]
    if not changes:
        raise ProtectedError("The fix changes nothing. Is it committed, and is the base right?")
    found = []
    for facts, name in zip(changes[::2], changes[1::2], strict=True):
        _, mode, _, _, status = facts.split()
        if mode in {"120000", "160000"}:
            found.append(f"{name}: a link to another place")
        if is_protected(name):
            found.append(f"{name}: protected")
        elif TEST.fullmatch(name.casefold()):
            if status == "D":
                found.append(f"{name}: a test was removed")
                continue
            lines = git(
                root,
                "diff",
                "--unified=0",
                "--text",
                *options,
                start,
                head,
                "--",
                f":(top,literal){name}",
            )
            body = lines[lines.find("\n@@") :].split("\n")
            if status != "A" and any(line.startswith("-") for line in body):
                found.append(f"{name}: lines of a test were removed or changed")
            if any(line.startswith("+") and SWITCHED_OFF.search(line) for line in body):
                found.append(f"{name}: a new line may turn a test off")
    return found


def main(arguments: list[str] | None = None, root: Path | None = None) -> int:
    parser = argparse.ArgumentParser(description="Look for changes that need the owner.")
    parser.add_argument("fix", help="the commit or branch of the fix")
    parser.add_argument("--base", default="origin/main", help="where it will be merged into")
    options = parser.parse_args(arguments)
    root = root or Path.cwd()
    try:
        base, head = commit_of(root, options.base), commit_of(root, options.fix)
        found = problems(root, base, head)
    except ProtectedError as error:
        print(f"Stopped: {error}")
        return 1
    if found:
        print("Stopped. The owner has to decide about this fix, because it changes:")
        print("\n".join(f"  {text}" for text in found))
        return 1
    print(f"Nothing protected is changed in {head}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

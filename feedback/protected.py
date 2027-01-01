"""Stops a fix from a feedback round that touches something only the owner may decide about.

    git show origin/main:feedback/protected.py \\
        | uv run --no-project --no-config python -I -S - <commit of the fix>

It names the few places that a fix may change, and stops for everything else, whatever an agent
calls the problem. Started like this, it is the version in main, and no file of the fix takes part
in the comparison. Exit code 1 means: stop, and ask the owner.
"""

# No import from __future__ and nothing else before this test, because even that reads a file.
import sys

if __name__ == "__main__" and not (sys.flags.isolated and sys.flags.no_site):
    sys.exit("Stopped: start this script with python -I -S, as its first lines say.")

import argparse
import os
import re
import shutil
import subprocess
from pathlib import Path

CODE = re.compile(
    # The shapes, but not which faces carry the load, and not what counts as "met"
    r"src/part_whisper/geometry/(?!(?:areas|rows)\.py)[a-z0-9_]+\.py"
    r"|src/part_whisper/examples/[a-z0-9_]+\.json"
    # The interface, but not results, settings, prices, explanations and the feedback form
    r"|web/src/ui/(?:App|Chat|Header|Sliders|Stage|dialog|icons|menu)\.tsx"
    r"|web/src/view3d/(?:dimensions|mesh|overlay|pictures|props|scene|stl|viewer)\.ts"
    r"|web/src/state/(?:context|recipe|session)\.ts|web/src/units\.ts|web/src/styles\.css"
    r"|README\.md|docs/ARCHITECTURE\.md|docs/gallery/README\.md"
)
WORDS = re.compile(
    r"(?i)warn|danger|caution|safety|strength|stress|feedback|api[ _-]?key|password|secret"
    # What a request may cost, and the question before it
    r"|price|cost|usd|dollar|confirm|limit"
)
"""A changed line with one of these, in a file of CODE, is for the owner too."""
RECORDS = re.compile(
    r"CHANGELOG\.md|ROADMAP\.md|SUMMARY\.md|docs/feedback/LOG\.md"
    r"|docs/agent-reports/[a-zA-Z-]+\.md|docs/(?:agent-reports/screenshots|visual)/[\w.-]+\.(?:png|md)"
)
BUILT = re.compile(
    r"(?:src/part_whisper/web_dist|docs/gallery)/(?:index\.html|assets/[\w.-]+\.(?:js|css|woff2))"
)
BUILT_PARTS = re.compile(r"docs/gallery/(?:parts\.json|parts/[a-z0-9_]+\.stl)")
TESTS = re.compile(
    r"(?:tests|web/tests)/(?:[\w-]+/)*(?!conftest\.|__init__\.)[\w.-]+\.(?:py|tsx?|json|step|stl|png)"
)
PICTURES = re.compile(r"web/tests/e2e/pictures/[\w.-]+\.png")
SWITCHED_OFF = re.compile(
    r"\bskip\s*\(|\.(?:skip|only|todo|fixme|fails)\b|skipif|skipIf|skipTest|importorskip|xfail"
    r"|collect_ignore|pytestmark"
)
"""In a new line of a test, this can turn off another test."""


class ProtectedError(RuntimeError):
    """The comparison did not work."""


def find_git() -> str:
    # Windows would look into the current folder first, and that can be the one of the fix.
    os.environ["NODEFAULTCURRENTDIRECTORYINEXEPATH"] = "1"
    found = shutil.which("git")
    if not found:
        raise ProtectedError("Git was not found.")
    return found


def git(root: Path, *arguments: str) -> str:
    done = subprocess.run(  # noqa: S603
        [find_git(), *arguments],
        cwd=root,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if done.returncode:
        raise ProtectedError(f"git {arguments[0]} did not work. Is the name of the commit right?")
    return done.stdout


def is_open(name: str) -> bool:
    """Whether a fix may change this file without the owner. Everything else is protected."""
    return any(
        place.fullmatch(name) for place in (CODE, RECORDS, BUILT, BUILT_PARTS, TESTS, PICTURES)
    )


def commit_of(root: Path, name: str) -> str:
    return git(root, "rev-parse", "--verify", "--end-of-options", f"{name}^{{commit}}").strip()


DIFF = ("diff", "--no-renames", "--no-ext-diff", "--no-textconv")


def changed_files(root: Path, start: str, head: str) -> list[tuple[str, str, str]]:
    """Name, kind of change, and the new mode of every changed file."""
    changes = git(root, *DIFF, "--raw", "-z", start, head).split("\0")[:-1]
    if not changes:
        raise ProtectedError("The fix changes nothing. Is it committed, and is the base right?")
    found = []
    for facts, name in zip(changes[::2], changes[1::2], strict=True):
        _, mode, _, _, status = facts.split()
        found.append((name, status, mode))
    return found


def changed_lines(root: Path, start: str, head: str, name: str) -> list[str]:
    text = git(root, *DIFF, "--unified=0", "--text", start, head, "--", f":(top,literal){name}")
    lines = text[text.find("\n@@") :].split("\n")
    return [line for line in lines if line.startswith(("+", "-"))]


def problems(root: Path, base: str, head: str) -> list[str]:
    """Why the owner has to decide. An empty list is good."""
    start = git(root, "merge-base", base, head).strip()
    files = changed_files(root, start, head)
    found = []
    for name, status, mode in files:
        if not is_open(name):
            found.append(f"{name}: protected")
        elif mode not in {"100644", "000000"}:
            found.append(f"{name}: a link or a program")
        elif PICTURES.fullmatch(name):
            if status == "D":
                found.append(f"{name}: a test was removed")
        elif TESTS.fullmatch(name):
            if status == "D":
                found.append(f"{name}: a test was removed")
                continue
            lines = changed_lines(root, start, head, name)
            if status != "A" and any(line.startswith("-") for line in lines):
                found.append(f"{name}: lines of a test were removed or changed")
            if any(line.startswith("+") and SWITCHED_OFF.search(line) for line in lines):
                found.append(f"{name}: a new line may turn a test off")
        elif CODE.fullmatch(name):
            words = [WORDS.search(line) for line in changed_lines(root, start, head, name)]
            if said := sorted({word[0].lower() for word in words if word}):
                found.append(f"{name}: a changed line is about {', '.join(said)}")
    names = [name for name, _, _ in files]
    if any(map(BUILT.fullmatch, names)) and not any(name.startswith("web/src/") for name in names):
        found.append("Built files of the interface changed, but not their source")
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
        names = [
            name
            for name, _, _ in changed_files(root, git(root, "merge-base", base, head).strip(), head)
        ]
    except ProtectedError as error:
        print(f"Stopped: {error}")
        return 1
    if found:
        print("Stopped. The owner has to decide about this fix, because it changes:")
        print("\n".join(f"  {text}" for text in found))
        return 1
    print(f"Nothing protected is changed in {head}.")
    if pictures := [name for name in names if PICTURES.fullmatch(name)]:
        print("A reviewer has to look at these pictures:\n  " + "\n  ".join(pictures))
    if any(BUILT.fullmatch(name) or BUILT_PARTS.fullmatch(name) for name in names):
        print("Built files changed. scripts/check.py has to confirm that they match the source.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

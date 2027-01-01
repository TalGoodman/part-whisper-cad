"""Every text that our own code can show has an entry in the catalog.

This reads the source files and compares each fixed piece of text with the English lines of the
catalog. So a new sentence makes this test fail until it is translated. docs/TRANSLATING.md says
how to add one. Texts that no user sees are listed in `not_shown.txt`.
"""

from __future__ import annotations

import ast
import itertools
import re
from collections.abc import Iterator
from pathlib import Path

from part_whisper.i18n.catalog import AMOUNT, catalog

ROOT = Path(__file__).parents[2] / "src" / "part_whisper"
IGNORED = (Path(__file__).parent / "not_shown.txt").read_text(encoding="utf-8").splitlines()
WHOLE_FILES = {line.removeprefix("file: ") for line in IGNORED if line.startswith("file: ")}
NOT_SHOWN = {line for line in IGNORED if line and not line.startswith(("#", "file: "))}
FOR_THE_AI = {"DraftProblem", "RepairProblem", "PlanProblem"}
"""Their texts go back to the AI. The user reads a sentence of `wording.for_user` instead."""
FOR_DEVELOPERS = {"debug", "info", "warning", "error", "exception", "compile", "TypeError",
                  "RuntimeError", "_regex", "search", "match", "sub", "fullmatch", "findall",
                  "finditer", "split"}  # fmt: skip
WORDS = re.compile(r"[A-Za-z]{2,}[,;:]? [A-Za-z“]{2,}")
REGEX = re.compile(r"\\[bwsd]|\(\?|\[\^|\.\*|\{\d|\w\|\w")
CSS = re.compile(r"\{[a-z-]+:\S")
UNIT = re.compile(r"^(?:°|%)?\s?(?:mm²|mm|kg|g|N|MPa|°C)?(?![A-Za-z])")


def _called(node: ast.Call) -> str:
    function = node.func
    return function.attr if isinstance(function, ast.Attribute) else getattr(function, "id", "")


def _texts(tree: ast.Module) -> Iterator[tuple[int, str]]:
    """The fixed pieces of every text in a file, without comments in quotes and regular
    expressions."""
    skipped: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            skipped.add(id(node.value))
        if isinstance(node, ast.Call) and _called(node) in FOR_THE_AI | FOR_DEVELOPERS:
            skipped |= {id(inner) for argument in node.args for inner in ast.walk(argument)}
        if isinstance(node, ast.Call) and _called(node) in {"Gap", "Missing"} and node.args:
            skipped |= {id(inner) for inner in ast.walk(node.args[0])}
        if isinstance(node, ast.Call) and _called(node) == "Field":
            skipped |= {id(inner) for word in node.keywords for inner in ast.walk(word)}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
            continue
        if id(node) not in skipped and not (REGEX.search(node.value) or CSS.search(node.value)):
            for piece in re.split(r"\{\}", node.value):
                yield node.lineno, piece


def _english() -> str:
    """All English lines, with a mark for every placeholder and all words that can stand there."""
    lines: list[str] = []
    for entry in catalog().entries:
        text = re.sub(r"\{[^{}]*\}", "\0", entry.english)
        parts = re.split(r"\[([^\[\]]*\|[^\[\]]*)\]", text)
        choices = [[p] if i % 2 == 0 else p.split("|") for i, p in enumerate(parts)]
        lines += ["".join(words) for words in itertools.product(*choices)]
    return "\n".join(_plain(line) for line in lines)


def _sentences(piece: str) -> Iterator[str]:
    text = re.sub(r"<[^<>]*>?", "|", UNIT.sub("", piece)).replace("\n", " ")
    for sentence in re.split(r"(?<=[.!?:])\s|\|", text):
        yield sentence.strip(" ,.:;")


def _plain(text: str) -> str:
    """Numbers are placeholders in the catalog."""
    return re.sub(AMOUNT, "\0", text)


def missing_texts() -> list[str]:
    known = _english()
    found: list[str] = []
    for file in sorted(ROOT.rglob("*.py")):
        name = file.relative_to(ROOT).as_posix()
        if name in WHOLE_FILES or any(name.startswith(f) for f in WHOLE_FILES if f[-1] == "/"):
            continue
        for line, piece in _texts(ast.parse(file.read_text(encoding="utf-8"))):
            for text in _sentences(piece):
                if WORDS.search(text) and text not in NOT_SHOWN and _plain(text) not in known:
                    found.append(f"{name}:{line}: {text}")
    return found


def test_every_text_of_the_source_is_in_the_catalog() -> None:
    missing = missing_texts()
    assert not missing, (
        "These texts have no translation. Add them to src/part_whisper/i18n/texts/, or to "
        "tests/i18n/not_shown.txt when no user sees them:\n" + "\n".join(missing)
    )

"""Writes a recipe as a CadQuery script.

The script is written by this code from the checked recipe. It runs alone with only CadQuery
installed, and it gives the same solid as the app, because it carries the functions of
geometry/kernel.py that it needs.

Text from the user or from an AI only gets into comments, as one line without control characters.

Owner: geometry.
"""

from __future__ import annotations

import ast
import json
import unicodedata
from functools import lru_cache
from importlib.resources import files
from typing import Any

from part_whisper.built_part import BuiltPart
from part_whisper.export.files import STL_ANGLE, STL_TOLERANCE, plain_name
from part_whisper.geometry.build import TrackedPart
from part_whisper.geometry.calls import Call, calls_for, fill
from part_whisper.recipe.formula import python_name, to_python
from part_whisper.recipe.schema import Recipe

WIDTH = 96
_START = """\
# A part made with PartWhisper, as a CadQuery script.
# It only needs CadQuery: pip install cadquery
# Run it to get a STEP and an STL file, or open it in CQ-editor."""
_UNITS = {"mm": "mm", "deg": "degrees", "count": "count"}


class _Code(str):
    """Text that is already Python source."""

    __slots__ = ()

    def __repr__(self) -> str:
        return str(self)


def script_file(part: BuiltPart) -> bytes:
    tidy = part.plan.tidy if isinstance(part, TrackedPart) else True
    return script_text(part.recipe, tidy).encode("utf-8")


def script_text(recipe: Recipe, tidy: bool = True) -> str:
    calls = calls_for(recipe)
    imports, helpers = _helpers(frozenset(call.method for call in calls))
    name = plain_name(recipe.name).lower()
    blocks = [
        f"{_START}\n#\n# {comment(recipe.name)}\n# {comment(recipe.summary)}",
        imports,
        "# ---- Sizes. Change them here.\n\n" + "\n".join(_sizes(recipe)),
        "# ---- The part, step by step\n\n\n" + _make_part(calls, tidy),
        "# ---- The functions used above",
        helpers,
        _ENDING.format(name=name, tolerance=STL_TOLERANCE, angle=STL_ANGLE),
    ]
    return "\n\n".join(blocks) + "\n"


_ENDING = """
result = make_part()
if "show_object" in globals():
    globals()["show_object"](result)
elif __name__ == "__main__":
    result.exportStep("{name}.step")
    result.exportStl("{name}.stl", {tolerance}, {angle})
    print("Saved {name}.step and {name}.stl")"""


def comment(text: str) -> str:
    """One line for a comment. Nothing in it can end the line or hide text."""
    clean = "".join(" " if unicodedata.category(c)[0] in "CZ" else c for c in text)
    return " ".join(clean.split())


def _sizes(recipe: Recipe) -> list[str]:
    lines = []
    for parameter in recipe.parameters:
        unit = _UNITS[parameter.unit]
        limits = f"{parameter.min:g} to {parameter.max:g}"
        lines.append(
            f"{python_name(parameter.id)} = {_number(parameter.value)}"
            f"  # {comment(parameter.label)}, {unit}, from {limits}"
        )
    return lines


def _number(value: float) -> str:
    return repr(int(value)) if value == int(value) else repr(value)


def _make_part(calls: list[Call], tidy: bool) -> str:
    lines = [
        "def make_part():",
        f"    part = Part({'' if tidy else 'tidy=False'})",
    ]
    for call in calls:
        arguments = fill(call.arguments, lambda formula: _Code(to_python(formula)))
        words = [_text(call.feature)]
        words += [f"{name}={_text(value)}" for name, value in arguments.items()]
        line = f"    part.{call.method}({', '.join(words)})"
        if len(line) > WIDTH:
            line = "\n".join(
                [f"    part.{call.method}(", *(f"        {word}," for word in words), "    )"]
            )
        lines.append(line)
    lines += [
        "    for feature, note in part.notes:",
        '        print(f"{feature}: {note}")',
        "    return part.finish()",
    ]
    return "\n".join(lines)


def _text(value: Any) -> str:
    """Python source of an argument. Plain text is always quoted."""
    if isinstance(value, _Code):
        return str(value)
    if isinstance(value, tuple):
        inside = ", ".join(_text(item) for item in value)
        return f"({inside},)" if len(value) == 1 else f"({inside})"
    if isinstance(value, list):
        return f"[{', '.join(_text(item) for item in value)}]"
    if value is None:
        return "None"
    if isinstance(value, str):
        return json.dumps(value)  # the same as in Python, because it is plain ASCII
    raise TypeError(f"no Python text for {type(value).__name__}")


# --------------------------------------------------------------------------- the helpers


class _Piece:
    """One function, class or constant of the kernel with its source lines."""

    def __init__(self, node: ast.stmt, lines: list[str]) -> None:
        first = node.lineno
        if isinstance(node, ast.FunctionDef | ast.ClassDef) and node.decorator_list:
            first = node.decorator_list[0].lineno
        self.first, self.last = first - 1, node.end_lineno or node.lineno
        self.lines = lines
        self.uses = _names(node)

    @property
    def text(self) -> str:
        return "\n".join(self.lines[self.first : self.last])


def _names(node: ast.AST) -> set[str]:
    found = set()
    for inner in ast.walk(node):
        if isinstance(inner, ast.Name):
            found.add(inner.id)
        elif isinstance(inner, ast.Attribute):
            found.add(inner.attr)
    return found


@lru_cache(maxsize=32)
def _helpers(methods: frozenset[str]) -> tuple[str, str]:
    """The imports and the parts of the kernel that these feature types need."""
    source = files("part_whisper.geometry").joinpath("kernel.py").read_text("utf-8")
    lines = source.splitlines()
    tree = ast.parse(source)
    imports: list[ast.Import | ast.ImportFrom] = []
    pieces: dict[str, _Piece] = {}
    steps: dict[str, _Piece] = {}
    part_class: ast.ClassDef | None = None
    before: _Piece | None = None
    for node in tree.body:
        if isinstance(node, ast.Import | ast.ImportFrom):
            imports.append(node)
        elif isinstance(node, ast.Expr) and before is not None:
            before.last = node.end_lineno or node.lineno  # the text that explains a constant
        elif isinstance(node, ast.ClassDef) and node.name == "Part":
            part_class = node
            steps = {
                item.name: _Piece(item, lines)
                for item in node.body
                if isinstance(item, ast.FunctionDef)
            }
        elif isinstance(node, ast.FunctionDef | ast.ClassDef):
            pieces[node.name] = _Piece(node, lines)
        elif isinstance(node, ast.Assign | ast.AnnAssign):
            target = node.targets[0] if isinstance(node, ast.Assign) else node.target
            if isinstance(target, ast.Name):
                before = pieces[target.id] = _Piece(node, lines)
                continue
        before = None if not isinstance(node, ast.Expr) else before
    if part_class is None:
        raise RuntimeError("the kernel has no Part")

    needed: set[str] = set()
    waiting = {"__init__", "finish", "notes", *methods}
    while waiting:
        name = waiting.pop()
        needed.add(name)
        for group in (pieces, steps):
            if name in group:
                waiting |= group[name].uses - needed

    kept = [piece.text for name, piece in pieces.items() if name in needed]
    head = "\n".join(lines[part_class.lineno - 1 : steps["__init__"].first]).rstrip()
    body = [piece.text for name, piece in steps.items() if name in needed]
    kept.append(head + "\n\n" + "\n\n".join(body))
    return "\n".join(_import_lines(imports, needed)), "\n\n\n".join(kept)


def _import_lines(imports: list[ast.Import | ast.ImportFrom], needed: set[str]) -> list[str]:
    found = []
    for node in imports:
        names = [
            alias
            for alias in node.names
            if (alias.asname or alias.name) in needed or alias.name == "annotations"
        ]
        if names:
            words = ", ".join(a.name + (f" as {a.asname}" if a.asname else "") for a in names)
            start = f"from {node.module} import" if isinstance(node, ast.ImportFrom) else "import"
            found.append(f"{start} {words}")
            if getattr(node, "module", "") == "__future__":
                found.append("")
    return found

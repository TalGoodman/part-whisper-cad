"""JSON schemas for structured output, made from our own models.

The schema of a recipe is long, because it also holds limits, texts and defaults that no provider
enforces. Those are removed here. Our own models check them again afterwards.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from copy import deepcopy
from typing import Any

from pydantic import BaseModel

_DROP = {"title", "description", "default", "discriminator", "minLength", "maxLength"}
_DROP |= {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"}


def slim(
    model: type[BaseModel], features: Collection[str] | None = None, *, answer_all: bool = False
) -> dict[str, Any]:
    """The schema without texts and limits.

    `features` keeps only these feature types. With `answer_all`, no field of the model itself may
    be left out, so the AI has to think about each one.
    """
    schema = model.model_json_schema()
    definitions = schema.pop("$defs", {})

    def clean(node: Any, *, names: bool = False) -> Any:
        """`names` is True inside "properties", where keys are field names."""
        if isinstance(node, list):
            return [clean(item) for item in node]
        if not isinstance(node, dict):
            return node
        if names:
            return {key: clean(value) for key, value in node.items()}
        result: dict[str, Any] = {}
        for key, value in node.items():
            if key in _DROP:
                continue
            if key in {"maxItems", "minItems"} and value > 6:
                continue
            if key == "properties":
                value = {k: value[k] for k in sorted(value, key=lambda k: k != "type")}
                result[key] = clean(value, names=True)
            elif key == "oneOf":
                result["anyOf"] = clean(value)
            else:
                result[key] = clean(value)
        if "anyOf" in result:
            result["anyOf"] = [b for b in result["anyOf"] if _wanted(b, definitions, features)]
        return result

    cleaned = clean(schema)
    used: dict[str, Any] = {}
    waiting = _references(cleaned)
    while waiting:
        name = waiting.pop()
        if name not in used:
            used[name] = clean(definitions[name])
            waiting |= _references(used[name])
    for node in [cleaned, *used.values()]:
        _require_type(node)
    if answer_all:
        cleaned["required"] = list(cleaned["properties"])
    return cleaned | ({"$defs": dict(sorted(used.items()))} if used else {})


def _wanted(
    branch: dict[str, Any], definitions: dict[str, Any], features: Collection[str] | None
) -> bool:
    if features is None or "$ref" not in branch:
        return True
    kind = definitions[branch["$ref"].rsplit("/", 1)[1]]["properties"].get("type", {}).get("const")
    return kind is None or kind in features


def _references(node: Any) -> set[str]:
    if isinstance(node, list):
        return set().union(*(_references(item) for item in node))
    if not isinstance(node, dict):
        return set()
    found = set().union(*(_references(value) for value in node.values()))
    if isinstance(node.get("$ref"), str):
        found.add(node["$ref"].rsplit("/", 1)[1])
    return found


def _require_type(node: dict[str, Any]) -> None:
    """The fields that tell the kinds apart have a default in our models, but are needed here."""
    properties = node.get("properties", {})
    required = [n for n in ("type", "kind", "op") if "const" in properties.get(n, {})]
    if properties.get("type", {}).get("const") in {"hole", "slot", "pocket", "boss"}:
        # Without this, small models leave the positions out and all holes sit in the centre.
        required.append("at")
    if required:
        node["required"] = [*required, *(n for n in node.get("required", []) if n not in required)]


def strict(schema: dict[str, Any]) -> dict[str, Any]:
    """For providers that want every field: optional fields become required and may be null.

    Patterns and list lengths are removed too, because not every provider accepts them.
    """
    schema = deepcopy(schema)

    def walk(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item)
            return
        if not isinstance(node, dict):
            return
        for key in ("pattern", "minItems", "maxItems"):
            node.pop(key, None)
        properties = node.get("properties")
        if isinstance(properties, dict):
            required = set(node.get("required", []))
            for name, value in properties.items():
                walk(value)
                if name not in required:
                    properties[name] = _or_null(value)
            node["required"] = list(properties)
            node["additionalProperties"] = False
        for key in ("items", "anyOf", "$defs"):
            if key == "$defs":
                walk(list(node.get(key, {}).values()))
            elif key in node:
                walk(node[key])

    walk(schema)
    return schema


def _or_null(node: dict[str, Any]) -> dict[str, Any]:
    null = {"type": "null"}
    if "anyOf" in node:
        return node if null in node["anyOf"] else {"anyOf": [*node["anyOf"], null]}
    return {"anyOf": [node, null]}


def without_nulls(data: Any) -> Any:
    """Remove the nulls that `strict` asked for, so that the usual values apply."""
    if isinstance(data, dict):
        return {key: without_nulls(value) for key, value in data.items() if value is not None}
    if isinstance(data, list):
        return [without_nulls(item) for item in data]
    return data


_UNITS = {
    "": "mm",
    "millimeter": "mm",
    "millimeters": "mm",
    "centimeter": "cm",
    "centimeters": "cm",
    "inch": "in",
    "inches": "in",
    '"': "in",
    "degree": "deg",
    "degrees": "deg",
    "°": "deg",
    "pcs": "count",
}


def without_slips(data: Any) -> Any:
    """Repair small slips of answers that were made without a schema.

    Only where the meaning is clear: another word for a unit, "none" for no screw, and a parameter
    that holds a word instead of a number. Everything else goes back to the AI as an error.
    """
    if isinstance(data, list):
        return [without_slips(item) for item in data]
    if not isinstance(data, dict):
        return data
    result = {key: without_slips(item) for key, item in data.items()}
    unit = result.get("unit")
    if isinstance(unit, str):
        result["unit"] = _UNITS.get(unit.strip().casefold(), unit)
    screw = result.get("for_screw")
    if isinstance(screw, str) and not re.fullmatch(r"M\d+(\.\d)?", screw):
        del result["for_screw"]
    parameters = result.get("parameters")
    if isinstance(parameters, list):
        result["parameters"] = [p for p in parameters if not _holds_a_word(p)]
    return result


def _holds_a_word(parameter: Any) -> bool:
    value = parameter.get("value") if isinstance(parameter, dict) else None
    return isinstance(value, str) and not re.fullmatch(r"-?\d+(\.\d+)?", value.strip())

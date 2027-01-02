"""Does our own design understand every word of the text? And is every wish in the finished part?

A usual design is quick and good, but it can only do what it knows. So it is used only when every
meaningful word of the text has a place in it. Anything else goes to the AI, and wishes that are
still missing in the end are named in the chat.
"""

from __future__ import annotations

import json
import re
from importlib import resources
from typing import Any

from part_whisper.ai import said
from part_whisper.ai.draft import Missing
from part_whisper.ai.facts import (
    SUPPORT_WISH,
    Shape,
    Understanding,
)
from part_whisper.ai.fastening import bites, too_thick, without_negations
from part_whisper.ai.layout import lay_out
from part_whisper.ai.scan import look_along
from part_whisper.ai.wording import plain_name
from part_whisper.contracts import BuildResult
from part_whisper.recipe.schema import Boss, Hole, LoadRequirement, Recipe

_TEXTS: dict[str, Any] = json.loads(
    (resources.files("part_whisper") / "ai" / "words.json").read_text(encoding="utf-8")
)
"""Word lists in three languages, and patterns made of them"""


def _regex(name: str) -> re.Pattern[str]:
    return re.compile(_TEXTS[name], re.IGNORECASE)


ABOUT_WEIGHT = frozenset(_TEXTS["about_weight"].split())
"""A wish with only these words is about weight and nothing else"""
LESS_WEIGHT = _regex("less_weight")

NO_RIM, NO_HOLES = _regex("no_rim"), _regex("no_holes")
MIDDLE_HOLE = _regex("middle_hole")
WITH_HANDLE, WITH_FEET = _regex("handle"), _regex("feet")

# --------------------------------------------------------------------------- square things

_SQUARE = _regex("square")
_ONE_SIDE = re.compile(r"\bsquared?\b|quadrat|vierkant|מרובע|ריבוע", re.IGNORECASE)


def is_square(text: str) -> bool:
    """Anything with four corners, where a round design would be wrong."""
    return bool(_SQUARE.search(text))


def has_equal_sides(text: str) -> bool:
    return bool(_ONE_SIDE.search(text))


# --------------------------------------------------------------------------- every word

_FILL = frozenset(_TEXTS["fill"].split())
"""Words that ask for nothing that a design could miss"""
_THINGS, _DINGE, _KINDS = _TEXTS["things"], _TEXTS["dinge"], _TEXTS["kinds"]
_OWN_WORDS: dict[Shape, str] = _TEXTS["own"]
"""What the design of each shape really has or does"""
_DANGEROUS = _regex("unusual")
_PLURAL = re.compile(rf"(?:{_THINGS}|{_KINDS}|{_DINGE})(?:'s)?", re.IGNORECASE)
_COMPOUND = re.compile(
    rf"(?:{_DINGE})(?:s|en|n|er|e)?(?:{_DINGE})?(?:s|en|n|er|e)?(?:{_KINDS}|{_DINGE})",
    re.IGNORECASE,
)
_HEBREW = re.compile(
    rf"(?:ו?[בהלמכש]{{0,2}})(?:{_TEXTS['hebrew_kinds']}|{_TEXTS['hebrew_things']})", re.IGNORECASE
)

_PRINTED = re.compile(r"\b3[- ]?D(?=[- ]?(?:print|druck|gedruckt))", re.IGNORECASE)
_NO = _regex("no")
_OBJECT = _regex("object")
_WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?")
_AMOUNT = re.compile(r"(?<![\w.,/])(?:\d+[ -])?\d+/\d+|[-±]?\d+(?:[.,]\d+)*", re.IGNORECASE)
_AFTER_A_NUMBER = _regex("after_a_number")


def words_left(facts: Understanding, text: str) -> list[str]:
    """Words and numbers of the text that our own design for this shape does not understand."""
    if found := _DANGEROUS.search(text):
        return [found[0]]
    rest = re.sub(
        rf"(?<![^\W_])(?:{said.SCREWS})(?:[- ]?holes?)?",
        " screws ",
        without_negations(_PRINTED.sub(" ", text)),
        flags=re.IGNORECASE,
    )
    for size in said.screw_sizes(text):
        rest = rest.replace(size.name, " ")
    rest = SUPPORT_WISH.sub(" ", rest)
    for weight in said.weights(text):
        rest = rest.replace(weight.quote, " ")
    own = _OWN_WORDS.get(facts.shape, "")
    if own:
        rest = re.sub(rf"(?<![^\W_])(?:{own})(?![^\W_])", " ", rest, flags=re.IGNORECASE)
    if found := _NO.search(rest):
        return [" ".join(rest[found.start() :].split()[:3])]
    left = [*_numbers_left(facts, text), *_additions(rest)]
    rest = _OBJECT.sub(" ", rest)
    rest = _AMOUNT.sub("\0", rest)
    rest = re.sub(rf"\0(?:{_AFTER_A_NUMBER.pattern})", " ", rest, flags=re.IGNORECASE)
    for word in _WORD.findall(rest):
        plain = word.lower()
        known = (
            plain in _FILL
            or said.names_number(plain)
            or _PLURAL.fullmatch(plain)
            or _COMPOUND.fullmatch(plain)
            or _HEBREW.fullmatch(plain)
            or (plain[0] in "ולבה" and plain[1:] in _FILL)
        )
        if not known:
            left.append(word)
    return left


_PLAIN_BRACKET = frozenset(_TEXTS["plain_bracket"].split())
_BRACKET_PHRASES = _regex("plain_bracket_phrases")


_HOW_MUCH = re.compile(
    r"(?:^|(?<=\. ))(?:light|medium|heavy|leicht|mittel|schwer|קל|בינוני|כבד)\W{1,3}"
    r"(?:(?:up to|about|bis|עד)\W)?$",
    re.IGNORECASE,
)
_LONGEST_START = 30
"""More characters than these words have"""


def _without_how_much(text: str) -> str:
    """Without the first words of an answer to "How much should it hold?", such as "Heavy, 20 kg".
    Anywhere else, "light" can be a wish of its own or a lamp."""
    for weight in said.weights(text):
        begin = max(0, weight.start - _LONGEST_START)
        before = _HOW_MUCH.search(text[begin : weight.start])
        if (
            before
            and (begin == 0 or before.start())
            and re.match(r"\s*(?:[.!]|$)", text[weight.end :])
        ):
            return text[: begin + before.start()] + text[weight.start :]
    return text


def more_than_a_bracket(text: str) -> list[str]:
    """Every word that says more than "a bracket of this size that holds so much". For a bracket,
    small words such as "over" or "side" decide about the shape. So here all words must be known."""
    rest = SUPPORT_WISH.sub(" ", _PRINTED.sub(" ", _without_how_much(text)))
    rest = _BRACKET_PHRASES.sub(" ", rest)
    for size in said.screw_sizes(text):
        rest = rest.replace(size.name, " ")
    rest = re.sub(rf"(?:{_AMOUNT.pattern})(?:{_AFTER_A_NUMBER.pattern})?", " ", rest, flags=re.I)
    words = (word.lower() for word in _WORD.findall(rest))
    return [w for w in words if w not in _PLAIN_BRACKET and not said.names_number(w)]


_ADDED, _ALSO, _STOP = _regex("added"), _regex("also"), _regex("stop")
_KIND = re.compile(rf"(?:{_KINDS})|[בהלמכשו]{{0,2}}(?:{_TEXTS['hebrew_kinds']})", re.IGNORECASE)


_NEAR = 150
"""So many characters after "with" can still belong to it, about 20 words"""


def _additions(rest: str) -> list[str]:
    """ "A cup with a handle": both are things that we know, but the design has no handle."""
    found: list[str] = []
    for words, alone in ((_ADDED, False), (_ALSO, True)):
        read = 0
        for match in words.finditer(rest):
            # Every word is read only once, however many joining words stand before it.
            start = max(read, match.end())
            near = rest[start : match.end() + _NEAR]
            stop = _STOP.search(near)
            near = near[: stop.start()] if stop else near
            read = start + len(near)
            for word in _WORD.findall(near):
                thing = _PLURAL.fullmatch(word) or _HEBREW.fullmatch(word)
                if _KIND.fullmatch(word) or (thing and not alone):
                    found.append(word)
    return [word for word in found if word.lower() not in {"screw", "screws"}]


def _numbers_left(facts: Understanding, text: str) -> list[str]:
    """Numbers without a unit that are neither a size in a list nor the count of something."""
    lists = [*(said.size_list(text) or ()), *(said.area(text) or ())]
    if three := said.triple(text):
        lists += three.sizes
    known = {round(value, 3) for value in lists} | {1.0}
    known |= {round(size.value, 3) for size in facts.sizes}
    known |= {float(group.count) for group in said.screw_groups(text)}
    if facts.shape in {"rack", "hook"}:
        known.add(float(said.count_things(text) or 1))
    if facts.shape == "bracket":
        known |= {2.0, 90.0}
    if facts.shape == "box" and WITH_FEET.search(text):
        known.add(4.0)
    if facts.max_size:
        known |= {facts.max_size.x, facts.max_size.y, facts.max_size.z}
    return [
        f"{mention.value:g}"
        for mention in said.mentions(_PRINTED.sub(" ", text))
        if mention.unit is None and mention.measure is None and round(mention.value, 3) not in known
    ]


# --------------------------------------------------------------------------- wishes in the part

_WISHES: list[tuple[str, str, str]] = [(n, w, d) for n, w, d in _TEXTS["wishes"]]
"""A wish: its name for the user, the words that ask for it, and the names of features that do it"""
_NO_BOTTOM = _regex("no_bottom")
_CEILING = _regex("ceiling")
_THING_OF = _regex("thing_of")


def _asks(words: str, text: str) -> bool:
    """A wish for the part itself: not "for a handle" and not "without feet"."""
    for match in re.finditer(words, text, re.IGNORECASE):
        before = text[max(0, match.start() - 40) : match.start()]
        if _NO.search(before[-25:]) or _THING_OF.search(before):
            continue
        if said.belongs_to_thing(text[: match.start()]):
            continue
        return True
    return False


def left_out(
    recipe: Recipe, facts: Understanding, text: str, built: BuildResult | None
) -> list[Missing]:
    """Wishes in the text that the part does not have. Those that an AI can add say how."""
    names = " ".join(f"{f.id} {f.type}" for f in recipe.features)
    names += " " + " ".join(p.label for p in recipe.parameters)
    names = names.lower().replace("_", " ").replace("linear pattern", "")
    missing: list[Missing] = []
    own = {"handle": "a handle", "knob": "a handle", "foot": "feet"}.get(facts.shape)
    for name, words, done in _WISHES:
        if name == own or not _asks(words, text):
            continue
        itself = re.split(r"\b(?:with|that|for|has)\b|[:,.]", facts.task, maxsplit=1)[0]
        if name == "a handle" and re.search(words, itself, re.IGNORECASE):
            continue  # the part itself is the handle: "a hexagonal key handle"
        if not re.search(done.replace("_", " "), names, re.IGNORECASE):
            hint = f"the user also wants {name}. Add a feature for it, with its name in the id"
            missing.append(Missing("" if done == "$^" else hint, name))
    if _NO_BOTTOM.search(text) and built is not None and _closed(built):
        hint = "the user wants no bottom: the part must be open from end to end"
        missing.append(Missing(hint, "open at the bottom"))
    bodies = [f.type for f in recipe.features if getattr(f, "operation", "") == "add"]
    if _wants_square(facts, text) and "cylinder" in bodies and "block" not in bodies:
        hint = "the user wants four corners, the part is round. Use a block and a hollow or pocket"
        missing.append(Missing(hint, "a square shape (the part is round)"))
    if facts.shape == "hook" and _CEILING.search(text):
        missing.append(Missing("", "made for the ceiling (please check how it is fixed)"))
    missing += _too_few(recipe, facts, text)
    missing += _too_many(text, built)
    for name in too_thick(text):
        missing.append(Missing("", f"holes for {name} screws (the largest size is M10)"))
    holes = [f for f in recipe.features if isinstance(f, Hole) and f.for_screw]
    if bites(text) and holes and all(f.depth == "through" for f in holes):
        wide = "the holes go through the part, so they are wide enough for the whole screw"
        missing.append(Missing("", f"screws that hold in the plastic ({wide})"))
    return missing + weights_left_out(text, recipe.requirements.load)


HALF_A_WEIGHT = "the weight with “and a half” (please write it as one number, such as 2.5 kg)"


def weights_left_out(text: str, load: LoadRequirement | None) -> list[Missing]:
    """Each weight of the text is the load of the check, or stands in the answer. So a weight that
    PartWhisper reads in another way than the user never goes lost without a word."""
    found = [Missing("", own)] if (own := own_weight_left_out(text, load)) else []
    weights = said.weights(text)
    if weights and load is None and not own:
        found.append(Missing("", f"a check with {weights[0]} (PartWhisper found no load in it)"))
    elif load is None and said.has_half_a_weight(text):
        found.append(Missing("", HALF_A_WEIGHT))
    return found


def own_weight_left_out(text: str, load: LoadRequirement | None) -> str:
    """What the part itself may weigh. PartWhisper shows the weight and checks no limit."""
    if limit := said.own_weight(text):
        return f"the weight limit of {limit} (the table shows the weight)"
    checked = (load.force_n or (load.mass_kg or 0) * said.GRAVITY) if load else 0.0
    found = said.weights(text)
    others = sum(weight.newtons for weight in found if abs(weight.newtons - checked) > 0.05)
    if abs(others - checked) < 0.05:
        return ""  # the answer to the question was "8 kg in all"
    for weight in found:
        if said.who_weighs(text, weight.start) == "open" and abs(weight.newtons - checked) > 0.05:
            rest = "" if load else ", so no load is checked"
            return f"the weight of {weight} (taken for the part itself{rest})"
    return ""


_WITH = re.compile(
    r"\b(?:with|plus|including)\s+(?:an? |the |its |some |\d+ |two |three |four |five |six )?"
    r"((?:(?!(?:for|of|in|on|at|that|which|so|to|and|or|from|with|as|is|are"
    r"|an?|one|two|three|four|five|six)\b)"
    r"[a-z]+(?![a-z\d])[ -]?){1,4})",
    re.IGNORECASE,
)
_PLAIN_ENGLISH = re.compile(r"[\x00-\x7f°²³½¼¾”“’″×±–-]*")
_OTHER_WORDS = re.compile(r"\b(?:mit|ein|eine|einen|für|und|der|die|das)\b", re.IGNORECASE)
_SAID_ELSEWHERE = re.compile(
    r"screw|bolt|hole|thread|dimension|measure"
    r"|width|height|depth|length|diameter|radius|thick|size|side|wall|room"
    r"|edge|corner|shape|space|load|weight|support|material|plastic|metal|steel|alumin",
    re.IGNORECASE,
)


def _wants_square(facts: Understanding, text: str) -> bool:
    return is_square(text) and facts.shape in {"cap", "lid", "plug", "cup", "box", "block", "plate"}


def unsure(recipe: Recipe, facts: Understanding, text: str) -> list[str]:
    """ "With a rubber strip": an extra of which no name in the part tells anything. Our own rules
    don't know such a word, so the user hears that it needs a look."""
    english = _PLAIN_ENGLISH.fullmatch(text) and not _OTHER_WORDS.search(text)
    names = " ".join(
        [recipe.summary, *(f"{f.id} {f.type}" for f in recipe.features)]
        + [f"{p.id} {p.label}" for p in recipe.parameters]
    ).lower()
    found: list[str] = []
    for match in _WITH.finditer(text if english else facts.task):
        words = match[1].strip(" -").split()
        head = words[-1].lower()
        ours = any(re.search(wish, match[1], re.IGNORECASE) for _, wish, _ in _WISHES)
        known = _SAID_ELSEWHERE.search(match[1]) or ours or head in _FILL
        if not known and head[: max(3, len(head) - 2)] not in names:
            found.append(plain_name(" ".join(words)))
    return list(dict.fromkeys(filter(None, found)))[:4]


def _closed(built: BuildResult) -> bool:
    ends = look_along(built, 2)
    return ends is not None and ends.open == 0


def _too_few(recipe: Recipe, facts: Understanding, text: str) -> list[Missing]:
    """ "Cup for 60 pens" and "rail with 30 hooks": the number must be there."""
    layout = lay_out(recipe)
    if facts.shape == "rack" and (count := said.count_things(text)):
        places = [
            layout.copies.get(f.id, 1)
            for f in recipe.features
            if (isinstance(f, Hole) and f.for_screw is None) or f.type in {"pocket", "slot"}
        ]
        most = max(places, default=0)
        if count > max(most, sum(places)):
            hint = f"the user wants {count} places, the part has {most}. Make {count} of them"
            return [Missing(hint, f"{count} places (there {'is' if most == 1 else 'are'} {most})")]
    if count := said.count_before(text, HOOKS):
        arms = [
            layout.copies.get(f.id, 1)
            for f in recipe.features
            if re.search(r"hook|arm|peg|tip", f.id) and not isinstance(f, Hole | Boss)
        ]
        most = max([*arms, len([a for a in arms if a == 1]) if len(arms) > 2 else 0], default=1)
        if count > most:
            hint = f"the user wants {count} hooks, the part has {most}. Use a linear_pattern"
            return [Missing(hint, f"{count} hooks (there {'is' if most == 1 else 'are'} {most})")]
    return []


_SIZED_HOLES = re.compile(
    rf"\b(?P<count>\d{{1,2}}|[^\W\d_]+) (?P<size>{said.NUMBER}) ?mm[ -]"
    r"(?:[a-z]+ ){0,2}?(?:holes|löcher)\b"
    rf"|\b(?P<count2>\d{{1,2}}|[^\W\d_]+) (?:[a-z]+ ){{0,2}}?(?:holes|löcher) (?:of|with|von|mit) "
    rf"(?P<size2>{said.NUMBER}) ?mm",
    re.IGNORECASE,
)
_SEVERAL_WALLS = re.compile(r"\bboth\b|\beach\b|\bevery\b|\ball\b|\bje\b|\bbeide", re.IGNORECASE)


def holes_in_all(text: str) -> dict[float, float]:
    """How many holes of each width the text wants, in all its places together."""
    wanted: dict[float, float] = {}
    for match in _SIZED_HOLES.finditer(text):
        count = said.number_in(match["count"] or match["count2"]) or 0
        size = float((match["size"] or match["size2"]).replace(",", "."))
        count *= said.rows_before(text, match.start())
        count *= said.on_sides(text, match.end(), match.start())
        more = said.more_of_them(text, int(count), match.end())
        # "Two 5 mm holes at the top and two 5 mm holes at the bottom" names both with their size.
        if count:
            wanted[size] = max(wanted.get(size, 0) + count, count + more)
    return wanted


def _too_many(text: str, built: BuildResult | None) -> list[Missing]:
    """ "Six 17 mm holes in the upper shelf" and twelve in the part: they go through the floor, too.
    The count comes from the finished solid."""
    if built is None or built.measurements is None or _SEVERAL_WALLS.search(text):
        return []
    found = []
    for size, count in holes_in_all(text).items():
        there = sum(0 <= hole.diameter - size < 0.6 for hole in built.measurements.holes)
        if 1 < count < there:
            hint = (f"the user wants {count:g} holes of {size:g} mm, the part has {there}. Let "
                    "them end with the piece that they belong to")  # fmt: skip
            found.append(Missing(hint, f"{count:g} holes of {size:g} mm (there are {there})"))
    return found


HOOKS = r"(?:[^\W\d_]+ )?(?:hooks?\b|haken\b|ווים|קולבים)"

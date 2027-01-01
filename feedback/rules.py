"""The fixed rules of a feedback round: limits, names, formats and the cleaning of texts.

Every text from a user is data. Nothing in this file acts on GitHub or on the service.
"""

from __future__ import annotations

import html
import json
import re
import shutil
import unicodedata
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
)
from scripts import check_private

ROOT = Path(__file__).resolve().parents[1]
INBOX = ROOT / "feedback" / "inbox"
"""Original texts. Only the agent feedback-manager reads them."""
ROUND = ROOT / "feedback" / "round"
"""Working files of the current round, without original texts."""
GUARDS = {"feedback-manager": "guard", "product-decider": "guard-decider"}
"""The folders in ROUND with the records of feedback/guard.py"""
REPLIES = ROOT / ".github" / "feedback-replies"
ROADMAP = ROOT / "ROADMAP.md"
LOG = ROOT / "docs" / "feedback" / "LOG.md"
QUESTIONS = ROOT / "docs" / "feedback" / "questions.json"
"""A code for the text of every question to the owner, to notice a later change"""

OWNER = "TalGoodman"
REPOSITORY = "TalGoodman/part-whisper-cad"

MAX_TEXT = 2000
MAX_RAW = 5 * MAX_TEXT
"""A longer message is cut before it is cleaned. HTML may take up the rest."""
MAX_ITEMS = 50
MAX_COPIES = 200
MAX_FIXES = 3
MAX_QUESTIONS = 5
SURE = 0.9
"""Below this, nothing counts as spam or abuse, and nothing is closed or deleted."""

Kind = Literal["problem", "idea", "question", "praise", "spam", "abuse", "unclear"]
Area = Literal[
    "chat", "sliders", "view", "geometry", "strength", "printing", "export", "install", "speed",
    "documents", "feedback", "other",
]  # fmt: skip
Severity = Literal["none", "low", "medium", "high"]
Choice = Literal["fix_now", "ask_owner", "roadmap", "answer_only", "no_action"]

OWNER_AREAS = {"strength", "feedback"}
"""Changes here always need the owner: limits and warnings about strength, and this system."""


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


Summary = Annotated[str, StringConstraints(min_length=3, max_length=200)]


class Judgement(Strict):
    kind: Kind
    area: Area
    severity: Severity
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    summary: Summary


class Item(Judgement):
    """What feedback-manager says about one message."""

    id: str
    duplicate_of: str | None


class Group(Judgement):
    """Messages about the same thing, and the conclusion for them."""

    id: Annotated[str, StringConstraints(pattern=r"^g[0-9]{1,2}$")]
    items: list[str] = Field(min_length=1, max_length=MAX_ITEMS)


class OwnerQuestion(Strict):
    title: Annotated[str, StringConstraints(min_length=5, max_length=80)]
    text: Annotated[str, StringConstraints(min_length=10, max_length=400)]
    recommendation: Annotated[str, StringConstraints(min_length=3, max_length=200)]


class Decision(Strict):
    """What product-decider says about one group."""

    group: str
    decision: Choice
    reason: Summary
    question: OwnerQuestion | None = None


class Decisions(Strict):
    decisions: list[Decision] = Field(max_length=MAX_ITEMS)


class Source(Strict):
    """Where one message came from. It holds no text."""

    source: Literal["github", "anonymous"]
    ref: str
    """Issue number, or the id of an anonymous message"""
    fingerprint: str = ""
    """Of the title and text of an issue, to notice a later change"""


class Entry(Source):
    id: str
    version: str
    with_recipe: bool = False
    copies: list[Source] = Field(default_factory=list)


class Asked(Strict):
    """An earlier question to the owner."""

    number: int
    title: str
    open: bool
    approved: bool


class Manifest(Strict):
    day: str
    collected: AwareDatetime
    """Records of the guard from before this moment belong to another round."""
    files: list[str]
    """The files in feedback/inbox/ that feedback-manager has to read"""
    items: list[Entry]
    empty: list[Source]
    """Messages without content"""
    asked: list[Asked]
    planned: list[int]
    """Open issues with a fix that an earlier round has planned"""


class CheckedItem(Item):
    source: Literal["github", "anonymous"]
    version: str
    with_recipe: bool
    copies: int


class Checked(Strict):
    """The only view of the messages that anyone but feedback-manager gets."""

    day: str
    time: AwareDatetime
    """Records of product-decider from before this moment don't count."""
    items: list[CheckedItem]
    groups: list[Group]
    rejected: list[str]
    asked: list[Asked]
    planned: list[int]
    """Open issues with a fix that an earlier round has planned"""
    blocked: int | None
    """How many calls of feedback-manager the guard blocked. None if nobody checked that the guard
    ran. Such a file is only for trials, and feedback.act refuses it."""


class GuardRecord(Strict):
    """What feedback/guard.py writes for one call."""

    time: AwareDatetime
    allowed: (
        Annotated[str, StringConstraints(pattern=r"^((items-[0-9]{2}|checked)\.json|repo)$")] | None
    )


class RoundError(RuntimeError):
    """The round can't go on. The message never holds a text from a user or an agent."""


# Cleaning

LINK = re.compile(r"(?i)\b(?:[a-z][a-z0-9+.-]*://|www\.)\S+|\bmailto:\S+")
DOMAIN = re.compile(
    r"(?i)\b(?:[a-z0-9-]+\.)+(?:com|net|org|io|dev|app|ai|co|ru|cn|info|biz|xyz|top|shop|site|online|"
    r"link|me|tv|gg|ly|de|il|uk|eu|us)\b(?:/\S*)?"
)
ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
MARKDOWN_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
CODE = re.compile(r"```.*?(?:```|$)|`[^`]*`|\$\([^)]*\)", re.S)
COMMAND = re.compile(
    r"(?i)\b(?:gh\s+(?:pr|issue|api|repo|auth|release|secret|workflow)(?:\s+[a-z]+)?|"
    r"git\s+(?:push|commit|merge|reset|clone|checkout|config|rebase)|rm\s+-\w+|sudo\s+\S+|"
    r"(?:curl|wget)\s+\S+|(?:npx|uvx)\s+\S+|powershell\s+\S+)(?:\s+-{1,2}[\w-]+)*"
)
MENTION = re.compile(r"(?<!\w)[@#](?=\w)")
COMMENT = re.compile(r"<!--.*?(?:-->|$)", re.S)
HIDDEN = re.compile(r"(?i)<(script|style|template)\b")
TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9-]*(?:\s[^<>]*)?/?>")


def visible(text: str) -> str:
    """Without control characters and without invisible ones, which can hide instructions."""
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    return "".join(
        letter
        for letter in text
        if letter in "\n\t" or unicodedata.category(letter) not in {"Cc", "Cf", "Cs", "Co"}
    )


def without_hidden(text: str) -> str:
    """Without scripts and styles. An opening tag without an end stays, and is searched only once,
    so that a text full of them costs no time."""
    kept, at, never_closed = [], 0, set()
    for opening in HIDDEN.finditer(text):
        name = opening[1].lower()
        if opening.start() < at or name in never_closed:
            continue
        end = re.compile(rf"(?i)</{name}\s*>").search(text, opening.end())
        if end:
            kept.append(text[at : opening.start()])
            at = end.end()
        else:
            never_closed.add(name)
    return "".join([*kept, text[at:]])


def without_html(text: str) -> str:
    for _ in range(3):
        before = text
        text = TAG.sub("", without_hidden(COMMENT.sub("", html.unescape(text))))
        if text == before:
            break
    return text


def clean_original(text: str) -> str:
    """A message for feedback-manager: no HTML, nothing invisible, at most 2,000 characters."""
    # Cut first too, so that a huge text can't keep the patterns busy.
    text = visible(without_html(visible(text[:MAX_RAW])))
    return re.sub(r"\n{3,}", "\n\n", text).strip()[:MAX_TEXT].rstrip()


def without_links_and_code(text: str) -> str:
    text = without_html(visible(text))
    text = MARKDOWN_LINK.sub(r"\1", CODE.sub("", text))
    for pattern in (ADDRESS, LINK, DOMAIN, COMMAND):
        text = pattern.sub("(removed)", text)
    return text


def clean_summary(text: str) -> str:
    """A sentence of an agent in one line, without links, addresses, code, commands and mentions."""
    text = without_links_and_code(text)
    text = re.sub(r"[`*_<>|\[\]\\]", lambda found: {"[": "(", "]": ")"}.get(found[0], ""), text)
    return " ".join(MENTION.sub("", text).split())


def has_content(text: str) -> bool:
    """False only for texts that nobody could use: no letter and no digit, a single Latin letter,
    or the same letter again and again. In Chinese, for example, two letters can say it all."""
    letters = [letter.casefold() for letter in text if letter.isalnum()]
    if len(letters) < 3:
        return bool(letters) and (len(letters) > 1 or not letters[0].isascii())
    return len(set(letters)) > 1


def says_something(summary: str) -> bool:
    """A summary is in English, so it needs a few letters."""
    summary = summary.replace("(removed)", "")
    return has_content(summary) and sum(letter.isalpha() for letter in summary) >= 3


def same(text: str) -> str:
    """Equal for exact copies, whatever their spaces and capital letters."""
    return " ".join(text.casefold().split())


def clean_version(text: str) -> str:
    text = text.strip()
    return text if re.fullmatch(r"[0-9A-Za-z.+-]{1,20}", text) else "unknown"


# Private data

KNOWN_KEYS = {"items", "groups", "decisions", "question", "summary", "reason", "title", "text"}


def all_texts(data: object, place: str = "") -> Iterator[tuple[str, str]]:
    """Every text in a reply, also the names of fields, and where it stands."""
    if isinstance(data, str):
        yield place, data
    elif isinstance(data, dict):
        for key, value in data.items():
            yield place, str(key)
            yield from all_texts(value, f"{place} {key}" if key in KNOWN_KEYS else place)
    elif isinstance(data, list):
        for number, value in enumerate(data, 1):
            yield from all_texts(value, f"{place} {number}")


def as_read(text: str) -> Iterator[str]:
    """A text in every form on its way through the cleaning, so that nothing private can hide behind
    HTML codes, invisible letters or marks that the cleaning takes away."""
    forms = [text]
    while len(forms) < 6 and (plain := html.unescape(forms[-1])) != forms[-1]:
        forms.append(plain)
    forms += [without_links_and_code(form) for form in forms]
    for form in forms:
        yield form
        shown = unicodedata.normalize("NFKC", visible(form))
        for marks in ("`*|<>[]", "`*|<>[]_"):
            yield shown.translate(dict.fromkeys(map(ord, marks)))
    yield clean_summary(text)


def refuse_private(who: str, data: object) -> None:
    """Stops the round when a text of an agent holds a key, an address or a private path. This has
    to see the texts before they are cleaned, because cleaning can hide such a thing."""
    for place, text in all_texts(data):
        if found := set().union(*map(check_private.kinds, set(as_read(text)))):
            raise RoundError(
                f"The reply of {who} holds private data ({', '.join(sorted(found))}) in"
                f"{place or ' an unknown place'}. Nothing of it is used. It has to be written "
                "without that."
            )


# Files


def remove_folder(path: Path) -> None:
    """Stops when something is left, for example because another program has a file open."""
    shutil.rmtree(path, ignore_errors=True)
    if path.exists():
        raise RoundError(
            f"feedback/{path.name}/ could not be deleted completely. Another program may use it."
        )


def write_json(path: Path, data: BaseModel | dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    plain = data.model_dump(mode="json") if isinstance(data, BaseModel) else data
    text = json.dumps(plain, ensure_ascii=False, indent=1)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")


def read_reply(path: Path) -> Any:
    """The JSON of an agent, also when it stands between ``` lines."""
    try:
        text = path.read_text(encoding="utf-8-sig").strip()
        fenced = re.fullmatch(r"```(?:json)?\s*\n(.*)\n```", text, re.S)
        return json.loads(fenced[1] if fenced else text)
    except (OSError, ValueError, RecursionError):
        raise RoundError(f"{path.name} is missing or is not JSON.") from None


def read_model[Model: BaseModel](path: Path, model: type[Model]) -> Model:
    try:
        return model.model_validate_json(json.dumps(read_reply(path)))
    except ValidationError as error:
        raise RoundError(f"{path.name} has the wrong format: {where(error)}") from None


def where(error: ValidationError) -> str:
    """The places that are wrong, without the values."""
    found = []
    for problem in error.errors(include_input=False, include_url=False, include_context=False)[:5]:
        # A name that the agent made up is a text from outside too.
        unknown = problem["type"] == "extra_forbidden"
        place = problem["loc"][:-1] if unknown else problem["loc"]
        found.append(f"{'.'.join(map(str, place)) or 'top'} ({problem['type']})")
    return ", ".join(found)

"""Keeps texts of the AI honest before the user reads them.

An AI likes to write that a part is "robust" or "designed to withstand 200 N". Only the strength
check may say something about strength, so such claims are cut out here.
"""

from __future__ import annotations

import re
import unicodedata

_PURPOSE = re.compile(
    r",?\s*(?:\band\s+)?(?:\b(?:is|are|was)\s+)?"
    r"(?:\b(?:designed|made|built|able|suitable|intended|meant|optimi[sz]ed|added|"
    r"sufficient|"
    r"(?:\w+ )?enough)\s+)?"
    r"\b(?:to|for|that|which|and|with)\s+(?:(?:safely|securely|easily|can|better|more|extra|"
    r"improved?|increased?|enhanced|added|good|high|maximum|structural|proper)\s+)*"
    r"(?:support|withstand|hold|carry|handle|prevent|resist|bear|ensure|guarantee|provide|"
    r"increase|improve|reduce|maintain|strength|stability|stiffness|rigidity|durability|stress|"
    r"load|strengthen|reinforce)(?:s|es|ing)?\b[^.;]*",
    re.IGNORECASE,
)
_ADJECTIVE = re.compile(
    r"\b(?:robust|sturdy|heavy[- ]duty|strong|durable|solid and|reliable|safe|stable)\b,?\s*",
    re.IGNORECASE,
)
_CLAIM = re.compile(
    r"\b(?:safe(?:ly|ty)?|certified|guaranteed?|withstand|sufficient|enough|strong\w*|strength\w*|"
    r"stress\w*|sturdy|robust|stab\w+|integrity|prevent\w*|ensur\w+|bending|sag\w*|pull-out|"
    r"fail\w*|break(?!fast)\w*|reinforc\w+|durab\w+|rigid\w*|resist\w*)\b",
    re.IGNORECASE,
)
_UNFINISHED = re.compile(r"\b(?:is|are|was|be|and|or|with|a|an|the|of|by)$", re.IGNORECASE)


def without_claims(text: str) -> str:
    """The text without promises about strength. Empty when nothing else is left."""
    kept: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", " ".join(text.split())):
        if any(pattern.search(sentence) for pattern in (_CLAIM, _ADJECTIVE, _PURPOSE)):
            shorter = _ADJECTIVE.sub("", _PURPOSE.sub("", sentence)).strip(" ,;.")
            if _CLAIM.search(shorter) or _UNFINISHED.search(shorter) or len(shorter.split()) < 4:
                continue
            sentence = shorter[0].upper() + shorter[1:]
            sentence = re.sub(r"^An (?=[^aeiouAEIOULMNFHSRX])", "A ", sentence)
            sentence = re.sub(r"\b(A|a) (?=[aeio])", r"\1n ", sentence)
            if not sentence.endswith((".", "!", "?")):
                sentence += "."
        kept.append(sentence)
    return " ".join(kept)


ADDRESS = re.compile(
    r"\b(?:https?|ftp)\b\S*|\bwww\.\S+|(?<![\w.])[a-z][\w-]*(?:\.[\w-]+)*\.[a-z]{2,10}"
    r"(?:[/?#:]\S*)?(?![^\s.,;:!?)\]\"'])"
    r"|\S+@\S+|<[^<>]{0,60}>",
    re.IGNORECASE,
)
CHECKED = re.compile(
    r"\b(?:tested|approved|verified|certif\w*|checked|inspected|proven|proof|warrant\w*|guarantee\w*"
    r"|unbreakable|indestructible|official\w*|licen[sc]ed|part[- ]?whisper\w*"
    r"|geprüft\w*|getestet\w*|zertifizier\w*|zugelassen\w*|garantier\w*|unzerbrechlich\w*|bruchfest\w*"
    r"|bruchsicher\w*|sicher(?:e[rnms]?|heit\w*)?|stabil\w*|belastbar\w*|bestanden|tüv|tuev|tuv|ce|ul)\b"
    r"|\b(?:(?:checks?|tests?) passed|pass(?:ed|es)? (?:all|every|the|its)|all checks"
    r"|requirements? (?:are |were )?met"
    r"|looks ok)\b"
    r"|\b(?:din|iso|en|gs)[- ](?:mark\w*|listed|norm\w*|conform\w*|compliant|\d{3,})|^(?:din|iso)$"
    r"|(?<!\w)ה?(?:בדוק|נבדק|מאושר|בטוח|חזק|מובטח|בלתי שביר)",
    re.IGNORECASE,
)
_SECRET = re.compile(
    r"\b(?:api[ _-]?keys?|api|openai|anthropic|credentials?|pin codes?"
    r"|(?:access|secret|private|your) keys?|password|passwort|kennwort|credit card"
    r"|account|log ?in|sign ?in|download\w*"
    r"|(?:paste|install|run|open) (?:your|this|the (?:app|file|program))"
    r"|(?:your|an) e-?mail|phone number|call us|visit)\b|סיסמ",
    re.IGNORECASE,
)


_HEAVY = re.compile(
    r"(?<![\w.,])\d[\d.,]*[ -]?"
    r"(?:kg|kilos?|kilograms?|tons?|tonnes?|tonnen?|t|lbs?|pounds?|kn|n|newtons?)\b[ -]*",
    re.IGNORECASE,
)
"""In a name, "500 kg bracket" sounds as if somebody had checked it"""


def _mixed(word: str) -> bool:
    """Latin letters with letters of another alphabet that look the same."""
    alphabets = {unicodedata.name(c, "").split(" ")[0] for c in word if c.isalpha()}
    return len(alphabets & {"LATIN", "CYRILLIC", "GREEK"}) > 1


_PRAISE = re.compile(
    r"^(?:(?:(?:stabil|sicher|belastbar)(?:e[rsn]?)?|safe|sturdy|strong)\s+)+(?=\S)", re.IGNORECASE
)


_ASKS_FOR = re.compile(
    r"\b(?:paste|send|enter|type|install|open|visit|call)\b.*\b(?:your|this|us)\b"
    r"|\b(?:api|secret|access|private)[ _-]?keys?\b|credentials|password|passwort|סיסמ",
    re.IGNORECASE,
)


def honest_name(name: str) -> str:
    """A name without weights. Empty when it says that somebody has checked or allowed the part, or
    when it asks the user for something."""
    name = unicodedata.normalize("NFKC", name).replace("_", " ")
    name = " ".join(_HEAVY.sub(" ", name).split())
    name = _PRAISE.sub("", name)  # "Stabile Halterung" is a "Halterung"
    sentence = f"{name} for that thing."
    promises = CHECKED.search(name) or without_claims(sentence) != sentence
    lures = ADDRESS.search(name) or _ASKS_FOR.search(name)
    return "" if promises or lures or any(_mixed(word) for word in name.split()) else name


def plain_name(name: str, instead: str = "") -> str:
    """A name of a piece, a size or a feature as the user reads it: without the words that promise
    something, so "reinforcement_rib" is a "rib". `instead` is used when nothing is left."""
    name = " ".join(name[:200].replace("_", " ").split())
    if ADDRESS.search(name) or _ASKS_FOR.search(name):
        return instead
    words = (word for word in _HEAVY.sub(" ", name).split() if re.search(r"\w", word))
    # Two harmless words can promise something together, such as "tests passed".
    return honest_name(name) or honest_name(" ".join(filter(honest_name, words))) or instead


def words_of_the_ai(text: str) -> str:
    """The few words of an AI that the user reads, such as a question back. An AI can repeat what
    somebody has hidden in a text. So sentences with an address, with a promise or with a wish for a
    key or a password are left out."""
    plain = unicodedata.normalize("NFKC", text)
    plain = "".join(c for c in plain if unicodedata.category(c) not in {"Cf", "Cc", "Co", "Cs"})
    kept = [
        sentence
        for sentence in re.split(r"(?<=[.!?])\s+", without_claims(plain))
        if not any(pattern.search(sentence) for pattern in (ADDRESS, CHECKED, _SECRET))
        and not any(_mixed(word) for word in sentence.split())
    ]
    return " ".join(kept)


_KINDS = (
    (r"does not fit on|does not fit", "{} does not fit into its place"),
    (r"does not touch", "{} would not be connected to the rest of the part"),
    (r"overlap", "the positions of {} overlap"),
    (r"share no edge|has no straight edges", "{} found no edge that it could round"),
    (r"only room for|must be much larger|leaves the corner", "the sizes of {} do not go together"),
    (r"cuts nothing", "{} would lie outside the part"),
)


def for_user(problem: str) -> str:
    """A problem that was written for the AI, in words for the user."""
    name, colon, rest = problem.partition(": ")
    if colon and re.fullmatch(r"[a-z][a-z0-9_]*", name):
        quoted = f"“{plain_name(name, 'a piece')}”"
        for pattern, text in _KINDS:
            if re.search(pattern, rest):
                return text.format(quoted)
    return "the AI did not describe the shape completely"

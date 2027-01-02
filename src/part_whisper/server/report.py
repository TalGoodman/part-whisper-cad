"""The one-page HTML report of a part. It opens without the app and loads nothing."""

from __future__ import annotations

import base64
import binascii
from collections.abc import Callable
from datetime import date
from html import escape

from part_whisper import __version__
from part_whisper.ai.describe import describe
from part_whisper.ai.wording import without_claims
from part_whisper.checks.words import length_text, load_text, times
from part_whisper.contracts import BuildResult, ChecksResult, RequirementRow
from part_whisper.i18n import Language, Translator, number
from part_whisper.recipe.schema import Parameter, Recipe
from part_whisper.server.models import ReportPicture
from part_whisper.server.opened import honest_recipe

PNG_START = b"\x89PNG\r\n\x1a\n"
STATUS = {
    "met": ("✓", "Met", "good"),
    "warning": ("!", "Look at this", "warn"),
    "not_met": ("✗", "Not met", "bad"),
    "could_not_check": ("?", "Could not check", "warn"),
    "checking": ("…", "Not checked yet", "warn"),
}
SOURCES = {"user": "you said so", "standard": "standard", "assumed": "assumed"}
STYLE = """
:root{color-scheme:light}body{font:15px/1.5 system-ui,sans-serif;color:#1d2528;background:#fff;
max-width:960px;margin:2rem auto;padding:0 1.25rem}h1{font-size:1.6rem;margin:0}h2{font-size:1.1rem;
margin:1.8rem 0 .5rem}p{margin:.3rem 0}table{border-collapse:collapse;width:100%}th,td{text-align:start;
padding:.4rem .6rem;border-bottom:1px solid #d8dfe1;vertical-align:top}th{font-weight:600}
.views{display:grid;grid-template-columns:1fr 1fr;gap:12px}figure{margin:0;border:1px solid #d8dfe1;
border-radius:8px;overflow:hidden}figure img{width:100%;display:block}figcaption{padding:.35rem .6rem;
color:#4c5a5f}.good{color:#1b6b3a}.warn{color:#7a4b00}.bad{color:#a32020}.muted{color:#4c5a5f}
@media print{body{margin:0;max-width:none}h2{break-after:avoid}figure,tr{break-inside:avoid}}
"""


def checked_png(png: str) -> str | None:
    """Only real PNG data gets into the report and into saved parts."""
    try:
        data = base64.b64decode(png, validate=True)
    except (binascii.Error, ValueError):
        return None
    return base64.b64encode(data).decode() if data.startswith(PNG_START) else None


class _Words:
    """Writes our English texts in the language of the report, ready for HTML."""

    def __init__(self, language: Language) -> None:
        self.language: Language = language
        self.plain = Translator(language)

    def __call__(self, text: str) -> str:
        return self._ready(text, self.plain(text))

    def of_recipe(self, text: str) -> str:
        """A text that can come from a file. It is not translated with the words of a result."""
        return self._ready(text, self.plain(text, "recipe"))

    def _ready(self, text: str, translated: str) -> str:
        done = escape(translated, quote=False)
        # What a user or an AI wrote keeps its own direction inside Hebrew text.
        return (
            f"<bdi>{done}</bdi>"
            if self.language == "he" and done == escape(text, quote=False)
            else done
        )

    def day(self, day: date) -> str:
        if self.language == "de":
            return f"{day:%d.%m.%Y}"
        return f"{day.day}.{day.month}.{day.year}" if self.language == "he" else day.isoformat()


def _rows(rows: list[RequirementRow], say: _Words) -> str:
    lines = []
    for row in rows:
        sign, word, css = STATUS[row.status]
        detail = f'<br><span class="muted">{say(row.detail)}</span>' if row.detail else ""
        lines.append(
            f"<tr><td>{say(row.asked)}</td><td>{say(row.got)}{detail}</td>"
            f'<td class="{css}">{sign} {say(word)}</td></tr>'
        )
    return "".join(lines)


def _list(items: list[str], say: Callable[[str], str]) -> str:
    return "<ul>" + "".join(f"<li>{say(item)}</li>" for item in items) + "</ul>"


def _open_rows(recipe: Recipe) -> list[RequirementRow]:
    """What the checks would have answered. Without these rows the table would look complete."""
    wishes = recipe.requirements
    asked = {"load": load_text(wishes.load)} if wishes.load else {}
    if wishes.no_supports:
        asked["no_supports"] = "3D-printable without supports"
    got = "The checks were not finished when this report was made"
    return [
        RequirementRow(id=row_id, asked=text, got=got, status="checking")
        for row_id, text in asked.items()
    ]


def _value(parameter: Parameter, recipe: Recipe) -> str:
    if parameter.unit == "mm":
        return length_text(parameter.value, recipe)
    return f"{parameter.value:g}{'°' if parameter.unit == 'deg' else ''}"


def _weight(grams: float) -> str:
    if grams >= 1000:
        return f"{grams / 1000:.2f} kg"
    return f"{grams:.0f} g" if grams >= 10 else f"{max(grams, 0.1):.1f} g"


def _checks(checks: ChecksResult | None, recipe: Recipe, say: _Words) -> str:
    if checks is None:
        text = "The strength and print checks were not finished when this report was made."
        return f"<p>{say(text)}</p>"
    stress, printing = checks.stress, checks.printing
    facts = [f"<strong>{say(f'Strength: {stress.headline}')}</strong>"]
    if stress.uncertain:
        doubts = [w for w in stress.warnings if w.startswith("Uncertain:")]
        facts += [say(doubt) for doubt in doubts or ["This result is uncertain."]]
    if stress.reason:
        facts.append(say(stress.reason))
    if stress.safety_factor is not None and stress.required_factor is not None:
        factor, wanted = times(stress.safety_factor), f"{stress.required_factor:g}"
        facts.append(say(f"Safety factor {factor}, wanted at least {wanted}."))
    if stress.max_bending_mm is not None:
        facts.append(say(f"Bends up to {length_text(stress.max_bending_mm, recipe)}."))
    if stress.weak_spot:
        facts.append(say(f"{stress.weak_spot.sentence} {stress.weak_spot.suggestion}"))
    facts.append(f"<strong>{say(f'Printing: {printing.headline}')}</strong>")
    texts = [printing.reason, printing.explanation, *(p.message for p in printing.problems)]
    facts += [say(text) for text in dict.fromkeys(texts) if text]
    text = "".join(f"<p>{fact}</p>" for fact in facts)
    if others := [w for w in stress.warnings if not w.startswith("Uncertain:")]:
        text += _list(others, say)
    if stress.not_checked:
        text += f"<h2>{say('Not checked')}</h2>" + _list(stress.not_checked, say)
    return text


def make_report(
    recipe: Recipe,
    build: BuildResult,
    checks: ChecksResult | None,
    pictures: list[ReportPicture],
    today: date | None = None,
    language: Language = "en",
) -> str:
    say = _Words(language)
    recipe = honest_recipe(recipe)
    # The browser has already written the titles of its pictures in the language of the user.
    views = "".join(
        f'<figure><img alt="{escape(p.title)}" src="data:image/png;base64,{png}">'
        f"<figcaption>{escape(p.title)}</figcaption></figure>"
        for p in pictures
        if (png := checked_png(p.png))
    )
    sizes = "".join(
        f"<tr><td>{say.of_recipe(p.label)}</td><td>{escape(number(_value(p, recipe), language))}</td>"
        f"<td>{say(SOURCES[p.source])}</td></tr>"
        for p in recipe.parameters
    )
    rows = _rows([*build.rows, *(checks.rows if checks else _open_rows(recipe))], say)
    weight = f"Weight about {_weight(build.weight_g)}." if build.weight_g is not None else ""
    # Our own sentence about the finished part. The one in an opened file could promise anything.
    summary = without_claims(describe(recipe, build))
    made = f"PartWhisper {__version__}, {say.day(today or date.today())}"
    careful = "This is a rough guide. It can't prove that the part is strong enough for real use."
    written = "Written when the part was made. The dimensions below are the newest ones."
    title = say.plain(f"{recipe.name} - PartWhisper report")
    policy = "default-src 'none'; img-src data:; style-src 'unsafe-inline'"
    direction = "rtl" if language == "he" else "ltr"
    return f"""<!doctype html>
<html lang="{language}" dir="{direction}"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title><style>{STYLE}</style></head><body>
<h1>{say.of_recipe(recipe.name)}</h1>
<p>{say.of_recipe(summary)} {say(weight)}</p>
<p class="muted"><bdi dir="ltr">{made}</bdi>. {say(careful)}</p>
<div class="views">{views}</div>
<h2>{say("What you asked for / what you got")}</h2>
<table><tr><th>{say("Asked for")}</th><th>{say("Got, measured on the finished part")}</th>\
<th>{say("Result")}</th></tr>{rows}</table>
<h2>{say("Checks")}</h2>{_checks(checks, recipe, say)}
<h2>{say("Assumptions")}</h2>\
{_list(recipe.assumptions, say.of_recipe) if recipe.assumptions else f"<p>{say('None.')}</p>"}
<p class="muted">{say(written)}</p>
<h2>{say("Dimensions")}</h2><table><tr><th>{say("Name")}</th><th>{say("Value")}</th>\
<th>{say("Where it comes from")}</th></tr>{sizes}</table>
</body></html>
"""

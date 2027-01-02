"""From a message of the user to a recipe, a change, a question or an honest "no"."""

from __future__ import annotations

import asyncio
import json
import math
import re
import time
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass, field, replace
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from part_whisper.ai import edits, keys, prompts, recorded, replies
from part_whisper.ai.by_pieces import best_by_pieces, plan_ask
from part_whisper.ai.describe import describe, part_name, refreshed, with_size
from part_whisper.ai.draft import (
    Draft,
    DraftProblem,
    Missing,
    complete,
    cut,
    unmet,
    validation_problems,
)
from part_whisper.ai.facts import Shape, Understanding, said_count, settle_load, too_large
from part_whisper.ai.fastening import bites, screwed_on
from part_whisper.ai.layout import lay_out
from part_whisper.ai.more_holes import more_screw_holes
from part_whisper.ai.plan import Plan
from part_whisper.ai.prices import FREE, Price, in_words, tokens_in
from part_whisper.ai.providers.anthropic import MOST_OUTPUT, SUGGESTED, Anthropic
from part_whisper.ai.providers.base import AiError, Ask, CutOff, Provider, Reply, Turn
from part_whisper.ai.providers.ollama import DEFAULT_MODEL, Ollama
from part_whisper.ai.providers.openai_compatible import OpenAiCompatible
from part_whisper.ai.purpose import Purpose, purpose_of
from part_whisper.ai.repair import Repair, TryBuild, along_an_edge, bad_rows, lopsided
from part_whisper.ai.said import lengths_mm, own_weight, weights
from part_whisper.ai.schemas import slim, without_nulls, without_slips
from part_whisper.ai.sense import Gap, cannot_do
from part_whisper.ai.standards import standards_in
from part_whisper.ai.tidy import asks_hole, asks_sunk, hole_larger_than_part, sharper_facts
from part_whisper.ai.usual import kind_of, usual_design
from part_whisper.ai.wishes import ABOUT_WEIGHT, LESS_WEIGHT, left_out, unsure
from part_whisper.ai.wording import for_user, words_of_the_ai
from part_whisper.contracts import (
    BuildResult,
    ChatRequest,
    ChatResult,
    Choice,
    Question,
    Usage,
)
from part_whisper.recipe.schema import Recipe
from part_whisper.server.models import AppSettings, ProviderStatus

TRIES = 3
"""The first answer, and at most two corrections"""
PATIENCE = 20.0
"""Seconds after which the last way to a part gets only one try. Only for a model that has planned
by pieces before. A large model may think longer about its first answer, and is corrected."""

EXPECTED_OUTPUT = {"understand": 900, "design": 3000, "edit": 1500}
"""Tokens of a usual answer, thinking included"""
ROOM = 2
"""A yes of the user covers so many times the amount that the question named, never more"""
MOST_WORDS = 4_000
"""Characters of several messages in a row that are read together. One message has no more either"""
_PER_TOKEN = Price(1e6, 1e6)
"""Counts tokens instead of dollars, for a model whose price is not known"""

_LIGHTER = re.compile(
    r"(?:please |can you |could you |now |and )*(?:make|get) (?:it|this|the \w+(?: \w+)?)"
    r"(?: (?:a )?(?:bit|little|lot|much|even))* lighter(?: (?:please|now))?"
    r"|(?:a (?:bit|little) |even )?lighter(?: please)?"
    r"|(?:reduce|lower|cut|save)(?: (?:the|its|some))? weight|less weight"
    r"|(?:mach\w*|bitte) (?:es|das|ihn|sie|das teil)(?: (?:etwas|noch|bitte|viel))* leichter"
    r"(?: machen)?"
    r"|(?:etwas )?leichter(?: bitte)?|(?:das )?gewicht (?:sparen|reduzieren)"
    r"|(?:תעשה|תעשי|עשה|תהפוך)(?: את)?(?: זה| החלק| אותו)?(?: ל?יותר)? ל?קל(?:ה)?(?: יותר)?",
    re.IGNORECASE,
)


def wants_lighter(text: str) -> bool:
    """ "Make it lighter" in so many words needs no AI at all."""
    return bool(_LIGHTER.fullmatch(" ".join(re.sub(r"[.!?,]", " ", text).split())))


def means_lighter(text: str) -> bool:
    """The whole message wishes for less weight and for nothing else. Small models then change
    sizes on their own, but only the search for a lighter version checks the strength."""
    words = re.findall(r"[^\W\d_]+|\d+", text.lower())
    return bool(LESS_WEIGHT.search(text)) and all(word in ABOUT_WEIGHT for word in words)


def connect(settings: AppSettings) -> Provider:
    """The provider from the settings. Raises AiError when something is missing."""
    if settings.provider == "ollama":
        return Ollama(settings.model)
    if settings.provider == "anthropic":
        key = keys.get("anthropic")
        if not key:
            raise AiError(replies.NO_KEY)
        return Anthropic(key, settings.model)
    if settings.provider == "openai_compatible":
        key = keys.get("openai_compatible", settings.base_url)
        provider = OpenAiCompatible(settings.base_url, key, settings.model)
        if (
            provider.price is None
            and settings.price_input_usd is not None
            and settings.price_output_usd is not None
        ):
            provider.price = Price(settings.price_input_usd, settings.price_output_usd)
        return provider
    raise AiError(replies.NO_AI)


class _TooExpensive(Exception):
    """The next request could cost more than the user has allowed."""

    def __init__(self, amount: float, most: float, spent: float) -> None:
        super().__init__()
        self.amount = amount
        """What the whole message will probably cost from the start, in dollars or tokens"""
        self.most = most
        self.spent = spent


@dataclass(slots=True)
class _Talk:
    """One message of the user: the requests it takes, their tokens and their cost.

    Before every request, `check_cost` makes sure that its usual cost fits into what the user has
    allowed. The length of the answer is then limited, so that the real cost fits too.
    """

    provider: Provider
    limit_usd: float
    confirmed: bool
    confirmed_usd: float | None = None
    """The amount that the question named to which the user said yes"""
    started: float = field(default_factory=time.perf_counter)
    input_tokens: int = 0
    output_tokens: int = 0
    allowed: float | None = None
    """Dollars, or tokens when the price is not known. Set by the first `check_cost`."""

    @property
    def price(self) -> Price:
        return self.provider.price or _PER_TOKEN

    @property
    def spent(self) -> float:
        return self.price.cost(self.input_tokens, self.output_tokens)

    def usage(self, usd: float | None = None) -> Usage:
        if usd is None and self.provider.price and self.provider.name != "ollama":
            usd = self.spent
        return Usage(
            provider=self.provider.name,
            model=self.provider.model,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            estimated_usd=None if usd is None else round(usd, 5),
            seconds=round(time.perf_counter() - self.started, 2),
        )

    def input_of(self, ask: Ask) -> int:
        text = ask.system + "".join(turn.text for turn in ask.turns)
        if self.provider.sends_schema_as_text:
            text += json.dumps(ask.schema)
        return tokens_in(text)

    def check_cost(self, *coming: Ask) -> None:
        """Ask the user before spending more than the limit, or an unknown amount."""
        known = self.provider.price is not None
        usual = sum(self.price.cost(self.input_of(a), EXPECTED_OUTPUT[a.name]) for a in coming)
        # All tries of every step, each with the longest answer, which the next try repeats.
        longest = sum(
            self.price.cost(TRIES * self.input_of(a) + MOST_OUTPUT, TRIES * MOST_OUTPUT)
            for a in coming
        )
        if self.allowed is None:
            if not self.confirmed:
                self.allowed = self.limit_usd if known else 0.0
            elif known:
                shown = usual if self.confirmed_usd is None else self.confirmed_usd
                self.allowed = max(self.limit_usd, ROOM * shown)
            else:
                self.allowed = longest
        total = self.spent + usual
        if total > self.allowed:
            most = ROOM * total if known else max(longest, ROOM * total)
            raise _TooExpensive(total, most, self.spent)

    def longest_answer(self, ask: Ask) -> int | None:
        """How many tokens the answer may have, so that it can't cost more than is allowed."""
        if not self.price.output or self.allowed is None:
            return None
        room = self.allowed - self.spent - self.price.cost(self.input_of(ask), 0)
        return min(MOST_OUTPUT, max(1, math.floor(room * 1_000_000 / self.price.output)))

    def count(self, ask: Ask, reply: Reply, *, cut_off: int = 0, requests: int = 1) -> None:
        """Add up the tokens. Our own estimate counts when the service does not tell them."""
        guess = cut_off or (tokens_in(reply.text) if reply.text else EXPECTED_OUTPUT[ask.name])
        if self.provider.name == "ollama":
            guess = 0  # Nothing to pay, so an estimate would only confuse.
        known = reply.input_tokens > 0 or self.provider.name == "ollama"
        self.input_tokens += (reply.input_tokens if known else self.input_of(ask)) * requests
        self.output_tokens += (reply.output_tokens or guess) * requests

    async def ask(self, ask: Ask) -> str:
        self.check_cost(ask)
        most = self.longest_answer(ask)
        try:
            reply = await self.provider.ask(replace(ask, most_output=most))
        except AiError as error:
            too_long = isinstance(error, CutOff)
            if error.used:
                full = (most or MOST_OUTPUT) if too_long else 0
                self.count(ask, error.used, cut_off=full, requests=error.requests)
            if not too_long or self.provider.price == FREE:
                raise
            if most is not None and most < MOST_OUTPUT:
                # Our own limit for the cost has cut it off. More is up to the user.
                total = max(self.allowed or 0.0, self.spent)
                raise _TooExpensive(total, ROOM * total, self.spent) from None
            raise AiError(str(error)) from None
        self.count(ask, reply)
        return reply.text

    async def correct[Model: BaseModel](
        self,
        ask: Ask,
        model: type[Model],
        use: Callable[[Model], Awaitable[Any]],
        tries: int = TRIES,
    ) -> Any:
        """Ask, check and, if needed, send the errors back at most twice.

        `use` may raise DraftProblem. The last DraftProblem is raised when nothing helped.
        """
        turns = list(ask.turns)
        problem = DraftProblem(["no answer"])
        for attempt in range(tries):
            text = "{}"
            try:
                text = await self.ask(Ask(ask.name, ask.system, turns, ask.schema, attempt))
                return await use(parse(model, text))
            except DraftProblem as error:
                problem = error
            except CutOff:
                problem = DraftProblem(["the answer was far too long. Use short lists"])
            if attempt == 0:
                answer = Turn("assistant", text or "{}")
                turns = [*ask.turns, answer, Turn("user", prompts.correction(problem.problems))]
            else:
                # Small models copy their own last answer. The second correction starts afresh.
                last = ask.turns[-1]
                hint = prompts.fresh_start(problem.problems)
                turns = [*ask.turns[:-1], Turn(last.role, f"{last.text}\n{hint}")]
        raise problem


def parse[Model: BaseModel](model: type[Model], text: str) -> Model:
    try:
        return model.model_validate(without_slips(without_nulls(json.loads(text))))
    except ValidationError as error:
        raise DraftProblem(validation_problems(error)) from None
    except (ValueError, RecursionError):
        raise DraftProblem(["the answer was not valid JSON"]) from None


# --------------------------------------------------------------------------- the two ways


@dataclass(slots=True)
class Made:
    """A new part with everything that our own rules found out about it."""

    recipe: Recipe
    missing: list[Missing]
    rows: list[str]
    built: BuildResult | None = None


def retold(new: Recipe, built: BuildResult | None, old: Recipe) -> Recipe:
    """The sentence about the part follows the change."""
    return new.model_copy(update={"summary": cut(refreshed(new, built, old.summary), 300)})


@dataclass(slots=True)
class _Service:
    talk: _Talk
    request: ChatRequest
    try_build: TryBuild | None

    def result(
        self,
        kind: Literal["recipe", "questions", "not_understood", "out_of_scope"],
        message: str,
        **more: Any,
    ) -> ChatResult:
        return ChatResult(kind=kind, message=message, usage=self.talk.usage(), **more)

    def refusal(self, wish: str) -> ChatResult:
        message, alternative = replies.OUT_OF_SCOPE[wish]
        return self.result("out_of_scope", message, alternative=alternative)

    async def built(self, recipe: Recipe) -> BuildResult | None:
        """What the CAD core says about the part, when the server lets us try."""
        return await self.try_build(recipe) if self.try_build else None

    # ------------------------------------------------------------------ a new part

    def was_asked(self) -> bool:
        """True when this message answers a question about the same part."""
        last = next((m.text for m in reversed(self.request.history) if m.role == "assistant"), "")
        return bool(self.request.answers) or last.startswith(replies.FIRST) or last.endswith("?")

    def description(self) -> str:
        """What the user has said about this part so far. An earlier, other part does not count."""
        said = []
        if self.request.recipe is None and self.was_asked():
            said = [m.text for m in self.request.history if m.role == "user"]
        if self.request.message not in said:
            said.append(self.request.message)
        # The newest message is whole, and the earlier ones fill what is left.
        room = max(0, MOST_WORDS - len(said[-1]))
        earlier = " . ".join(said[-3:-1])[:room]
        return prompts.clean(" . ".join(text for text in (earlier, said[-1]) if text))

    async def new_part(self) -> ChatResult:
        answers = self.request.answers
        description = self.description()
        # Numbers in an answer count as said by the user.
        text = " . ".join([description, *(prompts.clean(a) for a in answers.values())])
        may_ask = not self.was_asked()

        ask = self.understand_ask(text, may_ask)
        next_ask = self.design_ask if self.strong else plan_ask
        self.talk.check_cost(ask, next_ask(_TYPICAL, text, answers))

        async def keep(facts: Understanding) -> Understanding:
            return facts

        facts: Understanding = await self.talk.correct(ask, Understanding, keep)
        facts = facts.model_copy(update={"shape": kind_of(facts, text)})
        facts = sharper_facts(facts, text)
        facts, loads = self.with_true_load(facts)
        if may_ask and not facts.conflict:
            conflict = hole_larger_than_part(facts, text)
            facts = facts.model_copy(update={"conflict": conflict})
        if facts.wish in replies.OUT_OF_SCOPE:
            return self.refusal(facts.wish)
        if facts.wish == "not_a_part":
            return self.result("not_understood", replies.NOT_A_PART)
        if facts.load and too_large(facts.load):
            return self.result("not_understood", replies.LOAD_TOO_LARGE)
        if not facts.conflict and usual_design(facts, text):
            # A usual thing leaves nothing open, whatever the AI would like to know. Only for a
            # bracket, the load decides about everything.
            may_ask = may_ask and facts.shape == "bracket" and facts.load is None
            facts = facts.model_copy(update={"wish": "part"})
        questions = as_questions(facts) if may_ask and needs_questions(facts, text) else []
        if len(loads) > 1:
            others = [question for question in questions if question.id != LOAD]
            questions = [load_question(loads), *others[:1]]
        if questions:
            return self.result(
                "questions",
                replies.FIRST[len(questions) - 1],
                questions=questions,
            )
        if facts.wish == "unclear":
            return self.result("not_understood", replies.UNCLEAR)
        # After an answer the old words still contradict each other, but the user has decided.
        if facts.conflict and may_ask:
            what = cut(words_of_the_ai(facts.conflict), 300)
            message = f"Two of your wishes do not fit together. {what}".strip()
            return self.result("not_understood", message)
        return await self.design(facts, text, answers)

    def with_true_load(self, facts: Understanding) -> tuple[Understanding, list[str]]:
        """The load with the number that the user's own text has, or the loads it can mean."""
        answers = {key: prompts.clean(answer) for key, answer in self.request.answers.items()}
        answer = answers.pop(LOAD, "")
        earlier = [m.text for m in reversed(self.request.history) if m.role == "user"]
        texts = [answer, " . ".join(answers.values()), prompts.clean(self.request.message)]
        if self.request.recipe is None and self.was_asked():
            texts += [prompts.clean(text) for text in earlier[:3]]
        load, choices = settle_load(facts.load, texts, sure=bool(answer))
        if load and too_large(load) and not any(weights(text) for text in texts):
            load = None  # nobody named such a load
        task = facts.task
        for weight in weights(task) if load and load != facts.load else ():
            task = task.replace(weight.quote, f"{load.value:g} {load.unit}") if load else task
        return facts.model_copy(update={"load": load, "task": task}), choices

    def understand_ask(self, text: str, may_ask: bool) -> Ask:
        schema = slim(Understanding, answer_all=True)
        system = prompts.UNDERSTAND
        if may_ask:
            system += prompts.QUESTIONS
        else:
            del schema["properties"]["questions"], schema["$defs"]["Ask"]
            schema["required"].remove("questions")
        for message, answer in prompts.UNDERSTAND_EXAMPLES:
            if may_ask or not answer["questions"]:
                shown = answer if may_ask else {k: v for k, v in answer.items() if k != "questions"}
                system += f"\nExample: {message}\n{prompts.compact(shown)}\n"
        return Ask("understand", system, [Turn("user", f"<user>{text}</user>")], schema)

    def design_ask(self, facts: Understanding, text: str, answers: dict[str, str]) -> Ask:
        return Ask(
            "design",
            prompts.design_system(facts, text, self.strong),
            [Turn("user", prompts.design_task(facts, text, answers))],
            slim(Draft, set(prompts.features_for(facts.shape, text, self.strong))),
        )

    @property
    def strong(self) -> bool:
        """Large models of a service write good features themselves. A small model on this computer
        can't work out places, so it only names pieces. See docs/DECISIONS.md for the trial."""
        provider = self.talk.provider
        return provider.name == "anthropic" or (
            provider.name == "openai_compatible" and not getattr(provider, "nearby", False)
        )

    async def repaired(self, draft: Draft, facts: Understanding, text: str) -> Made:
        """The built and repaired part, the wishes it misses, and rows that are still not met.

        Long calculations run in a thread, so that the server answers other requests meanwhile.
        """
        if self.try_build is None:
            recipe, missing = await asyncio.to_thread(complete, draft, facts, text)
            return Made(recipe, missing, [])
        misplaced: set[str] = set()
        recipe, missing = await asyncio.to_thread(complete, draft, facts, text, misplaced)
        purpose = purpose_of(facts, recipe.name, text)
        repair = Repair(
            self.try_build, purpose, sunk=asks_sunk(text), bites=bites(text), onto=screwed_on(text)
        )
        count = said_count(facts.screws[0], text) if len(facts.screws) == 1 else None
        holes = {name for needs in recipe.requirements.screws for name in needs.holes}
        if count and holes and sum(lay_out(recipe).copies.get(h, 1) for h in holes) != count:
            misplaced |= holes
        misplaced |= along_an_edge(recipe)
        if misplaced:
            saved = await repair.rescue(recipe, misplaced, count)
            if saved is None:
                await asyncio.to_thread(
                    complete, draft, facts, text
                )  # says what does not fit, in words for the AI
            else:
                recipe = saved
                missing = [m for m in missing if m.for_ai.startswith("the summary names")]
                missing += unmet(recipe, facts, text)
        elif (uneven := lopsided(recipe)) and (even := await repair.rescue(recipe, uneven, None)):
            recipe = even
        before = recipe
        recipe, built = await repair.improve(recipe)
        if not built.ok:
            raise DraftProblem(errors_of(built))
        if recipe is not before:
            # A repair may not lose a wish without a word.
            known = {wish.for_ai for wish in missing}
            missing += [w for w in unmet(recipe, facts, text) if w.for_ai not in known]
        rows = [f"{row.asked}: {row.got}. {row.detail or ''}".strip() for row in bad_rows(built)]
        if wrong := purpose.problem(built):
            missing.append(Missing(wrong, wrong.split(".", 1)[0]))
        return Made(recipe, missing, rows, built)

    async def design(self, facts: Understanding, text: str, answers: dict[str, str]) -> ChatResult:
        usual = usual_design(facts, text)
        if usual and (result := await self.from_usual(usual, facts, text)):
            return result
        if not self.strong and (result := await self.from_pieces(facts, text, answers)):
            return result
        return await self.from_draft(facts, text, answers)

    async def from_pieces(
        self, facts: Understanding, text: str, answers: dict[str, str]
    ) -> ChatResult | None:
        """The AI names the pieces, and our own code puts them together. See by_pieces.py."""
        plain = facts.model_copy(update={"shape": neutral(facts, text)})

        async def build(draft: Draft) -> Made:
            return await self.repaired(draft, plain, text)

        def look(part: Made) -> tuple[Recipe, BuildResult | None, list[Gap], int]:
            wishes = [*part.missing, *left_out(part.recipe, plain, text, part.built)]
            gaps = [Gap(wish.for_ai, wish.for_user) for wish in wishes if wish.for_ai]
            if facts.shape in {"cup", "box"} and plain.shape == "outline" and part.built:
                closed = Purpose(closed=True, holes_allowed=asks_hole(text))
                named = purpose_of(
                    facts.model_copy(update={"shape": kind_of(_TYPICAL, text)}), "", text
                )
                wrong = closed.problem(part.built) if named.opening else None
                gaps += [Gap(wrong)] if wrong else []
            return (
                part.recipe,
                part.built,
                [*gaps, *(Gap(row) for row in part.rows)],
                len(part.rows),
            )

        found = await best_by_pieces(
            plan_ask(facts, text, answers),
            facts,
            text,
            self.talk.ask,
            lambda answer: parse(Plan, answer),
            build,
            look,
            (_TooExpensive, AiError),
        )
        if found.best is None:
            return None
        part = found.best.part
        known = {wish.for_user for wish in part.missing}
        part.missing += [
            Missing(gap.for_ai, gap.for_user)
            for gap in found.best.gaps
            if gap.for_user and gap.for_user not in known
        ]
        return self.made(part, plain, text, unsure(part.recipe, facts, text))

    async def from_draft(
        self, facts: Understanding, text: str, answers: dict[str, str]
    ) -> ChatResult:
        """The AI writes the features itself."""
        ask = self.design_ask(facts, text, answers)
        # The user should not wait a second time as long as for the plans before this.
        waited = not self.strong and time.perf_counter() - self.talk.started > PATIENCE
        tries = 1 if waited else TRIES
        best: list[tuple[int, Made]] = []
        sent_back = False

        async def use(draft: Draft) -> Made:
            nonlocal sent_back
            draft.assumptions = []  # only our own code says what was assumed
            part = await self.repaired(draft, facts, text)
            wishes = [w for w in left_out(part.recipe, facts, text, part.built) if w.for_ai]
            open_points = [*(w.for_ai for w in wishes), *part.rows]
            score = len(part.missing) + len(open_points)
            if open_points and not sent_back:
                # Our own rules could not repair this. The AI gets one chance, not more.
                sent_back = True
                best.append((score, part))
                raise DraftProblem([*(wish.for_ai for wish in part.missing), *open_points])
            if part.missing:
                best.append((score, part))
                raise DraftProblem([wish.for_ai for wish in part.missing])
            if part.rows and score >= min((item[0] for item in best), default=99):
                best.append((score, part))
                raise DraftProblem(open_points)
            return part

        try:
            part = await self.talk.correct(ask, Draft, use, tries)
        except DraftProblem as problem:
            if not best:
                return self.result("not_understood", gave_up(problem))
            # A valid part that misses a wish is still useful. The table shows what is missing.
            # Of equally good ones, the last has been through the most corrections.
            _, part = min(reversed(best), key=lambda item: item[0])
        return self.made(part, facts, text, unsure(part.recipe, facts, text))

    async def from_usual(
        self, usual: dict[str, Any], facts: Understanding, text: str
    ) -> ChatResult | None:
        """A usual thing from our own design, when it really does what the user asked for."""
        if self.try_build is None:
            return None
        try:
            part = await self.repaired(Draft.model_validate(usual), facts, text)
        except DraftProblem:
            return None
        wishes = [w for w in left_out(part.recipe, facts, text, part.built) if w.for_ai]
        if part.missing or part.rows or wishes:
            return None
        return self.made(part, facts, text, usual=True)

    def made(
        self,
        part: Made,
        facts: Understanding,
        text: str,
        open_wishes: Sequence[str] = (),
        *,
        usual: bool = False,
    ) -> ChatResult:
        recipe = part.recipe
        # No sentence of the AI reaches the user. Our own code looks at the part and describes it.
        if usual:
            summary = with_size(recipe.summary, recipe, part.built)
        else:
            name = part_name(facts.task)
            recipe = recipe.model_copy(update={"name": name})
            summary = describe(recipe, part.built)
        recipe = recipe.model_copy(update={"summary": cut(summary, 300)})
        wishes = [*part.missing, *left_out(recipe, facts, text, part.built)]
        names = [wish.for_user for wish in wishes if wish.for_user]
        if written := cannot_do(text):
            open_wishes = [wish for wish in open_wishes if not cannot_do(wish)]
            names = [
                *written,
                *(name for name in names if not name.startswith("text or a picture")),
            ]
        # Small models name sizes like in code, such as "grip_length".
        names = list(dict.fromkeys(name.replace("_", " ") for name in names))
        note = f" Not done as you asked: {cut('; '.join(names), 300)}." if names else ""
        if open_wishes:
            note += f" Please check yourself: {cut('; '.join(open_wishes), 200)}."
        if not usual:
            note_at_end = replies.LOOK_AT_IT if self.strong else replies.FIRST_TRY
        else:
            note_at_end = ""
        sentence = edits.one_sentence(recipe.summary)
        load = edits.used_load(recipe.requirements.load)
        if usual and facts.shape == "bracket" and not load:
            load = replies.NO_LOAD
        return self.result(
            "recipe",
            f"{sentence}{note}{load}{about_rows(part.built, names)}{note_at_end}",
            recipe=recipe,
            changed_parameters=[parameter.id for parameter in recipe.parameters],
        )

    # ------------------------------------------------------------------ a change

    async def change(self, recipe: Recipe) -> ChatResult:
        text = prompts.clean(self.request.message)
        earlier = [m.text for m in self.request.history if m.role == "user"]
        ask = Ask(
            "edit",
            prompts.edit_system(),
            [Turn("user", prompts.edit_task(recipe, text, earlier))],
            slim(edits.Edit),
        )
        ask.schema["required"] = list(ask.schema["properties"])

        async def use(edit: edits.Edit) -> ChatResult | str:
            if edit.wish in replies.OUT_OF_SCOPE:
                return self.refusal(edit.wish)
            if edit.wish == "make_lighter" or (edit.wish == "change" and means_lighter(text)):
                return self.lighter()
            if edit.wish == "new_part":
                return "new_part"
            if edit.wish == "unclear":
                question = words_of_the_ai(edits.one_sentence(edit.message)) if edit.message else ""
                if not question.endswith("?"):
                    question = replies.UNCLEAR_CHANGE
                return self.result("not_understood", question)
            load_answer = prompts.clean(self.request.answers.get(LOAD, ""))
            new, sentence = await asyncio.to_thread(edits.apply, recipe, edit, text, load_answer)
            built = await self.built(new)
            if built and not built.ok:
                raise DraftProblem(errors_of(built))
            new = retold(new, built, recipe)
            return self.result(
                "recipe",
                f"{sentence}{about_rows(built)}",
                recipe=new,
                changed_parameters=edits.changed_parameters(recipe, new),
                changed_requirements=edits.changed_requirements(recipe, new),
            )

        for edit in more_screw_holes(recipe, text):
            with suppress(DraftProblem):
                new, sentence = await asyncio.to_thread(edits.apply, recipe, edit, text)
                built = await self.built(new)
                if built and built.ok and not about_rows(built):
                    new = retold(new, built, recipe)
                    return self.result(
                        "recipe",
                        sentence,
                        recipe=new,
                        changed_parameters=edits.changed_parameters(recipe, new),
                        changed_requirements=edits.changed_requirements(recipe, new),
                    )
        try:
            answer = await self.talk.correct(ask, edits.Edit, use)
        except edits.LoadUnclear as unclear:
            if len(unclear.choices) < 2:
                return self.result("not_understood", replies.WHICH_LOAD)
            questions = [load_question(unclear.choices)]
            return self.result("questions", replies.FIRST[0], questions=questions)
        except edits.LockedValue as problem:
            reason = problem.problems[0].split(", because", 1)[0]
            return self.result(
                "not_understood",
                f"{reason}, because you asked for it. Say a new value if it should change.",
            )
        except DraftProblem as problem:
            if own_weight(self.request.answers.get(LOAD, "")):
                return self.result("not_understood", replies.OWN_WEIGHT)
            return self.result("not_understood", gave_up(problem))
        return await self.new_part() if answer == "new_part" else answer

    def lighter(self) -> ChatResult:
        return ChatResult(
            kind="recipe",
            message=replies.LIGHTER,
            recipe=self.request.recipe,
            action="make_lighter",
            usage=self.talk.usage(),
        )


def about_rows(built: BuildResult | None, known: Sequence[str] = ()) -> str:
    """Names the wishes that the built part does not meet, or only just."""
    if built is None:
        return ""
    notes = ""
    for status, words in (("not_met", "Not met"), ("warning", "Only just")):
        rows = [
            f"{row.asked} ({row.got})"
            for row in built.rows
            if row.status == status and not any(name.startswith(row.asked) for name in known)
        ]
        if rows:
            notes += f" {words}: {cut('; '.join(rows), 300)}."
    return notes


def errors_of(built: BuildResult) -> list[str]:
    if built.ok:
        return []
    errors = [
        f"{p.feature}: {p.message}" if p.feature else p.message
        for p in built.problems
        if p.level == "error"
    ]
    return errors[:5] or ["the part can't be built"]


def neutral(facts: Understanding, text: str) -> Shape:
    """The rules for a plain plate or block don't fit a part of several pieces. Those for a cap, a
    lid, a plug and an adapter do, when the words of the text name one."""
    named = kind_of(facts.model_copy(update={"shape": "outline"}), text)
    if named == "adapter" and re.search(r"\b\w*(?:plates?|platten?)\b|פלטה", text, re.IGNORECASE):
        return "outline"  # a plate between two hole patterns is no tube
    return named if named in {"cap", "lid", "plug", "adapter"} else "outline"


_TYPICAL = Understanding(wish="part", shape="bracket", task="")


def needs_questions(facts: Understanding, text: str = "") -> bool:
    """Only when nothing concrete was said, or when the wishes contradict each other.

    Small models like to ask for sizes and materials. These are assumed, listed and have sliders.
    """
    told = facts.sizes or facts.load or facts.screws or facts.max_size
    concrete = told or lengths_mm(text) or standards_in(text)
    return bool(facts.conflict) or facts.wish == "unclear" or not concrete


_USUAL = re.compile(
    r"size|width|height|depth|length|thick|diameter|radius|material|screw|hole|color|colour|finish",
    re.IGNORECASE,
)


LOAD = "load"
"""The id of our own question about the load"""


def load_question(choices: list[str]) -> Question:
    """Asked when the words of the user can mean several loads. A wrong guess could break a part."""
    return Question(
        id=LOAD,
        text="Which load should the part hold?",
        choices=[Choice(id=choice, label=choice) for choice in choices],
    )


def as_questions(facts: Understanding) -> list[Question]:
    """The choices carry their own text as id, because the server keeps no questions."""
    found: list[Question] = []
    for ask in facts.questions[:2]:
        if not facts.conflict and _USUAL.search(ask.about):
            continue
        said_by_ai = (cut(words_of_the_ai(choice), 80) for choice in ask.choices)
        labels = list(dict.fromkeys(choice for choice in said_by_ai if choice.strip()))
        text = cut(words_of_the_ai(ask.text), 200)
        if len(labels) >= 2 and text:
            about = cut(ask.about, 60) or "question"
            if any(question.id == about for question in found):
                about = f"{about} 2"
            choices = [Choice(id=label, label=label) for label in labels]
            found.append(Question(id=about, text=text, choices=choices))
    return found


def gave_up(problem: DraftProblem) -> str:
    return (
        "I did not manage to make a valid part from this, because "
        f"{for_user(problem.problems[0])}. Try it in simpler words, with the main sizes."
    )


# --------------------------------------------------------------------------- for the server


async def chat(
    request: ChatRequest,
    settings: AppSettings,
    *,
    try_build: TryBuild | None = None,
    provider: Provider | None = None,
) -> ChatResult:
    """Answer one message. Never raises for anything the AI or the network does wrong.

    `try_build` lets the AI correct a part that the CAD core can't build. `provider` replaces the
    one from the settings, for tests and the evaluation.
    """
    if wants_lighter(request.message):
        if request.recipe is None:
            return ChatResult(kind="not_understood", message=replies.NO_PART_YET)
        return ChatResult(
            kind="recipe", message=replies.LIGHTER, recipe=request.recipe, action="make_lighter"
        )
    if provider is None and settings.provider == "none":
        return recorded.answer(request) or ChatResult(kind="error", message=replies.NO_AI)
    try:
        provider = provider or connect(settings)
    except AiError as error:
        return ChatResult(kind="error", message=str(error))

    talk = _Talk(provider, settings.ask_above_usd, request.cost_confirmed, request.confirmed_usd)
    service = _Service(talk, request, try_build)
    try:
        if request.recipe is not None:
            return await service.change(request.recipe)
        return await service.new_part()
    except DraftProblem:
        message = "The AI did not answer in a form that PartWhisper can read. Try again."
        return ChatResult(kind="not_understood", message=message, usage=talk.usage())
    except AiError as error:
        return ChatResult(kind="error", message=str(error), usage=talk.usage())
    except _TooExpensive as stop:
        return ChatResult(
            kind="confirm_cost",
            message=cost_question(stop, provider, settings.ask_above_usd),
            usage=talk.usage(stop.amount if provider.price else None),
        )


def cost_question(stop: _TooExpensive, provider: Provider, limit: float) -> str:
    """Names what is already spent, the usual cost, and the highest possible cost after a yes."""
    model = provider.model
    first = "This request will"
    if provider.price is None:
        if stop.spent:
            used = f"{_rounded(stop.spent)} tokens"
            first = f"The answer did not work yet, and {used} are used. Starting again will"
        return (
            f"The price of {model} is not known to PartWhisper. You can enter it in the settings. "
            f"{first} use about {_rounded(stop.amount)} tokens, and at most "
            f"{_rounded(stop.most)}. Send it anyway?"
        )
    if stop.spent:
        used = in_words(stop.spent)
        first = f"The answer did not work yet, and {used} is spent. Starting again will"
    return (
        f"{first} cost about {in_words(stop.amount)} with {model}, and at most "
        f"{in_words(stop.most)}. Your limit is {in_words(limit)}. Send it anyway?"
    )


def _rounded(tokens: float) -> str:
    return f"{math.ceil(tokens / 1000) * 1000:,}"


async def provider_status(settings: AppSettings) -> ProviderStatus:
    """Whether the chosen AI can be reached, in words for the user. Costs nothing."""
    name = settings.provider
    if name == "none":
        return ProviderStatus(provider=name, reachable=True, message="No AI is connected.")
    suggested = SUGGESTED if name == "anthropic" else []
    try:
        provider = connect(settings)
        models = await provider.models()
    except AiError as error:
        return ProviderStatus(provider=name, reachable=False, message=str(error), models=suggested)
    if isinstance(provider, OpenAiCompatible) and provider.model:
        try:
            await provider.check_local()
        except AiError as error:
            text = str(error)
            return ProviderStatus(provider=name, reachable=False, message=text, models=models)
    if name == "ollama":
        wanted = settings.model or DEFAULT_MODEL
        if isinstance(provider, Ollama) and not {wanted, f"{wanted}:latest"} & set(models):
            try:
                await provider.check_local()  # says whether it is missing or a cloud model
            except AiError as error:
                text = str(error)
                return ProviderStatus(provider=name, reachable=False, message=text, models=models)
    message = (
        f"Connected with {provider.model}." if provider.model else "Connected. Choose a model."
    )
    return ProviderStatus(provider=name, reachable=True, message=message, models=models)

"""Messages that only the browser and the local server exchange."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from part_whisper.contracts import CheckSettings, ChecksResult, ExampleInfo, LighterResult
from part_whisper.recipe.schema import Recipe


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Health(Message):
    version: str
    ready: bool
    """False while the CAD worker is still starting"""


class RecipeRequest(Message):
    recipe: Recipe


class ReportPicture(Message):
    """A view of the part, drawn by the browser."""

    title: Annotated[str, Field(min_length=1, max_length=80)]
    png: Annotated[str, Field(min_length=8, max_length=6_000_000)]
    """PNG file as base64, without a "data:" prefix"""


class ReportRequest(Message):
    recipe: Recipe
    pictures: Annotated[list[ReportPicture], Field(max_length=8)] = Field(default_factory=list)


class RecordedStep(Message):
    """One step of a recorded chat. It is always shown as recorded."""

    message: str
    reply: str
    recipe: Recipe
    changed_parameters: list[str] = Field(default_factory=list)
    action: Literal["none", "make_lighter"] = "none"
    """"make_lighter" starts the real search, its result is not recorded"""


class Example(Message):
    info: ExampleInfo
    recipe: Recipe
    recorded_chat: list[RecordedStep] = Field(default_factory=list)


JobState = Literal["waiting", "running", "done", "failed", "cancelled"]


class Job(Message):
    """Slow work. The browser asks for it again until it is done."""

    id: str
    kind: Literal["checks", "lighter"]
    recipe_hash: str
    state: JobState
    progress: Annotated[float, Field(ge=0, le=1)] = 0.0
    message: str = ""
    checks: ChecksResult | None = None
    lighter: LighterResult | None = None


Provider = Literal["none", "ollama", "anthropic", "openai_compatible"]
KeyProvider = Literal["anthropic", "openai_compatible"]


class AppSettings(Message):
    provider: Provider = "none"
    model: Annotated[str, Field(max_length=200)] = ""
    base_url: Annotated[str, Field(max_length=500)] = ""
    ask_above_usd: Annotated[float, Field(ge=0, le=100)] = 0.15
    price_input_usd: Annotated[float | None, Field(ge=0, le=10_000)] = None
    """For a model whose price PartWhisper does not know: US dollars per million tokens"""
    price_output_usd: Annotated[float | None, Field(ge=0, le=10_000)] = None
    checks: CheckSettings = Field(default_factory=CheckSettings)


class SettingsView(AppSettings):
    """What the browser may see. Keys are never sent back, only whether one is stored that will be
    used with these settings."""

    has_key: dict[str, bool] = Field(default_factory=dict)
    other_key_address: str | None = None
    """A key is stored for this other address. It is not used, but the user can remove it."""


class KeyInput(Message):
    key: Annotated[str, Field(min_length=8, max_length=500)]
    address: Annotated[str, Field(max_length=500)] = ""
    """For an OpenAI-compatible service: the address the key belongs to. It is sent nowhere else."""


class ProviderStatus(Message):
    provider: Provider
    reachable: bool
    message: str
    models: list[str] = Field(default_factory=list)


class FeedbackLinks(Message):
    version: str
    github_url: str
    anonymous_url: str | None = None
    """None until the anonymous service is live. The app then shows only the GitHub way."""


class ErrorMessage(Message):
    """Every error the server sends, in words for the user."""

    message: str
    code: str

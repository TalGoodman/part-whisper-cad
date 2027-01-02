"""Messages that only the browser and the local server exchange."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from part_whisper.contracts import CheckSettings, ChecksResult, ExampleInfo, LighterResult
from part_whisper.i18n import Language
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
    language: Language = "en"


class TextsRequest(Message):
    """English texts of earlier answers, for an interface in another language."""

    language: Language
    texts: Annotated[list[Annotated[str, Field(max_length=10_000)]], Field(max_length=2_000)]


class Texts(Message):
    texts: list[str]
    """In the same order. A text that PartWhisper did not write comes back as it is."""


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


Picture = Annotated[str, Field(min_length=8, max_length=400_000)]
"""A small PNG file as base64, without a "data:" prefix"""
SizeMm = Annotated[
    list[Annotated[float, Field(ge=0, le=1e6, allow_inf_nan=False)]],
    Field(min_length=3, max_length=3),
]
Version = Annotated[int, Field(ge=1, le=1_000_000_000)]


class SavePartRequest(Message):
    recipe: Recipe
    size_mm: SizeMm | None = None
    """Measured on the finished part that the picture shows. Only for the list of parts."""
    picture: Picture | None = None
    version: Version | None = None
    """The version that this window knows. None replaces the saved part in any case."""


class SavedPartInfo(Message):
    """A line in the list of saved parts. Size and picture are from the moment of saving."""

    id: str
    name: str
    description: str
    display_unit: Literal["mm", "in"]
    size_mm: SizeMm | None
    saved_at: AwareDatetime
    version: Version
    """Goes up by one with every save"""
    has_picture: bool


class SavedPart(Message):
    info: SavedPartInfo
    recipe: Recipe


class SavedParts(Message):
    parts: list[SavedPartInfo]
    problems: list[str]
    """Files that are left out, and why, in words for the user"""
    limit: int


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
    language: Language | None = None
    """None until the user chooses one. Then the language of the browser decides."""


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

"""What the server needs from the other areas. Tests replace it with a stand-in."""

from __future__ import annotations

from typing import Literal, Protocol

from part_whisper.contracts import (
    BuildResult,
    ChatRequest,
    ChatResult,
    CheckSettings,
    ChecksResult,
    LighterResult,
    PrintResult,
)
from part_whisper.recipe.schema import Recipe
from part_whisper.server.jobs import Progress
from part_whisper.server.models import AppSettings, KeyProvider, ProviderStatus

ExportKind = Literal["step", "stl", "3mf", "pdf", "script"]


class Backend(Protocol):
    @property
    def ready(self) -> bool: ...
    async def start(self) -> None: ...
    async def stop(self) -> None: ...
    async def build(self, recipe: Recipe) -> BuildResult: ...
    async def export(
        self, recipe: Recipe, kind: ExportKind, printing: PrintResult | None = None
    ) -> bytes: ...
    async def checks(
        self, recipe: Recipe, settings: CheckSettings, progress: Progress
    ) -> ChecksResult: ...
    async def lighter(
        self, recipe: Recipe, settings: CheckSettings, progress: Progress
    ) -> LighterResult: ...
    async def chat(self, request: ChatRequest, settings: AppSettings) -> ChatResult: ...
    async def provider_status(self, settings: AppSettings) -> ProviderStatus: ...
    def save_key(self, provider: KeyProvider, key: str, address: str) -> None: ...
    def delete_key(self, provider: KeyProvider) -> None: ...
    def has_key(self, provider: KeyProvider, address: str) -> bool: ...

    def key_address(self) -> str | None: ...

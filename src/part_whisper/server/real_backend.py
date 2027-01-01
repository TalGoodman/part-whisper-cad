"""Connects the server with the CAD workers and the AI code."""

from __future__ import annotations

from importlib import import_module
from typing import Any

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
from part_whisper.server.backend import ExportKind
from part_whisper.server.jobs import Progress
from part_whisper.server.models import AppSettings, KeyProvider, ProviderStatus


class RealBackend:
    def __init__(self) -> None:
        # Loaded here, so that the server can be tested without the CAD libraries.
        self._workers: Any = import_module("part_whisper.worker").Workers()
        self._ai: Any = import_module("part_whisper.ai")
        self._keys: Any = import_module("part_whisper.ai.keys")
        self._ready = False

    @property
    def ready(self) -> bool:
        return self._ready

    async def start(self) -> None:
        await self._workers.start()
        self._ready = True

    async def stop(self) -> None:
        self._ready = False
        await self._workers.stop()

    async def build(self, recipe: Recipe) -> BuildResult:
        return await self._workers.build(recipe)

    async def export(
        self, recipe: Recipe, kind: ExportKind, printing: PrintResult | None = None
    ) -> bytes:
        return await self._workers.export(recipe, kind, printing)

    async def checks(
        self, recipe: Recipe, settings: CheckSettings, progress: Progress
    ) -> ChecksResult:
        return await self._workers.checks(recipe, settings, progress)

    async def lighter(
        self, recipe: Recipe, settings: CheckSettings, progress: Progress
    ) -> LighterResult:
        return await self._workers.lighter(recipe, settings, progress)

    async def chat(self, request: ChatRequest, settings: AppSettings) -> ChatResult:
        # Errors of the CAD core go back to the AI, so that it can correct its part.
        return await self._ai.chat(request, settings, try_build=self._workers.build)

    async def provider_status(self, settings: AppSettings) -> ProviderStatus:
        return await self._ai.provider_status(settings)

    def save_key(self, provider: KeyProvider, key: str, address: str) -> None:
        self._keys.save(provider, key, address)

    def delete_key(self, provider: KeyProvider) -> None:
        self._keys.delete(provider)

    def has_key(self, provider: KeyProvider, address: str) -> bool:
        return bool(self._keys.exists(provider, address))

    def key_address(self) -> str | None:
        return self._keys.stored_for()

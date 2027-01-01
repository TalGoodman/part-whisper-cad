"""The local server. It listens on 127.0.0.1 only and calls no one except a chosen AI provider.

Skeleton: the addresses and message types are final, the work behind them is connected later.

Owner: main session.
"""

from __future__ import annotations

from typing import Literal, NoReturn

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from starlette.middleware.base import RequestResponseEndpoint

from part_whisper import __version__
from part_whisper.contracts import BuildResult, ChatRequest, ChatResult, ExampleInfo
from part_whisper.server.models import (
    AppSettings,
    ErrorMessage,
    Example,
    FeedbackLinks,
    Health,
    Job,
    KeyInput,
    KeyProvider,
    ProviderStatus,
    RecipeRequest,
    SettingsView,
)

LOCAL_NAMES = frozenset({"127.0.0.1", "localhost"})


def _not_connected() -> NoReturn:
    raise HTTPException(status_code=501, detail="This part of PartWhisper is not connected yet.")


def is_local_request(request: Request) -> bool:
    """Refuse other websites that try to reach this server through the user's browser."""
    host = request.headers.get("host", "")
    if host.rsplit(":", 1)[0] not in LOCAL_NAMES:
        return False
    origin = request.headers.get("origin")
    if origin is not None and origin != f"http://{host}":
        return False
    return request.headers.get("sec-fetch-site", "same-origin") in {"same-origin", "none"}


def create_app() -> FastAPI:
    app = FastAPI(
        title="PartWhisper",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        responses={400: {"model": ErrorMessage}, 503: {"model": ErrorMessage}},
    )

    @app.middleware("http")
    async def only_local(request: Request, call_next: RequestResponseEndpoint) -> Response:
        if not is_local_request(request):
            return JSONResponse(
                {"message": "Only this computer may use it.", "code": "not_local"}, 403
            )
        return await call_next(request)

    @app.get("/api/health")
    async def health() -> Health:
        return Health(version=__version__, ready=False)

    @app.get("/api/examples")
    async def examples() -> list[ExampleInfo]:
        _not_connected()

    @app.get("/api/examples/{example_id}")
    async def example(example_id: str) -> Example:
        _not_connected()

    @app.post("/api/build")
    async def build(request: RecipeRequest) -> BuildResult:
        """Build, measure and mesh a part. Used after every slider move."""
        _not_connected()

    @app.post("/api/checks")
    async def start_checks(request: RecipeRequest) -> Job:
        """Start the stress and print checks in the background."""
        _not_connected()

    @app.post("/api/lighter")
    async def start_lighter(request: RecipeRequest) -> Job:
        """Start the search for a lighter version."""
        _not_connected()

    @app.get("/api/jobs/{job_id}")
    async def job(job_id: str) -> Job:
        _not_connected()

    @app.delete("/api/jobs/{job_id}")
    async def cancel_job(job_id: str) -> Job:
        _not_connected()

    @app.post("/api/chat")
    async def chat(request: ChatRequest) -> ChatResult:
        _not_connected()

    @app.post("/api/export/{kind}")
    async def export(kind: Literal["step", "stl", "script"], request: RecipeRequest) -> Response:
        """The finished part as a file."""
        _not_connected()

    @app.post("/api/report")
    async def report(request: RecipeRequest) -> Response:
        """A one-page HTML report with views, table, checks and assumptions."""
        _not_connected()

    @app.get("/api/settings")
    async def settings() -> SettingsView:
        _not_connected()

    @app.put("/api/settings")
    async def save_settings(settings: AppSettings) -> SettingsView:
        _not_connected()

    @app.put("/api/keys/{provider}", status_code=204)
    async def save_key(provider: KeyProvider, body: KeyInput) -> None:
        """Store a key in the credential store of this computer. It is never sent back."""
        _not_connected()

    @app.delete("/api/keys/{provider}", status_code=204)
    async def delete_key(provider: KeyProvider) -> None:
        _not_connected()

    @app.get("/api/provider")
    async def provider_status() -> ProviderStatus:
        _not_connected()

    @app.get("/api/feedback-links")
    async def feedback_links() -> FeedbackLinks:
        _not_connected()

    return app

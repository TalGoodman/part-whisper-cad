"""The local server. It listens on 127.0.0.1 only and calls no one except a chosen AI provider.

Owner: main session.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import re
from collections.abc import AsyncIterator, Coroutine
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, get_args

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import RequestResponseEndpoint

from part_whisper import __version__
from part_whisper.ai.keys import KeyStoreError
from part_whisper.contracts import (
    BuildResult,
    ChatRequest,
    ChatResult,
    ChecksResult,
    ExampleInfo,
    LighterResult,
    recipe_hash,
)
from part_whisper.i18n import Translator
from part_whisper.recipe.schema import Recipe
from part_whisper.server.backend import Backend, ExportKind
from part_whisper.server.jobs import JobStore, Progress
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
    ReportRequest,
    SavedPart,
    SavedPartInfo,
    SavedParts,
    SavePartRequest,
    SettingsView,
    Texts,
    TextsRequest,
)
from part_whisper.server.parts import PartsError, PartStore
from part_whisper.server.report import make_report
from part_whisper.server.shared import SharedChecks
from part_whisper.server.store import SettingsStore, load_examples
from part_whisper.worker import WorkerError

log = logging.getLogger(__name__)

LOCAL_NAMES = frozenset({"127.0.0.1", "localhost"})
WEB_FILES = Path(__file__).parents[1] / "web_dist"
Tab = Annotated[str, Header(max_length=40)]
"""The browser tab that asks. Each one has its own checks and its own search."""
GITHUB_ISSUES = "https://github.com/TalGoodman/part-whisper-cad/issues/new"
ANONYMOUS_FEEDBACK: str | None = None
"""Set once the anonymous service is live. Until then the app shows only the GitHub way."""

MAX_BODY = 60_000_000
PAGE_POLICY = (
    "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
    "worker-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)
FILE_TYPES: dict[str, tuple[str, str]] = {
    "step": ("model/step", ".step"),
    "stl": ("model/stl", ".stl"),
    "3mf": ("model/3mf", ".3mf"),
    "pdf": ("application/pdf", ".pdf"),
    "script": ("text/x-python; charset=utf-8", ".py"),
}


def is_local_request(request: Request) -> bool:
    """Refuse other websites that try to reach this server through the user's browser."""
    host = request.headers.get("host", "")
    if host.rsplit(":", 1)[0] not in LOCAL_NAMES:
        return False
    origin = request.headers.get("origin")
    if origin is not None and origin != f"http://{host}":
        return False
    return request.headers.get("sec-fetch-site", "same-origin") in {"same-origin", "none"}


def file_name(recipe: Recipe, ending: str) -> str:
    name = re.sub(r"[^a-z0-9]+", "-", recipe.name.lower()).strip("-")[:60]
    return f"{name or 'part'}{ending}"


def _error(status: int, message: str, code: str) -> JSONResponse:
    return JSONResponse(ErrorMessage(message=message, code=code).model_dump(), status)


def create_app(
    backend: Backend | None = None,
    store: SettingsStore | None = None,
    web_files: Path | None = WEB_FILES,
) -> FastAPI:
    """`backend` is left out only to read the addresses and message types."""
    store = store or SettingsStore()
    parts = PartStore(store.path.parent)
    jobs = JobStore()
    checked = SharedChecks()
    starting: set[asyncio.Task[None]] = set()

    def work() -> Backend:
        if backend is None or not backend.ready:
            raise HTTPException(503, "PartWhisper is still starting. Please wait a moment.")
        return backend

    def checks_key(recipe: Recipe, settings: AppSettings) -> str:
        return recipe_hash(recipe) + settings.checks.model_dump_json()

    async def check(recipe: Recipe, settings: AppSettings, progress: Progress) -> ChecksResult:
        async def start(tell: Progress) -> ChecksResult:
            return await work().checks(recipe, settings.checks, tell)

        return await checked.get(checks_key(recipe, settings), start, progress)

    async def while_connected[T](connection: Request, doing: Coroutine[Any, Any, T]) -> T:
        """Stops the work when the browser stops waiting for the answer."""
        answer = asyncio.create_task(doing)
        # The message was read, so the only thing that can still come is the end of the connection.
        gone = asyncio.ensure_future(connection.receive())
        try:
            await asyncio.wait({answer, gone}, return_when=asyncio.FIRST_COMPLETED)
            if not answer.done():
                raise HTTPException(499, "Stopped.")
            return answer.result()
        finally:
            answer.cancel()
            gone.cancel()

    def view(settings: AppSettings) -> SettingsView:
        names: tuple[KeyProvider, ...] = get_args(KeyProvider)
        has_key = {
            name: backend.has_key(name, settings.base_url) if backend else False for name in names
        }
        other = backend.key_address() if backend and not has_key["openai_compatible"] else None
        return SettingsView(**settings.model_dump(), has_key=has_key, other_key_address=other)

    async def start_backend(chosen: Backend) -> None:
        try:
            await chosen.start()
        except Exception:
            log.exception("The CAD workers could not be started")

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if backend is not None:
            task = asyncio.create_task(start_backend(backend))
            starting.add(task)
            task.add_done_callback(starting.discard)
        yield
        await jobs.stop()
        await checked.stop()
        for task in list(starting):
            task.cancel()
        if backend is not None:
            await backend.stop()

    app = FastAPI(
        title="PartWhisper",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
        responses={400: {"model": ErrorMessage}, 503: {"model": ErrorMessage}},
    )

    @app.middleware("http")
    async def only_local(request: Request, call_next: RequestResponseEndpoint) -> Response:
        if not is_local_request(request):
            return _error(403, "Only this computer may use PartWhisper.", "not_local")
        # Without a length ("chunked") the size is only known when it is too late. No browser page
        # of ours sends such a request.
        size = request.headers.get("content-length", "0")
        if (
            not (size.isascii() and size.isdigit() and len(size) < 12)
            or int(size) > MAX_BODY
            or "transfer-encoding" in request.headers
        ):
            return _error(413, "This request is too large.", "too_large")
        if request.method in {"POST", "PUT"} and not request.headers.get(
            "content-type", ""
        ).startswith("application/json"):
            return _error(415, "This request has the wrong type.", "wrong_type")
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers.setdefault("Content-Security-Policy", PAGE_POLICY)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, error: StarletteHTTPException) -> JSONResponse:
        codes = {404: "not_found", 503: "starting"}
        return _error(error.status_code, str(error.detail), codes.get(error.status_code, "error"))

    @app.exception_handler(KeyStoreError)
    async def key_not_stored(_: Request, error: KeyStoreError) -> JSONResponse:
        return _error(400, str(error), "key_not_stored")

    @app.exception_handler(WorkerError)
    async def no_result(_: Request, error: WorkerError) -> JSONResponse:
        return _error(400, error.problem.message, error.problem.code)

    @app.exception_handler(PartsError)
    async def part_not_stored(_: Request, error: PartsError) -> JSONResponse:
        return _error(error.status, str(error), error.code)

    @app.exception_handler(RequestValidationError)
    async def wrong_request(_: Request, error: RequestValidationError) -> JSONResponse:
        """Name the place and the reason, but never repeat the input: it could hold a key."""
        first = error.errors()[0]
        place = ".".join(str(part) for part in first["loc"] if part != "body")
        return _error(400, f"{place}: {first['msg']}"[:300], "invalid")

    @app.exception_handler(Exception)
    async def unexpected(_: Request, error: Exception) -> JSONResponse:
        log.error("Unexpected error", exc_info=error)
        return _error(500, "Something went wrong inside PartWhisper.", "internal")

    @app.get("/api/health")
    async def health() -> Health:
        return Health(version=__version__, ready=backend is not None and backend.ready)

    @app.get("/api/examples")
    async def examples() -> list[ExampleInfo]:
        return [example.info for example in load_examples().values()]

    @app.get("/api/examples/{example_id}")
    async def example(example_id: str) -> Example:
        found = load_examples().get(example_id)
        if found is None:
            raise HTTPException(404, "This example does not exist.")
        return found

    # These wait for the disk, so they are no "async" functions: they run beside everything else.

    @app.get("/api/parts")
    def saved_parts() -> SavedParts:
        """The saved parts, newest first."""
        return parts.all()

    @app.post("/api/parts")
    def save_new_part(request: SavePartRequest) -> SavedPartInfo:
        return parts.add(request)

    @app.get("/api/parts/{part_id}")
    def saved_part(part_id: str) -> SavedPart:
        return parts.get(part_id)

    @app.put("/api/parts/{part_id}")
    def save_part(part_id: str, request: SavePartRequest) -> SavedPartInfo:
        return parts.update(part_id, request)

    @app.delete("/api/parts/{part_id}", status_code=204)
    def delete_part(part_id: str) -> None:
        """The part can be brought back for an hour."""
        parts.delete(part_id)

    @app.post("/api/parts/{part_id}/restore")
    def restore_part(part_id: str) -> SavedPartInfo:
        return parts.restore(part_id)

    @app.get("/api/parts/{part_id}/picture")
    def saved_picture(part_id: str) -> Response:
        picture = parts.picture(part_id)
        if picture is None:
            raise HTTPException(404, "This part has no picture.")
        return Response(base64.b64decode(picture), media_type="image/png")

    @app.post("/api/build")
    async def build(request: RecipeRequest) -> BuildResult:
        """Build, measure and mesh a part. Used after every slider move."""
        return await work().build(request.recipe)

    @app.post("/api/checks")
    async def start_checks(request: RecipeRequest, x_tab: Tab = "") -> Job:
        """Start the stress and print checks in the background."""
        work()
        recipe, settings = request.recipe, store.load()
        key, mark = checks_key(recipe, settings), recipe_hash(recipe)
        jobs.cancel_outdated("lighter", mark, x_tab)
        if result := checked.known(key):
            return jobs.finished("checks", mark, result)

        async def run(progress: Progress) -> ChecksResult:
            return await check(recipe, settings, progress)

        return jobs.start("checks", mark, run, x_tab)

    @app.post("/api/lighter")
    async def start_lighter(request: RecipeRequest, x_tab: Tab = "") -> Job:
        """Start the search for a lighter version."""
        ready, settings = work(), store.load()

        async def run(progress: Progress) -> LighterResult:
            return await ready.lighter(request.recipe, settings.checks, progress)

        return jobs.start("lighter", recipe_hash(request.recipe), run, x_tab)

    @app.get("/api/jobs/{job_id}")
    async def job(job_id: str) -> Job:
        found = jobs.get(job_id)
        if found is None:
            raise HTTPException(404, "This calculation is no longer known. Please start it again.")
        return found

    @app.delete("/api/jobs/{job_id}")
    async def cancel_job(job_id: str) -> Job:
        found = jobs.cancel(job_id)
        if found is None:
            raise HTTPException(404, "This calculation is no longer known.")
        return found

    @app.post("/api/chat")
    async def chat(request: ChatRequest, connection: Request) -> ChatResult:
        """Ask the AI. It stops when the browser stops waiting, because it can cost money."""
        return await while_connected(connection, work().chat(request, store.load()))

    @app.post("/api/export/{kind}")
    async def export(kind: ExportKind, request: RecipeRequest, connection: Request) -> Response:
        """The finished part as a file. A 3MF file waits for the print check of this part."""
        ready, printing = work(), None
        if kind == "3mf":
            waiting = check(request.recipe, store.load(), lambda *_: None)
            printing = (await while_connected(connection, waiting)).printing
        data = await ready.export(request.recipe, kind, printing)
        media_type, ending = FILE_TYPES[kind]
        name = file_name(request.recipe, ending)
        headers = {"Content-Disposition": f'attachment; filename="{name}"'}
        return Response(data, media_type=media_type, headers=headers)

    @app.post("/api/report")
    async def report(request: ReportRequest) -> Response:
        """A one-page HTML report with views, table, checks and assumptions."""
        built = await work().build(request.recipe)
        if not built.ok:
            reason = built.problems[0].message if built.problems else "The part can't be built."
            raise HTTPException(400, reason)
        checks = checked.known(checks_key(request.recipe, store.load()))
        # In a thread of its own, because nobody else should wait for it.
        html = await asyncio.to_thread(
            make_report, request.recipe, built, checks, request.pictures, language=request.language
        )
        name = file_name(request.recipe, "-report.html")
        headers = {"Content-Disposition": f'attachment; filename="{name}"'}
        return Response(html, media_type="text/html; charset=utf-8", headers=headers)

    @app.post("/api/texts")
    def texts(request: TextsRequest) -> Texts:
        """Everything inside is English. The browser asks here for the language of its user."""
        translate = Translator(request.language)
        return Texts(texts=[translate(text) for text in request.texts])

    @app.get("/api/settings")
    async def settings() -> SettingsView:
        return view(store.load())

    @app.put("/api/settings")
    async def save_settings(settings: AppSettings) -> SettingsView:
        store.save(settings)
        return view(settings)

    @app.put("/api/keys/{provider}", status_code=204)
    async def save_key(provider: KeyProvider, body: KeyInput) -> None:
        """Store a key in the credential store of this computer. It is never sent back."""
        work().save_key(provider, body.key, body.address)

    @app.delete("/api/keys/{provider}", status_code=204)
    async def delete_key(provider: KeyProvider) -> None:
        work().delete_key(provider)

    @app.get("/api/provider")
    async def provider_status() -> ProviderStatus:
        return await work().provider_status(store.load())

    @app.get("/api/feedback-links")
    async def feedback_links() -> FeedbackLinks:
        return FeedbackLinks(
            version=__version__, github_url=GITHUB_ISSUES, anonymous_url=ANONYMOUS_FEEDBACK
        )

    @app.api_route(
        "/api/{rest:path}", methods=["GET", "POST", "PUT", "DELETE"], include_in_schema=False
    )
    async def unknown(rest: str) -> None:
        raise HTTPException(404, "This address does not exist.")

    if web_files is not None and (web_files / "index.html").is_file():
        app.mount("/", StaticFiles(directory=web_files, html=True), name="web")
    return app

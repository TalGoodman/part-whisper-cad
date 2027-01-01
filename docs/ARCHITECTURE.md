# Architecture

```text
browser (React, three.js)
   |  JSON over http://127.0.0.1
local server (FastAPI)  ---->  AI provider, only when the user chats
   |  JSON over pipes
worker processes        build worker: fast, answers sliders
                        check worker: slow, stress, print check, "make it lighter"
```

- The browser sends the whole recipe with every request. The server keeps no part, so undo is a list
  of recipes in the browser.
- CadQuery, Netgen and the stress calculation run only in worker processes with a time limit and a
  memory limit. A crash or a hang ends the worker, not the app.
- Every result carries the `recipe_hash` it belongs to. A result with another hash is outdated.

## Who owns what

| Folder or file | Owner |
| --- | --- |
| `recipe/schema.py`, `contracts.py`, `built_part.py`, `server/`, `cli.py`, `.github/workflows/`, `scripts/` | main session |
| `recipe/formula.py`, `geometry/`, `worker/`, `export/` | geometry |
| `checks/`, `docs/ENGINEERING.md` | engineering-checks |
| `ai/`, `evals/` | ai-designer |
| `web/`, `src/part_whisper/web_dist/`, `docs/gallery/`, `docs/visual/` | web-ui |
| `feedback/`, `.github/ISSUE_TEMPLATE/`, `.github/feedback-replies/`, `.claude/skills/feedback-round/` | feedback-builder |
| README and the other documents | docs-writer |

Tests live in `tests/<area>/` and belong to the owner of the area. An agent that needs a change in
another area, or a new dependency, asks for it in its report.

## Functions between the areas

Names and signatures are fixed.

```python
# geometry, inside a worker process
part_whisper.geometry.build_part(recipe: Recipe) -> BuiltPart        # raises BuildError
part_whisper.geometry.describe(part: BuiltPart) -> BuildResult       # measure, mesh, dimension lines, rows
part_whisper.geometry.triangulate(part: BuiltPart, tolerance: float = 0.1) -> Triangles
part_whisper.export.export_part(part: BuiltPart, kind: Literal["step", "stl", "script"]) -> bytes

# engineering-checks, inside a worker process
part_whisper.checks.run_checks(part: BuiltPart, settings: CheckSettings, progress: Progress) -> ChecksResult
part_whisper.checks.make_lighter(recipe: Recipe, settings: CheckSettings,
                                 build: Callable[[Recipe], BuiltPart], progress: Progress) -> LighterResult
part_whisper.checks.weight_g(volume_mm3: float, material: Material) -> float
# Progress = Callable[[float, str], None]: share done from 0 to 1, and a short text for the user

# geometry, called by the server
part_whisper.worker.Workers.start() / .stop()
await Workers.build(recipe) -> BuildResult
await Workers.export(recipe, kind) -> bytes
await Workers.checks(recipe, settings, progress) -> ChecksResult      # can be cancelled
await Workers.lighter(recipe, settings, progress) -> LighterResult    # can be cancelled

# ai-designer, called by the server
await part_whisper.ai.chat(request: ChatRequest, settings: AppSettings) -> ChatResult
await part_whisper.ai.provider_status(settings: AppSettings) -> ProviderStatus
part_whisper.ai.keys.save(provider, key) / .delete(provider) / .exists(provider)
```

"Make it lighter" is recognised by the AI code, which only returns `action: "make_lighter"`. The
search itself is done by `checks.make_lighter`, without any AI.

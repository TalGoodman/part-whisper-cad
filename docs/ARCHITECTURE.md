# Architecture

```text
browser (React, three.js)
   |  JSON over http://127.0.0.1
local server (FastAPI)  ---->  AI provider, only when the user chats
   |  JSON over pipes
worker processes        build worker: fast, answers sliders
                        check worker: slow, stress, print check, "make it lighter"
```

- The browser sends the whole recipe with every request. The server does not know which part is open,
  so undo is a list of recipes in the browser.
- Saved parts are files next to the settings, one per part (`server/parts.py`). A file holds the recipe,
  the time, a small picture and the size for the list. Nothing else that was measured or checked is
  stored: it is made again after opening.
- CadQuery, Netgen and the stress calculation run only in worker processes with a time limit and a
  memory limit. A crash or a hang ends the worker, not the app.
- Every result carries the `recipe_hash` it belongs to. A result with another hash is outdated.
- Everything inside is English: recipes, results and saved parts. The browser asks `POST /api/texts`
  for the texts of an answer in German or Hebrew and shows them (`i18n/`, `web/src/i18n/`). See
  docs/TRANSLATING.md.

## Who owns what

| Folder or file | Owner |
| --- | --- |
| `recipe/schema.py`, `contracts.py`, `built_part.py`, `server/`, `cli.py`, `.github/workflows/`, `scripts/` | main session |
| `recipe/formula.py`, `geometry/`, `worker/`, `export/` | geometry |
| `checks/`, `docs/ENGINEERING.md` | engineering-checks |
| `ai/`, `evals/` | ai-designer |
| `web/`, `src/part_whisper/web_dist/`, `src/part_whisper/i18n/`, `docs/gallery/`, `docs/visual/` | web-ui |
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
part_whisper.export.export_part(part: BuiltPart, kind: Literal["step", "stl", "3mf", "pdf", "script"], printing: PrintResult | None = None) -> bytes

# engineering-checks, inside a worker process
part_whisper.checks.run_checks(part: BuiltPart, settings: CheckSettings, progress: Progress) -> ChecksResult
part_whisper.checks.make_lighter(recipe: Recipe, settings: CheckSettings,
                                 build: Callable[[Recipe], BuiltPart], progress: Progress) -> LighterResult
part_whisper.checks.weight_g(volume_mm3: float, material: Material) -> float
# Progress = Callable[[float, str], None]: share done from 0 to 1, and a short text for the user

# geometry, called by the server
part_whisper.worker.Workers.start() / .stop()
await Workers.build(recipe) -> BuildResult
await Workers.export(recipe, kind, printing=None) -> bytes   # 3MF needs the finished print check
await Workers.checks(recipe, settings, progress) -> ChecksResult      # can be cancelled
await Workers.lighter(recipe, settings, progress) -> LighterResult    # can be cancelled

# ai-designer, called by the server
await part_whisper.ai.chat(request: ChatRequest, settings: AppSettings) -> ChatResult
await part_whisper.ai.provider_status(settings: AppSettings) -> ProviderStatus
part_whisper.ai.keys.save(provider, key) / .delete(provider) / .exists(provider)
```

"Make it lighter" is recognised by the AI code, which only returns `action: "make_lighter"`. The
search itself is done by `checks.make_lighter`, without any AI.

## How a description becomes a part

1. **Understand** (`ai/facts.py`): the AI writes down what the user said: sizes, load, screws, material.
   Our code compares every value with the text. Only values that stand there count as "you said so".
2. **A tested design** (`ai/usual.py`): for usual things such as lids, caps, hooks or trays, our own code
   has a design and fills in the sizes. The AI is not asked again.
3. **Everything else** takes one of two ways:
   - **Pieces** (`ai/by_pieces.py`), for models on the own computer: the AI only names simple pieces and
     cuts and says where they sit ("a peg on the front of the board, four in a row"). Our code works out
     the positions, makes room, adds sliders and repairs usual slips.
   - **Features** (`ai/draft.py`), for AI services with large models: the AI writes the features of the
     recipe itself and may use all of them. It is also the last resort after the pieces.
4. **Build and look** (`ai/repair.py`, `ai/sense.py`): the part is built and measured. When something is
   missing, the AI gets the exact problems back, at most twice.
5. **Describe** (`ai/describe.py`): our code writes the sentence about the part from the finished solid.
   The AI never describes the part. What is missing is named. A part without a tested design comes with
   the advice to look at it from all sides.

**Where the user reads words of the AI.** Three kinds of answers come without a part: which wishes
contradict each other, a question with its choices before a part is made, and a question when a change is
unclear. With a part come: one sentence about a feature that a change has added or removed, the names of
pieces and features, the labels of the sliders, the names of sizes that are missing, and things to check
yourself. In all of them `ai/wording.py` cuts out promises, web addresses and requests for a key or a
password, as far as its word lists go. The page shows these words as plain text, never as a link.

Chat changes (`ai/edits.py`) are a few small operations on the recipe, checked against the text in the
same way.

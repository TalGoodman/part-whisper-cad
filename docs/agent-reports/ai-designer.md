# ai-designer: reports

## 2027-01-01: the AI side for Milestone 1

Model running on: Opus 5.6 (claude-opus-5-6)

### Goal
From a description in plain words to a valid recipe, small changes by chat, four providers, recorded
chats without an AI, and an evaluation that code can check.

### What I did
- **Two steps for a new part.** Step 1 reads the facts and picks a shape family (about 1,000 tokens).
  Step 2 designs the part with only the features of that family and two examples (about 2,000
  tokens). The full recipe schema has 34,000 characters. The model only fills in a short draft, and
  our code adds the rest: requirements, slider ranges, how each size is measured, screw clearances.
- **Checks before CAD.** `layout.py` works out positions and sizes by arithmetic and tells the AI
  what is wrong in words it can use. Errors go back at most twice. A valid part that misses a wish is
  still shown, and the message says what is missing.
- **"You said so" is checked against the text**, in English, German and Hebrew, with inches,
  fractions and decimal commas. The AI can't claim it.
- **Changes** are operations: set a value, add, change or remove a feature, set a requirement.
  Locked values change only when the message asks for it, no matter what the AI says. "Make it
  lighter" returns only the action.
- **Questions** only when nothing concrete was said or wishes contradict each other, at most two.
- **Refusals** are fixed texts with the closest alternative.
- **Strength claims are cut** from texts of the AI ("designed to withstand 200 N"). Uses such as
  swings, vehicles or climbing are also found by a word list, so the notice does not depend only on
  the AI.
- **Keys** only in the credential store or in environment variables. Errors of a provider are
  replaced by our own texts. Keys go only to https addresses, this computer or the home network.
- **Cost** is estimated before each request of a paid provider, corrections included. Above the limit,
  or when the price is unknown, the user is asked first.
- **Recorded chat** of the wall bracket: description, "make it lighter", "add a fillet".
  `part_whisper.ai.recorded_steps(example_id: str) -> list[RecordedStep]` takes the id of an example,
  such as "wall_bracket", and returns its steps in order, or an empty list. The lighter step has the
  action "make_lighter" and an unchanged recipe. Its result is not recorded.
- **Evaluation:** 20 descriptions and 6 changes, `uv run python -m evals.run --model <name>`. A new
  file in `evals/cases/` adds cases. `--build` also builds the parts and checks the measured values.

### What works for small models
- A first step that chooses the shape family, a short draft schema, and examples near the wish.
- Hooks from three blocks instead of a drawn outline.
- Thinking off and 8,192 tokens of context.
- A second correction that starts afresh. With their last answer in view, small models copy it.
- With a schema, Ollama returned the keys of granite4.2:8b in alphabetical order. The type of a
  feature then comes last, and the design was useless. The code notices this in the first step and
  asks for plain JSON from then on.
- Small slips of such answers are repaired ("inches", a screw as a parameter, undeclared height).

### Trials on the laptop (short, not the full evaluation)
These are the 26 own cases (20 descriptions, 6 changes), checked on the recipe and not on a built part.
I improved the instructions and the code with the same cases, so the numbers are likely better than
for new descriptions. The 10 descriptions of the main session are the fair test.

| Model | Passed | Median time | Code |
| --- | --- | --- | --- |
| qwen3.5:9b, first full trial | 18 of 26 | not noted | early |
| qwen3.5:9b, last full trial | 24 of 26 | 15.9 s | before the last three fixes |
| granite4.2:8b, only full trial | 19 of 26 | 24.2 s | older than the last qwen trial |

- The two failures of the last qwen trial were `hebrew_shelf` (used a height that it never declared)
  and `special_use_swing` (labelled "medical"). After fixes I repeated these two once.
  `hebrew_shelf` passed. `special_use_swing` got the right label and failed on a new point: four
  holes and a ring over the same four places were counted as 16. The counting is fixed and the saved
  recipe now counts 4, but I did not ask the model again. There is no full trial with the final code.
- Results differ from run to run.
- I built the 18 recipes of the last full trial and the 2 repeated ones with a copy of the geometry
  branch. Each became one solid. The only failed check was the "medical" label. In `german_hook` one
  size can't be measured.
- Granite failed a fillet change, `bracket_8kg`, `very_short_washer`, `hebrew_plate`,
  `impossible_gear` (fixed since, not repeated), `special_use_swing` and `knob_in_space`.
- Recommended default: qwen3.5:9b.

### Files
`src/part_whisper/ai/`, `evals/`, `tests/ai/`, `tests/evals/`, this report.

### Tests
- `pytest -m "not ollama"` for the whole repo: 293 passed.
- The one test with the mark `ollama`: passed with the local model.
- format, lint, types, private and licenses pass. Pyright on `evals/` has 0 errors.
- All tests use prepared answers. The tests import `httpx2`, which comes with `anthropic`.

### Open issues
- Anthropic and OpenAI-compatible services are tested only against prepared answers, because no paid
  API may be called. The limit for the complexity of a schema is not published. When a schema is
  refused, the code sends it as text instead.
- The `--build` option of the evaluation is tested only with stand-in workers, because
  `part_whisper.worker` does not exist on this branch.
- `recipe/formula.py` is still a stub on this branch. `tests/ai/conftest.py` holds a stand-in that
  switches itself off when the real one is there. Then it can be deleted.
- Curved outlines (clips, clamps) are likely the hardest shapes for local models. No case tests them.
- The word lists know only English, German and Hebrew.
- Texts for the user are in English, also after a German or Hebrew description.
- Claude can decline a request. The beta option that lets another model answer then is not used.

### Changes needed from others (main session)
1. `server/real_backend.py`: call `ai.chat(request, settings, try_build=self._workers.build)`. Then
   the AI can also correct what only the CAD core notices. The argument is optional.
2. `server/store.py`: fill `Example.recorded_chat` from `recorded_steps(example_id)` and set
   `has_recorded_chat`.
3. `server/app.py`: show the message of `ai.keys.KeyStoreError` when a key can't be saved. It is
   written for the user and never holds the key.
4. `AppSettings`: two optional prices per million tokens for a model that we don't know. Without them
   the user is asked before every request to such a model.
5. `AppSettings.ask_above_usd`: with 0.05 the user is asked before every request to Opus 5.6 and every
   new part with Sonnet 5.6. The careful estimates are $0.11 and $0.055 per new part. Real costs are
   not measured. A higher default may suit better, which is for the main session to decide.
6. `pyproject.toml`: add `evals` to the folders that pyright checks. It passes today.
7. Web: send the answers as `{question.id: choice.id}` with the original message. The ids are readable
   texts, because the server keeps no questions.

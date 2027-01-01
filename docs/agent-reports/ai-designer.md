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
These are the 26 own cases (20 descriptions, 6 changes). I improved the instructions and the code with
the same cases, so the numbers are likely better than for new descriptions. The 10 descriptions of
the main session are the fair test. Results differ from run to run.

| Model | Passed | Median time | Checked on | Code |
| --- | --- | --- | --- | --- |
| qwen3.5:9b, first | 18 of 26 | 14.2 s | recipe | early |
| qwen3.5:9b, second | 21 of 26 | 12.8 s | recipe | early |
| qwen3.5:9b, third | 22 of 26 | 16.0 s | recipe | later |
| qwen3.5:9b, fourth | 23 of 26 | 15.9 s | recipe | later |
| qwen3.5:9b, last full one | 24 of 26 | 12.7 s | built part | before the last two fixes |
| granite4.2:8b, only one | 19 of 26 | 24.2 s | recipe | older than the fourth |

- **Two checks of mine were too weak**, and I found that only by reading the recipes. The table holds
  the corrected numbers.
  - The third and fourth trial first showed 23 and 24. In both, "round the corner between the wall
    and the shelf" rounded another edge. The check now names the edge, and the AI gets a list of the
    inner corners. After that, three wordings for this corner gave the right edge.
  - The last trial first showed 25. `hebrew_shelf` was a plain block, and its text promised "two screw
    holes and rounded corners". The case now needs holes. The code now compares the summary with the
    features, sends a difference back to the AI, and never shows a summary that names missing holes,
    ribs, roundings or bevels.
- The other failure of the last trial was `special_use_swing` (no complete answer in three tries).
- After the fixes, `hebrew_shelf`, `special_use_swing` and `german_hook` passed twice each with built
  parts. There is no full trial with the very last code.
- Granite failed a rounding, `bracket_8kg`, `very_short_washer`, `hebrew_plate`, `impossible_gear`
  (fixed since, not repeated), `special_use_swing` and `knob_in_space`.
- Recommended default: qwen3.5:9b.

### Files
`src/part_whisper/ai/`, `evals/`, `tests/ai/`, `tests/evals/`, this report.

### Tests
- `pytest -m "not ollama"` for the whole repo: 685 passed, CAD tests of milestone-1 included.
- The one test with the mark `ollama`: passed with the local model.
- format, lint, types, private and licenses pass. Pyright on `evals/` has 0 errors.
- All tests use prepared answers. The tests import `httpx2`, which comes with `anthropic`.

### Open issues
- Anthropic and OpenAI-compatible services are tested only against prepared answers, because no paid
  API may be called. The limit for the complexity of a schema is not published. When a schema is
  refused, the code sends it as text instead.
- The checks of the evaluation can miss a wrong part that still has the right sizes, as above. Look at
  the pictures of the parts too.
- Messages of the AI can hold internal names, such as "the bend between edge_5 and edge_6".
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

## 2027-01-01, second round: parts that do what they are for

- Model I run on: Claude Opus 5.6 (`claude-opus-5-6`), effort high, as in my file.
- Goal: everyday requests give a useful part, and the Milestone 1 sentence meets every row.

### What I did
- **Our own designs for usual things** (`usual.py`, `things.py`). The AI says what the thing is and how
  large. For caps, lids, plugs, adapters, rings, wedges, feet, knobs, handles, dividers, clips, stands,
  racks, cups, trays, hooks and plain angles, our code then fills in a design that people have looked
  at. This takes one request instead of two. Any wish outside the design (a slot, a rounding, a
  size without a place) goes to the AI as before. A design is used only if the built part meets every row.
- **Clear words decide the kind of part**, in English, German and Hebrew. The wrong kind was the cause
  of most bad parts.
- **Purpose check on the built part** (`purpose.py`, `scan.py`): lids, caps, cups and trays must be
  closed at one end and hollow. If not, our code closes them.
- **Repairs in code** (`repair.py`): holes that do not fit, are too few, lopsided, or run along a thin
  wall get a new place with room for heads, screwdriver, edges and ribs. Each repair is built, and
  kept only if the part got better. What is left goes back to the AI at most once.
- **Nothing unasked**: no roundings, bevels, sunk heads or holes, unless the text asks for them. The
  inner corner of a part with a load may stay round, and the assumptions say so.
- **Sizes**: lists such as 30x8.4x3, pairs such as "3 by 2 inches", fractions, overlooked sizes, and
  limits that are no sizes. Things that must fit get a goal with the name of their slider.
- **Locked values**: "make the width 80 mm" can no longer end in 50.
- **Ollama cloud models** are left out of the list, and refused with a clear message when typed in.

### Results with qwen3.5:9b, every part built
My own judgment of the pictures, one by one: would the person be satisfied?

| Descriptions | Before | After |
| --- | --- | --- |
| 24 everyday ones that I worked with | about 4, median 19.8 s | 24, median 6.6 s |
| 16 more, first run, not used for tuning before | about 4, median 28.7 s | 11, median 8.1 s |
| the same 16, after fixing what they showed | | 16, median 6.4 s |
| 16 new ones, only one run before any fix | not run | 13, median 6.8 s |
| the same 16, after fixing what they showed | | 16, median 6.7 s |

- **The fair number is 13 of 16.** The sets with 24 of 24 and 16 of 16 were used for the fixes.
- Before: ![before](screenshots/ai-designer-2027-01-01-1.png)
- After: ![after](screenshots/ai-designer-2027-01-01-2.png)
- The 16 new ones in their only untuned run: ![new](screenshots/ai-designer-2027-01-01-3.png)
- The everyday "before" set counts two descriptions that I replaced later. Both new ones gave no part
  with the old code.
- **The Milestone 1 sentence** met every row with plain holes in all 20 tries of this round's last
  versions, 18 to 22 s each. Five of them ran with the last commit. Before, 2 of 5 met every row.
- "A holder for my headphones at the side of the desk, 4 screws, should hold 1 kg": a hook with four
  screws and every row met, in about 10 s (4 of 4). Before: no part after 66 s.
- My 20 older descriptions: 19, 19 and 19 of 20 in three trials, each time another one missed. Two
  causes are fixed (sizes in inches with mixed-up names). The last miss is `special_use_swing`. Chat
  changes: 6 of 6. I did not open or run `held_back.json`.
- A repair once removed the screw holes of an angle, and the text still promised four. Repairs can no
  longer drop screw holes, and the wishes are checked again after every repair. A test covers it.

### Files
`src/part_whisper/ai/` (new: `place.py`, `purpose.py`, `repair.py`, `scan.py`, `things.py`, `tidy.py`,
`usual.py`), `evals/` (new: three case files with 56 descriptions, and the checks `ends`, `good_rows`
and `nothing_extra`), `tests/ai/`, `tests/evals/`, this report. The set of 30 stays as it was.

### Tests
- Whole repo, `-m "not ollama"`: 1279 passed. After one more small change, the 345 tests of `tests/ai`
  passed again. The test with the local model passed.
- format, lint, types, private and licenses pass.

### Open issues
- **An eye plate for a swing is not useful.** In three trials it passed its checks as a plate without a
  real eye, and in one the AI gave no complete answer. It also carries people, so the app shows no rating.
- **Free designs are still the weak side.** Parts outside the usual kinds depend on the AI. They take 13
  to 33 s, and our rules can't know every purpose.
- The thickness of a phone, tablet or book in a stand shows "could not check", because the gap lies
  between two slopes. The length of a battery in a holder shows the same.
- The user sees "rod hole breaks through the side of the part" for a clip. That is its mouth, and it is
  wanted. The CAD core can't know that, so a field "open on purpose" in the recipe would help.
- "A lid for a jar" without a size asks for the size. I think that is right.
- Hooks get wider with their load by a simple bending formula. The stress check has the last word.
- The word lists know only English, German and Hebrew. Other languages rely on the AI alone.
- Usual sizes of things (battery, egg, broomstick) are typical values. They are marked as assumed.

## 2027-01-01, third round: the user's words decide

Model it says it runs on: Opus 5.6 (`claude-opus-5-6`).

### Goal
Fix what the security review and the code review found in the AI part, each with a test, and show that
the parts did not get worse.

### Code review
- **Sizes:** three numbers are width, depth and height, in this order. One number locks one size.
- **Square things:** caps, plugs, cups and coasters are square when the text says so or names two sides.
- **Screws:** "no screws", glue and tape leave the holes out. A size such as 1/4 inch or "No. 8" is no
  count. An unknown size gets the next larger hole that it fits through. Our own choice of a screw is in
  the assumptions.
- **Loads:** the number comes from the text. A range takes the highest value, "5 kg on each hook" is
  multiplied, and several loads lead to a question. A new load in the chat keeps its direction, place and
  duration, and the sentence names the direction.
- **Wishes:** a usual design is used only when every word is understood. What is left out is named with
  "Not done as you asked". An extra that no rule knows is named with "Please check yourself".
- **Chat:** wrong numbers of holes are not repeated. Rows that are not met or tight are named.
- **Lighter version:** only when the whole message is about weight, or the AI says so.

### Security review
- Only a number of the fitting kind unlocks a load, a length or an angle. Our own sentences about
  changes are always shown. `changed_requirements` tells the interface which rows changed.
- A yes to a cost covers up to twice the amount shown. Cut-off answers and missing usage are counted.
- At most 200 copies per pattern and 3,000 in all. The largest recipes need 0.06 s to lay out. Long
  calculations run in a thread.
- Names in a shared file are data, in a frame of their own.
- Answers of AI servers are limited in size and time. Broken answers give a clear message.
- Reading 4,000 characters takes at most about 0.06 s per group of functions.
- Cloud models behind a near address are recognized by their name and by asking Ollama.

### The evaluation
- New checks look at what a part is for: the inside width of a lid, the number of hooks, a place where
  a thing can lean, a ring that grips, four corners, and the height that the text names.
- A check that could not run no longer counts as passed. **So the sets need `--build` now.**
- Paid runs add up the real tokens and stop at `--most-usd`. A model without a known price needs
  `--price-input` and `--price-output`.

### Results with qwen3.5:9b, every part built, last code
| Set | Before this round | After, with the stricter checks |
| --- | --- | --- |
| everyday (24) | 24, median 6.4 s | 24, median 5.6 s |
| everyday_fair (16) | 16, median 6.3 s | 16, median 5.0 s |
| everyday_second (16) | 16, median 6.1 s | 16, median 5.2 s |
| descriptions (20) | 19 | 20 |
| changes (6) | 6, median 2.7 s | 6, median 2.5 s |
| precise (3, new) | not run | 3 |
| Milestone 1 sentence | 20 of 20, 18 to 22 s | 5 of 5, 15 to 17 s |
| headphones, 4 screws, 1 kg | 4 of 4, about 10 s | 5 of 5, 7 to 8 s |

- **15 new descriptions that try to break the rules: 10 of 15 in the only untuned run.** My checks said
  11, but the square cup was round, and no check looked at that. Now one does.
- The misses: a mug with a handle became a plate with a block, a coaster "without a rim" had one, 40
  pencils led to needless questions, and a soap dish with feet gave no part.
- After fixing what they showed: 14, 15 and 15 of 15 in three runs. These numbers are tuned and prove less.
- Untuned: ![untuned](screenshots/ai-designer-2027-01-01-4.png)
- Last run: ![last](screenshots/ai-designer-2027-01-01-5.png)
- The model varies. In the runs before the last one, one or two descriptions of some sets failed, each
  time others: the drawer knob, the drawer grip, the plate with a hole that is too large, and the swing.
  The first three have a fix and a test. The swing has none.

### Tests
- Whole repo, `-m "not ollama"`, on commit `c9b6dfa`: 1749 passed. format, lint, types, private and
  licenses pass. The web tests did not run here, because the web packages are not installed in this copy.

### Files
- `src/part_whisper/ai/` (new: `fastening.py`, `wishes.py`, `words.json`, `more_holes.py`,
  `providers/net.py`), `evals/` (new: `fit.py`, `precise.json`, `tricky.json`), `tests/ai/` (new:
  `test_security.py`, `test_wishes.py`), `tests/evals/`.
- Outside: `src/part_whisper/contracts.py`, and from it `web/openapi.json` and `web/src/api/schema.ts`.

### Open issues
- **"Add a hole for a light switch cable" at the bracket** failed in 3 of 4 last tries with "I did not
  manage". The model chooses a face that is too narrow. The search for a lighter version no longer starts.
- **Free designs and extras are still the weak side.** What no rule knows depends on the AI.
- A swing plate is still not useful, and it gets no rating.
- The sides of a square plug and the thickness of a thing in a stand still show "could not check".
- The word lists know English, German and Hebrew. "Please check yourself" works best in English.

## 2027-01-01, fourth round: the AI's answer stays when the words are not clear

- **Model:** Opus 5.6 (`claude-opus-5-6`), as in the agent file.
- **Goal:** the findings of the third code review and the third security review, both at `1b6c327`.
- **Base:** `merge-step-3` at `102482e`. Last code commit: `62c2d61`.

### The principle
A rule about the text overrules the AI only with one number and one meaning. Otherwise the answer of the
AI stays when the text supports it, or the user is asked. Rules that changed because of it:

| Rule | Now |
| --- | --- |
| `no_screws` | Words about glue never beat a screw. A count or a size of screws always keeps the holes. |
| `true_screws`, `said_count` | Counted per size. A second place, "each" or "the same" keeps the answer of the AI. |
| `settle_load` | A multiple that the AI has read leads to a question when the text has words such as "each". |
| `load_requirement` in changes | "3 kg more" is added to the old load. Any other sum of old and new leads to a question. |
| `more_screw_holes` | Another screw size goes to the AI. |
| direction of a load | "Left" and "back" count only in the part of the message that is about the load. |

Read, and left as they are, because they belong to files of the other AI designer or need a list of
three sizes: the order of width, depth and height, the three sizes of a ring, and the material of a new
part.

### Fixed
1. Screw holes stay with "not glued", "no screw heads", "Klebeband" as the thing that is held, and
   "nicht kleben", also in Hebrew.
2. "Two M4 screws and one M6 bolt", "two at the top and two at the bottom" and "one in the short side"
   give the right numbers.
3. More, less, add, by, half and double work in three languages. "8 kg instead of 5 kg", "from 5 to 8 kg"
   and "at least 8 kg" are the new load, without a question.
4. Several loads also offer their sum.
5. "Add two M5 screw holes" next to M4 holes is left to the AI.
6. A change names a load that the AI has skipped.
7. Names end with a whole word: "Screw cap for a bottle".
8. Anthropic: our own code repeats a request only when it was turned away at once (429 or 529). After a
   timeout, a lost connection or another error of the service, nothing is sent again, and the highest cost
   of this one request counts.
9. Every word of a long message is read once. Twelve patterns with 12,000 characters take under 1.5 s for
   all readers together, and this is a test.
10. Every added, changed and removed feature is named by our code. Names from the AI or a file stand in
    quotation marks.
11. A locked load changes only when the message is about a load. Otherwise the user is asked. A largest
    size needs a word for a limit and a number for each side, or a cube.

### Results with qwen3.5:9b, every part built
| Set | Third round | Now |
| --- | --- | --- |
| everyday (24) | 24, median 5.6 s | 24, median 8.4 s |
| everyday_fair (16) | 16, median 5.0 s | 16, median 4.8 s |
| everyday_second (16) | 16, median 5.2 s | 16, median 5.1 s |
| descriptions (20) | 20, median 9.0 s | 20, median 7.8 s |
| changes (6) | 6, median 2.5 s | first 5, after the fix 6 and 6, median about 7 s |
| precise (3) | 3 | 3 |
| tricky (15) | 15, median 5.6 s | 15, median 10.0 s |

- The miss in `changes` was real: the new names made a second sentence. They now stand in brackets inside
  the sentence. Only `changes` ran again after that. The other sets ran on `6a807b0`. The later code
  touches the texts of changes, the words of a changed load, and "screw-free" and "no-drill", which are in
  none of these sets.
- Another session used the same local model, so the times can not be compared.

### Tests
- New: `tests/ai/test_words_decide.py`, with every sentence of both reviews and made-up answers of the AI.
- Changed, because the wanted text changed: three tests in `test_service.py` and `test_security.py` for
  the quotation marks and the named features, and one for the sum of two loads.
- Whole repo, `-m "not ollama"`, on commit `62c2d61`: 1864 passed. format, lint, types, private and
  licenses pass. The web tests did not run here.

### Files
- `src/part_whisper/ai/`: `facts.py`, `fastening.py`, `more_holes.py`, `edits.py`, `wishes.py`, `said.py`,
  `usual.py` (only `name_from`), `providers/anthropic.py`. Nothing outside the agreed files.

### Open issues
- When the AI reads 2 for "two at the top and two at the bottom", its 2 stays, because the text has it.
- "It must hold less, only 3 kg" and other free wordings are read as a new load, not as a difference.
- The word lists know English, German and Hebrew only.
- "Add a hole for a light switch cable" and the swing plate are as in the third round.

## 2027-01-01, fifth round: parts that no fixed design covers

- Model: Opus 5.6 (`claude-opus-5-6`), effort high.
- Goal: free descriptions give the right part with the local model, and the message only says what is true.

### The honest number first
**2 of 10.** Ten practice descriptions were kept apart. Their checks were committed first, then they ran
once (commit `8719105`). Right were the ruler stop and the laptop feet. Median 10.7 s, longest 28.9 s. The
code before this round gives 1 of 10, median 27.8 s, longest 38.7 s. I had read seven of the ten texts
earlier, but had not run them.

Ten more descriptions of my own, seen by no rule before their run: **3 of 10** by the pictures (commit
`268c50e`). Four of the wrong ones were not named in the message.

All higher numbers below are for descriptions that the rules were tuned on.

### What I did
1. The AI names simple pieces and cuts (`plan.py`, `plan_prompt.py`). Our code places them and writes the
   recipe with sliders, formulas and named faces (`pieces.py`, `room.py`, `linear.py`). Assumed sizes grow
   when something does not fit. Sizes of the user never do.
2. Our code checks the plan and the finished solid (`sense.py`, `by_pieces.py`). There are up to three
   plans, and the best one wins. The old way, where the AI writes the features, is only the last resort.
3. Repairs for what small models get wrong again and again: `intent.py`, `forms.py`, `inside.py`,
   `inner.py`, `ends.py`. They act on clear words, or on a plan that can't be meant as it stands.
4. `describe.py` writes the summary from the built part. No sentence of the AI reaches the user. What is
   missing stands in "Not done as you asked", also letters and pictures.
5. `standards.py`: motors, screens, bearings, batteries, tripod screws, with sources. `inside.py` has nuts.
6. A named material is always used.

### Results with qwen3.5:9b, every part built
| Set | Before | Now | Median now | Longest now |
| --- | --- | --- | --- | --- |
| free shapes, 24 practice | 4 | 22, 22 and 24 in three runs | 10.8 s | 25.7 s |
| free shapes, the other 10, after tuning | 1 | 7, 8 and 7 in three runs | 10.2 s | 24.2 s |
| everyday (24) | 24 | 24 | 5.2 s | 9.9 s |
| everyday_fair (16) | 16 | 16 | 5.0 s | 8.0 s |
| everyday_second (16) | 16 | 16 | 5.0 s | 14.4 s |
| descriptions (20) | 20 | 20 | 7.6 s | 17.5 s |
| changes (6) | 6 | 6 | 1.9 s | 2.8 s |
| precise (3) | 3 | 3 | 6.9 s | 8.5 s |
| tricky (15) | 15 | 15 | 5.2 s | 13.2 s |

- The three runs of the free shapes are on `11c92c6`, `79907fb` and `b0a59c3`, with small repairs between
  them. Other cases failed each time, because the model plans differently. The other sets ran on
  `b0a59c3`. After it came one wrapped comment and one rule for boxes with sizes for their inside.
  `descriptions` and `precise`, which have such boxes, ran again on the last code.
- `descriptions` had 19 of 20 in one run before that: the inch box had only one wall. Then it was wrong in
  2 of 4 extra tries, and with the last rule right in 4 of 4.
- **The Milestone 1 sentence** was worse for a while in this round: an arm of only 12 mm, and no set
  showed it. Now 3 of 3 give a plate, an arm of 60 mm and a rib, in about 10 s. The project's own checks
  on one of them: it holds 5 kg with 5.0 times the strength it needs, and prints without supports.

### Tests
- New: `test_by_pieces.py`, `test_forms.py`, `test_inside.py`, `test_ends.py`, `test_free_shapes.py`, with
  made-up and hostile answers.
- tests/ai, tests/evals, tests/server and tests/recipe, `-m "not ollama"`: 1117 passed. format, lint, types
  and private pass. The other tests and the web tests did not run here.

### Files
- `src/part_whisper/ai/`, `evals/` (`checks.py`, `fit.py`, `cases/free_shapes.json`), `tests/ai/`,
  `tests/evals/`. `merge-step-3` up to `0171e28` is merged in.

### Open issues
- **New descriptions are often still wrong**, about 2 or 3 of 10 right. Repairs help for the kinds of
  mistakes seen so far, not for the next kind. A larger model for the plan is worth a try.
- **Some wrong parts are not named as wrong.** Our code finds missing sizes, counts and holes, but not
  a shape that makes no sense, such as a cable bridge whose slopes hang in the air.
- Still changing from run to run: flask ring, key tag, sponge holder, cable comb, battery tray.
- No set has the Milestone 1 sentence with a check of its shape. I suggest one: an arm of 40 mm or more.
- After a slider moves, `recipe.summary` keeps the old sizes. `server/report.py` could call
  `describe.refreshed(recipe, built)`.
- The word lists know English, German and Hebrew only.

## 2027-01-01, sixth round: our repairs must not damage good plans

- Model: Opus 5.6 (`claude-opus-5-6`), effort high.
- Goal: fix the findings of the fourth code review and the security review, and three mistakes from the
  trial evaluation.

### What I did
1. **A guard around every repair rule** (`guard.py`). A rule is taken back when a named size, count, piece
   or hole gets lost, when names are used twice, or when the rule fails. Rules for rings, angles, clips and
   compartments leave a plan alone that already fits the words.
2. **The edge of a board:** the clip is added at the back, and the arm, holes and other pieces stay.
3. **Holes end with their own piece.** The count comes from the finished solid, so "six 17 mm holes" with
   twelve in the part is named in the message.
4. **Patterns** turn around the axis of their own piece, and go around a tube. Dividers follow their box.
5. **No endless search** over pieces that sit on each other, and limits for long numbers and for the
   number of bodies. Our own failures become a normal message.
6. **Weight of the part and load** are kept apart. When the words are not clear, the user is asked. A load
   of the user stays locked. Names in the summary come from a fixed set of characters.
7. **Strong models** get corrections also after a slow first answer. The summary names drawn openings,
   grooves and drain holes.
8. **The three mistakes of the trial evaluation:**
   - A screw hole lets the screw through (M5: 5.5 mm). It is narrow only for a tapped hole, for screws that
     hold in the plastic, or for a blind hole in a part that is not screwed onto something.
   - "A 5 mm hole" stays 5 mm wide and is for no screw.
   - "20 mm thick" belongs to the thin side of a plate.
9. Found while testing: round ends that were planned as holes or extra pieces, a hole for the board beside
   the clip, and "Please check yourself: M".

### Results with qwen3.5:9b, every part built
| Set | Passed | Median | Commit |
| --- | --- | --- | --- |
| everyday | 24 of 24 | 6.1 s | `f7df57b` |
| everyday_fair | 16 of 16 | 5.0 s | `28d429e` |
| everyday_second | 15 of 16, then 16 of 16 | 5.2 s | `28d429e`, `f7df57b` |
| descriptions | 20 of 20 | 8.4 s | `f7df57b` |
| changes | 6 of 6 | 2.1 s | `28d429e` |
| precise | 4 of 4 | 9.1 s | `28d429e` |
| tricky | 15 of 15 | 5.3 s | `28d429e` |
| free_shapes | 30 of 34, and 30 of 34 | 11.2 s | `28d429e`, `f7df57b` |

- **free_shapes is lower than in the fifth round** (31 to 34). Failed in the first run: cable comb, flask
  ring, shelf divider, key tag. In the second run: funnel, steps, flask ring, shelf divider.
- The shelf divider had become worse through this round. It is fixed in `290bfef`, and then 3 of 3 tries
  were right. The recorded plans of the key tag now give the right part in 8 of 9 cases.
- Funnel and steps: for the plans that I rebuilt, old and new code give the same pieces. In three more
  tries each, the funnel was right 3 times and the steps 2 times.
- `290bfef` has one more change after these runs, for the clip of a board only.
- The Milestone 1 sentence: 3 of 3 with a plate, an arm of 60 mm and a rib. One was checked: it holds 5 kg
  with 5.0 times the strength it needs.

### Tests
- New: `tests/ai/test_good_plans.py`, 158 cases. Before the fixes 77 of its first 125 cases failed, and
  20 of the 25 that came later for the other findings. The cases for round ends and the board came from
  recorded plans that were wrong.
- 33,000 random plans in total raise nothing but a normal plan problem, about 7 ms to 18 ms each.
- All 482 recorded plans: 478 give a part, 4 are refused. The guard takes back one rule, and rightly.
- tests/ai, tests/evals, tests/server and tests/recipe, `-m "not ollama"`: 1288 passed. format, lint, types
  and private pass. The other tests and the web tests did not run here.

### Files
- `src/part_whisper/ai/`, `tests/ai/`.

### Open issues
- "The screws hold in the plastic" with a hole that goes through: the hole stays wide and the message says
  so. The check in `geometry/rows.py` accepts a narrow hole only when it ends in the part.
- A model that names the wrong shape is still not noticed in every case, such as steps of 20, 40 and 60 mm
  on top of each other.
- Bookend, cable comb, corner guard and flask ring got no rules, as agreed. The ten new descriptions of the
  inspector did not run here.
- The word lists know English, German and Hebrew only.

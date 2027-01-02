# web-ui

## 2027-01-01: the interface for Milestone 1

**Model:** I run as Opus 5.6 (`claude-opus-5-6`), as my agent file asks (opus, high).

**Goal:** build the interface, the 3D views, the picture and recording tools and the gallery.

**State:** built. Nine of the ten local checks pass. The check `licenses` fails, because
THIRD_PARTY_LICENSES.md does not list the new npm packages yet. That file belongs to the main
session. The stress, print and AI answers in all my tests were made up, see "Not tested yet".

### What was done

- The app in `web/` with chat, 3D view, sliders and results, for wide and narrow windows, light and dark.
  The first start shows an example without any AI.
- Six views, dimensions on the model that light up with their slider, and a bank card or AA battery for size.
- Checks are marked as outdated as soon as the part changes. Results have an icon and text, not only a color.
- Undo and redo, exports, report, settings, and feedback with a preview of exactly what is sent.
- A gallery in `docs/gallery/` that works on a phone. Its list of parts is still empty.
- A made-up server in `web/mock/` for development and tests.

### Files

- `web/`: source, unit tests, browser tests with 12 stored pictures, tools.
- `src/part_whisper/web_dist/` and the page and `assets/` of `docs/gallery/`: written by `npm run build`.
- `docs/gallery/parts.json` and `docs/gallery/README.md`: written by hand. The README explains each field.

### Tests

| What | Result |
| --- | --- |
| `scripts/check.py` | 9 of 10 pass, `licenses` fails (see above) |
| Unit tests (Vitest) | 113 passed |
| Browser tests with the made-up server (Playwright) | 41 passed |
| Browser tests with the real server and real geometry, but made-up checks | 13 passed, 1 failed, 27 skipped because they need the made-up server |

The one failure was the recorded chat, which the server did not deliver. I added the recorded chat of the
AI branch to my test copy by hand and changed how the app plays it. Then I ran that test and two others
again: 3 passed. I did not repeat the full run with the real server after this change or after the last
changes to the dimension labels.

To draw the stored pictures again I used `--update-snapshots`, after the dimensions changed on purpose.
I looked at most of them afterwards, not at every one.

### Not tested yet

- Real stress results, real print directions and a real AI. Repeat the browser tests after the merge:
  `PART_WHISPER_URL=http://127.0.0.1:<port>/ npm run e2e`.
- `check-build` on Linux. GitHub runs it there, and I built only on Windows.
- The speed goals of section 13, a screen reader, and browsers other than Chromium.

### Known limits

- The browser tests do not run on GitHub. The stored pictures are for Windows only.
- On parts with many sizes, such as the flange, labels can cover a small part of the model, and some labels
  are left out when there is no room. Pointing at the slider always shows its dimension.
- A recorded step has no field for an action. The app starts the real "make it lighter" search when a
  recorded step changes nothing and its message has the word "lighter".

### Needed from others

Main session:
- Run `uv run python scripts/check_licenses.py --write` after the merge.
- Fill `recorded_chat` of the examples from `recorded_steps()` of the AI branch. `has_recorded_chat` is
  already true for the wall bracket, but its list is empty.
- Nice to have: an `action` field in `RecordedStep`, a kind "chamfer" in `DimensionLine` (a chamfer now
  arrives as "radius"), and the axis of round dimensions.
- Make the pictures with real parts: `npm run pictures -- --url <address>` writes `docs/visual/`, which
  does not exist yet. Fill `docs/gallery/parts.json` and add the STL files.
- README animation: `npm run record`, then `web/tools/make_animation.py`.

Geometry:
- In the version I tested, knob "Diameter" and pegboard "Hole spacing" came back as "Not measured".
- Hole dimensions lie on the back of the wall bracket. The app now moves them to the side that can be seen.

feedback-builder:
- The app opens the issue forms `problem.yml`, `idea.yml` and `other.yml` and fills the fields `message`,
  `version` and `recipe`.
- The anonymous page gets `#type=...&message=...&version=...` after its address.

### Decisions to know

- A slider that the user moves counts as "you said so" and is locked for the AI.
- "New part" in the chat sends no recipe. "Change this part" sends the current one.
- "Make it lighter" works without an AI.

### Dependencies

All are permissive. In the app:

| Package | License | Reason |
| --- | --- | --- |
| react, react-dom | MIT | interface |
| three | MIT | 3D view |
| @fontsource-variable/atkinson-hyperlegible-next | OFL-1.1 | easy to read font, part of the app |

Only for development:

| Package | License | Reason |
| --- | --- | --- |
| vite | MIT | build. Version 7, because version 8 needs lightningcss (MPL-2.0) |
| typescript | Apache-2.0 | types |
| vitest, happy-dom, @testing-library/react, @testing-library/dom | MIT | unit tests |
| @playwright/test | Apache-2.0 | browser tests, pictures, recording |
| eslint, typescript-eslint, eslint-plugin-react-hooks | MIT | lint |
| @types/node, @types/react, @types/react-dom, @types/three | MIT | types |

Indirect packages with less common licenses: caniuse-lite (CC-BY-4.0, development only) and two with
BlueOak-1.0.0.

### Screenshots

Pictures 1 to 6 show made-up answers. Picture 8 shows real geometry with made-up checks. Their strength
and print results are not real.

1. [First start](screenshots/web-ui-2027-01-01-1.png)
2. [A slider marks its dimension, results are outdated](screenshots/web-ui-2027-01-01-2.png)
3. [Stress view in the dark](screenshots/web-ui-2027-01-01-3.png)
4. [Questions as buttons](screenshots/web-ui-2027-01-01-4.png)
5. [Searching for a lighter version](screenshots/web-ui-2027-01-01-5.png)
6. [Phone](screenshots/web-ui-2027-01-01-6.png)
7. [Gallery on a phone, with the reference flange as test data](screenshots/web-ui-2027-01-01-7.png)
8. [Flange with real geometry](screenshots/web-ui-2027-01-01-8.png)

## 2027-01-01: a library of saved parts (roadmap R6)

**Model:** I run as Opus 5.6 (`claude-opus-5-6`).

**Goal:** parts can be saved, found, opened and deleted, also after a restart of the program.

**State:** done. It works with the made-up server and, tried once by hand, with the real program.

### What a user can do

- "Save" (or Ctrl+S) keeps the open part on this computer. Saving again updates the same part. The menu
  with the name of the part has "Change the name" and "Save as a new part".
- The same menu lists "Your parts" above the examples, newest first, with picture, size and date. A few
  letters of the name or description find a part. The search also covers the examples.
- "Not saved" stands beside the name as soon as the part differs from what is saved. Opening another part
  then asks first: save and open, open without saving, or cancel.
- A deleted part leaves a line with "Undo" in the list for 10 minutes.
- When another window has saved the same part in the meantime, the user chooses: keep both, or replace.

### How it works

- `server/parts.py` writes one JSON file per part into `parts/` next to the settings: first a new file,
  then it takes the place of the old one. A lock file makes windows and copies of the program wait for each
  other.
- Ids are made by the server. Only 32 letters and digits of that form ever become a file name.
- Files that are damaged, too large or from a newer version stay as they are. The list names each one.
- Results are not stored. Picture and size in the list are from the moment of saving.
- A new part from the chat is never saved over the part before, and undo goes back to the right one.

| Limit | Value | Reason |
| --- | --- | --- |
| Saved parts | 200 | The list reads every file once after a start. With a virus scanner 500 files took 9.5 s on this computer. |
| One file | 1.5 MB | The largest file in my trial had 41 KB. |
| Picture | 400,000 characters of base64 | It is drawn with 176 x 132 pixels. |
| Bringing back a deleted part | 10 minutes in the window, 1 hour on the server | Then the file is removed when the list is read or a part is deleted. |
| Waiting for another program | 10 s | Then a message asks to try again. |

### Files

- New: `src/part_whisper/server/parts.py`, `tests/server/test_parts.py`, `web/src/ui/Parts.tsx`,
  `web/src/state/library.ts`, `web/mock/parts-store.ts`, `web/tests/e2e/parts.spec.ts`.
- Changed on the server: `app.py` (7 addresses), `models.py`, and `checked_png` in `report.py`, which now
  takes the picture text. Changed in the web app: session, header, menu, chat greeting, styles.
- `docs/ARCHITECTURE.md`: the sentence that the server keeps no part was no longer true.

### Tests

| What | Result |
| --- | --- |
| Server tests (`tests/server`) | 73 passed |
| Unit tests of the interface (Vitest) | 155 passed |
| Browser tests with the made-up server (Playwright) | The last two full runs: 45 passed each. The run before: 44 passed, 1 failed |
| Ruff, Pyright, private data, licenses, ESLint, web types, web build | passed |
| The whole flow with the real program, its CAD workers and a real restart | passed once, not part of the tests in the repo |

- The one failure was the stored picture "the whole window in the dark". I did not save the difference, and
  the test passed in every later run, so the cause is not known.
- Five stored pictures were drawn again, because the header has a new button. I looked at two of them.
- I did not run the Python tests of other areas, because nothing there was changed.
- Two copies of the program that save at the same time are tested with real processes on Windows only. The
  lock for Linux and macOS is a different call and has not run yet. GitHub runs it on Linux.

### Known limits

- The chat is not saved with a part. After opening, it is empty, as with an example.
- Closing the tab does not ask about changes that are not saved.
- The search runs in the browser, so the server has no search address and no test for one.

### Needed from others

- README, list "It cannot": remove "Keep a library of your parts ...". List "It can": "Save your parts on
  this computer, find them again and open them later, also without an AI." Privacy: "Saved parts are files on
  your computer, next to the settings."
- CHANGELOG: a line for saved parts.

### Screenshots

Pictures 9 to 11 show made-up results, picture 12 the real program.

9. [Saved parts, one just deleted](screenshots/web-ui-2027-01-01-9.png)
10. [The same in a narrow window](screenshots/web-ui-2027-01-01-10.png)
11. [Question before another part is opened, in the dark](screenshots/web-ui-2027-01-01-11.png)
12. [A part that was opened after a restart of the real program](screenshots/web-ui-2027-01-01-12.png)

## 2027-01-01: German, Hebrew and right to left (roadmap R7)

- Model: Opus 5.6 (claude-opus-5-6)
- Goal: every text in English, German and Hebrew, and the main flow tested in all three.

### What a user gets

- The language is the first choice in the settings. It changes at once and is kept. Until somebody
  chooses, the language of the browser decides.
- In Hebrew the page runs from right to left, with panels, menus, sliders and arrow keys. The 3D view,
  sizes, file names and model names stay from left to right. The slider that cuts the part open does too,
  because it follows the 3D view.
- "4.5" and "4,5" both work in every language. A number that can mean two things, such as "1,250", is
  never guessed: the field asks.
- The report comes in the same language. STEP, STL, 3MF and the script stay English, and so do the
  gallery and the documents.
- What a user or an AI wrote is not translated. It keeps its own direction.

### How it works

- Recipes, results, saved parts and the history for the AI stay English, because code compares them.
- The browser collects the texts of each answer and asks `POST /api/texts` once for those it does not
  know. The proposal was to translate inside each answer. I chose this way because one saved part or one
  cached result then works in every language, and a change of language needs no new calculation.
- If a translation can't be fetched, the English text is shown.
- `docs/TRANSLATING.md` says how to add a text or a language.

### Files

- New: `src/part_whisper/i18n/`, `web/src/i18n/`, `web/src/ui/number.tsx`, `web/src/ui/rich.tsx`,
  `web/mock/texts.ts`, `tests/i18n/`, `web/tests/unit/i18n.test.ts`, `web/tests/e2e/languages.spec.ts`,
  `docs/TRANSLATING.md`.
- Server: `app.py` (one address, and the language of the report), `models.py`, `report.py`. Every
  component, the session and the styles of the web app use the catalogs.
- Nothing in `ai/`, `checks/` or `geometry/` was changed, and no dependency was added.

### Tests

| What | Result |
| --- | --- |
| `tests/i18n` and `tests/server` | 141 passed. An earlier run had 1 failure, see below. One line of `engine.py` changed after that, then `test_engine.py` and `test_sources.py` passed again (18) |
| `tests/ai` and `tests/server`, `tests/checks` and `tests/geometry`, early in this task | 969 and 563 passed. Nothing in `ai`, `checks` or `geometry` changed after that |
| Unit tests of the interface (Vitest) | 229 passed |
| Browser tests with the made-up server (Playwright) | 59 passed in the last full run. The run before: 58 passed, 1 failed |
| Ruff, Pyright, private data, licenses, ESLint, web types, web build | passed |
| The real program in German and Hebrew, all 12 examples with their checks | No English left, apart from two quoted wishes of our examples. Those were translated afterwards |

- `test_two_programs_that_save_at_the_same_time_lose_nothing` ran into its time limit once, while several
  other programs were running. It passed in the next run.
- A stored picture sometimes showed the part a little larger or smaller. The camera was set before the
  font had loaded, and the layout changed afterwards. It is now set again, unless the user has moved it.
  After that the pictures passed four times in a row. This may also explain the unexplained failure in
  the section above.
- The five older pictures were drawn again. The made-up server now uses real sentences, and the unit
  beside a number no longer sticks out of its column.

### Known limits

- A name that a user typed in English and that is also a word of the catalog, such as "Hook", is shown
  translated.
- Nobody who speaks the languages has read the texts yet. The words I am least sure about are in my
  report to the main session.
- The stored pictures are for Windows only, as before.

### Needed from others

- New sentences from other branches make `tests/i18n/test_sources.py` fail until they are in the catalog.
- README, list "It can": "Use PartWhisper in English, German or Hebrew. Choose it in the settings."
- CHANGELOG: "The interface and the report speak German and Hebrew, and Hebrew runs from right to left."
- `ai/describe.py`: a part with three or more kinds of openings gets ",, " in its summary.

### Screenshots

Pictures 13 to 18 show made-up results, 19 and 20 the real program.

13. [Hebrew](screenshots/web-ui-2027-01-01-13.png)
14. [German](screenshots/web-ui-2027-01-01-14.png)
15. [Settings in Hebrew](screenshots/web-ui-2027-01-01-15.png)
16. [Settings in German](screenshots/web-ui-2027-01-01-16.png)
17. [Results in Hebrew, narrow window](screenshots/web-ui-2027-01-01-17.png)
18. [Results in German, narrow window](screenshots/web-ui-2027-01-01-18.png)
19. [Results in Hebrew, real program](screenshots/web-ui-2027-01-01-19.png)
20. [The report in Hebrew, real program](screenshots/web-ui-2027-01-01-20.png)

## 2027-01-02: German and Hebrew for the new chat texts (roadmap R7)

- Model: Opus 5.6 (claude-opus-5-6)
- Goal: translate the 22 chat texts that came in with the other roadmap branches.

### What was done

- 20 of the 22 texts are translated as whole sentences. The other two are notes to the AI that no user
  sees, and stand in `tests/i18n/not_shown.txt`.
- The two outdated entries about locked screw holes and printing without supports are replaced.
- Two gaps that the source test can't see are closed too: "6 holes of 17 mm (there are 12)" and 13 words
  for counted things, such as compartments and spokes.
- A click on a choice of the load question sends the English words back, in every language. This is now
  tested in the browser part and through the whole chat.

### Found: one answer about the load is lost (not fixed, `ai/facts.py`)

- "A hook for a coat, should weigh around 3 kg. It must hold 5 kg" leads to the choice "5 kg, and it may
  weigh at most 3 kg itself". After a click on it, the new part has **no load at all**, so its strength is
  not checked. This happens in English too.
- Cause: `settle_load` returns no load as soon as the answer names an own weight. With
  `if sure and said.own_weight(texts[0]) and not said.weights(texts[0]):` the 5 kg stay. I tried this
  line and took it out again, because the file is not mine.
- `tests/i18n/test_load_choices.py` holds a test for it that is marked as a known failure. It reports an
  error as soon as the line is fixed, and then the mark has to go.

### Tests

| What | Result |
| --- | --- |
| `tests/i18n` | 85 passed, 1 known failure (see above) |
| Unit tests of the interface (Vitest) | 232 passed |
| Format, lint, types, private data, ESLint, web types | passed |
| With the line above tried out: the new test, `test_good_plans.py`, `test_narrow_rules.py` | 320 passed, and the known failure worked |
| Browser tests, all other Python tests, web build | not run. No file of the built interface changed |

### Open

- `ai/describe.py` writes "2 groove all arounds" instead of "2 grooves all around". Both are translated.
- After "8 kg in all" the answer still says that the 3 kg were "taken for the part itself", although the
  check uses all 8 kg.
- A limit for the part itself that is typed in Hebrew, such as the words on the button, is read as a
  load. German and English are understood. A click is not affected.
- A native speaker should read the sentences about the load, above all "לחלק עצמו מותר לשקול לכל היותר"
  and "הובן כמשקל של החלק עצמו, ולכן לא נבדק שום עומס".

## 2027-01-02: findings of the security review, translation and server (roadmap R7)

- Model: Opus 5.6 (claude-opus-5-6)
- Goal: fix M1, L1, L3 and L4 of the security review of `f5ba940`. The main session asked for these
  changes in `server/` and `recipe/schema.py`, which are its own files.

### M1: a short text kept the translation busy for minutes

- Every text has a budget for its search, and all texts of one request or report share a second one.
  When it is used up, the English text stays. The costliest text of ours needs about an eighth of it.
- A whole text stands at most once inside itself. Only as many sentences are read together as the
  longest entry has, and one more. What was found in a text is remembered while it is searched.
- An entry is only compared when all its fixed words stand in the text. This makes our own texts faster
  too. The longest text that is searched has 3,000 characters now, before 6,000.
- The report is written in a thread, so other requests go on.

| Text, in German, measured alone | Before | After |
| --- | --- | --- |
| "“a” can't be measured. " 9 times and "Zz q." | 2.7 s | 0.012 s |
| The same 12 times | 49 s (142 s in the review) | 0.002 s |
| "A. " up to 900 characters | 10 s | 0.001 s |
| "Ab cd. " up to 2,400 characters | 14 s | 0.001 s |
| English text of 4,000 characters | 0.4 s | not searched |
| Worst of about 7,200 texts built from our own entries, up to 3,000 characters | not measured | 0.030 s |
| 200 hostile texts in one request | not measured | about 0.5 s |

- 1,036 texts that the old engine had translated in the tests were translated again. All are the same,
  except for 6 hostile ones that are now too long or over the budget.

### L1: hidden signs that turn a text around

- `recipe/schema.py` takes U+202A to U+202E and U+2066 to U+2069 out of every free text of a recipe.
  Hebrew text and other signs stay. A text of nothing but such signs becomes "-", so a stored part with
  one still opens.

### L3: a 3MF file started a check of its own

- Requests for the same part and settings wait for the same check (`server/shared.py`). It goes on while
  anybody waits, and stops when nobody does, also when the browser that wanted the 3MF file is gone.

### L4: an assumption that looks like a result

- `server/opened.py` cuts promises and copied results out of the name, the description and the
  assumptions. It works when a part is saved, when a stored one is read, and for the report.
- The catalog keeps texts of a recipe apart from results (`[about]`, `[assumption]`). The report never
  translates a text of a recipe with the words of a result. Our own assumptions stay and are translated.

## 2027-01-02: findings of the interface review

Model: Opus 5.6 (`claude-opus-5-6`). Goal: fix two high, five medium and ten low findings of a review
of `roadmap-1` (f5ba940), and one point of the security review.

### Fixed

| Finding | What happens now |
| --- | --- |
| H1 English verdict after a change of the language and an undo | The texts of all kept results are fetched too. After the change the app looks again for answers that arrived in the meantime |
| H2 Ctrl+S saved the old number | The field hands over its number first and keeps the focus. A click on Export or Report already did that, and now a test proves it |
| M1 Closing the tab | The browser asks, but only while something is not saved |
| M2 A second window put back old settings | A choice of the language reads the settings first and changes only the language. The open settings dialog takes over newer values, except in fields that were already changed |
| M3 German sentence about the material | Corrected |
| M4, L9 Header too wide, name not readable | Only the name gives way. Up to 1440 px "Not saved" stands below the name. Up to 480 px the name and "Save" have a row of their own |
| M5, L2 Steps lost after a reload | 30 steps around the current one are kept, and the newest step of every unsaved part. The limit of 100 steps while working follows the same rule |
| L1 Deleted part that is still open | It counts as not saved. Bringing it back restores the old state |
| L3 Names of the user were translated | See below |
| L4, L5, L6 Dialogs and menu | A failed save keeps the dialog and the name. The focus goes into the next dialog. The list of parts closes when Tab leaves it |
| L7 "1 characters left" | Plural forms in all three languages |
| L8 One word for one thing | Hebrew "נחיר" and "תוכנת החיתוך", German "Druckbett" |
| L10 `tools/guide.ts` | Stops at the start with a clear message when another language is set or nothing answers |
| Security: words of the user sent to `/api/texts` | Own chat messages and typed names are left out, also in the notes of the undo button |

### L3: what is still open

A saved part does not say who wrote its name. This browser now remembers the names that were typed and
leaves them alone, and a part called "Save" is never taken for the button. These cases remain:

- Another browser, or cleared browser data: "Hook" is shown as "Haken" again.
- The report: the server translates the name.
- A name that was given in the chat, or typed before this change.

A full solution needs a mark in the saved file and in the request for the report, which are in
`server/parts.py`, `server/models.py` and `server/report.py`. Those belong to the main session.

### Tests

| What | Result |
| --- | --- |
| `tests/i18n`, `tests/server`, `tests/export`, `tests/ai`, `tests/recipe` | 2,970 passed, 1 failed, 9 known gaps of `ai`. The failure was a wrong expectation in a new test |
| After its correction: `tests/i18n`, `tests/server`, `tests/worker`, `tests/test_gallery.py` | 282 passed |
| Ruff, Pyright, private data | passed |
| Pyright for Linux | 2 errors, see below |
| Messages between browser and server (`web/openapi.json`) | written again, no difference |
| `tests/checks`, `tests/geometry`, browser tests, the real CAD workers | not run |

### Open

- A promise is also cut out of a name that the user typed: "Strong hook" is saved as "Hook", and a name
  that is only a promise as "Part". The open window still shows the old name until the part is opened
  again. "Breakfast tray" was hit by the old rule for "break", so that rule in `ai/wording.py` is a little
  narrower now.
- `POST /api/texts` does not know where a text comes from. So the label of a slider that reads
  "Looks OK" is still translated in the browser. Names, descriptions and assumptions are clean before they
  get there. A mark for each text would need a change in `web/`.
- The hidden signs in the titles of the report's pictures are not touched, because the browser writes them.
- Pyright for Linux reports two errors in `worker/limits.py`. That file is the same as in `f5ba940`.

| Vitest | 252 passed, 20 of them new |
| Browser tests | 70 passed in the last run, 11 of them new (`review.spec.ts`). The run before had 69 passed and 1 failed, see below |
| `tests/i18n`, `tests/server` | 173 passed |
| Ruff, Pyright, ESLint, web types, private data, committed build | passed |
| The faults of H1 (both ways), M5 with L2, and the sent messages put back on purpose | the new tests failed each time |

11 comparison pictures were renewed and looked at: ten of narrow windows, where the header now has two
rows, and `slider`, where "Not saved" stands below the name.

### Open

- The picture "the whole window in the dark" fails now and then. The part stands a few pixels elsewhere.
  Found and fixed in the next section.
- "in en, the main flow" failed once. Two moves of a slider within 1.2 seconds are one step, and the
  test was sometimes that quick. It now waits between them.
- The Hebrew words of L8 are my choice. A native speaker who prints should confirm them.

## 2027-01-02: the part sometimes stood a few pixels off

Model: Opus 5.6 (`claude-opus-5-6`). Goal: find out why the picture "the whole window in the dark"
fails now and then, and fix the cause.

### Cause

- The guess about the controls was wrong. They were 99 px high in all 30 logged runs.
- While the program starts, a bar stands above the 3D view. In 29 runs the view had already grown from
  633 to 671 px when the camera was set. In one run the camera came first and stayed fitted to the
  smaller view, because a new size of the view never fitted the part again.
- Proof: when the message about the new size is delayed on purpose, it happens every time. The old code
  then differs by 6,675 pixels, the same number as in the random failure.
- A user met this at the start, and also after changing the size of the window.

### Fix

- `view3d/viewer.ts` fits the part again whenever the free area changes: the window, the bar, or the
  controls over the picture. It keeps the chosen direction, also while the camera is still moving.
- Once the user has turned or zoomed the part, it stays as it is.
- The old extra step for late fonts is gone. Late fonts change the height of the controls, and that is
  covered now.
- New behavior: the views with a text strip, such as "Stress", show the part a little smaller than
  "Part", because there is less free room.

### Tests

| What | Result |
| --- | --- |
| `camera.spec.ts`, 4 new tests | with the old code 2 failed (bar at the start, window grows) and 2 passed (late fonts, view chosen by the user). With the fix all passed |
| All picture and camera tests, 10 times | 190 of 190 passed |
| All browser tests, once | 74 passed |
| Vitest, ESLint, web types, committed build | 252 passed, others passed |
| Python tests | not run, no Python file changed |

11 comparison pictures were renewed and looked at: `view-stress`, `view-bending`, `view-printing`,
`view-cut`, `view-compare`, and for German and Hebrew `narrow`, `narrow-results` and
`narrow-results-more`. The narrow ones now show the part exactly as the English one does. Before, it was
too large there and its dimensions reached into the controls.

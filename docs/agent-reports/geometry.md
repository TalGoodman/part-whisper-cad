# Reports of the geometry agent

## 2027-01-01: formulas, features, measuring, exports and workers

**Model:** Opus 5.6 (`claude-opus-5-6`), as it says itself. Same as in the agent file.

**Goal:** turn a recipe into one valid, closed solid, measure that solid, compare it with the
requirements, export it, and keep the CAD engine in processes that can fail without harm.

### What was done

- **Formulas** (`recipe/formula.py`): own reader for numbers, sliders, `+ - * /`, brackets, `min` and
  `max`. Nothing is ever run as code. It also writes the same formula for the CadQuery script.
- **Features** (`geometry/`): all 16 feature types with their face names, patterns and mirrors.
  Roundings and chamfers that don't fit are made smaller or left out, and the user is told.
- **Measuring:** sizes, holes, volume, centre of mass and distances come from the finished solid, never
  from the recipe. The requirement table covers screws (clearance, head, screwdriver), values the user
  named, dimension requirements, the largest size and "one solid part".
- **Exports** (`export/`): STEP, STL and a CadQuery script that runs without PartWhisper.
- **Workers** (`worker/`): one process for building and one for checks, with time and memory limits,
  a new start after a crash or a hang, and cancelling.

### Files changed

`src/part_whisper/recipe/formula.py`, `src/part_whisper/geometry/`, `src/part_whisper/export/`,
`src/part_whisper/worker/`, `tests/recipe/test_formula.py`, `tests/geometry/`, `tests/export/`,
`tests/worker/`. Files of other agents were not changed.

### Tests and results

All on Windows, with 4 test workers, while other builders used the same computer.

- The whole suite passed: 446 tests in 9 minutes 22 seconds. Afterwards only the worker tests were
  changed, to start faster. They passed again: 18 tests in 52 seconds.
- 349 of the tests belong to this area. The 48 tests with random sliders are marked `slow`.
- The three reference parts match in volume (1e-4), size, centre of mass, holes and every measured
  slider. The reference files were not changed.
- Each of the 12 examples was built with 200 random slider settings. Every build gave one valid, closed
  solid.
- STEP, STL and script of all 12 examples were read back or run, and compared with the part.
- Crash, hang, too much memory, cancelling and stopping were tested with real processes.
- A new slider value of the wall bracket takes 0.12 to 0.15 seconds through a real worker. This does
  not include the server and the browser.
- Format, lint, types, private data and licences pass. `scripts/check.py` was run one check at a time,
  and the tests by hand, because the script starts 6 test workers and the limit here was 4.

### Found by the tests and fixed

- A pattern that repeated a chamfered post cut the edges of the first post a second time.
- A size was up to 0.3 mm too large when it was read after the triangles for the screen were made.
- Faces about 2 mm wide were not recognised, so roundings on them were left out.
- A job was reported as crashed when the worker had died before the job reached it. Now the job is
  given to a new worker.

### How the recipe is read where RECIPE.md leaves it open

- `"through"` goes one way: from the face inward, through everything behind it.
- The centre of a face is the middle of its outer box. A feature on a name that stands for several
  faces is made on each of them.
- Names in a pattern stand for all copies so far. Roundings are made again on the copies. Hollowing out
  can't be repeated. Copies in the same place count once.
- A circular pattern of 360 degrees or more divides the full circle by the count. A smaller angle is
  divided by the count minus one.
- A partial revolve starts at the next axis (X for Z, Y for X, Z for Y) and turns right-handed.
- `head_depth` of a countersunk hole is the whole depth of the head.
- `around` leaves out edges between pieces with the same name, and edges that are already smooth.
- Sizes go from 0.01 to 2000 mm, patterns up to 200 copies.

### Screw sizes, for docs/ENGINEERING.md

All values stand in `geometry/screws.py`, next to their source.

| Value | Source |
| --- | --- |
| Clearance holes, fine, medium and coarse | ISO 273:1979, read in the identical IS 1821:1987 |
| Pan heads and recess numbers | ISO 7045:2011, table 1 |
| Countersunk heads | ISO 7046-1:2011, table 1 |
| Cap heads | ISO 4762:1997, table 1 |
| Screwdriver blade lengths | ISO 8764-2:2004, table 1, series B |
| Screwdriver blade diameters | catalogues of Wera and Wiha |
| Pilot holes, 0.70 to 0.85 of the thread | table of Westfield Fasteners |
| Pilot holes up to 0.90 | own allowance, because printed holes come out smaller. Not from a source |

### Open issues

- **The tests are slower than planned.** The goal was about two minutes for this area. The random slider
  tests alone took 5 minutes 36 seconds on the busy computer. They were not reduced.
- **Linux and macOS are not tested.** On Linux only the memory limit of the system was tried, with a
  small program and without the CAD engine. On macOS nothing was run.
- **The checks are missing in this branch,** so the worker was tested with stand-ins for them.
- A running "make it lighter" job blocks the checks, because both use the same worker.
- The recipe has no way to measure the length of a slot, the size of a pocket, the hole of a boss or an
  angle. Such values show "could not check" when the user named them.
- `cable_clip`: with an opening below about 6.2 mm the foot is thinner than its slider says, because the
  recipe limits it. The table shows it.
- `drawer_handle`: with a corner of 1 mm the bevel is made smaller, and the user is told.
- `hook` and `spacer`: some settings give a warning about room for the screwdriver or the screw head.

## 2027-01-01: sizes of slots, pockets and the holes of posts

**Model:** Opus 5.6 (`claude-opus-5-6`), as it says itself. Same as in the agent file.

**Goal:** measure the two sizes that were added to the recipe: `extent` (length or width of a slot or
pocket) and the diameter of the hole in a boss.

### What was done

- A slot or pocket is measured like with a caliper: straight lines through the free space of the finished
  solid, from wall to wall. Round ends are included. Every copy and every wall of a hollow part counts,
  and the one farthest from the wanted size is shown.
- Posts that stand in a pocket, and holes through its wall, do not change its size. A wall across it does.
- At the edge of the part a slot ends where its walls end.
- A slot that runs into another opening has no clear length. The table says "could not check" and why.
- When one of several slots, pockets or post holes is missing, the size is "not met", and the table says
  how many are there.
- All these sizes have a dimension line.
- `cable_width` of the electronics box is now measured.

### Files changed

`geometry/kernel.py` (a slot remembers the direction of its length), `geometry/measure.py`,
`geometry/rows.py`, `examples/electronics_box.json` (one line), `tests/geometry/test_measure.py`,
`tests/geometry/test_reference.py`.

### Tests and results

On Windows, with at most 4 test workers. The full suite was not run, because the main session ran it at
the same time.

- 386 quick tests of geometry, exports and recipes pass in 30 seconds.
- The 4 random slider tests of the electronics box (200 settings) and the speed test pass in 62 seconds.
- All 12 examples build without problems.
- 150 parts with random slots and pockets were measured once, outside the test suite. Of 300 sizes, 289
  were right, and 11 were "could not check", all in parts where a second, turned copy was made.
- New tests cover the right value, slots at five angles, repeated slots, slots that are too long or too
  wide, one changed slot out of two or four, and missing slots, pockets and post holes.
- Format, lint, types and the check for private data pass.

### Open issues

- An angle still can't be measured.
- The expected sizes of the electronics box in `tests/reference/` do not list `cable_width`. The file was
  not changed. Instead, a new test measures the reference solid itself: its opening is 12 mm long.

## 2027-01-01: held and loaded areas, ribs that are too long

**Model:** Opus 5.6 (`claude-opus-5-6`), as it says itself. Same as in the agent file.

**Goal:** three findings of the code review. A held or loaded face grew over a flush neighbor, and the
strength looked far too good (blocker). A rib could stick out of the part without a message. The length
of a rib had no measure.

### What was done

**Held and loaded areas**

- When the faces of two features lie flush, the finished part has one large face, and both names stand
  for all of it. For the checks, this face is now divided along the border of the named feature. Only
  this area is held or loaded.
- The shown part, the measurements, STEP, STL and the script still use the undivided part.
- The 3D view marks the same area that is calculated. It draws no line at the new border.
- A border inside a flat face is no sharp edge for the evaluation, unless the held area ends there.
- When the area is not clear, the strength shows "could not check" with the reason, and no number.
- When a part of the loaded area is also held, the result is "could not check", with its own text.
- "Make it lighter" looks at the same areas when it compares the held and loaded faces and the wall
  behind them. Its search for places for recesses is unchanged: it skips the whole joined face.
- All copies of a pattern, later holes and roundings, and round faces work.

**Ribs**

- A leg that is longer than the part below it is reduced to where the part ends, with a warning. This is
  the same as for a rounding that is too large. A floor made of two flush features counts as one.
- New measure `leg` with `along` `first` or `second`. It runs from the other face to the end of the
  slope, both looked up in the finished solid. Every copy counts. If an end is cut off or covered, the
  table says "could not check".
- The AI side gives a slider this measure when it is used alone as a leg.

### The two cases of the review

Both have PLA. The stress is the value that is judged.

| Case | By hand | Flush, before | Flush | 0.01 mm apart | 1 mm apart |
| --- | --- | --- | --- | --- | --- |
| Arm on a foot, 30 N | 22.5 MPa | "Looks OK" | 22.7 MPa | 23.0 MPa | 23.0 MPa |
| Arm on a plate, 110 N | 28.6 MPa | "Looks OK" | 30.1 MPa | 27.6 MPa | 28.3 MPa |

All six are now "Likely too weak". The values before are those of the review.

### The 12 examples, before and after

- No shape, volume, face name or area of a named face changed in any example.
- 11 examples give exactly the same result.
- `phone_stand` changed: the loaded area is 5,659 mm² instead of 6,190 mm², because a face of the cable
  opening in the same plane no longer counts. Safety factor 16.1 instead of 17.0, bending 0.44 mm instead
  of 0.43 mm. The verdict stays "Looks OK". In the 3D view this strip is no longer marked.
- `flange` and `knob` stay the same: the second feature lies inside the area of the held one.

### Files changed

- `geometry/areas.py` (new), `geometry/kernel.py`, `geometry/measure.py`, `geometry/mesh.py`,
  `geometry/build.py`, `geometry/describe.py`, `geometry/__init__.py`, `export/files.py`.
- Files of others: `checks/run.py` (use the own areas, one new text), `checks/lighter.py` (use the own
  areas, 7 lines), `recipe/schema.py` (the new measure), `ai/finish.py` (the new measure for the legs of a
  rib), `docs/RECIPE.md`, and the generated `web/openapi.json` and `web/src/api/schema.ts`.
- `checks/solid.py`, `checks/fem.py`, `checks/stress.py` and `checks/words.py` were not changed.
- Tests: `tests/geometry/test_areas.py` (new), additions in `test_features.py`, `test_measure.py`,
  `tests/export/test_export.py` and `tests/ai/test_layout_and_edits.py`.
- `test_names_survive_a_join_that_makes_a_face_larger` still holds for the shown part. Only a comment was
  added that held and loaded areas are different.

### Tests and results

On Windows, with at most 3 test workers, apart from one mistake: `scripts/check.py --help` started every
check, which uses 6 workers. It was stopped after less than 3 minutes.

- The full suite was run once: 1004 tests passed in 12 minutes 51 seconds.
- Format, lint, types, licenses and the check for private data pass.
- The checks of the front end were not run, because its packages are not installed in this copy. Only
  generated types changed there.
- Each fix was taken away once to see whether the tests notice. Without the division of the faces 14 tests
  fail, among them both cases of the review. Without the limit for ribs 3 tests fail, and without the marks
  or the hidden border in the 3D view 1 test fails each.
- "Make it lighter" was run by hand for a foot with a flush arm and for `wall_bracket`. Both found a
  lighter version with a safety factor above 3.

### Open issues

- **The safety factor can still jump because of the print direction.** The flush arm shows 1.7, the arm
  0.01 mm above the underside 0.7. The stress is the same, but another print direction is chosen, probably
  because a gap of 0.01 mm already counts as an overhang. With a smaller load the verdict could differ.
  This is in `checks/printing.py` and was not changed.
- A step of about 0.0002 mm between two features can't be meshed. The strength then shows "could not
  check".
- A part with 110 flush copies needs about 2.6 seconds more. Ordinary parts need 3 to 51 milliseconds more.
- A rib as wide as its wall with full legs hides the corner, so its length shows "could not check".
- Only the length of a rib is limited. A rib that is moved over the side of its wall still sticks out.
- The quick size estimate of the AI side does not know that a rib is shortened.

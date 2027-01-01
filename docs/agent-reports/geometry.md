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

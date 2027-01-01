# Reports of the engineering-checks agent

## 2027-01-01: stress check, print check, materials and the search for a lighter part

**Model:** Opus 5.6 (`claude-opus-5-6`), as it says itself. Same as in the agent file.

**Goal:** calculate how strong a part is, look at how it can be printed, choose the print direction with
both, search for a lighter version, and name the source of every number.

### What was done

- **Stress check:** linear calculation with second-order tetrahedra on two or three mesh sizes. Verdicts with
  the limits of the owner. Printed plastic is weaker between layers, in the chosen print direction.
- **Sharp edges:** the rule uses only the shape and the held faces, never the result. Small zones at sharp
  inner corners and at the border of held faces are left out. In exchange, the force and the bending moment in
  the wall are judged at each of these edges, so that a thin wall there can't hide.
- **Print check:** six directions with overhang, bed contact, height, small holes, bridges, ledges, starts in
  the air, print bed and wall thickness.
- **Direction:** chosen with strength and printing together, explained in one sentence.
- **Lighter version:** thinner walls, smaller ribs, recesses and openings. The best version passes the
  complete check again.
- **Buckling, which was not asked for:** the first search made the web of the shelf support so thin that it
  would buckle at 1.9 times the load, while its strength alone gave 3.3. So buckling is now checked too.
- **docs/ENGINEERING.md:** formulas, limits, materials, screws, own decisions and 47 sources.

### Files changed

`src/part_whisper/checks/`, `tests/checks/`, `docs/ENGINEERING.md` and this report. Files of other agents were
not changed.

### Tests and results

All on Windows, while other builders used the same computer.

- The whole suite of this branch passed: 169 tests in 77 seconds with 4 workers. 84 of them belong to this
  area.
- `scripts/check.py` passed: format, lint, types, private data, licenses and tests. It starts 6 test workers
  by itself. It was run once, so the limit of 4 was broken for 74 seconds.

| Test | Expected | Calculated |
| --- | --- | --- |
| Beam, bending | 5.0 mm | 4.95 mm |
| Beam, stress | 15 MPa | 15.1 MPa |
| Plate with a hole | 16.1 MPa | 15.5 MPa |
| Column 1, buckling factor | 4.26 | 4.28 |
| Column 2, buckling factor | 2.40 | 2.44 |

- **Weak spot near the held face:** six parts, compared with the beam formula. The tests were also tried with a
  broken rule (zones about seven times too large, no force and moment), and all six failed.
- **Bracket, overhang:** with its rib in the middle 0 mm² on its back and about 732 mm² on its side. The
  example bracket has 0 mm² on its left side and keeps its layers in the strong direction there.
- **Bracket, result:** looks OK, factor 4.4, bends 0.63 mm, printed on its left side. The whole check took 10 to
  15 seconds. The limit is 30.

**With the geometry code.** The branch `merge-step-3` (commit 9b5616a) was merged for a trial and the merge was
undone. It had no conflicts. All 76 worker, server and export tests, the 80 fast tests of this area and the type
check passed. A check and a search for the bracket ran through the real workers (11 and 62 seconds). All 12
examples gave a result:

- 8 with a load: looks OK. 7 of them print without supports, and the flange is metal.
- 4 without a load (cable clip, electronics box, knob, spacer): could not check, with the reason. All 4 print
  without supports.

Search for a lighter version, before and after:

| Part | Before | After | Time |
| --- | --- | --- | --- |
| Wall bracket | 43 g | 37 g | 62 s |
| Shelf support | 162 g | 123 g | 188 s |
| Hook | 29 g | 24 g | 31 s |
| Drawer handle | 34 g | 28 g | 61 s |
| Pegboard hook | 4.2 g | 2.8 g | 18 s |
| Pipe clamp | 11.5 g | 7.6 g | 20 s |

Phone stand and flange were searched only with an older version, before buckling was added.

### Found by the tests and fixed

- A thick section right behind a thin one was not looked at. Now every section behind a sharp edge counts.
- The eigenvalue routine of SciPy returned a wrong buckling factor when it stopped early (76 instead of 8.9).
  The steps are now in `fem.py`.
- The round corner bevels of the drawer handle counted as overhang, because their flat triangles lean about 1
  degree more than the real surface.
- The solver of pyamg for the coarsest level took 14 seconds. It was replaced.

### Open issues

- **The whole marked face is held, not only the screws.** The stress around the screws is not shown. The app
  says so. In the search, the held wall therefore keeps at least 80% of its thickness.
- **The shelf support needs 35 to 50 seconds** for a check, and about 3 minutes for a search.
- **Hole and bridge limits:** the defaults of 8 and 10 mm have a source, but the most careful sources say 5 mm
  for both.
- **Shear between layers:** no good source was found. The rule used is careful.
- **Safety factors for printed parts:** no binding source was found. They are the decision of the owner.
- **Some sources were read only as search extracts.** They are marked in docs/ENGINEERING.md.
- **Pan heads M3 and M5:** a second source gives larger heads than `geometry/screws.py`.
- Linux and macOS were not tested.

### Needed from others

- **Main session:** decide on the defaults for holes and bridges (`PrinterSettings`), 8 and 10 mm or 5 and 5 mm.
- **Main session:** `safety_factor` is the lower one of strength and buckling. It can be lower than `strength`
  divided by `judged_stress`.
- **Interface:** `color_max` is the higher one of the judged stress and the allowed stress, so a part that looks
  OK does not show red.
- **Geometry:** `triangulate` must keep the order of the triangles, because the overhangs are given by number.
  Please compare the pan heads of M3 and M5 with the standard.
- After the merge, `words.names_in` and `words.length_text` can be replaced by the same functions of the geometry
  code.

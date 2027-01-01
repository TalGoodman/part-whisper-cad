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

## 2027-01-01: parts that were judged too well, after the code review

**Model:** Opus 5.6 (`claude-opus-5-6`), as it says itself. Same as in the agent file.

**Goal:** fix the cases in which the app said "Looks OK" although the part is too weak, and say next to the
verdict what it does not cover.

### What was done

1. **Narrow necks** between two sharp inner corners are judged by the stress on their own cross-section. Ways
   through the material to other sharp edges and to faces beside a corner are looked up, and the left-out zones
   get smaller with them. A neck that is too narrow for the elements gives "could not check".
2. **Buckling** stops only when the residual of the equation is small. Otherwise the direct solution is used.
   If that fails too, buckling is on the list of what was not checked.
3. **Make it lighter** leaves a rib alone when a leg uses a slider that the user or a standard set. A wall with a
   fixed thickness gets no recess. When a leg is a free slider of its own, the slider now moves with the rib.
4. **Print direction:** the verdict and the row of the load name it, for printed plastic.
5. **Held face with holes:** one sentence next to the verdict. The calculation is unchanged.
6. **Fillet:** the advice names a radius of one and a half times the wall thickness, if there is room for it.
7. **Long slender parts** are solved directly when the iteration does not get there.
8. **Tests from the recipe to the verdict:** `tests/checks/test_from_recipe.py`, with the values by hand.
9. **Factors are rounded down**, and tipping over is on the list for parts that only stand.
10. **Steps below 0.05 mm** do not count as an overhang. This was the cause of the other print direction for
    an arm that lies 0.01 mm higher.

Also found and fixed: two direct solutions could be in memory at once. And a first version of the neck rule
also looked along the free surface beside a corner, where no force goes through. A test of the geometry agent
showed it (40 MPa instead of 28.6).

### Files changed

`fem.py`, `lighter.py`, `printing.py`, `run.py`, `solid.py`, `stress.py` and `words.py` in
`src/part_whisper/checks/`, `tests/checks/`, `docs/ENGINEERING.md` and this report.

### Results

Safety factors of the cases from the review:

| Case | By hand or reference | Before | Now |
| --- | --- | --- | --- |
| PLA plates, 2 mm overlap in height | 1.6 | 3.07, looks OK | 1.13, likely too weak, uncertain |
| PLA plates, 2 × 2 mm | 1.8 | 4.35, looks OK | 1.81, likely too weak |
| PLA plates, 3 × 3 mm | 1.8 | 2.89, borderline | 1.97, likely too weak |
| S235 plates, 1 mm overlap | 1.5 | 2.96, looks OK | 1.30, likely too weak |
| Shelf support, web 1.2 | 2.31 | 3.32, looks OK | 2.31, borderline |
| Shelf support, web 1.2, plate 6 | 2.60 | 4.69, looks OK | 2.60, borderline |
| Shelf support, web 1.5, 200 mm high | 3.15 | 15.4, looks OK | 3.15, looks OK |

The 12 examples: every verdict, print direction and status of a row is the same as before.

| Example | Before | Now | Why |
| --- | --- | --- | --- |
| Drawer handle | 40.4 | 28.2 | The corners of the handle face each other, so the neck rule counts |
| Phone stand | 17.0 | 16.3 | Mostly the smaller loaded area from the geometry agent |
| Flange, hook, pipe clamp, shelf support, pegboard hook, wall bracket | 79.9, 60.4, 36.5, 6.7, 5.2, 4.4 | the same | |
| Cable clip, electronics box, knob, spacer | could not check | the same | No load |

New in the texts: the print direction (7 examples), the sentence about the held face (6), a fillet radius in the
advice, and tipping over (phone stand, electronics box). Flange, pipe clamp and pegboard hook read 0.1 lower
because factors are rounded down. The search for a lighter version gives the same weights as before for all six parts that were searched.

**Only the screw holes held**, for the decision of the owner. It takes about as long as the normal check:

| Example | Whole face | Only screw holes | Verdict then | Time |
| --- | --- | --- | --- | --- |
| Wall bracket | 4.4 | 1.1 | likely too weak | 12 s |
| Shelf support | 6.7 | 1.8 | likely too weak | 27 s |
| Hook | 60 | 1.9 | likely too weak | 11 s |
| Pipe clamp | 36 | 11 | looks OK | 5 s |
| Drawer handle | 28 | 21 | looks OK | 32 s |
| Flange | 80 | 46 | looks OK | 11 s |

The pegboard hook and the phone stand have no screws. Both ways are extremes: a real wall also pushes back.

**Time and memory in the real worker:** the thin-web shelf supports take 31, 41 and 49 seconds with about 3 of 20
processor threads used by other programs, and 76 to 82 seconds beside a search for a lighter part. The limit is
180. They reserve up to 6.2 GB of the 6.4 GB that the limit allows, and use less than 2 GB of it.

### Tests

- The whole suite: 1,501 passed in 535 seconds with 3 processes. It ran twice. The first run had one failure, the
  false neck described above, and the code was changed after it.
- The beam test, the plate with a hole, the bracket in under 30 seconds and all limits are unchanged.
- Each fix was taken away once in a copy of the code, 16 times in all. The test that belongs to it failed every
  time. Two tests did not fail at first and were replaced by better ones: a hole beside a corner, and a buckling
  search that stops too early.
- `scripts/check.py --only` passed for format, lint, types, private data and licenses.

### Open issues

- **Screws:** the owner has to decide if a held face with holes should be calculated differently.
- **Narrow necks are judged up to about 30% too strictly.** One case far from the limit came out 20% too
  favorable (7.1 instead of 5.9). The factor of 1.25 is an own decision from measurements.
- **What the neck rule can't see** is listed in section 5 of docs/ENGINEERING.md. Examples: a neck between two
  corners that both start with a thinner lip, and a neck next to the border of a held face.
- **The direct solution comes close to the memory limit.** It reserves less when there is less, and the result
  stays the same. On a computer with little memory the answer can be "could not check".
- **The advised fillet may not fit.** Then it is made smaller when the part is built, and the app says so.
- **A hole in a held face counts as a screw hole**, whatever it is for.

### Needed from others

- **Interface, `Results.tsx`, and server, `report.py`:** both still round the safety factor to the nearest tenth,
  so 2.97 reads as 3.0 there. Please round down, as `words.times` does.
- **Main session, `contracts.py`:** the comment of `StressResult.reason` says "Why it could not be checked or was
  not rated". Now it also says what the verdict holds for.

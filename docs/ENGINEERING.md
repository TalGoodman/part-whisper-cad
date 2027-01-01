# Engineering rules and sources

This file lists every formula, limit and material value that PartWhisper uses for its checks, and where
it comes from. Numbers in square brackets point to the list of sources at the end.

Three rules apply to the whole file:

- When good sources disagree, the more careful value is used, and the text says so.
- When no source was found, the text says **own decision**. Section 13 lists all of them again.
- A source that could only be read as a search extract, and not as the full document, is marked
  *(extract)*.

The checks are a first estimate for hobby parts. They do not replace an engineer. Section 11 lists what
they leave out.

## 1. Units

All lengths are in millimeters, forces in newtons, stresses in megapascals (1 MPa = 1 N/mm²), weights in
grams. One inch is 25.4 mm.

## 2. Materials

These are typical values for a solid part. For plastic that means printed with 100% infill.

| Value | PLA | PETG | ABS | Aluminum 6061-T6 | S235 steel |
| --- | --- | --- | --- | --- | --- |
| Density, g/cm³ | 1.24 | 1.28 | 1.10 | 2.70 | 7.85 |
| Stiffness (Young's modulus), MPa | 2,160 | 1,120 | 1,699 | 68,900 | 210,000 |
| Poisson's ratio | 0.35 | 0.37 | 0.36 | 0.33 | 0.30 |
| Strength, MPa | 39 along the layers | 34 along the layers | 29 along the layers | 240 | 235, 225 above 16 mm, 215 above 40 mm |
| Strength between layers, MPa | 17 | 18 | 19 | - | - |
| Gets soft under load at, °C | 55 | 68 | 86 | not used | not used |

For plastic, the strength is the lower one of yield strength and breaking strength that a source gives.
For metal it is the yield strength (the stress at which the part stays bent).

Real filaments differ a lot between makers, colors and printers. That is one reason for the safety
factor of 3.

### PLA

| Value | What the sources say | Used |
| --- | --- | --- |
| Strength along the layers | Bambu PLA Basic 39 ± 2 [1]; break 45.5, yield 52.5 UltiMaker [2]; yield 51 ± 3 flat and 59 ± 2 on the side, Prusament [3]; 42.9 in a research paper [4] | 39 |
| Strength between layers | 17 ± 3, Prusament, measured with the maker's own method [3]; 33.1 ± 2.8 UltiMaker [2]; 35 ± 3 Bambu [1] | 17 |
| Stiffness | 2,160 ± 90 upright and 2,680 ± 130 flat, Bambu [1]; 2,300 Prusament [3]; 3,071 to 3,292 UltiMaker [2] | 2,160 |
| Poisson's ratio | 0.35 [5] *(extract)* | 0.35 |
| Density | 1.24 [1] [3] | 1.24 |
| Gets soft at | 55 °C [3] | 55 |

The value between layers is about half of what the two other makers measured. It is the most careful one,
and it often decides the result for PLA.

### PETG

| Value | What the sources say | Used |
| --- | --- | --- |
| Strength along the layers | 34 ± 4 Bambu PETG HF [47]; break 38.5, yield 46.2 UltiMaker [6]; 47 ± 2 and 50 ± 1 Prusament [7]; 48 ± 5 Bambu PETG Basic [8] | 34 |
| Strength between layers | 18 ± 4 Prusament [7]; 19.0 ± 6.4 UltiMaker [6]; 23 ± 4 Bambu PETG HF *(extract)*; 39 ± 3 Bambu PETG Basic [8] | 18 |
| Stiffness | 1,120 ± 130 upright and 1,460 ± 190 flat, Bambu PETG Basic [8]; 1,500 to 1,600 Prusament [7]; 1,711 to 1,939 UltiMaker [6] | 1,120 |
| Poisson's ratio | 0.37 [9] | 0.37 |
| Density | 1.28 Bambu PETG HF [47]; 1.27 Prusament [7]; 1.25 Bambu PETG Basic [8] | 1.28 |
| Gets soft at | 68 °C [7] | 68 |

The data sheet of Bambu PETG HF itself could not be opened. Its values come from the page of a shop.

### ABS

| Value | What the sources say | Used |
| --- | --- | --- |
| Strength along the layers | yield 29.0 on the edge, breaking strength 30.7 to 33.5, University of Florida [10]; 33.4 ± 0.8 Overture [11]; break 33.9, yield 38.1 UltiMaker [12]; 41 ± 1 Bambu [13] | 29 |
| Strength between layers | 19.0 ± 0.6 UltiMaker [12]; 28.4 Overture [11]; about 30 University of Florida [10]; 32 ± 2 Bambu [13] | 19 |
| Stiffness | 1,699 upright and 1,962 flat, UltiMaker [12]; 1,910 to 2,050 University of Florida [10]; 1,866 to 2,174 Overture [11]; 2,960 to 3,800 Bambu [13] | 1,699 |
| Poisson's ratio | 0.36 to 0.38 [10] | 0.36 |
| Density | 1.10 UltiMaker [12]; 1.05 Bambu [13] | 1.10 |
| Gets soft at | 86.6 °C [12] | 86 |

### Aluminum 6061

The values are for the temper T6. The app says so, because softer tempers are much weaker.

- Strength: 240 MPa is the smallest yield strength that BS EN 755-2 allows for extrusions [14]. The
  typical value is 276 MPa [15]. The smaller one is used.
- Stiffness 68,900 MPa, Poisson's ratio 0.33, density 2.70 g/cm³ [15]. Another source gives 70,000 MPa [14].

### S235 steel

- Strength from EN 10025-2: 235 MPa up to 16 mm thickness, 225 MPa from 16 to 40 mm [16]. Above 40 mm,
  EN 1993-1-1 gives 215 MPa up to 80 mm [17].
- EN 1993-1-1 allows 235 MPa up to 40 mm [17]. The more careful value of the product standard is used.
- The smallest of the three outer sizes of the part counts as its thickness. This is careful for a
  bracket bent from thin sheet.
- Above 80 mm the strength is lower still. The app keeps 215 MPa there, so it is too optimistic for such
  blocks. They are far outside of what it is made for.
- Stiffness 210,000 MPa, Poisson's ratio 0.30, density 7.85 g/cm³ [17].

### Weight

`weight = volume × density`. A printed part with less than 100% infill is lighter than shown, and weaker.

## 3. Load

- "Holds X kg" means a force of `X × 9.81 N`, straight down unless the user says otherwise. The factor and
  this default come from the build prompt of the project.
- The force is spread evenly over the **outer third** of the load face by default. This is the third of its
  area that is farthest from where the part is held. It is worse than an even load: on a shelf of length L
  the force then pulls at 5/6 L instead of 1/2 L, so the bending moment is 5/3 as high. A test checks this.
- When the whole load face is equally far away from where the part is held, the third at one end of its
  longer side is used. **Own decision.**
- The weight of the part itself is left out.

## 4. Stress calculation

- Linear static calculation with tetrahedra of second order (ten nodes), for one elastic material (Hooke's
  law) [18]: `σ = E / (1 + ν) · (ε + ν / (1 − 2ν) · tr(ε) · I)`.
- Netgen makes the mesh, scikit-fem supplies the element functions, pyamg the multigrid method. The
  equations are solved with conjugate gradients to a relative error of 1e-5.
- Every node on a held face is fixed in all directions. **The whole marked face is held**, not only the
  screws. In reality a wall bracket is held at its screws, so the stress around them is not shown.
- Printed plastic is calculated as if it were equally stiff in all directions. Only its strength depends on
  the direction. The lowest stiffness of the sources is used, so the part bends less in reality.
- Elements are at most 0.7 times as large as the wall is thick there, and as small as the left-out zone
  (section 5) at sharp edges. **Own decision**, tested with the formulas in section 10.

### Two mesh sizes

The calculation runs with two element sizes (1 and 0.7). The finer one has at least 1.4 times as many
elements. If the highest used share of the strength differs by more than 10%, a third calculation follows
(size 0.5). If the last two still differ by more than 10%, the result is called "uncertain" and the less
favorable one is shown. The limit of 10% comes from the build prompt.

A mesh may have at most 60,000 elements, and the first one a third of that. A part with too many small
details for this gets "could not check", or "uncertain" when only one calculation was possible.

## 5. Sharp edges

### The problem

At a sharp inner corner, and at the border of a held face, the calculated stress has no real limit. It
grows with every finer mesh [19] [20]. Judging a part by this single value would only judge the mesh. But
simply leaving out the highest values could hide a real weak spot.

### The rule

The rule uses only the shape of the part and what is held. It never looks at the calculated stress.

1. **Which edges.** An edge counts when it is an inner corner whose faces meet at more than 10 degrees, or
   when it is the border between a held face and a face that is not held.
2. **How much is left out.** Around each edge a zone with the radius
   `r = min(0.4 t, 2.3 mm, 0.25 a)` is left out. `t` is the thinnest wall at this point of the edge. `a` is
   the distance, across the same face, to the next sharp edge.
   - `0.4 t` is the distance at which the hot-spot method for welded joints reads the stress next to such a
     corner [21] [22] *(both read in secondary sources)*.
   - `2.3 mm` is half of the critical distance of 4.6 mm measured for notches in printed PLA [4]. In those
     tests the stress at this distance predicted the breaking load within about 20%. No such value was
     found for the other materials, so the value of PLA is used for them too.
   - `0.25 a` makes sure that two zones never cover more than half of the surface between two edges. **Own
     decision.**
3. **What replaces it.** At every one of these edges, the force and the bending moment in the wall still
   count. Lines run from the edge through the wall: behind both faces, and diagonally through the corner.
   Along each line the calculated stress is replaced by the straight line with the same force and the same
   moment. This is called stress linearization [23]:
   `σ_m = (1/t) ∫ σ dx`, `σ_b = (6/t²) ∫ σ (t/2 − x) dx`, and both surfaces get `σ_m ± σ_b`.
   Only the stress components inside the plane of the wall take part in bending.

The third step is what keeps a real weak spot visible. A wall that is too thin right next to where it is held
has a high force and moment in its section, no matter what is left out around its edge.

Details, all **own decisions**: the lines start 0.2 t beside the edge, because the calculated stress exactly
at the edge depends on the mesh. A line counts when it ends on a surface that faces away from its start,
within 35 degrees. Neighboring lines are averaged, which evens out single elements.

### How it was tested

Parts whose thinnest section lies close to the held face, all compared with the beam formula for that thin
section: grooves that start 0, 0.5, 1 and 2 mm from the held face, notches from both sides, and a thin neck
that is pulled. The judged stress must not fall clearly below the formula. The tests are in
`tests/checks/test_stress.py`.

The tests were also tried with a broken rule. With zones about seven times as large and without step 3, all six
parts were rated too well, and every test failed. With step 3 switched on again, five of the six passed in spite
of the far too large zones.

### What the user sees

The highest value is never hidden. When it is more than 20% above the judged stress, a warning names it, says
why it does not count, and suggests a fillet. The left-out places are marked in the stress picture.

## 6. Verdict

### Metal

The von Mises stress is compared with the yield strength [24]:
`σ_v = √(½[(σx−σy)² + (σy−σz)² + (σz−σx)²] + 3(τxy² + τyz² + τzx²))`

### Printed plastic

Two values are compared, and the higher share of the strength counts:

- the von Mises stress with the strength along the layers,
- the pull `σ_n` and the shear `τ` between two layers with the strength between layers:
  `√(max(σ_n, 0)² + 3 τ²)`.

Pressing the layers together does not count. Shear counts with the factor 3 of the von Mises rule. **No good
source was found for shear between layers.** One search extract gives 18 MPa for an upright PLA sample and
36 MPa for a flat one. With the rule here, PLA may only take 17/√3 = 9.8 MPa, so the rule is careful.

### Safety factor and limits

`safety factor = strength / judged stress`, or the buckling factor of section 7 if that is lower.

| Verdict | Printed plastic | Metal |
| --- | --- | --- |
| Looks OK | 3 or more | 2 or more |
| Borderline | 2 to 3 | 1.33 to 2 |
| Likely too weak | below 2 | below 1.33 |

The factors 3 and 2 and the limit at two thirds are decisions of the project owner. No binding source for
safety factors of printed parts was found. The user can change both factors.

### No verdict

- **Could not check**: no load was given, it is not known where the part is held or loaded, or the
  calculation failed. The reason is always shown.
- **Not rated**: parts that hold people, and parts for vehicles, climbing, pressure, lifting equipment or
  medical use. Nothing is calculated for them, and no number is shown.

## 7. Buckling

A thin wall that is pressed together can suddenly give way to the side, long before the material breaks. The
build prompt does not ask for this check. It was added because of a test: the search for a lighter version
made the web of the shelf support so thin that it would buckle at 1.9 times the load, while its strength
alone still gave a factor of 3.3.

- Linear buckling: the smallest `λ` with `(K + λ K_σ) v = 0`. `K` is the stiffness, and `K_σ` is the change of
  the stiffness by the stress of the load [25].
- The smallest `λ` is found with the method LOBPCG [26], on the first mesh.
- It is compared with the same factors as the strength. Real parts are never perfectly straight, so a linear
  calculation gives a buckling load that is too high [27] [28]. The factor of 3 or 2 has to cover this. No
  source was found for how large this error is for printed parts.
- It was tested with Euler's formula for a column held at one end, `F = π² E I / (2 L)²` [29].
- If this calculation fails, buckling is added to the list of what was not checked.

## 8. Bending and creep

- The shown bending is the largest movement of any point of the part.
- When the part bends more than half of its wall thickness, a warning says that the numbers are less exact. The
  calculation assumes small movements, and this is the usual limit for it [30].
- PLA under a constant load keeps bending slowly, also at room temperature [31]. This is not calculated. The
  app shows a clear warning when PLA carries a constant load. Its advice to use PETG, ABS or metal instead is
  an **own decision**: PETG and ABS creep too, so it also asks for a thicker shape.

## 9. Print check

### Default limits

The user can change all of them.

| Limit | Default | Sources |
| --- | --- | --- |
| Nozzle | 0.4 mm | build prompt |
| Thinnest wall | 1.2 mm | build prompt. Fits to 1.2 mm for free-standing walls, University of Melbourne [32]. Prusa prints walls from 0.45 mm [33] |
| Print area | 220 × 220 × 250 mm | build prompt |
| Overhang without supports | up to 45 degrees from vertical | 45 degrees [34] [35] [36]; 45 to 60 degrees [32] [33]; about 50 degrees [37]. The careful value is used |
| Round holes lying on their side | up to 8 mm | 8 mm [35]; 6.35 mm [38]; 5 mm [39]. **8 mm is not the careful value** |
| Bridges | up to 10 mm | 10 mm [36] [37]; 5 mm [34]; about 20 mm [32]; 30 mm for Bambu PLA [1]. **10 mm is not the careful value** |
| Ledges | up to 2 nozzle widths (0.8 mm) | about 0.9 mm or two printed lines [37]; 1.2 mm [40]. Fixed |

About the holes and bridges: 8 mm comes from the build prompt, which asked for a source, and MakerVerse
confirms it. 10 mm for bridges stands in two of the sources. The most careful value is 5 mm for both. Anyone who
wants the careful result can set both limits to 5 mm.

### How it is measured

Six directions are tried: each of the six sides of the part once at the bottom.

- **Overhang**: the area of all surfaces that lean over by more than the limit. 1.5 degrees are added, because
  a round surface at exactly 45 degrees is made of flat triangles that lean a little more. Less than 0.5 mm² is
  ignored as rounding. **Own decisions.**
- **Left out of the overhang**: surfaces on the print bed, the walls of small round holes, narrow ledges, and
  flat roofs that plastic can bridge. A roof is a bridge when straight lines can cross it in one direction, each
  one ends on a wall on both sides, and none is longer than the limit.
- **A start in the air**: a place where the part begins above the bed with nothing below it always needs
  supports, however small it is.
- **Print bed**: the footprint may be turned by 90 degrees to fit.
- **Wall thickness**: measured straight through the part from many points of the surface. It counts when both
  sides are nearly parallel. Walls thinner than the limit give a warning. Walls thinner than one nozzle width
  can't be printed.

### Example

A bracket with its rib in the middle: 0 mm² on its back, about 732 mm² on its side. The bracket of the
examples has its rib at the left edge. Lying on its left side it also needs no supports:

| Direction | Overhang | Contact with the bed | Safety factor |
| --- | --- | --- | --- |
| Lying on its left side | 0 mm² | 1,225 mm² | 4.4 |
| Standing as drawn | 0 mm² | 3,000 mm² | 3.3 |
| Lying on its back | 0 mm² | 3,568 mm² | 3.2 |
| Lying on its right side | 700 mm² | 525 mm² | 4.4 |

The safety factors change by about 5% when the mesh is made again from the same shape in another file.

### Choosing the direction

Strength and printing are compared together. **Own decision.** The first difference in this list decides:

1. It fits on the printer.
2. The group. If the user ruled out supports: looks OK without supports, borderline without, looks OK with,
   borderline with, then likely too weak. Otherwise: looks OK without supports, looks OK with, borderline
   without, borderline with, then likely too weak.
3. Less overhang.
4. A higher safety factor, in steps of 20% of the wanted one. More than twice the wanted factor is not counted
   as better.
5. More contact with the bed, then a lower height.

If the print check fails, the strength is shown for the weakest print direction.

## 10. Comparison with known formulas

Measured with the tests in `tests/checks/`.

| Test | Formula | Expected | Calculated |
| --- | --- | --- | --- |
| Beam 100 × 20 × 10 mm, 50 N at its end, E = 2,000 MPa: bending | `F L³ / (3 E I)`, `I = b h³ / 12` [41] | 5.0 mm | 4.95 mm (1% less) |
| The same beam: stress where it is held | `M c / I` [41] | 15 MPa | 15.1 MPa (1% more) |
| Twice the load | twice the stress and bending | 2 | 2.00 |
| Plate with a round hole, pulled | `σ = F / ((W − d) t) · (2 + (1 − d/W)³)` [42] | 16.1 MPa | 15.5 MPa (4% less) |
| Column 150 × 10 × 6 mm, held at one end: buckling | `π² E I / (4 L²)` [29] | 4.26 | 4.28 |
| Column 100 × 20 × 3 mm, held at one end: buckling | the same | 2.40 | 2.44 |

## 11. What is not checked

The app shows this list with every strength result:

- wall screws, anchors and the wall itself,
- impact,
- repeated loads,
- heat (with the temperature at which the plastic gets soft),
- print quality, or for metal the quality of the material and the work,
- slow bending of plastic under a constant load,
- the weight of the part itself,
- buckling, if its calculation failed.

Also not covered: infill below 100%, aging, sunlight, moisture, chemicals, screws that are tightened too much,
and several parts that touch each other.

## 12. Lighter version

The search is plain trial and error, without any AI. It tries:

1. thinner walls: all wall and rib sliders together, by halving the range, then each one alone,
2. smaller ribs: 80%, 65% and 50% of their length,
3. recesses in large flat faces, and openings through ribs, up to six tries.

A slider is only changed when its value was an assumption. What the user asked for, and the sizes of screws,
stay. A version counts only when it passes every check, needs supports only if the original does, and still
meets every requirement that was met before. The best version goes through the complete check again, with two
mesh sizes. If nothing lighter passes, the app says so.

Limits of the search:

| Limit | Value | Source |
| --- | --- | --- |
| Thinnest wall, printed | as in section 9 | see there |
| Thinnest wall, metal | 0.8 mm | recommended for machined metal [43] *(extract)* |
| Wall behind the held face | keeps at least 80% of its thickness, gets no recess | **own decision**: the calculation holds the whole face, so it can't see that the wall gets too thin for its screws |
| Safety factor during the search | 3% above the wanted one | **own decision**: the search uses one coarse mesh |
| Time | no new try after 120 seconds | **own decision** |

## 13. Own decisions in one place

No source was found for these. They were chosen and then tested with the example parts:

- the third at one end when the load face is equally far away everywhere (section 3),
- element sizes (section 4),
- `0.25 a`, the start and the end of the lines through the wall, and averaging neighbors (section 5),
- shear between layers with the factor 3 (section 6),
- using the normal safety factors for buckling (section 7),
- the advice on other materials for a constant load (section 8),
- 1.5 degrees and 0.5 mm² of room for overhangs, and the order of the print directions (section 9),
- the limits of the search for a lighter version (section 12).

## 14. Screws

### Clearance holes

ISO 273, read in the identical Indian Standard IS 1821:1987 [44]. The medium fit is the default.

| Screw | Fine | Medium | Coarse |
| --- | --- | --- | --- |
| M2 | 2.2 | 2.4 | 2.6 |
| M2.5 | 2.7 | 2.9 | 3.1 |
| M3 | 3.2 | 3.4 | 3.6 |
| M4 | 4.3 | 4.5 | 4.8 |
| M5 | 5.3 | 5.5 | 5.8 |
| M6 | 6.4 | 6.6 | 7.0 |
| M8 | 8.4 | 9.0 | 10.0 |
| M10 | 10.5 | 11.0 | 12.0 |

### Screw heads

Largest diameter / largest height in mm.

| Screw | Pan head, ISO 7045 | Countersunk, ISO 7046-1 (diameter) | Socket cap, ISO 4762, knurled | Socket countersunk, ISO 10642, sharp edge (not used) |
| --- | --- | --- | --- | --- |
| M2 | 4.0 / 1.6 | 3.8 | 3.98 / 2 | 4.7 |
| M2.5 | 5.0 / 2.1 | 4.7 | 4.68 / 2.5 | 5.88 |
| M3 | 6.0 / 2.4 (ISO 7045: 5.6) | 5.5 | 5.68 / 3 | 6.72 |
| M4 | 8.0 / 3.1 | 8.4 | 7.22 / 4 | 8.96 |
| M5 | 10.0 / 3.8 (ISO 7045: 9.5 / 3.7) | 9.3 | 8.72 / 5 | 11.20 |
| M6 | 12.0 / 4.6 | 11.3 | 10.22 / 6 | 13.44 |
| M8 | 16.0 / 6.0 | 15.8 | 13.27 / 8 | 17.92 |
| M10 | 20.0 / 7.5 | 18.3 | 16.27 / 10 | 22.4 |

These are the values in `geometry/screws.py`, which names table 1 of each standard. They were compared with a
second source [45]:

- Countersunk heads are the same. Socket cap heads without knurling are 0.2 to 0.3 mm smaller, so the larger
  ones are used.
- **Pan heads differ.** ISO 7045 gives 5.6 mm for M3 and 9.5 / 3.7 for M5, the second source 6.0 mm and
  10.0 / 3.8. Room is made for the larger head, and a hole is judged as too large by the smaller one.
  For M2.5 the second source has a height of 2.0, and the higher value of 2.1 is used.
- Countersunk socket screws (ISO 10642) have larger heads than the ones used here. A countersunk hole made for
  ISO 7046-1 is too small for them.

### Screwdrivers and holes for self-tapping screws

These values also come from `geometry/screws.py`. They were not checked a second time here.

| Value | Source named there |
| --- | --- |
| Blade length 60, 75, 100, 150 and 200 mm for the recess sizes 0 to 4 | ISO 8764-2:2004, table 1, series B |
| Blade diameter 3, 4.5, 6, 8 and 10 mm for the recess sizes 0 to 4 | catalogs of Wera and Wiha |
| Recess size: M2 0, M2.5 and M3 1, M4 and M5 2, M6 3, M8 and M10 4 | ISO 7045:2011, table 1 |
| Hole for a self-tapping screw: 0.70 to 0.85 of the thread | Westfield Fasteners [46] |
| The same hole up to 0.90 | **own decision** of the geometry code, because printed holes come out smaller |

## 15. Sources

Read in December 2026 and January 2027.

1. Bambu Lab, PLA Basic, technical data sheet.
   https://cdn.shopify.com/s/files/1/0380/5149/files/Bambu_PLA_Basic_Technical_Data_Sheet.pdf
2. UltiMaker, PLA, technical data sheet v5.00. https://alloys.com.au/Documents/Ultimaker-PLA-TDS-v5.00.pdf
3. Prusa Polymers, Prusament PLA, technical data sheet v1.1. https://www.matterhackers.com/r/xFvGl8
4. Ahmed, Susmel: notched parts of printed PLA and the theory of critical distances. Fatigue & Fracture of
   Engineering Materials & Structures 41(10), 2018, pages 2071 to 2098. https://doi.org/10.1111/ffe.12746,
   free version: https://eprints.whiterose.ac.uk/123322
5. Gaweł and others, Polymers 15(7), 2023, 1651. https://www.mdpi.com/2073-4360/15/7/1651
6. UltiMaker, PETG, technical data sheet v1.00.
   https://um-support-files.ultimaker.com/materials/2.85mm/tds/PETG/Ultimaker-PETG-TDS-v1.00.pdf
7. Prusa Polymers, Prusament PETG, technical data sheet.
   https://3dprintergear.com.au/assets/files/technical-data-sheet%20(1).pdf
8. Bambu Lab, PETG Basic, technical data sheet V2.
   https://additive-x.com/shop/mpattachments/file/viewonline/id/580/product_id/2330
9. Wikło and others, Materials 18(5), 2025, 1086. https://pmc.ncbi.nlm.nih.gov/articles/PMC11901100/
10. Cantrell and others, University of Florida: properties of printed ABS and polycarbonate.
    https://web.mae.ufl.edu/rapidpro/pages/3D%20Printing%20Paper%20Final%20Manuscript.pdf
11. Overture, ABS, technical data sheet.
    https://cdn.shopify.com/s/files/1/0207/3624/5824/files/OVERTURE_ABS_TDS_EN.pdf
12. UltiMaker, ABS, technical data sheet v5.00.
    https://um-support-files.ultimaker.com/materials/2.85mm/tds/ABS/Ultimaker-ABS-TDS-v5.00.pdf
13. Bambu Lab, ABS, technical data sheet.
    https://additive-x.com/shop/mpattachments/file/viewonline/id/566/product_id/2315
14. Aalco, aluminum alloy 6061-T6 extrusions, with the limits of BS EN 755-2.
    https://www.aalco.co.uk/datasheets/Aluminium-Alloy-6061-T6-Extrusions_145.ashx
15. Aluminum 6061-T6, data sheet with typical values.
    https://quickparts.com/wp-content/uploads/2024/05/Aluminum-6061.pdf
16. Metinvest, steel grade S235JR, EN 10025-2. https://metinvestholding.com/en/products/steel-grades/s235jr
17. Eurocode Applied, steel properties of EN 1993-1-1, table 3.1.
    https://eurocodeapplied.com/design/en1993/steel-design-properties
18. Continuum Mechanics, Hooke's law. https://www.continuummechanics.org/hookeslaw.html
19. COMSOL, singularities in finite element models.
    https://www.comsol.com/blogs/singularities-in-finite-element-models-dealing-with-red-spots
20. SolidWorks help, assessing stress hot spots *(extract)*.
    https://help.solidworks.com/2017/english/solidworks/cworks/r_assessing_stress_hot_spots.htm
21. Hot-spot stress of welded joints, read at 0.4 t and 1.0 t as recommended by the International Institute of
    Welding. Used in: https://link.springer.com/article/10.1007/s13296-020-00345-1
22. TWI, recommended hot-spot stress design curves, 2001 *(extract)*.
    https://www.twi-global.com/technical-knowledge/published-papers/recommended-hot-spot-stress-design-s-n-curves-for-fatigue-assessment-of-fpsos-june-2001
23. COMSOL, introduction to stress linearization.
    https://www.comsol.com/blogs/introduction-to-modeling-stress-linearization-in-comsol-multiphysics
24. Continuum Mechanics, von Mises stress. https://www.continuummechanics.org/vonmisesstress.html
25. Abaqus theory manual 2016, section 2.3.1, eigenvalue buckling prediction.
    https://ceae-server.colorado.edu/v2016/books/stm/ch02s03ath17.html
26. Knyazev: Toward the Optimal Preconditioned Eigensolver. SIAM Journal on Scientific Computing 23(2), 2001,
    pages 517 to 541. https://doi.org/10.1137/S1064827500366124
27. Kurowski in Machine Design, on linear buckling analysis *(extract)*. https://machinedesign.com/21831716
28. Autodesk, understanding and mitigating linear buckling *(extract)*.
    https://blogs.autodesk.com/inventor/understanding-mitigating-linear-buckling
29. Purdue University, ME 323, summary of Euler's buckling theory.
    https://purdue.edu/freeform/me323/wp-content/uploads/sites/2/2024/06/column_buckling.pdf
30. COMSOL, geometric nonlinearity. https://www.comsol.com/blogs/geometric-nonlinearity/
31. Fischbach, Weinberg: creep of printed PLA. https://arxiv.org/abs/2302.11240
32. University of Melbourne, NExT Lab, design guidelines for 3D printing.
    https://ms-kb.msd.unimelb.edu.au/next-lab/3d-printing/design-guidelines
33. Prusa, modeling with 3D printing in mind.
    https://help.prusa3d.com/article/modeling-with-3d-printing-in-mind_164135
34. Hubs, how to design parts for FDM 3D printing.
    https://www.hubs.com/knowledge-base/how-design-parts-fdm-3d-printing/
35. MakerVerse, FDM design guide.
    https://www.makerverse.com/resources/the-fused-deposition-modeling-fdm-design-guide/
36. UltiMaker, design for 3D printing. https://ultimaker.com/?p=4519
37. John Kray, design rules for 3D printing. https://john-kray.squarespace.com/design-rules
38. GoEngineer, holes in Stratasys FDM parts.
    https://www.goengineer.com/en-us/blog/stratasys-fdm-holes
39. GrabCAD, designing for FDM production parts.
    https://cad.grabcad.com/tutorials/designing-for-fdm-production-parts
40. HLH Rapid, design guide for FDM 3D printing.
    https://hlhrapid.com/knowledge/design-guide-fdm-3d-printing
41. University of Cambridge, DoITPoMS, beam bending.
    https://www.doitpoms.ac.uk/tlplib/beam_bending/beam_deflection.php, and SimScale, what is deflection.
    https://www.simscale.com/docs/simwiki/fea-finite-element-analysis/what-is-deflection/
42. Hong Kong Polytechnic University, stress concentration, formula of Heywood (1952).
    https://www.polyu.edu.hk/aae/AAEVirtualLab/modules/fatigue-crack-growth/stress-concentration.html
43. Hubs, how to design parts for CNC machining *(extract)*.
    https://www.hubs.com/knowledge-base/how-design-parts-cnc-machining/
44. IS 1821:1987, identical to ISO 273:1979.
    https://law.resource.org/pub/in/bis/S01/is.1821.1987.pdf
45. fasten.it, tables of ISO 4762, ISO 7045, ISO 7046-1 and ISO 10642. https://www.fasten.it/norms
46. Westfield Fasteners, thread-forming screws for plastics.
    https://westfieldfasteners.co.uk/Standards/ThreadForming-PhilPan30.html
47. MatterHackers, product page of Bambu Lab PETG HF.
    https://www.matterhackers.com/store/l/bambu-lab-petg-hf-filament-175mm-1kg/sk/MJ4HMHGD

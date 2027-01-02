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
- The load can act on several places: the arms of a pattern, the pegs of one feature with several
  positions, or two single arms. The load is the whole load, so they share it. The app then says so next to
  the verdict and in the row of the load: "The load is shared by 3 places. Each one carries 48.9 newtons."
  Two areas of the same arm, and arms that touch each other, are one place. If each arm has to carry the
  full load alone, the user has to enter three times the load.
- The weight of the part itself is left out.

## 4. Stress calculation

- Linear static calculation with tetrahedra of second order (ten nodes), for one elastic material (Hooke's
  law) [18]: `σ = E / (1 + ν) · (ε + ν / (1 − 2ν) · tr(ε) · I)`.
- Netgen makes the mesh, scikit-fem supplies the element functions, pyamg the multigrid method. The
  equations are solved with conjugate gradients to a relative error of 1e-5.
- Long slender parts and thin webs need hundreds of steps for this. When more than half of the error is left
  after 20 steps, or after 80 steps at the latest, the equations are solved directly with SuperLU [48],
  because that is faster. This is done for up to 150,000 unknowns, because it takes much memory. When a part is
  larger, or the memory is not enough, the steps go on from where they are, up to 400. Only after that the
  result is "could not check". **Own decisions**, from measurements: compact parts need 10 to 45 steps, and
  open boxes with walls of 1.2 to 2 mm need 130 to 170.
- SuperLU reserves much more memory than it uses. For a shelf support with a thin web it used 1.8 GB and
  reserved up to 8.7 GB. Under the limit of the app (6 GB reserved) it makes do with less, and the same check
  reaches the same result.
- When SuperLU runs out of memory, it never gives back what it has, up to 4 GB in a test. Everything that the
  same process calculates later then lacks this memory. So the free memory is looked up first. SuperLU asks
  for 720 bytes per entry of the matrix and halves this until it fits. In three thin parts it needed a sixth
  to a quarter of it. It starts only when a quarter and 300 MB more are free, and is made to take less when
  almost nothing would be left beside it. **Own decisions**, from measurements with SciPy 1.18.
- After 140 seconds no calculation goes on, and the app uses what is done by then. Without this, the limit of
  180 seconds for a whole check would end it without any result. The direct solution can't be stopped, so it
  is not started in the last 45 of the 140 seconds. **Own decisions.**
- Every node on a held face is fixed in all directions. **The whole marked face is held**, not only the
  screws. In reality a wall bracket is held at its screws, so the stress around them is not shown. When a
  held face has a hole in it, the app says this right below the verdict. See "Held only at the screws" below.
- When two features lie flush, only the area that the named feature made is held or loaded.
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
details for this gets "could not check".

When only the first calculation is possible, its result is shown and called "uncertain". This can happen when
the second one takes too long, needs too much memory or has too many elements.

### Held only at the screws

The examples with screws were also calculated with only the walls of their screw holes held. Nothing else
was changed. This is the other extreme: a real wall also pushes back where the part is pressed against it, so
the truth lies somewhere between the two. It takes about the same time as the normal check.

| Example | Whole face held (shown in the app) | Only the screw holes held |
| --- | --- | --- |
| Wall bracket, 5 kg | 4.4 | 1.1 |
| Hook, 3 kg | 60 | 1.9 |
| Shelf support, 10 kg | 6.7 | 1.8 |
| Pipe clamp, 50 N | 36 | 11 |
| Drawer handle, 50 N | 28 | 21 |
| Flange, 500 N | 80 | 46 |

The numbers are safety factors. Three of these six would fall from "Looks OK" to "Likely too weak". The
verdict of the app uses the whole face.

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

### Narrow necks

Two sharp inner corners can lie closer to each other than the walls around them are thick. The joint of two
plates that overlap like a stair step is an example. No line that runs straight into a face shows how narrow
it is. So for every sharp inner corner, two more ways are looked up:

- **to the nearest point of every other sharp inner edge**, straight through the material,
- **to the nearest point of every other face**, for example of a hole beside the corner.

They count when they are at least 5% shorter than the lines behind both faces of the edge, and run across the
edge at 60 degrees or more. They must also lead at least 20 degrees away from both faces of the edge, because
no force goes through a line along a free surface. `t` in step 2 is then the length of this way, and `a` is not larger than it, so
the two zones leave at least half of the neck free.

Between two sharp edges the stress has a peak at both ends, and the elements miss a part of the force and the
moment there. In two stepped joints with known moment, 20 to 30% were missing. So for such a neck

- small elements are used along the whole edge, a quarter as large as the neck is wide,
- only the stress that acts on the cross-section of the neck counts, as in a calculation by hand,
- this stress is multiplied by 1.25.

When a neck is bent in two directions at once, the highest stress is in its corner. No line lies there: the
outermost one stands in the middle of its share of the edge, which can be a sixth of the edge length away from the
end, and it is averaged with its neighbor. In a neck of 3 × 3 mm that alone lowers 112 MPa to about 75. So
the second bending moment is taken from the whole cross-section, at 15 × 15 points, and the part of its stress
that the outermost line does not show is added there. For a long neck, only the part next to the corner counts,
up to five times as long as the neck is thick. This is done only when the smaller moment causes at least a
tenth of the stress of the larger one, and in full from a fifth on. Below that, it is no more than the error of the
calculation, and the result would be too strict.

A neck needs at least two elements across. If that is not possible, and the load through the neck matters (its
stress, taken three times, would be too high), the result is "could not check" and no number is shown. All
of this is an **own decision**.

| Stepped joint | By hand | App, before | App, now |
| --- | --- | --- | --- |
| PLA, 8 mm plates, 2 mm overlap in height, 10 N | 1.56 | 3.07, looks OK | 1.13, likely too weak |
| PLA, 2 × 2 mm overlap (diagonal), 18 N | 1.79 | 4.35, looks OK | 1.81, likely too weak |
| PLA, 3 × 3 mm overlap (diagonal), 40 N | 1.84 | 2.89, borderline | 1.97, likely too weak |
| PLA, 4 × 2 mm overlap (diagonal), 14 N | 5.9 | 8.1, looks OK | 7.1, looks OK |
| S235, 10 mm plates, 1 mm overlap, 10 N | 1.50 | 2.96, looks OK | 1.30, likely too weak |

By hand: `σ = 6 F l / (b n²)` with the width `b` and the neck `n` [41]. For a neck that is bent in two
directions, the stresses of both are added. The app can be up to about 30% too strict here, and in the fourth case
it is 20% less strict than the simple formula.

Two blocks of S235, 20 × 20 mm, that touch on a small area at one edge. The force at the end of one block,
25 mm away, is chosen so that the factor by hand is 2.00 each time:

| Width × height of the area | Bent in both directions, before | Bent in both directions, now | Bent in one direction, before and now |
| --- | --- | --- | --- |
| 3 × 3 mm | 2.46 | 1.83 | 2.01 |
| 2 × 2 mm | 2.41 | 2.14 | - |
| 5 × 5 mm | 2.44 | 2.01 | 1.96 |
| 1.5 × 3 mm | 2.57 | 1.89 | - |
| 4 × 2 mm | 2.54 | 1.86 | 1.78 |

The second kind of way finds a small hole beside a corner that no line meets. With a hole of 2 mm that runs
1.2 mm beside the corner of a step, the stress was 138 MPa without it, because the hole was left out together
with the corner. It is 233 MPa with it, and 236 MPa in a calculation with elements 0.3 times as large.

Narrow places at **holes** without a corner beside them need none of this, because there is no sharp edge, and the stress on the surface
counts. A hole of 10 mm with 1 mm of material beside it, and two holes of 6 mm with 1 mm between them, came
out within 2% of a calculation with elements a quarter as large.

### Other details

All **own decisions**: the lines start 0.2 t beside the edge, because the calculated stress exactly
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

### Fillets

A rounded corner has no endless peak, so its full stress counts. A small fillet therefore gets a worse result
than the sharp corner, of which a zone is left out. This is not hidden and not corrected. It means that a
very small fillet does not help, and that the sharp corner is judged by the force in the wall, not by its peak.

To find a radius that is worth it, an L profile of PETG (40 mm wide, 50 × 50 mm) was calculated. The
numbers are safety factors, and the radius is given as a multiple of the wall thickness:

| Wall | sharp | 0.2 | 0.4 | 0.6 | 0.8 | 1 | 1.25 | 1.5 | 2 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 3 mm | 5.2 | 3.0 | 4.0 | 4.6 | 4.9 | 5.1 | 5.4 | 5.8 | 5.9 |
| 5 mm | 5.1 | 3.2 | 4.2 | 4.6 | 5.5 | 6.2 | 6.5 | 6.7 | 6.5 |
| 8 mm | 5.5 | 3.1 | 4.3 | 5.1 | 5.7 | 6.1 | 6.9 | 7.1 | 5.8 |
| 12 mm | 5.3 | - | - | - | - | 6.5 | 7.4 | 8.2 | 6.0 |

The advice in the app names **one and a half times the wall thickness**, rounded up to 0.5 mm. In all four
cases this is clearly better than the sharp corner. A fillet that is smaller than the wall is thick, next to
the weakest spot, gets the advice to make it larger. **Own decision.** The app does not check whether such a
fillet fits. In a thick part it often does not: for the drawer handle the advice is 21 mm. A fillet that is
too large is made smaller when the part is built, and the app says so.

### What the method still can't see

- Lines start at points along the sharp edges, about every 3 mm and at most 40 per edge. A narrow place that is
  much shorter than this can be missed on a long edge.
- A neck counts only when it is narrower than the walls at its corner. When a thin lip starts at **both**
  corners, a neck between them that is thicker than the lips is not looked at on its own.
- In a neck that is bent in two directions, a second moment of less than a fifth of the first is not counted in
  full. In tests with three necks this made the factor up to 5% higher.
- A way from the border of a held face to an inner corner is not looked at.
- Necks that run at less than 60 degrees to the edge are not looked at.
- A hole of less than about 2.4 mm that lies flat under a face, right beside a sharp corner, can be left out
  together with the corner.
- Two features that only touch along a line have no neck at all. The geometry code refuses such a part before
  anything is calculated.

### What the user sees

The highest value is never hidden. When it is more than 20% above the judged stress, a warning names it, says
why it does not count, and suggests a fillet with its radius. The left-out places are marked in the stress
picture.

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

Shown factors are rounded down, so that 2.97 does not read as 3.0. For printed plastic the verdict holds for
one print direction only, and its text and the row of the load name this direction.

The factors 3 and 2 and the limit at two thirds are decisions of the project owner. No binding source for
safety factors of printed parts was found. The user can change both factors.

### Uncertain

A verdict gets the word "uncertain", and a warning with the reason, when

- two calculations differ by more than 10% (section 4),
- only one calculation was possible (section 4),
- there is no buckling value (section 7), unless the verdict is "Likely too weak" anyway.

The row of the load then shows a warning sign, also for "Looks OK". The search for a lighter version does not
accept such a result.

### No verdict

- **Could not check**: no load was given, it is not known where the part is held or loaded, or the
  first calculation failed. The reason is always shown.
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
- **When it stops.** Such a method comes closer to the real value from above, which is the wrong side. So it
  must not stop because the value changes slowly. An earlier version did, and gave 3.3 instead of 2.3 for a
  shelf support with a thin web. A test with a wall of 1.5 mm between two plates gives 1.66 when the search
  stops early, and 1.435 at the end and with the direct solution. Now only the residual of the equation counts: it has to be smaller than 0.5%
  of the value. **Own decision.**
- A part that is surely far above every other limit is not calculated to the end. The app then uses a value
  that lies below the real one.
- If the residual is not reached in 40 steps, or if the stress was solved directly, the value is found
  with the Lanczos method of ARPACK [49] and the direct solution. If the direct solution is not possible, the
  search goes on up to 400 steps.
- If that fails too, buckling is added to the list of what was not checked, and a verdict of "Looks OK" or
  "Borderline" is called "uncertain". A thin wall can give way at a small part of the load that its material
  can take, so a good result without this value means little.
- A buckling factor that means "Likely too weak" is always shown, also when the second calculation fails or
  when a neck is too narrow for a number. Nothing else can make the part stronger.
- A test proves the value for the thin web without any search. Just below it the part still resists every
  movement, just above it no longer. This is counted from the signs in the factorized matrix [50].
- It is compared with the same factors as the strength. Real parts are never perfectly straight, so a linear
  calculation gives a buckling load that is too high [27] [28]. The factor of 3 or 2 has to cover this. No
  source was found for how large this error is for printed parts.
- It was tested with Euler's formula for a column held at one end, `F = π² E I / (2 L)²` [29].

| Shelf support | Earlier version | Direct solution | Now |
| --- | --- | --- | --- |
| Web 1.2 mm, 1 kg | 3.32 | 2.31 | 2.31 |
| Web 1.2 mm, plate 6 mm, 1 kg | 4.69 | 2.60 | 2.60 |
| Web 1.5 mm, plate 6 mm, 200 mm high, 210 mm deep, 1 kg | 15.4 | 3.15 | 3.15 |
| Web 2 mm, plate 5 mm, 1 kg | 25.9 | 9.10 | 9.10 |
| Example as it is, 10 kg | - | 10.0 | 10.0 |

A whole check of the three thinnest ones takes 31 to 49 seconds on the computer it was developed on with
little other load, and 76 to 82 seconds while a search for a lighter part runs beside it. The limit is 180.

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
- **Steps of less than 0.05 mm** do not count, because no printer can make them. A surface that lies less than
  this above the bed lies on the bed, and two hanging surfaces with such a step between them are one surface.
  Prusa advises against layers below 0.10 mm [51], and this is half of it. **Own decision.** Without this rule,
  an arm 0.01 mm above the bed needed supports, another print direction was chosen, and the safety factor of
  the same part fell from 1.8 to 0.7.
- **Left out of the overhang**: surfaces on the print bed, the walls of small round holes, narrow ledges, and
  flat roofs that plastic can bridge. A roof is a bridge when straight lines can cross it in one direction, each
  one ends on a wall on both sides, and none is longer than the limit.
- **A start in the air**: a place where the part begins above the bed with nothing below it always needs
  supports, however small it is.
- **Print bed**: the footprint may be turned by 90 degrees to fit.
- **Wall thickness**: measured straight through the part from many points of the surface. It counts when both
  sides are nearly parallel. Walls thinner than the limit give a warning. Walls thinner than one nozzle width
  can't be printed.

### Parts that could fall over

A tall part on a small foot can come loose while it is printed. The real danger is not its weight: the nozzle
bumps against the top, for example on plastic that has curled up, and a tall part is a long lever. The
programs that prepare prints (slicers) react to this, and the makers advise a brim for "tall objects with a
small base" [52]. A guide for a Bambu Lab printer also names the swaying of a tall part while the bed moves [53].

**No source gives a simple ratio of height to width.** But two slicers have published what they calculate:

- **Bambu Studio and OrcaSlicer** choose the width of a brim from the height and the foot [54] [55] [56]:
  `b = H² · w / I / 1920 · v`. `H` is the height, `w` the width of the foot, `I` its second moment of area
  across this width, and `v` the fastest print speed. A brim of less than 5 mm is left out, and none is wider than
  18 mm.
- **PrusaSlicer** compares torques [57]: a push of 0.1 N at the top, or up to 0.74 N where plastic has curled
  up, against the grip on the bed. It uses 0.02 MPa for PLA, 0.1 for ABS and 0.3 for PETG.

**The rule.** The part gets a warning when the first formula gives **5 mm or more**, which is when Bambu Studio
and OrcaSlicer would add a brim because of the height. `v` is 300 mm/s, the fastest speed in the standard
profile of Bambu Lab for one nozzle [58]. A slower printer needs a brim later. At 400 mm/s, as with a high-flow
nozzle, the limits in the table below would be 13% lower.

- **The foot** is the cross-section of the finished solid 0.1 mm above the bed, in the middle of a first layer of
  0.2 mm [51]. So a round part on its side stands on a narrow strip, and not on nothing. All feet count
  together: four small feet far apart stand firmly, because `I` is large.
- **Its width** is taken from the outer outline, across each of its straight sides. The worst of these directions
  counts, so it does not matter how the part is turned on the bed.
- **The center of mass.** The part also gets the warning when its center of mass is not above the outer outline of
  the foot. Then only the grip on the bed holds it. **Own decision**, without a source for a limit.

| Foot | Warning from this height on | The same with the values of PrusaSlicer |
| --- | --- | --- |
| Rod, 5 mm | 14 mm | 2.5 mm |
| Rod, 10 mm | 40 mm | 20 mm |
| Rod, 20 mm | 112 mm | 160 mm |
| Wall, 100 × 2 mm | 33 mm | 14 mm |
| Wall, 100 × 5 mm | 82 mm | 85 mm |

The last column holds for PLA and a push of 0.1 N.

**Where the sources differ**, the more careful value is not always used here. **Own decision:** for small feet,
such as rods of less than about 16 mm, PrusaSlicer is stricter. With its values, a spacer like the one in the
examples (9.2 mm wide, 10 mm high) would get a warning from a height of 13.5 mm on. A warning that comes for
ordinary small parts is soon ignored. The sources also contradict each other for PETG: Bambu Studio makes its
brim twice as wide, and PrusaSlicer gives it the best grip. So no difference is made between the plastics.

**What the app advises:** a brim with the width of the formula, between 5 and 18 mm. Above 18 mm, it adds that a brim
may not be enough and that supports should hold the part higher up, as in [53]. When the part stands
firmly in another direction that needs no supports and has a strength that looks OK, this direction is named too.

**It is a warning only.** It changes neither the strength result nor the row "without supports". For the choice of the
direction, see below. In their print direction, all 11 printed examples stay below 1 mm in the formula.

Not covered: a thin pole on a wide foot that sways or breaks off, parts that lean out only halfway through the
print, a dirty or badly leveled bed, warping, and supports, which can hold a part as well.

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
5. It stands firmly (see "Parts that could fall over"). This comes after strength and supports on purpose: a brim
   is easily added, but a weak part stays weak.
6. More contact with the bed, then a lower height.

If the print check fails, the strength is shown for the weakest print direction.

## 10. Comparison with known formulas

Measured with the tests in `tests/checks/`.

| Test | Formula | Expected | Calculated |
| --- | --- | --- | --- |
| Beam 100 × 20 × 10 mm, 50 N at its end, E = 2,000 MPa: bending | `F L³ / (3 E I)`, `I = b h³ / 12` [41] | 5.0 mm | 4.95 mm (1% less) |
| The same beam: stress where it is held | `M c / I` [41] | 15 MPa | 14.5 MPa (3% less) |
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
- tipping over or sliding away, for a part that is held only at its underside and has no hole there,
- buckling, if its calculation failed.

When a held face has a hole in it, one more sentence stands next to the verdict: the whole face counts as
fixed, and loose screws or a wall that gives way are not covered.

Also not covered: infill below 100%, aging, sunlight, moisture, chemicals, screws that are tightened too much,
and several parts that touch each other.

## 12. Lighter version

The search is plain trial and error, without any AI. It tries:

1. thinner walls: all wall and rib sliders together, by halving the range, then each one alone,
2. smaller ribs: 80%, 65% and 50% of their length,
3. recesses in large flat faces, and openings through ribs, up to six tries.

A slider is only changed when its value was an assumption. What the user asked for, and the sizes of screws,
stay. This also holds for sizes that use such a slider in a formula:

- A rib is not made smaller when the length of one of its legs uses a fixed slider.
- A wall gets no recess, from any side, when its thickness is a fixed slider. An opening through a rib is
  allowed, because it does not change the thickness of the rib.
- When a leg of a rib is a slider of its own that may change, the slider moves too and shows the new size.

A version counts only when it passes every check, and still meets every requirement that was met before. It
may need supports, or fall over while it is printed, only if that was already so for the original. The best version goes through the complete check again, with two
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
- element sizes, when the equations are solved directly, the largest number of steps, and the time after which
  no calculation goes on (section 4),
- `0.25 a`, the start and the end of the lines through the wall, and averaging neighbors (section 5),
- everything about narrow necks, among it the factor 1.25, and when a second bending moment counts (section 5),
- the fillet radius of one and a half times the wall thickness (section 5),
- shear between layers with the factor 3 (section 6),
- using the normal safety factors for buckling, and the limit of 0.5% for its residual (section 7),
- the advice on other materials for a constant load (section 8),
- 1.5 degrees and 0.5 mm² of room for overhangs, 0.05 mm as the smallest step, and the order of the print
  directions (section 9),
- for parts that could fall over: which of the two published rules is used, no difference between the plastics, and
  the warning when the center of mass is not above the foot (section 9),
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
48. SciPy manual, splu, which uses the library SuperLU.
    https://docs.scipy.org/doc/scipy/reference/generated/scipy.sparse.linalg.splu.html
49. SciPy manual, eigsh, which uses the library ARPACK.
    https://docs.scipy.org/doc/scipy/reference/generated/scipy.sparse.linalg.eigsh.html
50. MathWorld, Sylvester's inertia law *(extract)*. https://mathworld.wolfram.com/SylvestersInertiaLaw.html
51. Prusa, layers and perimeters. https://help.prusa3d.com/article/layers-and-perimeters_1748
52. Prusa, skirt and brim. https://help.prusa3d.com/article/skirt-and-brim_133969
53. University of Northern British Columbia, SparkLab, tips to avoid model collapse on the Bambu Lab A1 series.
    https://sparklab.unbc.ca/?p=672
54. OrcaSlicer wiki, brim, section "Auto".
    https://www.orcaslicer.com/wiki/print_settings/others/others_settings_brim
55. OrcaSlicer, source code of the automatic brim, function `configBrimWidthByVolumeGroups`. Only the formula was
    taken, no code.
    https://github.com/OrcaSlicer/OrcaSlicer/blob/1de01873ae15566ce4d407a98209bf442380a2cf/src/libslic3r/Brim.cpp
56. Bambu Studio, the same function.
    https://github.com/bambulab/BambuStudio/blob/1f57f20db62a13903315df8ac6c4f2388bbe357f/src/libslic3r/Brim.cpp
57. PrusaSlicer 2.9.0, source code of the stability check. Only the values were read, no code was taken.
    https://github.com/prusa3d/PrusaSlicer/blob/version_2.9.0/src/libslic3r/SupportSpotsGenerator.hpp
58. Bambu Studio, standard profile for layers of 0.20 mm: inner walls with 300 mm/s.
    https://github.com/bambulab/BambuStudio/blob/0c242ddaaa2695cd7a3b8124aee046e7e72c2a77/resources/profiles/BBL/process/fdm_process_single_0.20.json

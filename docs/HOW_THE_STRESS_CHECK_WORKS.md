# How the stress check works

Will this part hold the load? PartWhisper can't try it out, so it calculates. This page explains how, and what
the calculation can't tell you. All formulas and values are in [ENGINEERING.md](ENGINEERING.md).

<img src="visual/pictures/wall_bracket-stress.webp" alt="A wall bracket, colored by stress. The weakest spot is marked beside the rib." width="300">

*An example: a wall bracket with 5 kg on it. The darker the orange, the harder the material has to work.*

## Step by step

1. **Cut it into small pieces.** There is no simple formula for a whole bracket. So the computer divides the
   part into thousands of tiny blocks, because one block is easy to calculate. Engineers call this the finite
   element method.
2. **Hold it.** The face where the part is fixed, here the back of the bracket, can't move. The app holds this
   whole face, not only the screws. That is kinder than reality.
3. **Push with the load.** "Holds 5 kg" becomes a force of 49 newtons, straight down (1 kg weighs about 10 newtons).
   It pushes on the third of the shelf that is farthest from the wall, because that is harder for the part.
4. **Look what happens.** How far does the part bend? And where is the **stress** highest, so where is the
   material pulled or squeezed the most?
5. **Look for thin walls that bow out.** Press on a thin ruler from above, and it bends to the side long before it
   breaks. This is called buckling.
6. **Calculate again with smaller pieces.** If the answers still differ by more than 10% at the end, the result is
   called uncertain.
7. **Compare with the material.** A printed part is a stack of thin layers and breaks more easily between two of
   them. So the result holds for one print direction only, and the app names it.

The outcome is the **safety factor**: how many times the load the part could take in this calculation. For the
bracket it is 4.4.

The gray strips in the picture mark sharp inner corners. There, smaller pieces always give a higher stress, without
an end. So the app checks the force through the whole wall instead, and tells you when the highest value is much higher.

## What the results mean

| Result | Printed plastic | Metal |
| --- | --- | --- |
| **Looks OK** | safety factor 3 or more | 2 or more |
| **Borderline** | 2 to 3 | 1.33 to 2 |
| **Likely too weak** | below 2 | below 1.33 |
| **Could not check** | no number, and the app says why | the same |

Plastic needs more, because prints differ a lot. The owner of this project chose these limits. We found no binding
rule for printed parts. Some parts, such as those that hold people, get no rating at all.

**"Looks OK" does not mean that the part will hold.** It means that this calculation found no problem.

## What is left out

- **Screws, wall plugs and the wall.** This matters. If only the screw holes of the bracket are held, its safety
  factor is 1.1 and not 4.4. A real wall is somewhere between the two.
- **Knocks**, loads that come back again and again, and the weight of the part itself.
- **Heat.** PLA, a common printing plastic, gets soft from about 55 °C.
- **Slow bending.** Under a load that stays on, plastic keeps bending for months, above all PLA.
- **Your print.** The values are for a new, solid part whose layers stick together well.

## How well it matches textbook formulas

| Test | Formula | App |
| --- | --- | --- |
| Bar, held at one end and pushed at the other: bending | 5.0 mm | 4.95 mm |
| The same bar: highest stress | 15 MPa | 14.5 MPa |
| Plate with a hole, pulled: stress beside the hole | 16.1 MPa | 15.5 MPa |
| Thin column, pressed from above: times the load until it bows out | 2.40 | 2.44 |

MPa (megapascal) is the unit of stress: 1 MPa is 1 newton on each square millimeter.

These are all within 5%. Narrow places between two sharp corners are harder. There, the app was up to about 30% too
strict, and in one test 20% too kind. Such tests show that the calculation is done right, not that a real part
behaves the same. No part from PartWhisper has been printed and loaded for a test yet.

## Sources

These are the main ones. [ENGINEERING.md](ENGINEERING.md#15-sources) has the full list, and says where a value is our
own decision.

- Bending of a bar: University of Cambridge,
  [beam bending](https://www.doitpoms.ac.uk/tlplib/beam_bending/beam_deflection.php)
- Plate with a hole: Hong Kong Polytechnic University,
  [stress concentration](https://www.polyu.edu.hk/aae/AAEVirtualLab/modules/fatigue-crack-growth/stress-concentration.html)
- Buckling: Purdue University,
  [Euler's buckling theory](https://purdue.edu/freeform/me323/wp-content/uploads/sites/2/2024/06/column_buckling.pdf)
- Sharp corners: COMSOL,
  [singularities in finite element models](https://www.comsol.com/blogs/singularities-in-finite-element-models-dealing-with-red-spots)
- Notches in printed PLA: [Ahmed and Susmel, 2018](https://eprints.whiterose.ac.uk/123322)
- Slow bending of PLA: [Fischbach and Weinberg](https://arxiv.org/abs/2302.11240)
- Strength of plastics: data sheets of the makers, for example
  [Bambu Lab PLA](https://cdn.shopify.com/s/files/1/0380/5149/files/Bambu_PLA_Basic_Technical_Data_Sheet.pdf)

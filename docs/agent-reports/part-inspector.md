# part-inspector

Saved by the main session, because this agent may not write files. It gets only descriptions,
exported files and pictures, never a recipe or code.

## 2027-01-01: the 12 example parts

- **Model:** Opus 5.6 (`claude-opus-5-6`), high effort
- **Inspected state:** the examples of commit `94c004b`
- **Result:** 10 match, 2 do not match. STL and STEP agree for all 12 (sizes within 0.02 mm, volume
  within 0.04 %). Every part is one closed solid. Nothing floats, is paper-thin or upside down.

| Part | Verdict | Main measured numbers (mm) |
| --- | --- | --- |
| Cable clip | matches | channel 8.5 x 8.5, walls 2.5, hole 4.5 |
| Drawer handle | matches | two blind holes 3.5, 96.0 apart, room for fingers 26 x 82 |
| Electronics box | matches | 80 x 60 x 30, walls 2, four posts, cable slot 12 x 5 |
| Flange | matches | bore 20.0, four holes 6.6 on a 60.0 circle |
| Coat hook | matches | holes 4.5 with 9.0 countersink, opening 28 |
| Knob | matches | 40 wide, bore 6.2, 4.7 across the flat |
| Pegboard hook | **does not match** | the bent peg needs a hole of 6.80, the board has 6.35 |
| Phone stand | **does not match** | 6.7 between the charging port and the table |
| Pipe clamp | matches | channel 25.0 x 25.0 |
| Shelf support | matches | wall holes 5.5, 67 apart, rib 13 from the screw axis |
| Spacer | matches | 10.0 long, 10.0 wide, bore 5.5 |
| Wall bracket | matches | two holes 4.5, 36 apart |

### Findings

| # | Severity | Finding | What the main session did |
| --- | --- | --- | --- |
| 1 | high | The pegboard hook can't be put into the board: its bent peg does not turn through the hole | New curved peg. A test moves the hook through a 6.35 mm hole, for boards from 3 to 7 mm, and shows that the old shape fails |
| 2 | high | The phone stand leaves no room for a charging plug under the phone | The phone now stands 32 mm above the base, with an open gap. A test places a phone with a plug |
| 3 | low to medium | The pipe clamp has no play and does not press the pipe to the wall | The channel is 0.4 mm wider and 0.4 mm lower than the pipe |
| 4 | low | The box has a recess nobody asked for, and its post holes are 4 mm deep, too short for an M3 x 6 screw | The description names the field for a label. The holes are 5 mm deep |
| 5 | low | A thick screwdriver touches the rib of the shelf support | 40 instead of 32 mm wide, so 17 mm from screw axis to rib |
| 6 | low | Only friction holds the knob on its shaft | Left as it is. The description asks for no clamping screw |

### Not checked

- Strength, real prints, and the fit on real shafts, pipes, phones and boards.
- Sizes of plugs, screw heads, tools and boards are common values from the agent's own knowledge.

## 2027-01-01: five changed example parts, second inspection

- **Model:** Opus 5.6 (`claude-opus-5-6`), high effort
- **Inspected state:** the examples of commit `e0b5e2a`
- **Result:** all five match. No high finding is left. STL and STEP agree.

| Part | Verdict | Main measured numbers (mm) |
| --- | --- | --- |
| Pegboard hook | matches | goes into 6.35 holes in boards of 3, 4.8 and 6.35, and does not come out when the load is lifted by up to 14 |
| Phone stand | matches | 34 free under the phone along the plug |
| Pipe clamp | matches | channel 25.4 wide and 24.6 high |
| Shelf support | matches | screw axis 17 from the rib |
| Electronics box | matches | post holes 5.0 deep |

| # | Severity | Finding | What the main session did |
| --- | --- | --- | --- |
| 1 | low to medium | A push of about 0.5 N at the top of a phone tips the stand backward | The base is 25 mm longer at the back |
| 2 | low | The hook leans forward by 5.5 degrees in a 3 mm board | Left as it is. The assumptions name the board and the free space behind it |
| 3 | low | The arm of the shelf support is wider, with the rib still at one edge | The strength check covers it: 6.7 times the needed strength |

Not checked: strength, real prints, and real boards, phones and plugs.

## 2027-01-01: ten parts from new descriptions, first try

- **Model:** Opus 5.6 (`claude-opus-5-6`), high effort
- **Inspected state:** parts that the local AI `qwen3.5:9b` made with commit `1b6c327`, one try each.
  The main session wrote the ten descriptions. The AI rules were never tuned for them.
- **Result:** 1 of 10 matches. STL and STEP agree for all parts (sizes within 0.01 mm, volume within
  0.04 %).

| Part | Verdict | What is wrong |
| --- | --- | --- |
| Saucer, 120 wide, 15 high | matches | |
| Bookend, 120 high | does not match | a plain block without a foot under the books |
| Cable comb for five cables | does not match | closed slots that touch each other, no open teeth |
| Door sign with a name | does not match | a rectangular opening where the name should be |
| Drill guide, 4, 5 and 6 mm | does not match | the 6 mm hole lies outside the block |
| Funnel | does not match | a closed cup without cone and spout |
| Aluminum plate for a NEMA 17 motor | does not match | no holes at all, and PLA instead of aluminum |
| T-shaped plate with six holes | does not match | four holes, and an L instead of a T |
| Cap for a square tube | does not match | round |
| Stand for a paper towel roll | no part | the app said that it did not manage |

In four of the nine wrong cases the app said so itself ("Not met", "Not done as you asked", or no
part). In the others its one-sentence summary claimed something that the part does not have. That is
the worse problem. Both go back to the AI designer.

## 2027-01-01: the same ten new descriptions from four different AI models

- **Model:** Opus 5.6 (`claude-opus-5-6`), high effort
- **Inspected state:** 40 parts, four sets of ten, built with commit `e946d11`. The sets were named A to D
  in random order, and the inspector did not know which model made which. One try per part.
- **Files:** pictures from four sides, the outer size and the holes, measured on the finished solid. No
  STL or STEP this time.
- **How the sets were made:** the local AI ran in the app. Opus, Sonnet and Haiku were **agents that got
  exactly the instructions of the app and wrote the answers**, in place of the paid service. No paid
  service was called. In the real service the results can differ.

| Part | `qwen3.5:9b` (local) | Haiku 5.5 | Sonnet 5.6 | Opus 5.6 |
| --- | --- | --- | --- | --- |
| Pulley | right | right, just | right | right |
| Plate for a Raspberry Pi | wrong | right | right | right |
| Curtain rod bracket | wrong | right | right | right |
| Holder for a hair dryer | wrong | wrong | right | right |
| Hand crank | wrong | wrong | right | right |
| Plant box | wrong | right | right | right |
| Holder for a power strip | wrong | wrong | right | right |
| Rack for SD cards | wrong | right, just | right | right |
| Toothpaste tube squeezer | wrong | wrong | right | right |
| Wire spool | wrong | right | right | right |
| **Right** | **1 of 10** | **6 of 10** | **10 of 10** | **10 of 10** |

Examples of what was wrong: the local AI made the plant box upside down, and a spool without flanges.
Haiku closed the ring of the dryer holder with its back plate, and put the tabs of the power strip
holder on the closed side, so the strip falls out.

Smaller remarks on parts that are right:

- The Raspberry Pi plates have no holes to fix the plate itself.
- The lower screw head of Sonnet's curtain bracket has only about 1 mm of space under the rib.
- Some screws near an arm need a long screwdriver.
- The plant boxes are 65 mm high, because the 5 mm feet come on top of the 60 mm.

Not checked: strength, real prints, and the STL and STEP files of these 40 parts.

## 2027-01-02: six brackets from the new designs

- **Model:** Opus 5.6 (`claude-opus-5-6`)
- **Goal:** check three wall brackets and three shelf brackets from pictures, measured sizes and the typed
  sentence only
- **Result:** none is wrong. Two are right, and four are right with a remark.

| Remark | What happened |
| --- | --- |
| The shelf can't be screwed to the shelf bracket | The answer and the assumptions now say so |
| Does one bracket carry the whole load, or a pair? | The assumptions now say that one carries it alone |
| The only rib of a 120 mm wide bracket is at its left end | left: with a second rib it can't be printed without supports |
| The upper screw of a shelf bracket is only 16 mm from the rib, so a long screwdriver is needed | left |

All six can be printed without supports, lying on the side with the rib. Every screw can be reached straight
on. Not checked: a real print.

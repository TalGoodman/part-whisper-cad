# reviewer

Read-only. The main session saves these reports in a shorter form. Two reviewers shared the code.

## 2027-01-01: server, interface, feedback round, scripts, documents

- **Model:** Opus 5.6 (`claude-opus-5-6`), xhigh effort
- **Reviewed commit:** `e0b5e2a`
- **Result:** no blocker, 2 high, 14 medium, and several low findings

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| 1 | high | Undo while the changed part is still being built left the wrong shape in the picture | fixed in `531b8a7`, tried in the real app |
| 2 | high | Written feedback was lost by a click beside the window or by a long text in the link | fixed in `531b8a7` |
| 3 | medium | One crash of the 3D engine was remembered as "can't be built" | fixed in `531b8a7` |
| 4 | medium | Undo while the AI writes was taken back by its answer | fixed in `531b8a7`: such an answer is not used, and the app says so |
| 5 | medium | A lock set while the AI writes was lost | fixed in `531b8a7` |
| 6 | medium | Two browser tabs stopped each other's checks | fixed in `531b8a7` |
| 7 | medium | For a part that can't be built, the results promised new ones | fixed in `531b8a7` |
| 8 | medium | Assumptions named sizes that a slider had changed since | fixed in `531b8a7` by a note beside them |
| 9 | medium | Typed values were moved to the next slider step | fixed in `531b8a7` |
| 10 | medium | "Stop" in the chat did not stop the AI on the server | fixed in `531b8a7` |
| 11 | medium | The report left out rows that were not checked | fixed in `531b8a7` |
| 12 | medium | A stop in the middle could hide closed spam | fixed in `6a2d736` |
| 13 | medium | Promised fixes could be forgotten | fixed in `6a2d736` |
| 14 | medium | Approved questions waited until new feedback arrived | fixed in `6a2d736` |
| 15 | medium | The roadmap answer was not true | fixed in `6a2d736` |
| 16 | medium | The browser tests don't run on GitHub | open, for the owner, because it costs more minutes. They run locally before each merge |

The low findings are fixed too, for example the lost keyboard focus after Escape and "0 mm" for small
bends.

## 2027-01-01: recipe, geometry, checks, exports, workers, examples

- **Model:** Opus 5.6 (`claude-opus-5-6`), xhigh effort
- **Reviewed commit:** `e0b5e2a`
- **Result:** 1 blocker, 3 high, 6 medium, 2 low. Not ready to merge.

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| 1 | blocker | A held or loaded face grew over a neighbor in the same plane, so weak parts got "Looks OK" | fixed in `4927d47`: areas that belong to different features stay apart |
| 2 | high | Step-shaped joints were judged at half to two thirds of their real stress | fixed in `a91fa1e`, one rest, see the second review below |
| 3 | high | The buckling calculation stopped too early, on the unsafe side | fixed in `a91fa1e` |
| 4 | high | "Make it lighter" made a rib smaller whose size the user had fixed | fixed in `4927d47` and `a91fa1e` |
| 5 | medium | The verdict holds for one print direction, but the STL is saved as drawn | fixed: the download, the verdict and the load row name the direction |
| 6 | medium | Holding the whole back face is kind to parts that hang on screws | a note stands beside the verdict. The method is a question for the owner |
| 7 | medium | A very small fillet gives a worse result than a sharp corner | the advice names a useful radius. Small fillets are still judged too strictly |
| 8 | medium | Long slender parts can't be calculated | fixed in `a91fa1e`, with a side effect, see the second review below |
| 9 | medium | A rib longer than its wall sticks out without a message | fixed in `4927d47` |
| 10 | medium | No strength test uses real parts from the geometry code | fixed: `tests/checks/test_from_recipe.py` and `tests/geometry/test_areas.py` |
| 11, 12 | low | Rounding of a factor just below the limit, and tipping over is not named | fixed in `a91fa1e` and `ba13c77` |

Checked and found good: hand calculations for beams, pins and grooves, the verdict limits, the exported
script in 72 random settings over all 12 examples, and "Make it lighter" on 8 examples.

## 2027-01-01: strength, geometry and exports, second review

- **Model:** Opus 5.6 (`claude-opus-5-6`), xhigh effort
- **Reviewed commit:** `2714db2`
- **Result:** no blocker, no high finding. Of the 12 findings above, 9 are fixed and 3 partly (2, 6, 7).

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| 1 | medium | Some sound parts with very thin walls now get "Could not check" | fixed in `cd1388a`, confirmed |
| 2 | medium | A load on a row of arms is shared by all arms, and nothing says so | fixed in `cd1388a`, confirmed |
| 3 | medium | Small necks that are bent in two directions at once are rated 20 to 42 % too well | fixed in `cd1388a`, confirmed |
| 4 | medium | A screw hole that is cut open at its side could count as "met" | fixed in `b3f6480`, confirmed |
| 5 | medium | Parts that are held only at their screws: the shelf support is rated too well | a question for the owner, with the numbers of both methods |
| 6 | low | When the buckling calculation fails, the verdict is not marked as uncertain | fixed in `cd1388a`, confirmed |
| 7 | low | Very small fillets on thin walls can't be calculated, and a shifted rib can stick out sideways by 1 mm | in `ROADMAP.md` |

Checked and found good: 8 examples with 4 slider settings each, with 31 times "Looks OK" and once
"Borderline", hand calculations for necks, slender parts and buckling, and no crash in any run.

### Confirming review at `43387fa`

- **Result:** no blocker, high or medium finding. Two low ones, both fixed after the review with a test.
- Eight new necks and arms: at most 9 % better than by hand. Four slider cases: the same results as before.
- The two boxes, the two walls and the panel from finding 1 were calculated again, with the same results as
  in the report of engineering-checks.

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| A | low | A load on two separate features is shared, and nothing says so | fixed |
| B | low | A cancelled job that keeps much memory does not get a new worker | fixed |

## 2027-01-01: the AI part and its evaluation, second and third review

- **Model:** Opus 5.6 (`claude-opus-5-6`), xhigh effort
- **Reviewed commits:** `75efa15` (second review) and `1b6c327` (third review)
- **Result of the second review:** no blocker, 6 high, 7 medium, 5 low. All six high ones happened with
  the real local model. Each time the AI's answer was usable, and our own rules spoiled it.
- **Result of the third review:** 14 of these 18 are fixed, 4 partly. The fixes brought 3 new high
  findings, so this commit was not ready to merge.

| # | Severity | Finding of the second review | State in the third review |
| --- | --- | --- | --- |
| 1 | high | "80 x 60 x 40 mm" gave a box that stands on its end | fixed |
| 2 | high | A cap for a square tube was round, and the table said "met" | fixed |
| 3 | high | "No screws" still gave screw holes | partly, see N1 |
| 4 | high | "Two 1/4 inch bolts" became four M4 screws | partly, see N2 |
| 5 | high | A new load in the chat silently pointed down | partly, see N3 |
| 6 | high | Usual designs dropped wishes without a word | partly, see N2 |
| 7 to 13 | medium | Lighter search at the wrong time, locked values, texts that don't fit the part, "You said so" without the words, load ranges, load per hook, an evaluation that let useless parts pass | fixed |
| 14 to 18 | low | Small mistakes in texts and waiting times | fixed |

| # | Severity | New finding of the third review | State |
| --- | --- | --- | --- |
| N1 | high | "Screwed to the wall, not glued" removed the screw holes | fixed in `62c2d61`, see the fourth review |
| N2 | high | The first number before "screws" counted for all screws | fixed in `62c2d61`, see the fourth review |
| N3 | high | "It must hold 3 kg more" lowered the load to 3 kg | fixed in `62c2d61`, see the fourth review |
| N4 | medium | With two loads in one sentence, their sum was not offered | fixed in `62c2d61`, see the fourth review |
| N5 | medium | After "don't send", the app said that nothing was charged, although an earlier try had cost something | fixed in `3e3ae65` |
| N6 | medium | "Add two M5 screw holes" made M4 holes | fixed in `62c2d61`, see the fourth review |
| N7 | low | One yes to the cost also covered the message after a question, and marks stayed after Undo | fixed in `3e3ae65` |
| N8 | low | An overlooked load in a chat change, a needless question, and names that are cut | fixed in `62c2d61`, see the fourth review |

Tests in the third review: 1,095 Python tests and 135 tests of the interface passed.

## 2027-01-01: fourth review, the new way to make unfamiliar parts

- **Model:** Opus 5.6 (`claude-opus-5-6`), xhigh effort
- **Reviewed commit:** `e946d11`
- **Result:** not ready to merge, 5 high findings
- **How:** hand-written correct plans, prepared answers and the real CAD core. How often the local AI
  writes such plans was not measured.

Earlier findings: N1 and N3 to N8 are fixed. N2 is fixed in part: "2 rows of 3 M4 screws" still gives
three holes.

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| R1 | high | "70 mm in diameter inside" is read as 70 inches, and "clear plastic" as a clear width | fixed in `b2999dd`, see the fifth review |
| R2 | high | A clip for a board edge replaces the whole plan, so the arm of a headphone hook is gone | fixed in `b2999dd`, see the fifth review |
| R3 | high | Holes in an upper shelf also go through the floor below | fixed in `b2999dd`, see the fifth review |
| R4 | high | Arms and holes around a round hub turn around the wrong axis | fixed in `b2999dd`, see the fifth review |
| R5 | high | On a round plate, the hole patterns of motors and screens use the side of the square as the diameter of the circle | fixed in `b2999dd`, see the fifth review |
| R6 | medium | Four kinds of plans end in a program error instead of a new try | fixed in `b2999dd`, see the fifth review |
| R7 | medium | A strong model that needs more than 20 seconds gets no correction | fixed in `b2999dd`, see the fifth review |
| R8 | medium | The description misses a window of another shape and a groove, and calls a pot with a drain hole open from end to end | fixed in `b2999dd`, see the fifth review |
| R9 | medium | Ten cases where a correct plan is replaced by a usual shape, some of them silently | fixed in `b2999dd`, see the fifth review |
| R10 | medium | "50 mm wide inside" is named as missing, although it is there | fixed in `b2999dd`, see the fifth review |
| R11 | medium | Dividers do not follow the size of their box | fixed in `b2999dd`, see the fifth review |
| R12 | medium | An 85 mm plate for a 75 mm screen pattern is refused | fixed in `b2999dd`, see the fifth review |
| R13 | low | "No screws, use tape" and "1,200 g" are misread, a foot height is marked as "you said so", an old summary after a change | fixed in `b2999dd`, see the fifth review |

Checked and good: the limits for paid services, chat changes, sliders of 12 parts, and 13,000 random
plans (none took longer than 1.5 seconds). About 30 ordinary plans stay as they are.

## 2027-01-01: fifth review, before the merge of Milestone 1

- **Model:** Opus 5.6 (`claude-opus-5-6`), xhigh effort
- **Reviewed commit:** `c0b9001`
- **Result:** not ready to merge. The high findings of the fourth review are fixed, apart from a rest of
  number 2. But four of the fixes brought new high findings.

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| A | high | "4 pairs of shoes" or "rows of five pegs" multiplies the screws. The row then says "met" | fixed: only rows of screws count |
| B | high | "The bag on the hook weighs 5 kg" is read as the weight of the hook, and the load is lost | fixed: see below |
| C | high | In a 3 mm plate for a motor, the holes for M3 screws become 3.0 mm wide | fixed: only a size that the text gives to a hole |
| D | high | "A hole through both arms" stops in the first arm | fixed |
| E | medium | "Two holes at the top and two at the bottom" is called wrong, although it is right | fixed: they are added |
| F | medium | The guard takes back the opening of a ring | fixed |
| G | medium | A desk clamp gets a second clip | fixed: a clamp has room for its screw |
| H | medium | Three correct plans are replaced: unequal compartments, a flat cover for a hole, a shelf bracket | fixed |
| I | low | Sewing thread, rows of pegs, "90 mm bolt circle", "one into the shelf" | fixed |
| J | low | "3 by 2" marks a 2 mm wall as "you said so" | in the roadmap |

B was wider than reported: "a hook for a bag that weighs at most 5 kg" lost its load too. Now a weight
counts as the one of the part only when the sentence says so clearly. In between, the user gets a question.

Checked and good: 26 correct plans of new kinds, about 3,800 random plans, the report sentence of all 12
examples, sliders and chat changes. Not checked: local AI, paid services, the browser.

The fixes have 76 tests in `tests/ai/test_narrow_rules.py`. All 20 parts of Sonnet and Opus from the blind
trial stay exactly the same.

## 2027-01-01: confirming review of these fixes

- **Model:** Opus 5.6 (`claude-opus-5-6`), xhigh effort
- **Reviewed commit:** `ceec3cf`, compared with `c0b9001`
- **Result:** not ready to merge. The fixes work for the reported sentences, but the wider rules misread
  other ones.

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| 1 | high | "The TV itself weighs 14 kg" and "the monitor and its stand weigh 7 kg": the load is lost | fixed |
| 2 | high | "A phone stand 120 mm wide that weighs less than 300 g": the limit becomes the load | fixed |
| 3 | high | "M4 screws in 2 rows of 3" gives three holes, and the row says "met" | fixed |
| 4 | high | "Must not weigh more than 300 g" and "not heavier than 300 g" become the load | fixed |
| 5 | high | "Through the two arms" and "holes in both arms" stop in the first arm | fixed |
| 6 | medium | "Holds 5 kg and weighs less than 50 g" brings a needless question | fixed |
| 7 | medium | "Four holes (6 mm)" become holes for screws | fixed |
| 8 | medium | "Through the whole upper shelf" goes through the floor too | fixed |
| 9 | medium | One "also" or "each" anywhere turns the count check off | fixed |
| 10 | medium | "4 M5 screws, two into the wall and two into the shelf" gives two | fixed |
| 11 | medium | "Lid for a jar with a 70 mm opening" becomes a flat plate | fixed |
| 12 | medium | A clamp without screws may have jaws that are much too wide | fixed |
| 13 | medium | A correct ring is called "not done as you asked" | fixed |
| 14 | low | "DIN rail clip" and "check valve holder" lose their names | fixed |
| 15 | low | "Supports a maximum weight of 5 kg" brings a needless question | fixed |

Two tests proved less than their names said. They are repaired.

**Why this happened again, and what is different now.** Each fix for one sentence changed the meaning of
others. So the rules for weights, rows, plain holes and pairs are written anew, and two things are new:

- **A collection of sentences.** The reviewer wrote 349 sentences in English, German and Hebrew with the
  meaning that a careful reader gives them, without running the code on them. They are in
  `tests/ai/data/sentences.json`, and `tests/ai/test_sentences.py` checks them all in every run.
- **No silent reading.** A weight that can be meant in two ways brings a question. A weight that is taken
  for the one of the part itself is always named in the answer.

## 2027-01-01: second confirming review of the text rules

- **Model:** Opus 5.6 (`claude-opus-5-6`), xhigh effort
- **Reviewed commit:** `026db1e`, compared with `ceec3cf`
- **Result:** not ready to merge. All 84 known sentences are right, but of 8 new ones about weights only 4.

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| H1 | high | A clear load becomes a limit for the part when a larger weight stands next to it | fixed: only without a word for carrying |
| H2 | high | "Reduce the load from 20 kg to at most 5 kg" ends in a server error | fixed |
| H3 | high | "Two M4 screws at the top, two at the bottom" gives two screws | fixed: they are added |
| H4 | high | Limits for the part without the word "weigh" become the load | fixed: a question, or a limit |
| M1 | medium | "Only 400 g will hang on it" brings a needless question | fixed |
| M2 | medium | "Two holes on each side" is called wrong, although it is right | fixed |
| M3 | medium | Hebrew texts with a weight under 1 kg are misread | fixed |
| M4 | medium | "A hole in each arm" goes through one arm only | fixed |
| M5 | medium | A question does not offer the right answer | fixed in part, see the next review |
| M6 | medium | A weight limit in a chat change is dropped without a word | fixed: the answer names it |
| M7 | medium | The test with 349 sentences proves too little | fixed: see below |
| M8 | medium | Jaws that do not fit get a second clip instead of the right distance | fixed |
| - | low | "Not all the way through", a cover for a hole of 100 mm, harmless words that are cut out, lost names | fixed |

**The stricter test.** The reviewer wrote 62 more sentences. The test now has 411. It also checks the final
number of screws and holes, that a plan with one hole too few is noticed, that the answer names the right
weight, and that no limit is made up. Nine texts whose number only follows from something else, such as
"six in a row", are listed by name in the test.

**A safety net.** When a text has several weights, or a weight without a clear word, the answer now says
which load the strength check uses. The next review found cases in which it stayed silent.

## 2027-01-02: third confirming review of the text rules

- **Model:** Opus 5.6 (`claude-opus-5-6`), xhigh effort
- **Reviewed commit:** `71d41d9`, compared with `026db1e`
- **Result:** not yet ready. One high and one new medium finding are left, each with a fix of one line.

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| N1 | high | "A hook that holds my headphones, use less than 40 g of plastic": the limit becomes the load, and the answer does not say so | fixed: the answer names the load of the check, see also the next review |
| N2 | medium | "3 M4 screws on the long side, one in the middle" gives four screws, and the row says "met" | fixed: a single later screw is added only when the AI has counted it too |
| N3 | medium | "Three along the top edge and two along the bottom" gives three | fixed |
| N4 | medium | For "15 kg, the bracket itself under 120 g", no choice of the question holds both | fixed |
| N5 | low | "Screws in the corner" gives four screws | fixed: only "the corners" or "each corner" |
| N6 | low | "Isn't heavier than 20 g" is not read as a limit | fixed |
| N7 | low | "Safe deposit holder" loses its name | fixed in part |

The `web-ui` agent found one more mistake while translating: after the answer "5 kg, and it may weigh at
most 3 kg itself" the load was lost, so nothing was checked. It is fixed and has a test.

**46 new sentences**, written before the reviewer read the changes: 22 of 27 loads were kept right, 11 of 13
limits were not taken for the load, and no limit was made up. In about 80 more sentences, silent wrong loads
fell from 21 to 3. They are fixed with N1.

The reviewer broke 24 rules on purpose, and the tests noticed 20. The other four have tests now. The
collection has 457 sentences. Five of the 46 new ones now also accept a question, and one accepts no limit
for the weight, which makes the test a little easier. Nine are not read right yet. They are marked in the
collection, and the roadmap lists them.

The reviewer advised against more rules for single wordings: each round brought one or two new mistakes. So
what is left is accepted for the first version, because the answer shows how PartWhisper has understood the
text.

## 2027-01-02: last confirming review before the merge

- **Model:** Opus 5.6 (`claude-opus-5-6`)
- **Reviewed commit:** `0471783`, compared with `71d41d9`
- **Result:** ready to merge from the code side. No blocker and no high finding is open.

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| P1 | medium | A load that the AI has guessed, such as 15 kg for "a shelf for books", is not named | fixed: every load is named, always |
| P2 | medium | "The strength check uses 2 kg (10 kg)" for five hooks is unclear | fixed: "10 kg (2 kg for each)" |
| P3 | medium | "Two and a half kg" becomes 0.5 kg | fixed: the number of the AI stays |
| P4 | low | "Two above the arm and two below it" adds two screws | fixed |
| P5 | low | After the answer "8 kg in all", a part of it is called "not done" | fixed |
| P6 | low | "Shelf for 12 kg, each side carries at most 4 kg" brings a question with an odd first choice | open, the right choices follow |
| P7 | low | "Hook for my bag. It isn't heavier than 2 kg" brings a needless question | open |

Checked: all 64 choices of the load question do what they say, in a new part and in a change. 20 sentences
with a limit and a load leave no load without a word. The reviewer broke 15 rules on purpose, and the tests
noticed 11. Not checked: a real AI, strength results and the page.

## 2027-01-02: review of the new bracket designs

- **Model:** Opus 5.6 (`claude-opus-5-6`)
- **Reviewed commits:** `ff9e39a` and `550245d`, compared with `0471783`
- **Result:** not ready. One blocker and one high finding, all fixed afterwards. The fixes get another look.

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| Q1 | blocker | A test file is no valid Python, a slip while shortening a line | fixed |
| Q2 | high | "Two screws in the wall and two in the arm", "45 degrees" or "for a pot" got the standard bracket without a word | fixed: every word of the text must be known, or the AI designs the part |
| Q3 | medium | The length of a screw or the thickness of a shelf became a size of the bracket | fixed: such texts go to the AI |
| Q4 | medium | Shelf brackets with an arm under 150 mm were too thin for heavy loads (factor 1.7) | fixed: 3.5 or more at all 13 tested points |
| Q5 | medium | "A wall bracket" got no question about the load, and no word about the missing check | fixed: the question of the AI comes through, and the answer says that the strength is not checked |
| Q6 | low | A repair moved the third screw | fixed |
| Q7 | low | A shelf bracket could be 1 mm thick | fixed: 4 to 12 mm |
| Q8 | low | The decision list promised too much for short arms | corrected |

Checked: about 140 sentences about brackets, 21 sizes and loads of the wall bracket, and 200 random slider
settings of five designs. `ff9e39a` does what it should. Not checked: a real AI and the page.

## 2027-01-02: confirming review of the bracket fixes

- **Model:** Opus 5.6 (`claude-opus-5-6`)
- **Reviewed commit:** `d4a2d32`, compared with `550245d`
- **Result:** ready to merge from the code side. No blocker and no high finding. Q1 to Q8 are fixed.

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| R1 | medium | "Two M5 screws for the wall and two for the shelf" gives two wall screws only. The answer says "none for the shelf" | next pull request |
| R2 | medium | "For a shelf with a thickness of 10 mm" can make the bracket itself 10 mm thick | next pull request |
| R3 | medium | "Screws with a length of 50 mm" can make the bracket 50 mm deep | next pull request |
| R4 | low | When the AI misses the load, the answer says "You named no load" | next pull request |
| R5 | low | An answer such as "Medium load, 5 kg" sends the text to the AI | next pull request |
| R6 | low | "Holes for hidden screws" passes as a plain screw hole | next pull request |
| R7 | low | "Two brackets for 20 kg" in German gives one, which carries everything alone | left |
| R8 | low | "5 kg and a half-round edge" counts as "and a half" | next pull request |

The strict list also costs some ordinary sentences: 15 of 41 went to the AI again, such as "wall bracket that
supports 5 kg". A few harmless words will be added in the next pull request. Checked: 220 sentences about
brackets, and the strength at five more sizes. Not checked: a real AI and the page.

## 2027-01-02: last look before the merge of Milestone 1

- **Model:** Opus 5.6 (`claude-opus-5-6`)
- **Reviewed commit:** `dea590a`, compared with `d4a2d32`. It holds no code, only documents and results.
- **Result:** ready to merge. All numbers match the result files. Five low remarks about wording, all used in
  the next pull request.

## 2027-01-02: type check on Linux

- **Model:** Opus 5.6 (`claude-opus-5-6`)
- **Reviewed commit:** `86e2def`, compared with `dea590a`. GitHub's first run had failed in the type check.
- **Result:** ready to merge. Stress results and the memory limit are the same in both versions. Checked
  against the real Linux package of the mesh library: 5 errors before, 0 now.
- One low finding: `types-linux` uses the packages of this computer, so GitHub can still find more. The
  wording in `CONTRIBUTING.md` says so from the next pull request on.

## 2027-01-02: roadmap tasks, calculation side

- **Model:** Opus 5.6 (`claude-opus-5-6`)
- **Reviewed commit:** `f5ba940`, compared with `dea590a`
- **Result:** no blocker and no high finding. 4 medium and 3 low findings.

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| M1 | medium | Warnings of parts in inches stay English in German and Hebrew | fixed |
| M2 | medium | "Make it lighter" can return a part that could fall over while printing, without a word | fixed |
| M3 | medium | The drawing leaves out a requested size that is missing in the part | fixed in the drawing |
| M4 | medium, older | The length of the screws can become the depth of the bracket | fixed |
| L1 | low | "A light bracket" gets the standard bracket without a word about "light" | fixed |
| L2 | low | A parts folder that can't be read looks like an empty list | fixed |
| L3 | low | No test compares the pictures of the features with their recipes | fixed |

Checked: 960 tests, 192 builds in mm and inches, 2,400 drawn sizes, 48 runs of save and reopen, 11 files for
3D printing read back, 800 brackets in both versions, and 14 rules broken on purpose, which the tests all
noticed. Not checked: a real slicer, a real AI, macOS and Linux.

## 2027-01-02: roadmap tasks, web interface

- **Model:** Opus 5.6 (`claude-opus-5-6`)
- **Reviewed commit:** `f5ba940`, compared with `dea590a`
- **Result:** not ready to merge. No blocker, 2 high, 5 medium and 10 low findings.

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| H1 | high | After a language change, undo shows the strength verdict in English | fixed |
| H2 | high | Ctrl+S while a number is being typed says "Saved", but saves the old number | fixed |
| M1 | medium | Closing the tab with unsaved changes asks nothing | fixed |
| M2 | medium | Choosing a language in a second window puts back old settings, the safety factor included | fixed |
| M3 | medium | One German sentence about bending calms instead of warns | fixed |
| M4 | medium | The Export button leaves the window at some widths, mostly in German | fixed |
| M5 | medium, older | Many undos and then a reload lose the part | fixed |
| L1 | low | After the open part is deleted, nothing says that it is unsaved | fixed |
| L2 | low, older | A reload after more than 30 steps drops an unsaved part from before a new chat part | fixed |
| L3 | low | Names typed by the user are translated | partly fixed, the rest is in the roadmap |
| L4 | low | A failed save loses the typed name | fixed |
| L5 | low | The keyboard focus is lost between two dialogs | fixed |
| L6 | low | The parts menu stays open when Tab leaves it | fixed |
| L7 | low | "1 characters left" | fixed |
| L8 | low | Different words for one thing in German and Hebrew | fixed |
| L9 | low | The name of the part has no room in very narrow windows | fixed |
| L10 | low | The tool for the guide's pictures needs English as the stored language | fixed |

Checked: 232 unit tests, 43 browser tests, 14 kinds of typed numbers in each language, all German and Hebrew
texts of the page and of the checks, two windows, a full library, and the exports right after a slider move.
Not checked: the real server, a real screen reader and browsers other than Chromium.

## 2027-01-02: confirmation of the web interface, at `7caea59`

- **Model:** Claude Opus 5.6 (`claude-opus-5-6`)
- **Goal:** check that the findings of the interface review at `f5ba940` are fixed, and that the fixes broke
  nothing.
- **Result:** may be merged from the side of the web interface. H1, H2, M1 to M5 and L1 to L10 are fixed,
  apart from the part of L3 that is in the roadmap on purpose.
- **Tests:** four unit test files, 176 tests, all passed. No browser tests, because another agent was
  measuring at the same time.

| # | Severity | Place | Finding | State |
| --- | --- | --- | --- | --- |
| N1 | low | `web/src/view3d/viewer.ts` | A plain click also counted as moving the camera, so the part was no longer fitted when the window changed | fixed, with a test |
| N2 | low | `web/src/ui/Parts.tsx` | A save that ended after the name dialog was closed could close the settings | fixed, with a test |
| N3 | low | `web/src/ui/App.tsx` | A number that was only typed so far did not count as unsaved when the tab was closed | fixed, with a test |
| N4 | low | `web/src/ui/Stage.tsx` | An example kept its English name over the 3D view when the user had given the same name to a part | fixed |

## 2027-01-02: confirmation of the calculation side, at `7caea59`

- **Model:** Opus 5.6 (`claude-opus-5-6`)
- **Goal:** check that the findings of the review at `f5ba940` are fixed, and that each new test can fail.
- **Result:** no blocker and no high finding. M1, M2, L1, L2 and L3 are fixed. M4 was fixed for some
  sentences only. M3 and the PDF drawing were not part of this commit.
- **Tests:** 436 tests in 10 files, all passed. Each fix was taken out in a copy, and its test failed then.
  3,528 texts were translated with the old and the new code, and none has more English than before.

| # | Severity | Place | Finding | State |
| --- | --- | --- | --- | --- |
| P1 | medium | `src/part_whisper/ai/usual.py` | "2 screws M4, 40 mm" still gave a bracket that is 40 mm deep | fixed, with tests |
| P2 | low | `src/part_whisper/checks/lighter.py` | When every lighter version could fall over, the answer named other reasons | fixed in all three languages |
| P3 | low | `src/part_whisper/server/opened.py` | An assumption that names a standard, such as "DIN 912 screws", disappears when a part is saved | stays: "DIN" with a number can also be a promise, and none of 181 stored assumptions is affected |
| P4 | low | `src/part_whisper/server/opened.py` | The name took the place of an empty description | fixed |
| P5 | low | `src/part_whisper/ai/wishes.py` | "Light 5 kg wall bracket" dropped the word "light" | fixed, with tests. The word is only left out before a weight that ends its sentence |
| P6 | low | `src/part_whisper/ai/wishes.py` | "Leicht, bis 5 kg" goes to the AI instead of our own design | stays: every sentence with "bis" does, and nothing gets wrong |
| P7 | low | `src/part_whisper/checks/printing.py` | No test noticed when `could_fall` was always false | two tests added |

## 2027-01-02: last review of the roadmap tasks, at `522c0bb`

Two reviewers looked at everything that changed after `7caea59`.

- **Model:** Claude Opus 5.6 (`claude-opus-5-6`), both
- **Result:** may be merged, from the side of the calculation and of the web interface. No blocker, high or
  medium finding is open.
- **PDF drawing:** the limit for the search never drops a size without a word. 72 sheets were drawn with six
  limits: every size was still in the table, and the note was there when it was needed. In 77 sheets of
  examples and features, the same sizes are in the views as before.
- **Measuring:** the shared point checker gave the same 2,858 answers as a fresh one, and it is thrown away
  when the shape changes.
- **Tests:** 203 Python tests and 171 unit tests of the page, all passed. Seven fixes on the Python side and
  three on the page were taken out one at a time. A test failed each time.

| Severity | Place | Finding | State |
| --- | --- | --- | --- |
| low | `src/part_whisper/ai/wishes.py` | "Light (5 kg)" goes to the AI instead of our own design | open, nothing gets wrong |
| low | `src/part_whisper/export/drawing/place.py` | Filler lines without length count as lines across every direction | open, seen only in a direct call |
| low | PDF of `docs/features/hollow_closed.json` | The file is not always the same byte for byte when the part is built again | open, all drawn sizes were the same |
| low | `web/src/state/library.ts` | The rule for the name of an example over the 3D view has no test | open |

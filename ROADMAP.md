# Roadmap

Milestone 1 is in development. These tasks come later. Size: S is small, M is medium, L is large.
The tasks marked R1 to R8 are approved and follow right after Milestone 1.

## Features

| Task | Size | Done when |
| --- | --- | --- |
| R7: interface in Hebrew and German, with right-to-left layout for Hebrew | M | Every text is translated, and the main flow passes its tests in all three languages |
| R2: 3MF export with print settings | S | A 3MF file opens in a slicer with the right size and print direction |
| R6: library of saved parts | M | Parts can be saved, found, opened and deleted after a restart |
| R8: dimensioned PDF drawing | M | A one-page PDF shows three views with all slider dimensions |
| Heat-set inserts and captive nuts | M | Holes for M3 to M5 inserts and nuts follow published sizes and are measured |
| Two-part designs such as box and lid | L | Both parts are built from one recipe, and the gap between them is measured |
| Real screw threads | M | A printed M8 thread from the app takes a standard nut |
| Describe a part with a photo or sketch | L | A sketch with three dimensions gives a recipe with these dimensions |
| Read dimensions from an existing STEP file | L | Outer size and holes of ten sample files are listed correctly |
| Letters and names on parts | M | "A door sign with the name Mia" gives a part with readable letters, on Windows, macOS and Linux |
| Better unusual parts with a free local AI | L | Of ten new descriptions of unusual parts, at least six are right with a model that fits into 8 GB of graphics memory |
| Voice input | S | A spoken description fills the chat box, without sending sound to a paid service |
| Price and print-time estimate | M | The estimate is within 25% of a slicer for all example parts |
| Online demo | L | The example parts work in the browser without an installation |

## Bugs and edge cases

| Task | Size | Done when |
| --- | --- | --- |
| R1: warn about parts that could fall over while printing | S | A tall, thin part gets a warning, and a flat part does not |
| Small fillets are judged like sharp corners | M | A 0.5 mm fillet on a bracket is within 20% of a finer calculation, instead of about half |
| Ribs beside the part | S | A rib that is moved over the edge of its part gets a message |
| Old sizes in the assumptions | S | An assumption that names a size follows its slider |
| Very small and very large parts | M | Parts of 2 mm and 1,000 mm build, show and check correctly |
| Contradictory requirements | M | Ten contradictory descriptions each get a clear explanation |
| Slow graphics cards | S | The 3D view stays usable without hardware acceleration |
| Sentences that are not read yet | M | The nine sentences marked with `gap` in `tests/ai/data/sentences.json` pass, such as "one M5 screw in each leg", and no other sentence breaks |
| "3 by 2" and other counts as sizes | S | A wall of 2 mm is "assumed", when the 2 in the text only counts compartments |
| Words from opened files in the report | S | Before people can open files of others, the report shows no promise from the name or the assumptions of a file |
| Loads in rare spellings | S | "2½ kg", "2x5 kg", "zweieinhalb kg" and "3 stone" are read, or the answer asks for a plain number. A load of 99,999,999 kg gets a clear message |
| Sentences about brackets | S | The points R1 to R6 and R8 of the last code review are tested, and "a wall bracket that supports 5 kg" gets the tested design |
| Tested designs with a material | S | "A wall bracket made of PETG for 10 kg" gets the tested design, in PETG |
| Long descriptions | S | A description of 4,000 characters gives a recipe or a clear message |

## Refactors

| Task | Size | Done when |
| --- | --- | --- |
| Plug-in interface for features | M | A new feature needs one new file and no change elsewhere |
| Plug-in interface for materials and printers | S | A material can be added in a data file |
| Shared picture renderer | S | Reports, gallery and README use the same code for pictures |

## Tests

| Task | Size | Done when |
| --- | --- | --- |
| Compare stress results with published examples | M | Five published cases are within 5% |
| Property-based recipe tests | M | 10,000 random recipes give a valid part or a clear message |
| Real print and load test with photos, by the owner or contributors | M | One bracket is printed, loaded and documented |
| Larger evaluation set | M | 100 descriptions with results that code can check |

## Docs

| Task | Size | Done when |
| --- | --- | --- |
| R5: guide for people without CAD knowledge | M | A reader can make a first own part with the guide alone |
| R4: how the stress check works | S | One page explains method, limits and sources in plain words |
| R3: example of every feature | S | Every feature has a picture and a recipe that is tested |
| How to add a feature | S | A contributor can follow it from schema to test |

## DevOps

| Task | Size | Done when |
| --- | --- | --- |
| Windows installer | L | The app starts on a fresh Windows computer without Git and uv |
| Container image | M | The app runs with one command, and only on the own computer |
| Windows test job, only after the owner agrees | S | All tests also pass on Windows on GitHub |
| Release workflow, only after the owner agrees | S | A tag creates a tested release |
| Dependency updates | S | Updates arrive as one tested pull request per month |

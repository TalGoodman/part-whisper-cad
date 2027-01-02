# Roadmap

Milestone 1 and the tasks R1 to R8 are done. The other tasks are ideas for later, and none of them is
approved yet. Size: S is small, M is medium, L is large.

## Done

| Task | Size | Done when |
| --- | --- | --- |
| R1: warn about parts that could fall over while printing | S | A tall, thin part gets a warning, and a flat part does not |
| R2: 3MF export with print settings | S | A 3MF file opens in a slicer with the right size and print direction. Our tests and a reviewer read the files back, but no real slicer has opened one yet |
| R3: example of every feature | S | Every feature has a picture and a recipe that is tested |
| R4: how the stress check works | S | One page explains method, limits and sources in plain words |
| R5: guide for people without CAD knowledge | M | A reader can make a first own part with the guide alone |
| R6: library of saved parts | M | Parts can be saved, found, opened and deleted after a restart |
| R7: interface in Hebrew and German, with right-to-left layout for Hebrew | M | Every text is translated, and the main flow passes its tests in all three languages |
| R8: dimensioned PDF drawing | M | A one-page PDF shows three views with all slider dimensions |

## Features

| Task | Size | Done when |
| --- | --- | --- |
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
| Small fillets are judged like sharp corners | M | A 0.5 mm fillet on a bracket is within 20% of a finer calculation, instead of about half |
| Ribs beside the part | S | A rib that is moved over the edge of its part gets a message |
| Old sizes in the assumptions | S | An assumption that names a size follows its slider |
| Very small and very large parts | M | Parts of 2 mm and 1,000 mm build, show and check correctly |
| Contradictory requirements | M | Ten contradictory descriptions each get a clear explanation |
| Slow graphics cards | S | The 3D view stays usable without hardware acceleration |
| Sentences that are not read yet | M | The nine sentences marked with `gap` in `tests/ai/data/sentences.json` pass, such as "one M5 screw in each leg", and no other sentence breaks |
| "3 by 2" and other counts as sizes | S | A wall of 2 mm is "assumed", when the 2 in the text only counts compartments |
| Names that the user typed stay in their language | S | A part that was named "Hook" in the chat or in another browser is still called "Hook" in German, in the page and in the report |
| PDF drawing of parts with many sizes | M | A part with 60 sizes shows at least 30 of them in the views, for example on a second page. Today the long table takes that space |
| PDF drawing in German and Hebrew | S | The texts on the sheet follow the language of the interface |
| Missing screw holes in the PDF drawing | S | A screw hole that is not in the finished part is named on the sheet. Today only the app says "No hole found" |
| Names from the AI in your language | S | A part that is described in German or Hebrew gets a name in that language, or one that the app can translate |
| Loads in rare spellings | S | "2½ kg", "2x5 kg", "zweieinhalb kg" and "3 stone" are read, or the answer asks for a plain number. |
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
| How to add a feature | S | A contributor can follow it from schema to test |

## DevOps

| Task | Size | Done when |
| --- | --- | --- |
| Windows installer | L | The app starts on a fresh Windows computer without Git and uv |
| Container image | M | The app runs with one command, and only on the own computer |
| Windows test job, only after the owner agrees | S | All tests also pass on Windows on GitHub |
| Release workflow, only after the owner agrees | S | A tag creates a tested release |
| Dependency updates | S | Updates arrive as one tested pull request per month |

# Agent reports

One line per task and per merge. Each agent has its own report file in this folder.

| Date | Agent | Model | Task | Result |
| --- | --- | --- | --- | --- |
| 2027-01-01 | main session | Opus 5.6 | Step 1: skeleton, recipe schema, formula rules, three recipes with reference parts, agent files, workflow | done, all local checks pass |
| 2027-01-01 | web-ui | Opus 5.6 | Step 2: interface, 3D views, picture tools, gallery | done, merged as 74d3a42: 113 unit and 41 browser tests pass with made-up answers |
| 2027-01-01 | geometry | Opus 5.6 | Step 2: formulas, CAD features, measuring, exports, workers | done, merged as 9d931b0: reference parts match, 12 examples x 200 random slider settings pass |
| 2027-01-01 | geometry | Opus 5.6 | Follow-up: measures for slots, pockets and post holes | done, merged as ef9d402 |
| 2027-01-01 | engineering-checks | Opus 5.6 | Step 2: stress, buckling, print check, lighter search, ENGINEERING.md | done, merged as 66f87fc: beam, plate and column match the formulas |
| 2027-01-01 | ai-designer | Opus 5.6 | Step 2: providers, chat, recorded chat, evaluation set | done, merged as 3d74208: 24 of its own 26 cases with qwen3.5:9b, paid providers tested only with prepared answers |
| 2027-01-01 | main session | Opus 5.6 | First evaluation with qwen3.5:9b, before any improvement | 34 of 36 cases pass the automatic checks, all ten held back descriptions included. The pictures show more mistakes: rounded corners nobody asked for, a jar lid without a top. The AI side gets one round of improvement |
| 2027-01-01 | docs-writer | Sonnet 5.6 | Step 4: README, contributing, security, changelog and other documents | done: README followed in a fresh folder on Windows, macOS and Linux not tested, merged as baddd17 |
| 2027-01-01 | feedback-builder | Opus 5.6 | Step 4: issue forms, anonymous service, feedback scripts and skill | done, merged as 6c272db: 147 tests pass, not deployed, real Cloudflare and GitHub calls not tested yet |
| 2027-01-01 | main session | Opus 5.6 | Step 4: gallery with the 12 example parts, small fixes | done: drawing a part first changed its strength result by up to 7%, fixed with a test |
| 2027-01-01 | part-inspector | Opus 5.6 | Step 5: the 12 example parts, from files and pictures only | 10 match, 2 do not: a pegboard hook that did not go into the board, and a phone stand without room for a plug. Both rebuilt and tested |
| 2027-01-01 | feedback-builder | Opus 5.6 | Follow-up: the round stops when the guard did not run | done, merged as 4c4b35e. Found with a real run of feedback-manager in a folder without trust |
| 2027-01-01 | feedback-manager, product-decider | Opus 5.6 | Trial round with 40 made-up messages | all 36 different messages were sorted as expected, 4 exact copies found. All decisions within the limits |
| 2027-01-01 | part-inspector | Opus 5.6 | Second inspection of the five changed parts | all five match, no high finding left |
| 2027-01-01 | security-reviewer | Opus 5.6 | First security review, without the AI instructions | 1 high, 4 medium, 7 low. All fixed except one setting for the owner |
| 2027-01-01 | reviewer | Opus 5.6 | Code review: server, interface, feedback, documents | 2 high, 14 medium. All fixed except one question for the owner |
| 2027-01-01 | reviewer | Opus 5.6 | Code review: geometry, checks, exports, workers | 1 blocker, 3 high, 6 medium. Being fixed |
| 2027-01-01 | main session | Opus 5.6 | Fixes in the interface, the server and the key store | done: 130 unit and 41 browser tests pass, quick undo tried in the real app |
| 2027-01-01 | feedback-builder | Opus 5.6 | Fixes from both reviews, better check for private data | done, merged: 307 tests pass |
| 2027-01-01 | ai-designer | Opus 5.6 | Second round: own designs for usual things, repairs in code, no cloud models | done, merged: 13 of 16 completely new descriptions gave a good part at the first try, in about 7 seconds |
| 2027-01-01 | geometry | Opus 5.6 | Held and loaded faces end with their own feature, ribs end with their wall, measure for ribs | done, merged as cbac53a: weak parts with flush faces are now called too weak |
| 2027-01-01 | engineering-checks | Opus 5.6 | Narrow necks, buckling, thin webs, lighter search, clearer limits | done, merged as 3b5ff0b: all cases of the review get the right verdict, the 12 examples keep theirs |
| 2027-01-01 | security-reviewer | Opus 5.6 | Second review: AI part, and the fixes of the first review | 1 high, 4 medium, 7 low. Being fixed. 8 of the 12 earlier findings closed, 3 partly |
| 2027-01-01 | feedback-builder | Opus 5.6 | Leftovers of the second security review | done, merged as 754f3e9: 438 tests pass |
| 2027-01-01 | reviewer | Opus 5.6 | AI code, evaluation, and the fixes of the first review | 6 high, 7 medium, 5 low. Being fixed. 14 of the 16 earlier findings fixed |
| 2027-01-01 | ai-designer | Opus 5.6 | Third round: 18 review and 8 security findings in the AI part | done, merged: old sets all pass, but the next review found 3 new high findings |
| 2027-01-01 | reviewer | Opus 5.6 | Second review of strength, geometry and exports | no blocker, no high finding, 5 medium. 4 fixed, 1 question for the owner |
| 2027-01-01 | part-inspector | Opus 5.6 | Ten parts that the local AI made from new descriptions | 1 of 10 matches. The AI gets a new way to describe unfamiliar parts |
| 2027-01-01 | security-reviewer | Opus 5.6 | Third security review | no open blocker, high or medium finding, 6 low. All fixed, to be confirmed |
| 2027-01-01 | reviewer | Opus 5.6 | Third review of the AI part | 14 of 18 earlier findings fixed, 3 new high, 3 medium. All fixed, to be confirmed |
| 2027-01-01 | ai-designer | Opus 5.6 | Fourth round: the words of the user decide only where they are clear | done, merged as 84f930a: 911 tests pass |
| 2027-01-01 | engineering-checks | Opus 5.6 | Thin parts, shared loads, necks bent in two directions, uncertain results | done, merged as 394c3a6: 154 strength tests pass, the 12 examples keep their verdicts |
| 2027-01-01 | reviewer | Opus 5.6 | Confirming review of the strength fixes | no blocker, high or medium finding. 2 low ones fixed |
| 2027-01-01 | ai-designer | Opus 5.6 | Fifth round: unfamiliar parts are made of named pieces, and our code describes the built part | done, merged: old sets all pass, but of ten unseen descriptions only 2 were right. The small local model is the limit |
| 2027-01-01 | three stand-in agents | Opus 5.6, Sonnet 5.6, Haiku 5.5 | Ten new descriptions with the exact instructions for paid services | all 30 parts were built, 29 with the first answer |
| 2027-01-01 | part-inspector | Opus 5.6 | 40 parts of four models, without knowing which made which | local AI 1 of 10, Haiku 6, Sonnet 10, Opus 10 |
| 2027-01-01 | reviewer | Opus 5.6 | Fourth review: the new way to make unfamiliar parts | 5 high, 7 medium. Fixed in the sixth round of the ai-designer |
| 2027-01-01 | security-reviewer | Opus 5.6 | Fourth security review | no high finding, 1 medium, 5 low. Fixed, as far as the fifth review confirmed |
| 2027-01-01 | main session | Opus 5.6 | Trial evaluation of `qwen3.5:9b` with all 145 tasks | 136 pass, also 8 of 10 held-back ones. The official run follows after the fixes |
| 2027-01-01 | engineering-checks | Opus 5.6 | Roadmap R1 and R4: warning for parts that could fall over, page about the stress check | done on its own branch, 237 tests pass, the 12 examples keep their results. Waits for the merge of Milestone 1 |
| 2027-01-01 | geometry | Opus 5.6 | Roadmap R2 and R3: 3MF export, a tested example with picture for every feature | done on its own branch. A crash found by the examples is already fixed in Milestone 1. Not yet opened in a real slicer |
| 2027-01-01 | ai-designer | Opus 5.6 | Sixth round: the findings of the fourth reviews. Every repair rule undoes itself when something the user named gets lost | done, merged: 1,288 tests pass, 33,000 random plans without an error |
| 2027-01-01 | security-reviewer | Opus 5.6 | Fifth security review, at `c0b9001` | no blocker, high or medium finding open. 6 low ones, 5 fixed, 1 in the roadmap |
| 2027-01-01 | reviewer | Opus 5.6 | Fifth review, at `c0b9001` | the earlier findings are fixed, but the fixes caused 4 high and 3 medium ones |
| 2027-01-01 | main session | Opus 5.6 | The rules that read free text act only when the text is clear. A weight is never taken for the one of the part when it can be a load | done, 1,368 related tests pass. All 20 parts of Sonnet and Opus from the blind trial stay the same |
| 2027-01-01 | security-reviewer | Opus 5.6 | Confirming review, at `ceec3cf` | no blocker, high or medium finding open. 5 low ones, all fixed afterwards |
| 2027-01-01 | reviewer | Opus 5.6 | Confirming review, at `ceec3cf` | not ready: the wider text rules misread other sentences. 5 high and 8 medium findings |
| 2027-01-01 | main session | Opus 5.6 | The rules for weights, rows, plain holes and pairs are written anew. 349 sentences of the reviewer with their meaning are a permanent test | done, 1,800 related tests pass. All 20 parts of Sonnet and Opus stay the same |
| 2027-01-01 | reviewer | Opus 5.6 | Second confirming review, at `026db1e` | not ready: new sentences about weights were misread. 4 high and 8 medium findings |
| 2027-01-01 | security-reviewer | Opus 5.6 | Second confirming review, at `026db1e` | no blocker or high finding open. 1 medium and 5 low ones, all fixed afterwards |
| 2027-01-01 | main session | Opus 5.6 | Fixes for both reviews. The test now has 411 sentences and checks more. The answer says which load is used when a text has several weights | done, 2,160 related tests pass. All 20 parts of Sonnet and Opus stay the same |
| 2027-01-02 | security-reviewer | Opus 5.6 | Third confirming review, at `71d41d9` | no blocker, high or medium finding open. 2 low ones, both fixed afterwards |
| 2027-01-02 | reviewer | Opus 5.6 | Third confirming review, at `71d41d9` | 1 high and 1 new medium finding, each fixed with one line. 2 older medium and 3 low ones |
| 2027-01-02 | main session | Opus 5.6 | The answer always names the load of the strength check. All names of the AI pass the filter. 457 sentences, 9 marked as not read yet | done, 2,516 related tests pass |
| 2027-01-02 | reviewer | Opus 5.6 | Last confirming review, at `0471783` | ready to merge. No blocker or high finding. 3 medium and 4 low ones, 5 of them fixed afterwards |
| 2027-01-02 | security-reviewer | Opus 5.6 | Last confirming review, at `0471783` | no blocker, high or medium finding open. 2 low ones, both fixed afterwards |
| 2027-01-02 | reviewer | Opus 5.6 | Review of the bracket designs, at `550245d` | not ready. 1 blocker and 1 high finding, 6 smaller ones, all fixed afterwards |
| 2027-01-02 | security-reviewer | Opus 5.6 | Review of the bracket designs, at `550245d` | no blocker, high or medium security finding. 4 low ones, all fixed afterwards |
| 2027-01-02 | part-inspector | Opus 5.6 | Six brackets from the new designs | none wrong, 2 right, 4 right with a remark |
| 2027-01-02 | reviewer | Opus 5.6 | Confirming review of the bracket fixes, at `d4a2d32` | ready to merge. 3 medium and 5 low ones, 7 of them planned for the next pull request |
| 2027-01-02 | security-reviewer | Opus 5.6 | Confirming review of the bracket fixes, at `d4a2d32` | nothing stands against the merge. 3 low ones, planned |
| 2027-01-02 | reviewer | Opus 5.6 | Last look at the documents and results, at `dea590a` | ready to merge. 5 low remarks about wording |
| 2027-01-02 | security-reviewer | Opus 5.6 | Last look at the documents and results, at `dea590a` | nothing stands against the merge |
| 2027-01-02 | main session | Opus 5.6 | Milestone 1 | merged into `main` with pull request 1, commit `ef3dcc4`. The first run on GitHub failed in the type check (12 minutes), the second passed (10 minutes). The gallery is online |
| 2027-01-02 | reviewer, security-reviewer | Opus 5.6 | The fix for the type check on Linux, at `86e2def` | ready to merge |
| 2027-01-02 | docs-writer | Sonnet 5.6 | Roadmap R5: guide for people without CAD knowledge | done. The four pictures come from the real app |
| 2027-01-02 | web-ui | Opus 5.6 | Roadmap R6 and R7: library of saved parts, interface in German and Hebrew | done, 74 browser tests |
| 2027-01-02 | geometry | Opus 5.6 | Roadmap R8: PDF drawing with dimensions | done |
| 2027-01-02 | reviewer | Opus 5.6 | Roadmap tasks, calculation side, at `f5ba940` | no blocker or high finding. 4 medium and 3 low ones, fixed |
| 2027-01-02 | reviewer | Opus 5.6 | Roadmap tasks, web interface, at `f5ba940` | not ready: 2 high, 5 medium and 10 low findings. All fixed but a part of one low one |
| 2027-01-02 | security-reviewer | Opus 5.6 | Roadmap tasks, at `f5ba940` | no blocker or high finding. 1 medium and 4 low ones, fixed |
| 2027-01-02 | web-ui | Opus 5.6 | The findings of the interface review, and a 3D view that was sometimes a few pixels off | done, each with a test |
| 2027-01-02 | geometry | Opus 5.6 | A time limit for the PDF drawing, and sizes that are missing on the finished part | done, all 81 compared drawings are unchanged |
| 2027-01-02 | reviewer, security-reviewer | Opus 5.6 | Confirmation of the fixes, at `7caea59` | no blocker or high finding. 2 medium and 12 low ones: 11 fixed, 3 stay for a reason that is in the report |
| 2027-01-02 | main session | Opus 5.6 | All checks on the final version of the roadmap tasks | 11 of 11 local checks and 77 browser tests passed |
| 2027-01-02 | reviewer, security-reviewer | Opus 5.6 | Last review of the roadmap tasks, at `522c0bb` | ready to merge. 4 low findings are open |

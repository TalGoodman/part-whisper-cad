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

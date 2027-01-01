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
| 1 | blocker | A held or loaded face grew over a neighbor in the same plane, so weak parts got "Looks OK" | geometry is working on it |
| 2 | high | Step-shaped joints were judged at half to two thirds of their real stress | engineering-checks is working on it |
| 3 | high | The buckling calculation stopped too early, on the unsafe side | engineering-checks is working on it |
| 4 | high | "Make it lighter" made a rib smaller whose size the user had fixed | both are working on it |
| 5 | medium | The verdict holds for one print direction, but the STL is saved as drawn | named at the download in `531b8a7`, the verdict follows |
| 6 | medium | Holding the whole back face is kind to parts that hang on screws | a note beside the verdict follows, the method is a question for the owner |
| 7 | medium | A very small fillet gives a worse result than a sharp corner | the advice will name a useful radius |
| 8 | medium | Long slender parts can't be calculated | engineering-checks is working on it |
| 9 | medium | A rib longer than its wall sticks out without a message | geometry is working on it |
| 10 | medium | No strength test uses real parts from the geometry code | both are working on it |
| 11, 12 | low | Rounding of a factor just below the limit, and tipping over is not named | engineering-checks is working on it |

Checked and found good: hand calculations for beams, pins and grooves, the verdict limits, the exported
script in 72 random settings over all 12 examples, and "Make it lighter" on 8 examples.

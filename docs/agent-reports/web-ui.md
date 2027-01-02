# web-ui

## 2027-01-01: the interface for Milestone 1

**Model:** I run as Opus 5.6 (`claude-opus-5-6`), as my agent file asks (opus, high).

**Goal:** build the interface, the 3D views, the picture and recording tools and the gallery.

**State:** built. Nine of the ten local checks pass. The check `licenses` fails, because
THIRD_PARTY_LICENSES.md does not list the new npm packages yet. That file belongs to the main
session. The stress, print and AI answers in all my tests were made up, see "Not tested yet".

### What was done

- The app in `web/` with chat, 3D view, sliders and results, for wide and narrow windows, light and dark.
  The first start shows an example without any AI.
- Six views, dimensions on the model that light up with their slider, and a bank card or AA battery for size.
- Checks are marked as outdated as soon as the part changes. Results have an icon and text, not only a color.
- Undo and redo, exports, report, settings, and feedback with a preview of exactly what is sent.
- A gallery in `docs/gallery/` that works on a phone. Its list of parts is still empty.
- A made-up server in `web/mock/` for development and tests.

### Files

- `web/`: source, unit tests, browser tests with 12 stored pictures, tools.
- `src/part_whisper/web_dist/` and the page and `assets/` of `docs/gallery/`: written by `npm run build`.
- `docs/gallery/parts.json` and `docs/gallery/README.md`: written by hand. The README explains each field.

### Tests

| What | Result |
| --- | --- |
| `scripts/check.py` | 9 of 10 pass, `licenses` fails (see above) |
| Unit tests (Vitest) | 113 passed |
| Browser tests with the made-up server (Playwright) | 41 passed |
| Browser tests with the real server and real geometry, but made-up checks | 13 passed, 1 failed, 27 skipped because they need the made-up server |

The one failure was the recorded chat, which the server did not deliver. I added the recorded chat of the
AI branch to my test copy by hand and changed how the app plays it. Then I ran that test and two others
again: 3 passed. I did not repeat the full run with the real server after this change or after the last
changes to the dimension labels.

To draw the stored pictures again I used `--update-snapshots`, after the dimensions changed on purpose.
I looked at most of them afterwards, not at every one.

### Not tested yet

- Real stress results, real print directions and a real AI. Repeat the browser tests after the merge:
  `PART_WHISPER_URL=http://127.0.0.1:<port>/ npm run e2e`.
- `check-build` on Linux. GitHub runs it there, and I built only on Windows.
- The speed goals of section 13, a screen reader, and browsers other than Chromium.

### Known limits

- The browser tests do not run on GitHub. The stored pictures are for Windows only.
- On parts with many sizes, such as the flange, labels can cover a small part of the model, and some labels
  are left out when there is no room. Pointing at the slider always shows its dimension.
- A recorded step has no field for an action. The app starts the real "make it lighter" search when a
  recorded step changes nothing and its message has the word "lighter".

### Needed from others

Main session:
- Run `uv run python scripts/check_licenses.py --write` after the merge.
- Fill `recorded_chat` of the examples from `recorded_steps()` of the AI branch. `has_recorded_chat` is
  already true for the wall bracket, but its list is empty.
- Nice to have: an `action` field in `RecordedStep`, a kind "chamfer" in `DimensionLine` (a chamfer now
  arrives as "radius"), and the axis of round dimensions.
- Make the pictures with real parts: `npm run pictures -- --url <address>` writes `docs/visual/`, which
  does not exist yet. Fill `docs/gallery/parts.json` and add the STL files.
- README animation: `npm run record`, then `web/tools/make_animation.py`.

Geometry:
- In the version I tested, knob "Diameter" and pegboard "Hole spacing" came back as "Not measured".
- Hole dimensions lie on the back of the wall bracket. The app now moves them to the side that can be seen.

feedback-builder:
- The app opens the issue forms `problem.yml`, `idea.yml` and `other.yml` and fills the fields `message`,
  `version` and `recipe`.
- The anonymous page gets `#type=...&message=...&version=...` after its address.

### Decisions to know

- A slider that the user moves counts as "you said so" and is locked for the AI.
- "New part" in the chat sends no recipe. "Change this part" sends the current one.
- "Make it lighter" works without an AI.

### Dependencies

All are permissive. In the app:

| Package | License | Reason |
| --- | --- | --- |
| react, react-dom | MIT | interface |
| three | MIT | 3D view |
| @fontsource-variable/atkinson-hyperlegible-next | OFL-1.1 | easy to read font, part of the app |

Only for development:

| Package | License | Reason |
| --- | --- | --- |
| vite | MIT | build. Version 7, because version 8 needs lightningcss (MPL-2.0) |
| typescript | Apache-2.0 | types |
| vitest, happy-dom, @testing-library/react, @testing-library/dom | MIT | unit tests |
| @playwright/test | Apache-2.0 | browser tests, pictures, recording |
| eslint, typescript-eslint, eslint-plugin-react-hooks | MIT | lint |
| @types/node, @types/react, @types/react-dom, @types/three | MIT | types |

Indirect packages with less common licenses: caniuse-lite (CC-BY-4.0, development only) and two with
BlueOak-1.0.0.

### Screenshots

Pictures 1 to 6 show made-up answers. Picture 8 shows real geometry with made-up checks. Their strength
and print results are not real.

1. [First start](screenshots/web-ui-2027-01-01-1.png)
2. [A slider marks its dimension, results are outdated](screenshots/web-ui-2027-01-01-2.png)
3. [Stress view in the dark](screenshots/web-ui-2027-01-01-3.png)
4. [Questions as buttons](screenshots/web-ui-2027-01-01-4.png)
5. [Searching for a lighter version](screenshots/web-ui-2027-01-01-5.png)
6. [Phone](screenshots/web-ui-2027-01-01-6.png)
7. [Gallery on a phone, with the reference flange as test data](screenshots/web-ui-2027-01-01-7.png)
8. [Flange with real geometry](screenshots/web-ui-2027-01-01-8.png)

# docs-writer

## 2027-01-01: documents for outside readers for Milestone 1

**Model:** I run as Sonnet 5.6 (`claude-sonnet-5-6`), as my agent file asks (sonnet).

**Goal:** write the README and the other documents, and test the README in a fresh folder.

**State:** written and tried on Windows. Five places in the README wait for content (see below).

### What was done

- `README.md` in the order of section 9 of the build prompt.
- `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md` (Contributor Covenant 2.0, as GitHub serves it),
  `SECURITY.md`, `CHANGELOG.md`, `.env.example`, `.github/pull_request_template.md`.
- Left for the main session, as HTML comments: `PENDING: animation`, `pictures`, `gallery link`,
  `anonymous feedback link`, `pass rates`. There is one of each.

### README test in a fresh folder

A clone of the branch in an empty folder, with an empty uv cache and an empty settings folder.
Windows 11, Python 3.12 already installed.

| Step | Time | Result |
| --- | --- | --- |
| `git clone` (from the local copy, not from GitHub) | 3 s | works. The GitHub address answers |
| `uv run part-whisper`, first start, on port 8812 | page after 48 s, 3D core after 53 s | works |
| The same, second start | page after 13 s, 3D core after 20 s | works |
| The same without `--port`, while 8765 was taken | not timed | works, took port 8766 |
| Wall bracket example, slider, checks, undo | checks took under 15 s | Looks OK, prints without supports |
| Make it lighter, without AI | about 2 minutes | 56 g to 44 g for the 80 mm wide bracket |
| Recorded chat, three steps | not timed | works |
| Ollama in Settings, "Save and test" | 1 s | works, but see open issue 1 |
| Describe the bracket with qwen3.5:9b | 31 to 37 s | builds, but see open issue 2 |
| "make it 80 mm wide", "add a fillet", a size in inches, "I need a hook" | 4 to 32 s | work |
| Export STL, STEP, script, and report (through the server) | not timed | work. The script ran and saved two files |
| Contributor setup: `uv sync`, `npm ci --prefix web`, hook | 9 s | works. npm warns that it skipped the install script of esbuild |

Size: 90 Python packages, about 375 MB to download (added up from `uv.lock`), 1.3 GB on disk.

### Tests

- `scripts/check.py --only` format, lint, private in this worktree: pass.
- In the fresh folder, as CONTRIBUTING.md says: `licenses`, `types`, `web-lint`, `web-typecheck`,
  `web-test`, `web-check-build` pass. Browser tests with two workers: 41 passed. `npm run dev`,
  `npm run build`, `npm run types` and `scripts/write_openapi.py` work and change no file.
- All 12 example parts build. The Python tests were not run. The main session runs them.

### Not tested

- macOS and Linux.
- Installing Git, uv, Node.js and Ollama (the winget package names exist). A first start on a computer
  without Python. Chromium was already there, so `npx playwright install chromium` was not run.
- That the browser opens by itself (all starts used `--no-browser`), Ctrl+C, `git pull`, and the
  download buttons in the browser (exports were fetched from the server).
- `ollama pull` (the model was already installed), and the paid AI services.

### Open issues

1. Settings: "Save and test" with Ollama fills the empty model box with the first installed model in
   alphabetical order, here `granite4.2:8b`, although the test used `qwen3.5:9b`. "Save" then keeps
   granite. The README warns about this. Remove the warning after a fix (web-ui).
2. The example sentence of the build prompt with qwen3.5:9b gave countersunk holes in 3 of 3 tries,
   which nobody asked for, and then "Room for the heads of the M4 screws and a screwdriver" is not met.
   Section 15 wants every row met (ai-designer).
3. The buttons "Send feedback" and "Settings" have no tooltip in a narrow window (web-ui).
4. The feedback dialog says "Nothing is sent from here". With GitHub, the text is part of the address,
   so it reaches GitHub as soon as the page opens. The README says so (web-ui, feedback-builder).
5. A model name of an Ollama cloud model would send descriptions away, while Settings says they stay
   on the computer. Not tried (ai-designer).
6. `uv run part-whisper` also installs the development tools (pytest, Ruff, Pyright and others).
   `[tool.uv] default-groups = []` in `pyproject.toml` would avoid that, and the guides would then need
   `uv sync --group dev` (main session).
7. The README and CONTRIBUTING.md rely on the issue forms of feedback-builder.

## 2027-01-01: guide for beginners (roadmap task R5)

**Model:** I run as Sonnet 5.6 (`claude-sonnet-5-6`), as my agent file asks (sonnet).

**Goal:** a guide with which somebody without CAD knowledge makes a first own part.

### What was done

- `docs/GUIDE.md`: start, first steps without an AI, a first own part with and without an AI, how to
  read the checks, changing and saving, printing, problems, a small dictionary. It uses three
  pictures from `docs/visual/pictures/` and has four screenshot requests as HTML comments.
- One line in `README.md` near the top and one line in `CHANGELOG.md`.
- `docs/index.html` only forwards to the gallery, so there is no index to link from.

### Files

`docs/GUIDE.md` (new), `README.md`, `CHANGELOG.md`, this report.

### Checks

- `scripts/check.py --only private`: run before the commit, see the hand-back.
- All relative links in the guide, the README and the changelog point to existing files and headings.
- No test suite and no build, as asked.
- Tried against the real server with a script (no browser), with a settings folder of its own:
  - Wall bracket, thickness 5 to 3 mm: 43 g to 29 g, "Looks OK" (4.4) to "Likely too weak" (1.1),
    a new row "Thickness: 3 mm".
  - "Make it lighter" on the wall bracket: 43 g to 37 g. 3MF export: works.
  - Spacer with length 15 mm: all rows met, strength "Could not check".
  - `qwen3.5:9b`: the guide's hook sentence and "Make it 40 mm wide" worked. "a holder for my things"
    gave the two questions that the guide quotes.
- The buttons and texts were compared with `web/src/i18n/en.ts` and the interface code.

### Open issues

1. Not tried by hand in a browser: mouse handling, the dialogs, saving a part, the downloads. Not
   tried: opening the files in a slicer, printing, the paid AI services, Settings with Ollama.
2. `qwen3.5:9b`, "A wall hook for a bag. It holds 3 kg. The bag strap is 40 mm wide. It is fixed with
   two M4 screws. It must print without supports.": a 120 x 40 x 45 mm shape that needs supports. A
   follow-up "Make the plate 90 mm high" changed "Arm height" (ai-designer).
3. In that part the row "Strap slot width: 40 mm" says "Not measured" (ai-designer or geometry).
4. The cable clip keeps the row "Room for the cable: at least 8 mm" when the slider is set for a
   thinner cable. Without an AI the user can't change it, so the guide uses the spacer instead.
5. The guide is about 2,500 words, so a little longer than five screens with its pictures.

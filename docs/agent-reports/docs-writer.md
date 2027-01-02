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

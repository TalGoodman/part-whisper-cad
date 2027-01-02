# Contributing to PartWhisper

Thank you for your interest. Please read the [code of conduct](CODE_OF_CONDUCT.md) first. Report
security problems privately, as [SECURITY.md](SECURITY.md) describes.

## Before you write code

Open an [issue](https://github.com/TalGoodman/part-whisper-cad/issues) first and say what you want to
change. The **Send feedback** button in the app does this too. The project is young, and much of it
is built by coding agents, so a talk first saves you work.

## Set up

You need [Git](https://git-scm.com/downloads) and
[uv](https://docs.astral.sh/uv/getting-started/installation/). For the web interface and for the full
set of checks you also need [Node.js](https://nodejs.org/) 24 or newer. PartWhisper is developed on
Windows. The commands were not tested on macOS or Linux.

```sh
git clone https://github.com/TalGoodman/part-whisper-cad.git
cd part-whisper-cad
uv sync
npm ci --prefix web
git config core.hooksPath .githooks
```

The last command turns on a check that stops a push which would publish keys, private paths or a
private email address. This repository is public. Use your GitHub `noreply` address for commits.

## Checks

Run all checks before you open a pull request:

```sh
uv run python scripts/check.py
```

To run one of them, add `--only` and its name:

| Name | What it checks |
| --- | --- |
| `format` | Python code is formatted (`uv run ruff format .` fixes it) |
| `lint` | Python code has no lint errors (Ruff) |
| `types` | Python types (Pyright) |
| `types-linux` | The same with Linux as the platform, where GitHub runs. It uses the packages of your computer, so GitHub can still find more. Left out when you work on Linux |
| `private` | No keys, private paths or private email addresses |
| `licenses` | All dependencies have an allowed license, and the list of licenses is current |
| `tests` | The Python tests (pytest) |
| `web-lint` | The web code has no lint errors (ESLint) |
| `web-typecheck` | Web types, and that they match the server |
| `web-test` | The web unit tests (Vitest) |
| `web-check-build` | The committed build of the web interface matches its source |

For example: `uv run python scripts/check.py --only tests`.

Tests that use a local AI model are left out. The tests never call a paid service and need no key.

## Work on the web interface

The built interface is stored in the repository (`src/part_whisper/web_dist/` and `docs/gallery/`),
so that users don't need Node.js. After a change in `web/`, build it and commit the result:

```sh
cd web
npm run build
```

While you work, `npm run dev` starts the interface with made-up answers, so you don't need the
server. Run it in the `web` folder and open the address that it prints.

If you change a message between the server and the interface, write the description of the
server again, and then the web types:

```sh
uv run python scripts/write_openapi.py
npm run types --prefix web
```

The browser tests are not part of `scripts/check.py` and do not run on GitHub. In the `web` folder,
run `npx playwright install chromium` once, then `npm run build` and `npm run e2e`. Their stored
pictures were made on Windows only.

## Add a feature (a new kind of shape)

A feature is one step of a recipe, such as a hole or a rib. Read [docs/RECIPE.md](docs/RECIPE.md) and
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) first. Then:

1. Add its fields to `src/part_whisper/recipe/schema.py`.
2. Build it in `src/part_whisper/geometry/`: the translation in `calls.py` and the shape in
   `kernel.py`. The downloaded CadQuery script is written from the same functions, so the shape has
   to be built there.
3. Give its faces names, and add them to the table in `docs/RECIPE.md`.
4. Check that the stress and print checks describe it in plain words (`checks/words.py`).
5. Teach the AI about it in `src/part_whisper/ai/`.
6. Add tests in `tests/geometry/`, `tests/export/` and, if needed, `tests/ai/`. A test must show
   that measuring finds a wrong or missing feature.

Nothing that the AI or a user writes may ever be executed. Never use `eval` or `exec` on it.

## Add an example part

1. Add a JSON file to `src/part_whisper/examples/`. Copy an existing one as a start. It has `info`
   (id, name, category, description) and `recipe`. The file name is the id.
2. Give every slider a range in which the part still builds.
3. Run `uv run python scripts/check.py --only tests`. The tests try every example with 200 random
   slider settings, and each one must give a valid part or a clear message.
4. Start the app and look at the part, its table and its checks.
5. Run `uv run python scripts/write_gallery.py`. It writes the gallery from the example parts.

Never report a wish as met only because the recipe says so. The finished part is measured.

## Dependencies and licenses

PartWhisper is under the [Apache License 2.0](LICENSE). By contributing you agree that your work
is under the same license.

- Please ask in an issue before you add a dependency.
- AGPL and GPL libraries are not allowed.
- After a change of dependencies, write the list again with
  `uv run python scripts/check_licenses.py --write` and commit
  [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
- Commit `uv.lock` and `web/package-lock.json` with your change.

## What happens with your pull request

- The project's coding agents may read a pull request from someone else and answer with a fixed text.
  They do not run your code on the maintainer's computer, and they never merge it.
- Only the maintainer decides whether it is merged. This can take a while, and not every pull request
  is merged.
- Checks on GitHub for a first contribution start only after the maintainer approves them.
- Give one pull request one topic. Keep it small.

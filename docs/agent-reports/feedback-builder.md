# Reports of feedback-builder

## 2027-01-01: Feedback system for Milestone 1

- Model it says it is running on: Opus 5.6 (`claude-opus-5-6`)
- Started from: `bc4b4ee`

### Goal

Issue forms, the anonymous service, the scripts and the skill of the feedback round, and a test set,
all without deploying or signing in anywhere.

### What is there now

- **Issue forms**: problem, idea, other. Blank issues are off, security problems go to the private
  report page. A test compares the field names with `web/src/feedback.ts`.
- **Anonymous service** (`feedback/service/`): a page and a Worker with D1 and Turnstile. It stores
  type, message, app version and day. Limits: 10 requests a day per sender, 200 messages a day, 90 days.
- **Scripts** (`feedback/`): `collect`, `check` and `act` for the round, `labels` and `service_setup`
  for the setup, and `guard`, which keeps feedback-manager inside its folder.
- **Eight fixed answers**, the skill `feedback-round`, and an empty `docs/feedback/LOG.md`.
- **40 made-up messages** and `tests/feedback/trial.py`, which tries the round with the real agents but
  without GitHub and Cloudflare.

### Decisions to know

- Cloudflare's tool is `cf`, which the current documentation recommends. Builds use Vite 7.
- Stored logs of Cloudflare are off, against the usual advice. They would contain IP addresses.
- "Handled" is kept on GitHub as a label and in the database as a mark, not in a local file. A round
  can therefore run in a fresh worktree.
- An issue that changes between reading and acting is left alone and read again in the next round.
- The original texts are deleted from the computer as soon as the check has passed.
- Insults get no answer and are not closed. Only spam with a confidence of at least 0.9 is.
- A fix without the owner is refused for the areas "strength" and "feedback".
- The page says that an AI reads the messages and that short summaries can become public.

### Tests

| What | Result |
| --- | --- |
| `uv run pytest tests/feedback -n 3` | 147 passed in 7 s. One of them runs the 31 Worker tests inside Node |
| `npm run test:runtime` in `feedback/service` | 28 passed in 22 s, in Cloudflare's runtime with a local database |
| `tsc` for the Worker and the script of the page | no errors |
| format, lint, types, private, licenses | pass |
| Page in a browser, built version, local | fields are filled from the address, the address is cleaned, the Turnstile test check loads under the strict headers, a refused message stays in the form |

The full test suite was not run.

### Not proven

- Nothing ran on Cloudflare. The output of `cf deploy` and `cf turnstile widgets create` is only known
  from the documentation, and the setup script reads both.
- A successful message was only tested with a made-up Turnstile answer. The test keys of Turnstile send
  no action, so the Worker refuses them, as it should.
- No call went to the real GitHub. The tests use a made-up `gh`.
- No AI has read the 40 messages yet. The tests use prepared answers of a careful and of a fooled agent.
- The guard was tested as a program, not as a hook of a running agent.

### Open issues

- **The label "approved" can't prove that a person added it.** `gh` on the owner's computer works with
  the owner's account, so a label added by an agent looks the same in the event log. The scripts refuse
  to add it, and the skill forbids it, but a rule in `.claude/settings.json` should block it too.
- The session that runs the round sees the reply of feedback-manager before the check, because every
  agent answers to its session.
- Comments under an issue are not read. The answer for unclear messages says so.
- A part recipe in an issue is noticed, but not passed on. Somebody who fixes a problem has to ask for it.

### Changes needed from others

- main session: add `feedback` to the folders of Pyright in `pyproject.toml`. It passes already.
- main session: let `scripts/check_licenses.py` read `feedback/service/package-lock.json` too.
- main session: block the label "approved" for agents in `.claude/settings.json`.
- main session: set `ANONYMOUS_FEEDBACK` in `server/app.py` once the service is live.

### Dependencies

Only for development, in `feedback/service/`. The deployed Worker contains no package.

| Package | License | Reason |
| --- | --- | --- |
| cf | MIT or Apache-2.0 | build, database and deployment |
| @cloudflare/vite-plugin | MIT | builds the Worker for `cf` |
| vite | MIT | used by the plugin, same version as in `web/` |
| miniflare | MIT | runs the tests in Cloudflare's runtime. `cf` already needs it |
| typescript | Apache-2.0 | types |
| @types/node | MIT | types |

Through miniflare comes sharp with libvips (LGPL-3.0-or-later). It is a tool on the developer's computer
and is not shipped. `ws` is set to 8.23.4, because 8.23.1 has known security problems.

### Screenshots

Both show a local copy with the test keys of Turnstile.

1. [The form, filled in by the app](screenshots/feedback-builder-2027-01-01-1.png)
2. [After sending, on a phone in the dark, with a made-up answer](screenshots/feedback-builder-2027-01-01-2.png)

## 2027-01-01: The round stops when the guard did not run

- Model it says it is running on: Opus 5.6 (`claude-opus-5-6`)
- Started from: `8d125fd`

### Goal

Claude Code skips the hook of feedback-manager without a message when nobody has trusted the folder.
The agent can then read any file. A round must notice this and refuse the reply.

### What changed

- `feedback/guard.py` writes one small file per call into `feedback/round/guard/`: the time, and the
  name of the items file, or null for a blocked call. If it can't write, it blocks. It also blocks files
  that do not belong to the round.
- `feedback.collect` removes old records and writes into the manifest when it collected and which files
  there are. It stops if old files can't be deleted.
- `feedback.check` looks at the records before it opens the reply. Without a record for every file, made
  after the collection, it stops and says what the owner has to do. It shows the number of blocked tries,
  and the log entry has it too.
- `tests/feedback/trial.py score` needs the records as well. Only `--without-guard` goes without them,
  and `feedback.act` refuses the result of such a trial.
- The skill says what to do in each case.

### Other things that fail without a message

| What | Now |
| --- | --- |
| Hooks turned off, `uv` missing, an old Claude Code, another agent in place of feedback-manager | no records, so the reply is refused |
| The original texts could not be deleted, so product-decider could still find them | `check` stops and writes no result |
| The check before a push is off in a new copy of the repo | the skill runs it by hand before the push |
| A blocked model is replaced by the default model | not solved: a hook before a tool call does not see the model |

Two things already had a message: a missing token of the service, and allow rules that wait for trust.

### Tests

| What | Result |
| --- | --- |
| `uv run pytest tests/feedback -q -n 3` | 158 passed |
| The exact command of the hook, by hand in this copy | allowed, blocked and recorded as expected |
| format, lint, types, private, licenses | passed |

### Not proven

- A real feedback-manager in a trusted folder, with its records. No agent was started for this.
- A record shows that the guard let a call pass, not that the agent read the whole file.
- The check comes after the reading. The scripts refuse the reply, they do not prevent the run.

### Changes needed from others

- owner: trust the folder once, before the first round.
- main session: think about a second hook in `.claude/settings.json`. According to the documentation,
  hooks there also run in a folder that is not trusted, so they could stop the agent before it reads. The
  guard would then need a way to let other agents pass.
- main session: the label "approved" for agents is a question to the owner, not a change on request.

## 2027-01-01: Findings of the security review and the code review

- Model it says it is running on: Opus 5.6 (`claude-opus-5-6`)
- Started from: `5ef5c6b`

### What changed

| Finding | Now |
| --- | --- |
| Private data in texts of agents | `check` and `act` search the texts as the agents wrote them, and again as they become public, with the patterns of `scripts/check_private.py`. A hit stops the round before the first change |
| product-decider without limits | It has the same guard with its own rules: files that Git tracks, folders with nothing else in them, and `checked.json`. `act` refuses decisions without its records |
| One start of an agent | A refused reply is removed together with its records, so every start needs its own |
| Protected areas | `feedback/protected.py` compares the changed files with a fixed list, before the pull request and before the merge |
| Private-data check | More kinds of keys, paths and addresses, UTF-16, hidden text in pictures, and files that were deleted later. On GitHub it reads the commits of the pull request. It takes 3 seconds instead of 10 |
| Approved questions | `feedback/approved.py` prints the text only if it is the one that a round wrote. Comments are never read |
| Slow cleaning | The tags are searched once, and long texts are cut first |
| Spam with a failed step | It is locked first and closed after that. It is listed as soon as something was done to it |
| Stop in the middle | The log entry is written before the first change and kept up to date. It says what was finished |
| Forgotten fixes | `collect` lists open issues with `fix-planned`. They count toward the three fixes of a round |
| Approved work in a quiet round | The round ends only if no approved question and no planned fix is open |
| Ideas for the roadmap | `act` writes the checked summary into ROADMAP.md before the answer goes out |
| Unsure spam without a group | It counts as unclear and does not stop the round |
| Short messages | Two letters are enough, in any writing. So are digits |

### Decisions to know

- "Close last" for spam means: after locking. Only the label `handled` comes later, because an open issue
  with that label would not be read again.
- The list of protected files is longer than asked: also the settings in `web/`, `SECURITY.md`,
  `conftest.py`, `.gitignore` and `.gitattributes`. A new line that may turn a test off stops too.
- Every email address counts as private, apart from noreply addresses and made-up domains.
- Two made-up values in `feedback/service/test/suite.ts` are allowed by their code, with a reason.

### Tests

| What | Result |
| --- | --- |
| `uv run pytest tests/feedback -q -n 3` | 307 passed |
| 13 fixes taken out one at a time | a test failed each time |
| `scripts/check_private.py` over every branch and its whole history | nothing found |
| The hook of product-decider, started by hand | allowed and blocked as expected |
| format, lint, types, private, licenses | passed |

### Not proven

- Both agents with their guards in a trusted folder. No agent was started for this.
- The check of the commits on GitHub itself. It was tested with the same kind of merge commit.
- Fixes that come only from anonymous messages have no issue. `collect` can't list them, so the skill
  looks for them in the log.
- The full test suite was not run.

## 2027-01-01: Leftovers of the second security review

- Model it says it is running on: Opus 5.6 (`claude-opus-5-6`)
- Started from: `cbac53a`

### What changed

- **Files that a fix may change**: `feedback/protected.py` now names the few open places and stops for
  everything else, also for every new file in the main folder. Open are the shape code without the load
  areas and the result rows, the example parts, most of the interface, new tests, README, ARCHITECTURE,
  CHANGELOG, ROADMAP, the log, reports and built files.
- In open code and documents, a changed line about warnings, strength, safety, prices, keys or feedback
  is for the owner too.
- The script runs only when Python ignores the folder and all installed packages. The skill has the
  exact command.
- Built files need a change in `web/src/`. The skill says that `scripts/check.py` has to confirm them.
- Changed comparison pictures of the interface do not stop a fix, because almost every fix there changes
  them. The script lists them, and a reviewer compares them.
- **Private-data check**: it also reads tags, names of files, branches and authors, zip, 3MF, gz, bz2 and
  xz files, and refuses `.dev.vars`. Archives are opened only in memory, up to 100 MB and three levels.
  One that can't be opened is refused.
- Passwords with 8 to 19 characters are found in quotes, with a letter and a digit. There was no false
  alarm in the repo and its history.
- **Texts of agents** are searched in every form on their way through the cleaning.
- `scripts/check.py --help` prints the help and runs nothing.

### Tests

| What | Result |
| --- | --- |
| `uv run pytest tests/feedback -q -n 2` | 438 passed |
| 12 of the fixes taken out one at a time | a test failed each time |
| format, lint, types, private | passed |
| `check_private.py --history`, and all branches with their whole history | nothing found |

### Not proven, and limits

- Tags are checked only on this computer, before a push. GitHub checks the commits of a pull request.
- Short passwords without quotes or without a digit are not found.
- Text inside PDF files and fonts is not unpacked.
- The word list is a help for reviewers, not a proof. A line can change a warning without naming it.
- The full test suite was not run.

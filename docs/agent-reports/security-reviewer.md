# security-reviewer

Read-only. The main session saves these reports in a shorter form.

## 2027-01-01: first security review

- **Model:** Opus 5.6 (`claude-opus-5-6`), xhigh effort
- **Reviewed commit:** `e0b5e2a`, without the instructions to the AI and its repair code, which were still changing
- **Result:** no blocker, 1 high, 4 medium, 7 low. No real key and no private data in files, pictures or history.

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| 1 | high | A key stored for one OpenAI-compatible service was sent to another address when only the address was changed | fixed in `8a73da8`: a key is stored with its address and used nowhere else |
| 2 | medium | Texts of the feedback agents went into public issues without a check for private data | fixed in `6a2d736`: raw texts are searched, and product-decider can read only files that Git tracks |
| 3 | medium | The protected areas of a feedback fix were protected only by words | fixed in `6a2d736`: a script compares the changed files with a fixed list |
| 4 | medium | The check for private data missed many forms of keys, paths and addresses | fixed in `6a2d736`, and GitHub checks the commits of a pull request too |
| 5 | medium | The key for Anthropic followed the variable `ANTHROPIC_BASE_URL` | fixed in `8a73da8`: the address is fixed |
| 6 | low | A request without a length could get past the size limit | fixed in `8a73da8` |
| 7 | low | The deny rules for `.env` files cover only the main folder | open, for the owner: agents don't change permission settings |
| 8 | low | Strangers can comment on an approved question | fixed in `6a2d736` |
| 9 | low | Cleaning one hostile message took 1.6 seconds | fixed in `6a2d736` |
| 10 | low | A slider called `feature` or `note` broke the exported script | fixed in `8a73da8` |
| 11 | low | An endless number as printer size could reset the settings | fixed in `8a73da8` |
| 12 | low | A key with a foreign letter in the variable gave only a general message | fixed in `8a73da8`: such a key is not used |

Checked and found good: exported script and HTML report with hostile texts, the formula reader with
about 30,000 random formulas, file names, worker limits, the local server against other websites,
keys in logs and answers, the guard of feedback-manager, the anonymous service, the workflow, and the
dependencies. Pillow has one known problem in a part that this project does not use.

What remains when everything works as written:

- A stranger can influence summaries and decisions with a believable false report.
- The label `approved` proves only that the login of the owner set it.
- Somebody who solves the bot check can fill the 200 messages a day.

Not checked: a feedback round with real agents, the live anonymous service, macOS and Linux.

## 2027-01-01: second security review

- **Model:** Opus 5.6 (`claude-opus-5-6`), xhigh effort
- **Reviewed commit:** `75efa15`, now with the instructions to the AI and its repair code
- **Result:** no blocker, 1 high, 4 medium, 7 low. Of the first review, 1, 5, 6 and 8 to 12 are closed.
- This section was published after the gaps were closed. The last column is what the third review found.

| # | Severity | Finding | State in the third review |
| --- | --- | --- | --- |
| 1 | high | The load row repeated words from the recipe instead of the load that was checked | closed: it always shows the checked number |
| 2 | medium | An answer of the AI could change a locked load without a word about it | closed for all cases found. Every change is named. Two small rests, see below |
| 3 | medium | One "yes" to a small cost allowed a much larger one | closed: a yes covers at most twice the amount shown. One small rest |
| 4 | medium | A small file with a very large pattern stopped the server at the next message | closed |
| 5 | medium | The list of files that only the owner may change had gaps | closed: now only named places are open. One small rest |
| 6 | low | Names in an opened file reached the AI without being marked as data | closed |
| 7 | low | A broken AI server could fill the memory | closed |
| 8 | low | Dates and other odd numbers in a text stopped the chat, and very many numbers made it slow | closed |
| 9 | low | Cloud models of Ollama worked through the setting "Another service" | closed |
| 10 | low | Gaps in the check for private data | closed |
| 11 | low | One form of a private path passed the check of the feedback texts | closed |
| 12 | low | A key of an earlier address could not be removed in the settings | closed |

## 2027-01-01: third security review

- **Model:** Opus 5.6 (`claude-opus-5-6`), xhigh effort
- **Reviewed commit:** `1b6c327`
- **Result:** no open blocker, high or medium finding. Six new low ones.

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| N1 | low | A request to Anthropic that runs out of time is repeated, and each try may cost the allowed amount | fixed in `62c2d61`, see the fourth review |
| N2 | low | One text rule is slow for a very long message of one repeated word | fixed in `62c2d61`, see the fourth review |
| N3 | low | A feedback fix could have changed the question about costs without the owner | fixed in `1bbc5d7` |
| N4 | low | The sentence about a changed shape comes from the AI and can leave something out | fixed in `62c2d61`, see the fourth review |
| N5 | low | A locked load can change when a message names another weight. The message and the table show it | fixed in `62c2d61`, see the fourth review |
| N6 | low | The report repeated promises from the summary of an opened file | fixed in `1bbc5d7` |

Checked and found good: keys go only to their own address, an answer stops when the browser leaves,
worker limits with 100 pockets, and none of 101 text patterns is slow on cleaned text.

What remains: names written with spaces or look-alike letters pass the automatic check of feedback
texts, so the rule for feedback-manager stays the main protection. The deny rules for `.env` files in
other folders are for the owner.

Not checked: a real paid service, the interface in a browser, macOS and Linux, the live feedback service.

## 2027-01-01: fourth review, the new way to make unfamiliar parts

- **Model:** Opus 5.6 (`claude-opus-5-6`), xhigh effort
- **Reviewed commit:** `e946d11`
- **Result:** no blocker and no high finding. One medium finding must be fixed before the merge.

Earlier findings: N1 to N4 are fixed, N5 and N6 in part.

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| S1 | medium | A plan can loop forever, when the AI gives a piece the same name as one that our code adds | fixed in `b2999dd`, see the fifth review |
| S2 | low | Some plans end in a program error, without a second try | fixed in `b2999dd`, see the fifth review |
| S3 | low | Thousands of digits in a description keep the server busy for seconds | fixed in `b2999dd`, see the fifth review |
| S4 | low | The name of a part is the AI's own text, for example a web address or a promise | fixed in `b2999dd`, see the fifth review |
| N5 | low | "Max weight 200 g" can change a locked load | fixed in `b2999dd`, see the fifth review |
| N6 | low | The report repeats promises from an opened file, such as "Tested for 500 kg" | fixed: the report always uses our own sentence, with a test |

Checked and good: nothing from a description, plan or file is executed, the report escapes everything,
the cost limits hold, and the largest normal plans take at most 0.4 seconds. 370 related tests pass.

Not checked: a real AI model, the held-back descriptions, and very many copies under full load.

## 2027-01-01: fifth review, before the merge of Milestone 1

- **Model:** Opus 5.6 (`claude-opus-5-6`), xhigh effort
- **Reviewed commit:** `c0b9001`
- **Result:** no blocker, high or medium finding is open. From the security side, nothing stands against
  the merge.

Earlier findings: S1 (endless loop), S2 and S3 are fixed. S4, N5 and N6 are fixed in part, and the rest is
low. 12,157 random plans that reuse the fixed names of our code all end within 0.21 seconds.

| # | Severity | What remains or is new | State |
| --- | --- | --- | --- |
| N5 | low | "Reduce the weight to 200 g" can still change a locked load, when the AI misreads it. The answer names the new load | fixed in part, see the next review |
| S4 | low | Names such as "All checks passed bracket" still open our sentence | fixed in part, see the next review |
| N6 | low | The report repeats the name and the assumptions of a recipe. Today no file from others can be opened | in the roadmap |
| T1 | low | Two kinds of answers of the AI are shown word for word, and the architecture page said otherwise | fixed in part, see the next review |
| T2 | low | The search for a repair counts tries, not seconds, and can take minutes | fixed: no new try after 30 seconds |
| T3 | low | Three very long messages in a row block the server for up to 2.5 seconds | fixed: 4,000 characters in all |

Checked and good: no data is executed, 447 text patterns with 4,000 hostile characters, all loops in the AI
part, the workflow (least rights, no secrets, pinned actions), the lock files, licenses, and no private data in
the new files and pictures.

Not checked: a real AI or paid service, macOS and Linux, the live feedback service, and new security notices
for dependencies.

## 2027-01-01: confirming review of these fixes

- **Model:** Opus 5.6 (`claude-opus-5-6`), xhigh effort
- **Reviewed commit:** `ceec3cf`, compared with `c0b9001`
- **Result:** no blocker, high or medium finding is open. T2 and T3 are fixed.

| # | Severity | What remained | State |
| --- | --- | --- | --- |
| N5 | low | "Not heavier than 200 g" or "target weight 200 g" still changes a locked load of 5 kg. The answer names it | fixed for these sentences, see the next review |
| S4 | low | Names such as "Requirements met plate", "500 kg bracket" or letters of another alphabet. "DIN rail clip" loses its name | fixed in part, see the next review |
| T1 | low | The words of the AI can still hold an address, a request for a key, or "PartWhisper has tested this part". Its questions before a part is made were not mentioned | fixed in part, see the next review |
| U1 | low | A load can be lost without a word: "a bracket for my tool holder. The holder weighs 5 kg" | fixed: a weight is either the load, or a question, or named in the answer |
| U2 | low | A text that repeats "through both arms" takes one second | fixed: it stops after 20 places |

## 2027-01-01: second confirming review

- **Model:** Opus 5.6 (`claude-opus-5-6`), xhigh effort
- **Reviewed commit:** `026db1e`, compared with `ceec3cf`
- **Result:** no blocker or high finding is open. One new medium one, which should be fixed before the merge.

U1 and U2 are fixed: in 60,000 random sentences no load was lost without a word. N5, S4 and T1 were fixed
only in part.

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| V1 | medium | One very long word before a weight can freeze the whole program | fixed: nothing is tried twice. 4,000 letters take 0.002 seconds |
| V2 | low | The sentence about an added or removed feature was checked less strictly than other words of the AI | fixed for this sentence, see W1 |
| V3 | low | An address before a full stop, "your OpenAI key" and "tests passed" were not noticed | fixed for the reported texts. A word list is never complete |
| V4 | low | Tested designs and labels of sliders could carry a promise in their name | fixed for names and for labels that the AI writes, see W1 |
| V5 | low | Texts were shortened before signs were normalised, which can make them longer | fixed: shortened afterwards |
| V6 | low | A text with 1,000 weights takes 1.4 seconds | fixed: about half the time |
| N5 | low | "It holds fine, use 200 g of plastic" still changed a locked load | fixed for the reported sentences. In others the answer names the new load |

Checked and good: private data, hidden characters, huge numbers, and 51 new text patterns with 4,000
hostile characters. Not checked: a real AI or paid service, the page in a browser, macOS and Linux.

## 2027-01-02: third confirming review

- **Model:** Opus 5.6 (`claude-opus-5-6`), xhigh effort
- **Reviewed commit:** `71d41d9`, compared with `026db1e`
- **Result:** no blocker, high or medium finding is open. From the security side, nothing stands against
  the merge.

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| W1 | low | Names of missing sizes, of pieces and of things to check yourself reach the user without the filter | fixed for the reported texts, see the next review |
| W2 | low | In a change, a second weight is not mentioned when another one equals the load | fixed |

Measured: one very long word takes 0.001 seconds, and no text of 4,000 characters stops the server for more
than about one second. In 40,000 random changes every changed load was named, and in about 70,000 random texts
no load was lost.

Not checked: a real AI or paid service, the page in a browser, macOS and Linux, and new security notices for
dependencies.

## 2027-01-02: last confirming review before the merge

- **Model:** Opus 5.6 (`claude-opus-5-6`)
- **Reviewed commit:** `0471783`, compared with `71d41d9`
- **Result:** no blocker, high or medium finding is open. From the security side, nothing stands against
  the merge.

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| X1 | low | Two harmless words can promise something together, such as "tests passed" in a name | fixed: what is left is checked once more |
| X2 | low | Names and labels can ask for a key, and two notes name pieces without the filter | fixed |

Checked: four kinds of hidden texts in all text fields of the AI, 11 new text patterns, 45 hostile chats,
25,000 random changes and about 40,000 random texts for new parts. No load was lost or changed without a
word. Not checked: a real AI or paid service, the page in a browser, macOS and Linux.

## 2027-01-02: review of the last text rules and the bracket designs

- **Model:** Opus 5.6 (`claude-opus-5-6`)
- **Reviewed commits:** `ff9e39a` and `550245d`, compared with `0471783`
- **Result:** from the security side nothing stands against the merge. The broken test file (see the code
  review) had to be fixed first.

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| Y2 | low | With underscores instead of spaces, a name can still ask for a key or promise something | fixed |
| Y3 | low | "Twelve and a half kg" is passed over without a word when the AI passes over it too | fixed for "and a half", other spellings are in the roadmap |
| Y4 | low | The thickness of a shelf bracket has no limits | fixed |
| Y5 | low | A negative length stops the answer with a general error | fixed for the shelf bracket |

Checked: 11 patterns with texts of 4,000 characters, 52 hostile chats through both brackets, about 89,000
random texts, and every frame of the animation. No private data was found. Not checked: a real AI, the page,
macOS and Linux.

## 2027-01-02: confirming review of the bracket fixes

- **Model:** Opus 5.6 (`claude-opus-5-6`)
- **Reviewed commit:** `d4a2d32`, compared with `550245d`
- **Result:** nothing stands against the merge from the security side. No blocker, high or medium finding is
  open.

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| Z1 | low | Loads in rare spellings, such as "2½ kg" or "3 stone", are passed over without a word when the AI misses them too | roadmap |
| Z2 | low | The answer can say "You named no load" although the user named one | next pull request |
| Z3 | low | "A hook that holds 99999999 kg" can end in a general error message | roadmap |

Checked: 424 chats and about 50 spellings of a load through the new brackets, 1,155 odd sizes, and the new
patterns with texts of 4,000 characters (12 ms at most). Not checked: a real AI, the page, macOS and Linux.

## 2027-01-02: last look before the merge of Milestone 1

- **Model:** Opus 5.6 (`claude-opus-5-6`)
- **Reviewed commit:** `dea590a`, compared with `d4a2d32`
- **Result:** nothing stands against the merge. No private data, paths, keys, hidden characters or harmful
  links in the documents and the two result files.

## 2027-01-02: type check on Linux

- **Model:** Opus 5.6 (`claude-opus-5-6`)
- **Reviewed commit:** `86e2def`, compared with `dea590a`
- **Result:** nothing stands against the merge. The memory limit of the workers on Windows works as before,
  also in the error case. The checks that GitHub runs are the same, and no private data was found.

## 2027-01-02: roadmap tasks

- **Model:** Opus 5.6 (`claude-opus-5-6`)
- **Reviewed commit:** `f5ba940`, compared with `dea590a`
- **Result:** no blocker and no high finding. 1 medium and 4 low findings.

| # | Severity | Finding | State |
| --- | --- | --- | --- |
| M1 | medium | A short text with the same sentence many times keeps the translation busy for minutes, and a report then freezes the server | fixed |
| L1 | low | A hidden direction mark in a name or label turns sizes around | fixed |
| L2 | low | The PDF drawing gets slow with many sizes, and the sliders wait for it | fixed in the drawing (`943171e`) |
| L3 | low | A 3MF export starts its own full check | fixed |
| L4 | low | Text in a part file can look like a result of ours and is translated like one | fixed in the report. A label in the page can still look like a result |

Checked: 14 hostile ids, 7 wrong origins, 15 damaged files and 1,500 files for the saved parts; 6,000 names
in 3MF and PDF; HTML in every text of page and report; built files, dependencies and private data. Not
checked: a real AI, real slicers and PDF programs, macOS and Linux.

## 2027-01-02: confirmation of the roadmap tasks, at `7caea59`

- **Model:** Opus 5.6 (`claude-opus-5-6`)
- **Goal:** check that the findings at `f5ba940` are fixed, and look at what is new since then.
- **Result:** no blocker and no high finding. One new medium finding, and a rest of a low one.
- **Earlier findings:** M1 (slow translation), L1 and L3 are fixed. A text that took 142 seconds now takes
  0.007, and the slowest of 52,048 random texts took 0.064. L2 was not part of this commit.
- **Private data:** nothing in the lines, messages, authors and pictures of the 10 commits. The built app
  and gallery are identical to a new build.
- **Tests:** 144 tests in four files, all passed, and own hostile texts.

| # | Severity | Place | Finding | State |
| --- | --- | --- | --- | --- |
| K1 | medium | `web/src/ui/SettingsDialog.tsx` | With two windows open, a key that was typed for one AI service could be stored for another one | fixed, with a test |
| L4, rest | low | `src/part_whisper/server/opened.py` | When nothing of a description was left, the name took its place, and a name can look like a result | fixed, a fixed sentence is used |
| L4, rest | low | `src/part_whisper/server/app.py` | The page translates a name that looks like a result of ours | stays: the same name can be read in English too, and it stands where the name of a part stands. The report does not translate it |
| Note | | README.md | The browser remembers names that the user typed | now in the privacy part of the README |

## 2027-01-02: last review of the roadmap tasks, at `522c0bb`

- **Model:** Opus 5.6 (`claude-opus-5-6`)
- **Result:** may be merged from the security side. No blocker, high or medium finding is open.
- **K1:** fixed. The four steps were repeated in the real page, with a stand-in for the key store. The key
  field is emptied, and no key is sent.
- **L2:** fixed. A plate with 100 holes and 60 sizes takes 4.3 seconds instead of 33.5. A part with 600 holes
  takes 16 seconds, most of it for measuring.
- **L4:** the description is fixed. That the page translates a name which looks like a result stays on
  purpose, and the reviewer agrees.
- **Patterns:** the slowest of 6,908 hostile texts took 0.18 seconds.
- **Private data:** none in the lines, messages and authors. The built app and gallery are identical to a new
  build. Dependencies, workflow and agent files are unchanged.
- **Tests:** 241 tests from a copy of the commit, all passed.

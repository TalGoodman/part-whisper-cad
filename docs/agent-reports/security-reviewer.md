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

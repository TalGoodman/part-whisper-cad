# PartWhisper: summary

## Done

**Milestone 1** is in `main`, and the gallery is online: https://talgoodman.github.io/part-whisper-cad/gallery/

- You describe a part in plain words and get a 3D model with sliders, checks and exports.
- 12 example parts work without any AI. An inspector without access to the code checked all of them.
- The strength and print checks match textbook formulas. "Make it lighter" searches for a version that
  still passes.
- Installed from GitHub in a fresh folder on Windows, as the README says: it starts and works.
- Code and security reviews are done. No blocker or serious finding is open.
- The license is Apache-2.0, the same as CadQuery.

**How good the AI is**

- 145 tasks, mostly usual parts: free `qwen3.5:9b` 143 right (138 to 143 in six runs), free
  `granite4.2:8b` 121 (113 to 121). The goal was 80%.
- 10 unusual parts, judged without knowing the model: free local AI 1 right, Haiku 6, Sonnet 10, Opus 10.
  The Claude models were played by agents, so nothing was paid.
- Wall brackets and shelf brackets come from our own tested design, because the free AI often drew them
  wrong.

**The eight roadmap tasks (R1 to R8)** are built and reviewed

- A warning when a part could fall over while printing.
- Export as 3MF for 3D printing and as a PDF drawing with dimensions.
- A picture and a tested recipe for every feature.
- A page that explains the strength check, and a guide for people who never used a CAD program.
- A library of saved parts.
- The interface in Hebrew and German.

## In progress

- The roadmap tasks go into `main` with the second pull request.

## Next

- Start the anonymous feedback form. This needs your Cloudflare sign-in.
- Create the schedule for the feedback rounds (Sunday and Wednesday evening).

## Known limits

- The free local AI gets most unusual parts wrong. A stronger model with your own key helps. The app and
  the README say so.
- Paid AI services are only tested with prepared answers.
- The app is only tried on Windows. On Linux, only the automatic tests run, on GitHub. macOS is untested.
- No real slicer has opened the 3MF files yet, and no part has been printed and loaded.
- The Hebrew and German texts were written by an AI. A native speaker should read them.

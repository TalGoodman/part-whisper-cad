# Changelog

All notable changes to this project are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - not released yet

### Added

- A local web app, started with `uv run --no-dev part-whisper`.
- 12 example parts that work without any AI, and a recorded chat for the wall bracket.
- A new part from a description in plain words, and changes by chat, with a local model (Ollama), the
  Claude API or an OpenAI-compatible service. The paid services were tested only with prepared
  answers.
- A slider for every size, with the source of each value, and undo.
- 3D views with dimensions, stress, bending, print direction, a cut-open view and before and after.
- A table that compares what was asked for with what was measured.
- A stress check with a verdict, a print check, and a search for a lighter version. Both checks are a
  first estimate for hobby parts.
- Export to 3MF in the checked print direction, STL, STEP and a CadQuery script, and a one-page HTML
  report.
- A PDF drawing: one page with three views, the measured slider sizes and a title block.
- A library of saved parts on this computer.
- A warning for parts that could fall over while printing.
- The interface and the report in German and Hebrew. Hebrew runs from right to left.
- A "Send feedback" button that opens a prefilled form on GitHub.
- An evaluation set for AI models, in `evals/`.
- A [guide for beginners](docs/GUIDE.md), for people who have never used a CAD program.

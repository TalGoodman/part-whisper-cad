# PartWhisper

Describe a mechanical part in plain words, then adjust it with sliders, check it and export it for 3D printing.

Developed with Claude (Claude Code).

> **Status: in development.** There is nothing to run yet. The first version is being built on the branch `milestone-1`.

## What the first version will do

- Turn a description such as "a wall bracket holding 5 kg, with two M4 screw holes, 3D-printable without supports" into a parametric 3D model.
- Give every dimension a slider. Moving a slider rebuilds the part without any AI.
- Measure the finished part and compare it with what you asked for.
- Run a basic stress check and a 3D-print check, and list what was not checked.
- Export to STEP, STL and a CadQuery script.

It will run on your own computer. You can use a free local AI model, your own API key, or the example parts without any AI.

The stress check will be a rough guide. It can't prove that a part is strong enough for real use.

## How it is built

The full instructions for the coding agents are in [docs/BUILD_PROMPT.md](docs/BUILD_PROMPT.md).

## License

[Apache License 2.0](LICENSE). PartWhisper is built on [CadQuery](https://github.com/CadQuery/cadquery) and [Open CASCADE](https://dev.opencascade.org/).

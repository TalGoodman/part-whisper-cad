# Decisions

Decisions made after the build prompt. Newest at the bottom.

## Made by the owner with the plan, 2027-01-01

- Ollama is installed on the development laptop, with `qwen3.5:9b` and `granite4.2:8b`.
- Commits use the GitHub noreply address, in this project only.
- The built front end is stored in the repo. The GitHub check confirms that it matches the source.
- "Borderline" starts at two thirds of the full safety factor: 2 to 3 for printed plastic, 1.33 to 2
  for metal. Below that the result is "Likely too weak".
- All eight roadmap tasks R1 to R8 follow after Milestone 1.

## Made by the main session

- **Parameters are a list, not a table by name** (2027-01-01). The plan showed them by name. AI
  providers can't limit free names in structured output, and a list also keeps the slider order.
- **Parameter values are plain numbers, only features use formulas** (2027-01-01). Endless references
  are then impossible.
- **No rules that allow commands in `.claude/settings.json`** (2027-01-01). The build prompt suggests
  them to save permission prompts. Agents should not loosen their own permissions, so the file only
  holds limits: models, effort, no force-push and no reading of `.env`. The owner can add allow
  rules.
- **Strength and printing are checked in one step** (2027-01-01). They share the print direction, and
  section 5.3 asks to choose it with both checks together.
- **Holes up to 8 mm and bridges up to 10 mm count as printable without supports** (2027-01-01). The
  build prompt names about 8 mm for holes, and both values have sources. The most careful sources say
  5 mm for both. Users can change both values, and docs/ENGINEERING.md names all sources.
- **Two sources disagree on the heads of M3 and M5 pan head screws** (2027-01-01). Room is made for the
  larger head, and a hole is judged as too large by the smaller one.
- **The app asks before a message that costs more than $0.15** (2027-01-01). A new part costs about
  $0.11 with Opus 5.6 and $0.055 with Sonnet 5.6, estimated with the prices of that day. A lower limit
  would ask for almost every new part. Users can change it, and can enter the price of a model that
  PartWhisper does not know.
- **Example parts must work in real life, not only meet their numbers** (2027-01-01). The inspector found
  two parts that met every row but could not be used. `tests/geometry/test_use.py` now tries the
  pegboard hook with a board and the phone stand with a phone and a plug.
- **A wish can name a slider instead of a number** (2027-01-01). For a part that must fit something, such
  as a 25 mm pipe, the goal then follows the slider.
- **A feedback round stops when its guard did not run** (2027-01-01). Claude Code skips the guard of an
  agent without a message when the folder is not trusted. The guard now leaves a record, and without it
  no reply is used.
- **Ten of the thirty evaluation descriptions were held back** (2027-01-01). They are in
  `evals/cases/held_back.json`. Their rules were written before any model had seen them.
- **Buckling counts in the stress check** (2027-01-01). Thin webs can buckle long before they break. The
  shown safety factor is the lower one of strength and buckling.
- **The model list works from the project file** (2027-01-01). Tested with a list that held only
  haiku: a request for sonnet was not followed. The session ran on the account's default model
  instead, without a message. Agent reports therefore name the model that ran.
- **The license is Apache-2.0, confirmed by the owner** (2027-01-01). CadQuery uses the same one, no
  package that we use asks for another, and it covers patents and limits liability. Open CASCADE and
  Netgen are LGPL, which fits because users install them unchanged. A ready-made installer would contain
  them, so their rules have to be checked before one is offered.
- **The table and the report name the load that was calculated** (2027-01-01), never the words of the
  user, because those can hold another number, also in a file from somebody else.
- **An opening that another feature cuts into a plain hole is no fault** (2027-01-01), such as the mouth
  of a clip. A screw hole with an open side is still reported.
- **A feedback fix may change only a short list of places without the owner** (2027-01-01). A script
  compares the files with this list and stops for everything else.
- **The app says when several places share one load** (2027-01-01). For three hooks in a row, the load is
  divided by three. The verdict stays the same, and the text names what each one carries.
- **A result counts as uncertain when a part of the check is missing** (2027-01-01): only one calculation
  was possible, two did not agree, or buckling could not be calculated. The reason is always shown.
- **A worker that keeps more than a third of its memory is replaced** (2027-01-01). A solver that fails
  does not give its memory back, and the next part could then get another result.
- **A model on the own computer names pieces, and our code places them** (2027-01-01). A small model is
  bad at coordinates. This helps with the kinds of parts that it was tuned on. For new kinds, 1 of 10
  parts was right before and after.
- **AI services get the full list of features instead** (2027-01-01). In a trial, a Claude agent answered
  the same ten descriptions in both ways, in place of the paid service. With the features all ten parts
  looked right, with the pieces about seven. So the small local model is the limit, not the method.
- **The app says when it has no tested design for a part** (2027-01-01), with the advice to look at it from
  all sides. Most parts that the local model got wrong had passed all automatic checks.
- **Sonnet 5.6 is the recommended Claude model** (2027-01-01). In a blind inspection of ten new parts it
  made as many right as Opus 5.6 (10 of 10), for half the price. Haiku 5.5 made 6, the local AI 1. The
  Claude models were played by agents, because no paid service may be called. Users can choose another
  model in the settings, which now also say that the free AI is often wrong with unusual parts.
- **Wall brackets and shelf brackets come from our own design** (2027-01-02). The local model often drew a
  post on a plate instead, and the automatic checks did not notice. The thickness follows the load. In all
  tested sizes up to 20 kg on the wall and 30 kg under a shelf, the strength check said "Looks OK". The
  design is used only when every word of the sentence is known. Any other wish goes to the AI, because our
  design would leave it out.
- **Names stay as they were typed** (2027-01-02). Promises are cut out of the description and the
  assumptions of a part file, because only the checks may say how strong a part is. The name is left
  alone: "Strong hook" must not come back as "Hook".
- **A lighter version must not fall over** (2027-01-02). "Make it lighter" refuses a version that could
  fall over while it is printed, when the part before did not.

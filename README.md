# PartWhisper

![A sentence becomes a wall bracket: the slider changes its width, the checks run again, and the menu
shows the export files](docs/visual/partwhisper.webp)

Describe a mechanical part in plain words, then adjust it with sliders, check it and export it for 3D
printing.

Developed with Claude (Claude Code).

New to this? Start with the [guide for beginners](docs/GUIDE.md).

| Wall bracket | Phone stand | Electronics box |
| --- | --- | --- |
| <img src="docs/visual/pictures/wall_bracket-main.webp" alt="Wall bracket" width="260"> | <img src="docs/visual/pictures/phone_stand-main.webp" alt="Phone stand" width="260"> | <img src="docs/visual/pictures/electronics_box-main.webp" alt="Electronics box" width="260"> |
| **Pipe clamp** | **Knob** | **Hook** |
| <img src="docs/visual/pictures/pipe_clamp-main.webp" alt="Pipe clamp" width="260"> | <img src="docs/visual/pictures/knob-main.webp" alt="Knob" width="260"> | <img src="docs/visual/pictures/hook-main.webp" alt="Hook" width="260"> |

These are example parts that come with PartWhisper. [See all of them with sizes, stress and print
direction](docs/visual/REPORT.md), or [turn them around in the online
gallery](https://talgoodman.github.io/part-whisper-cad/gallery/).

PartWhisper runs on your own computer and you use it in your web browser. You do not need to know CAD
(computer-aided design, the software that engineers use to draw parts).

> **The checks are a first estimate for hobby parts.** They can't prove that a part is strong enough
> for real use. Read [what is not checked](#how-to-read-the-checks) before you rely on a part.

## What it can and cannot do

### It can

- Open 12 example parts, with no AI and no account.
- Turn a description such as "a wall bracket holding 5 kg, with two M4 screw holes, 3D-printable
  without supports" into a 3D model. This needs an AI, see [Set up an AI](#set-up-an-ai-optional).
  If something important is missing, it asks at most two multiple-choice questions.
- Give every size a slider, and list what it assumed. Moving a slider rebuilds the part without any
  AI.
- Measure the finished part and compare it with what you asked for.
- Run a basic stress check (would it hold the load?) and a 3D-print check (would it print?).
- Search for a lighter version that still passes both checks. This works without an AI.
- Change the part by chat, for example "make it 80 mm wide" or "add a fillet" (a rounded edge). This
  needs an AI. You can undo every change.
- Save the part as a file: 3MF (for 3D printing, already lying in the checked print direction), STL
  (for older printing programs), STEP (the exact shape, for CAD programs and workshops), a PDF drawing
  (one page to print, with three views and the sizes) or a CadQuery script (a Python file that builds
  the same part). It can also save a one-page report with pictures and check results.
- Save your parts on this computer, find them again and open them later, also without an AI.
- Speak English, German or Hebrew. Choose the language in the settings. Files for CAD programs and
  printers and the PDF drawing stay in English, and so do most names that the AI gives to a new part.

### It cannot

- Make parts of more than one piece (assemblies). It makes one solid part at a time.
- Make real screw threads, gear teeth, figures and other free shapes, or flat patterns for bent sheet
  metal.
- Open or change existing CAD files, also not the ones it exported.
- Run online. There is no hosted version and there are no accounts.

## Install and start

You need two free programs: [Git](https://git-scm.com/downloads) (it downloads the project) and
[uv](https://docs.astral.sh/uv/getting-started/installation/) (it installs Python and everything
else that PartWhisper needs). You do not need Node.js or a CAD program.

Type the commands into a terminal (on Windows: press the Windows key, type "PowerShell", press
Enter).

### Windows

If Git or uv is missing, install them, then close the terminal and open a new one:

```powershell
winget install --id Git.Git -e
winget install --id astral-sh.uv -e
```

Download PartWhisper and start it:

```powershell
git clone https://github.com/TalGoodman/part-whisper-cad.git
cd part-whisper-cad
uv run --no-dev part-whisper
```

### macOS (not tested)

Only for a Mac with an Apple chip (M1 or newer). Some packages that PartWhisper needs do not exist for
Macs with an Intel chip. Install Git and uv with the two links above. Then run:

```sh
git clone https://github.com/TalGoodman/part-whisper-cad.git
cd part-whisper-cad
uv run --no-dev part-whisper
```

### Linux (not tested)

Only for computers with an Intel or AMD processor (x86-64), so not for a Raspberry Pi. Install Git and
uv with the two links above. Then run:

```sh
git clone https://github.com/TalGoodman/part-whisper-cad.git
cd part-whisper-cad
uv run --no-dev part-whisper
```

The 3D core needs some system libraries that small Linux installs may lack. On Ubuntu:

```sh
sudo apt-get install libgl1 libglu1-mesa libxrender1 libxcursor1 libxft2 libxinerama1
```

### The first start

- The first start downloads and installs everything by itself: about 400 MB to download and about
  1.3 GB on your disk (measured on Windows). If your computer has no Python 3.12, uv downloads that
  too, which adds to these numbers.
- On the test computer the first start took about 1 minute, and later starts about 20 seconds. With a
  slower internet connection the first one takes longer.
- Your browser opens by itself. The terminal shows the address, normally `http://127.0.0.1:8765`.
  Open it yourself if no window appears.
- The wall bracket example appears as soon as the 3D core has loaded.
- To stop PartWhisper, press Ctrl+C in the terminal. To start it again, run
  `uv run --no-dev part-whisper` in the folder `part-whisper-cad`.
- If the port 8765 is taken, PartWhisper picks the next free one. To choose one yourself:
  `uv run --no-dev part-whisper --port 9000`
- To update later: `git pull` in the same folder.

Tested on Windows 11 (64-bit) on a computer that already had Python 3.12. Not tested on macOS and
Linux.

## Set up an AI (optional)

Without an AI you can open the examples, move sliders, run the checks, search for a lighter version
and export. For the wall bracket there is also a recorded chat, clearly marked "Recorded", that shows
how a chat works: press the recorded message below the chat. To describe your own part, choose one of
these.

### Free, on your own computer (Ollama)

[Ollama](https://ollama.com/download) is a free program that runs an AI model on your computer. A
model is the file that holds the AI. Your descriptions stay on your computer. A graphics card with
about 8 GB of memory is recommended.

1. Install Ollama.
2. Download the recommended model (about 6.6 GB):

   ```sh
   ollama pull qwen3.5:9b
   ```

3. In PartWhisper, press **Settings** and choose **On this computer, with Ollama**. Leave the box
   **Model** empty to use the recommended model. Press **Save and test**.

On the test laptop, with an 8 GB graphics card, a usual part such as a bracket or a box took about 5
seconds, and an unusual one 10 to 30 seconds.

The free AI is good with usual parts such as brackets, boxes, hooks and lids. With unusual parts it is
often wrong, see [how well the AI does](#how-well-the-ai-does).

An AI makes mistakes. It can misread your wish or add something you did not ask for. Always read the
table and the assumptions.

PartWhisper uses only models that run on your computer. Ollama also offers "cloud" models that run on
other computers. PartWhisper leaves those out, so that your descriptions stay with you.

### Your own API key (paid)

An API key is a password that lets a program use a paid AI service. The service charges you for every
message.

1. In PartWhisper, press **Settings**.
2. Choose **Claude, with your own key**, or **Another service, with your own key** for any service
   with an OpenAI-compatible address (a common way for programs to talk to AI services). For the
   second, also enter the address. The key is stored for this address and sent nowhere else.
3. Paste your key, press **Save and test**, then **Save**. Leave the box **Model** empty to use the
   recommended Claude model, Sonnet 5.6. By our estimate a new part costs about 0.06 US dollars with it.

The key is kept in the password store of your computer. It is never kept in the browser. The app
shows an estimate of the cost of each message, and asks before a message that would cost more than
your limit (0.15 US dollars unless you change it).

These two ways were not yet tested with a real paid service, only with prepared answers and with
Claude agents in its place.

If your computer has no password store, set the key as an environment variable (a setting of the
terminal) with one of the names in [.env.example](.env.example). To read them from a file, copy
`.env.example` to `.env`, fill in your key and start with:

```sh
uv run --no-dev --env-file .env part-whisper
```

Never share your `.env` file.

## Your first part in five steps

In a small window some buttons show only a picture: the speech bubble is **Send feedback**, the two
small sliders are **Settings** and the sheet of paper is **Report**. **Chat**, **Adjust** and
**Results** are then tabs on the right.

1. **Start** PartWhisper. The wall bracket example opens. Drag the picture to turn it.
2. **Pick your part.** Press the name at the top to choose another example. Or, with an AI: choose
   **New part** in the chat, say what the part does, what it holds and how it is fixed, and press
   **Send**. Answer the questions if it asks any.
3. **Adjust** the sizes with the sliders. Each one says where its value came from: **You said so**
   (the chat will not change it), **Standard** (for example the hole size for a screw) or **Assumed**
   (PartWhisper chose it, check it). Point at a slider to see its size on the part.
4. **Check** the results: **Strength**, **Printing** and **What you asked for**. Open **Results**
   for the details. There you also find **Make it lighter**, if you like. The search can take a
   couple of minutes. **Undo** takes back the last change.
5. **Save and export.** **Save** keeps the part in your list on this computer. For 3D printing, press
   **Export**, choose **3MF** and open the file in a slicer (the program that prepares a file for your
   3D printer). Choose the material and 100% infill there, because the strength check assumes a solid
   print.

Values are in millimeters. If you write sizes in inches to the AI, the app shows inches.

## How to read the checks

The checks run by themselves after each change. While they run, old results are marked as outdated.

### What you asked for, what you got

One row for each thing you asked for, with the value measured on the finished part: **Met**, **Look
at this**, **Not met**, **Could not check** or **Checking**.

### Strength

The app calculates the stress (how hard the material is pulled or squeezed) and how far the part
bends. "Holds 5 kg" means a force of about 49 newtons, straight down, on the outer third of the
surface that carries the load.

[How the stress check works](docs/HOW_THE_STRESS_CHECK_WORKS.md) explains the method in plain words.

The **safety factor** says how many times the load the part could take, in this calculation.

| Result | Printed plastic | Metal |
| --- | --- | --- |
| **Looks OK** | safety factor 3 or more | 2 or more |
| **Borderline** | 2 to 3 | 1.33 to 2 |
| **Likely too weak** | below 2 | below 1.33 |

- **Could not check:** the calculation was not possible, for example because no load is known.
- **Not rated:** PartWhisper does not rate parts that hold people, and parts for vehicles, climbing,
  pressure, lifting equipment or medical use. Ask a qualified engineer.
- **Uncertain:** two calculations with different detail did not agree.
- **Single highest value:** sharp inner corners show high numbers that a finer calculation would only
  make higher. PartWhisper judges the part without the spots right at such edges and shows the
  highest value separately. A fillet often helps.

### What is not checked

"Looks OK" does not mean that the part will hold. The strength check leaves out:

- **Screws, wall anchors and the wall itself.** The calculation holds the whole marked face, but
  screws hold a part only at a few points.
- **Impact**, for example something falling on the part.
- **Repeated loads.** A part can break after many loads that it holds once.
- **Heat.** PLA gets soft from about 55 °C, PETG from about 68 °C, ABS from about 86 °C.
- **Print quality.** The values are for a solid print (100% infill, the share of the inside that is
  filled) with layers that stick together well. A part with less infill is weaker.
- **Slow bending of plastic under a constant load.** It goes on for weeks and months. **PLA with a
  load that stays on it can bend more and more, and may break later**, even when the result says
  "Looks OK". For such a load use PETG or ABS in a thicker shape, or metal.
- **The weight of the part itself.**
- Aging, sunlight, moisture, chemicals and screws that are tightened too much.

Material values are typical values. Your filament can be weaker. No part made with PartWhisper has
been printed and load-tested yet.

### Printing

The app tries six ways to lay the part on the printer and picks one together with the strength check,
because a printed part breaks more easily between two layers. Results: **Prints without supports**,
**Needs supports** (extra material that is printed under overhanging areas and broken off
afterwards), **Thin walls**, **Could fall over** (tall with a small foot), **Too thin to print**,
**Too large for the printer**, **Not printed** (for metal parts) or **Could not check**.

It assumes a common printer: 0.4 mm nozzle, walls of at least 1.2 mm and a print area of
220 x 220 x 250 mm. It also assumes that round holes up to 8 mm and bridges (short spans printed in
the air) up to 10 mm print without supports. Some sources say only 5 mm for both. You can change all
of these in **Settings**.

Every formula, limit and material value, with its source, is in
[docs/ENGINEERING.md](docs/ENGINEERING.md).

## Feedback and privacy

Press **Send feedback** in the app. You see exactly what will be filled in. The button then opens a
form on GitHub in your browser. Your text reaches GitHub when that page opens, and it is published
only when you submit the form there. GitHub is **public** and needs a free account. Your part is added
only if you tick the box.

An anonymous form that needs no GitHub account is built, but not online yet.

Privacy:

- PartWhisper listens only on your own computer (address `127.0.0.1`). Other computers can't reach
  it.
- It has no telemetry (it reports nothing about you or your use).
- Your descriptions leave your computer in two cases only. With a paid AI, what you type in the chat
  and the data of the current part go to that service. And feedback that you choose to send goes to
  GitHub. With Ollama, the chat stays on your computer.
- Settings are kept in a file on your computer, keys in its password store. Saved parts are files next
  to the settings. Your browser also remembers up to 200 names that you gave to parts, so that they are
  not translated.

To report a security problem, see [SECURITY.md](SECURITY.md).

## How well the AI does

Both free AI models got the same 145 tasks: descriptions in English, German and Hebrew, chat changes,
questions, and wishes that the app must refuse. Every part was built and measured.

| | `qwen3.5:9b` | `granite4.2:8b` |
| --- | --- | --- |
| **All tasks** | **143 of 145 (99%)** | **121 of 145 (83%)** |
| All runs, lowest to highest | 138 to 143 | 113 to 121 |
| Usual parts and questions | 101 of 101 | 90 of 101 |
| Less usual parts | 32 of 34 | 22 of 34 |
| Held back: not looked at during development | 10 of 10 | 9 of 10 |
| Typical time for one task | 8 seconds | 9 seconds |

Failed tasks:

- `qwen3.5:9b` (2): `door_hanger`, `flask_ring`
- `granite4.2:8b` (24): `edit_fillet`, `edit_load`, `force_in_newtons`, `knob_in_space`,
  `headphone_hook`, `hose_adapter`, `bag_hook`, `curtain_clip`, `gate_handle`, `shelf_lip`, `saucer`,
  `bookend`, `roll_stand`, `drill_guide`, `funnel`, `spool_post`, `picture_ledge`, `aa_tray`,
  `peg_board`, `flask_ring`, `shelf_divider`, `sponge_holder`, `plate_hole_edges`, `fraction_screws`

Please read these numbers with care:

- Most tasks are usual parts, and PartWhisper was improved with them. Only the ten held-back tasks were
  not used for that. The harder test follows below.
- The automatic checks look at sizes, holes, screws and loads. They can't say whether a part is a good
  idea.
- The result changes with every run, because the AI doesn't always answer in the same way. In six runs
  within two days, with small changes to the app in between, `qwen3.5:9b` passed 138 to 143 tasks. This
  was the best one. `granite4.2:8b` passed 113 to 121 in three runs.
- After this run, the rules for brackets and two small text rules were changed. The six tasks about
  brackets and wall holders were repeated, and all passed. Their new answers are not in the files.
- Measured on a laptop with a graphics card. The tasks are in `evals/cases/`, all answers in
  `evals/results/`. To repeat it: `uv run python -m evals.run --model qwen3.5:9b --build`

### Parts that it has never seen

The tasks above are mostly usual parts, which PartWhisper knows well. For a harder test, ten new
descriptions of less usual parts went to four AI models, with one try each: among them a hand crank, a
wire spool, a holder for a hair dryer and a rack for SD cards. An inspector (an AI agent without access
to the code) then judged the 40 parts from pictures and measured sizes, without knowing which model had
made which part.

| AI model | Right parts |
| --- | --- |
| `qwen3.5:9b`, free, on your computer | **1 of 10** |
| Claude Haiku 5.5 | **6 of 10** |
| Claude Sonnet 5.6 | **10 of 10** |
| Claude Opus 5.6 | **10 of 10** |

In this test the three Claude models were agents that got the exact instructions of the app, not the
paid service itself, where results can differ. All reasons are in the
[report of the inspector](docs/agent-reports/part-inspector.md).

What this means for you: the free AI is fine for usual parts. For anything else, look at the part from
all sides, or use a stronger model with your own key.

## Contribute

See [CONTRIBUTING.md](CONTRIBUTING.md) and the [code of conduct](CODE_OF_CONDUCT.md). Changes are
listed in [CHANGELOG.md](CHANGELOG.md). How the program is built:
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/RECIPE.md](docs/RECIPE.md). Everything a part
can be made of, with pictures: [docs/FEATURES.md](docs/FEATURES.md).

## License

[Apache License 2.0](LICENSE). The licenses of the packages that PartWhisper uses are listed in
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

## Credits

PartWhisper is built on [CadQuery](https://github.com/CadQuery/cadquery) and
[Open CASCADE](https://dev.opencascade.org/).

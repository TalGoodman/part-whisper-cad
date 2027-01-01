# Guide for beginners

This guide is for people who have never used a CAD program. CAD (computer-aided design) means drawing
parts on a computer. You may also be new to 3D printing. That is fine.

Words such as *infill* or *fillet* are explained in the [small dictionary](#small-dictionary) at the
end. In the program, many technical words have a dotted line under them. Point at such a word, or tap
it, to read what it means.

## 1. What you get, and what you need

At the end you have a part that you described or changed yourself, saved on your computer, and a file
for a 3D printer.

You need:

- A computer. PartWhisper was tested on Windows 11. It was not tested on macOS or Linux.
- A free AI program on your computer is **optional**. Without it you can still make a first own part
  (see [4A](#4a-without-an-ai-change-an-example)).
- A 3D printer, or a print service (a company that prints your file). You need this only for the
  last step.

**Please read this first.** The program checks your part, but the checks are a rough guide. They can't
prove that a part is strong enough. **Do not use these parts where people depend on them**, for
example to hold a person, for climbing, in a car or bicycle, or for medical use.

## 2. Start the program

Follow [Install and start](../README.md#install-and-start) in the README. It tells you what to type.

Keep the terminal window (the window where you typed the commands) open while you work. PartWhisper
runs in it and shows its page in your web browser. To stop the program, click into that window and
press Ctrl+C.

The first picture is a **wall bracket**, a shelf holder for the wall. It is a ready example.

## 3. First steps, without an AI

<img src="visual/pictures/wall_bracket-main.webp" alt="The wall bracket example: a flat back plate with two screw holes, a shelf at the bottom, and a slanted stiffening wall on one side" width="360">

<!-- SCREENSHOT 1: whole window in a wide browser window (about 1280 x 800), English, the wall
bracket example as it opens, after the checks are done. Visible: the top bar (name of the part, Save,
Undo, Export), the chat panel on the left, the 3D view in the middle with its view buttons at the
bottom, and the Adjust tab on the right with the three result lines and the first sliders. -->

The window has three areas. On the left is the **chat**. In the middle is the **3D view**. On the
right are the tabs **Adjust** and **Results**. In a narrower window, **Chat** is a third tab on the
right, and some buttons show only a small picture.

The program also speaks German and Hebrew: press **Settings** and choose under **Language**. This
guide uses the English words.

Now try this:

1. **Turn the part.** Hold the left mouse button on the 3D view and move the mouse. The mouse wheel
   brings it closer or moves it away. The buttons **Front**, **Side** and **Top** show it straight from
   one side.
2. **Change a size.** On the right, find the slider **Thickness**. A slider is a handle that you drag
   to change a number. You can also type the number: click into the box next to **Thickness**, type
   `3` and press Enter.
3. **Watch.** The part gets thinner. The weight at the top of the 3D view drops from 43 g (grams)
   to 29 g. The word next to **Thickness** changes from **Assumed** to **You said so**. The checks
   run again. After a short wait, **Strength** says **Likely too weak**.
4. **Look at the results.** Press the tab **Results**. In the table **What you asked for, what you
   got** there is a new line for your thickness. The line **Holds 5 kg** now says **Not met**.
5. **Take it back.** Press **Undo** at the top. The bracket is 5 mm thick again. **Redo** repeats the
   step.

<!-- SCREENSHOT 2: wall bracket example with Thickness typed as 3, checks finished, the Results tab
open, scrolled to the top. Visible: the table "What you asked for, what you got" with the row
"Thickness: 3 mm" (Met) and the row "Holds 5 kg" (Not met, Likely too weak). -->

Feel free to try things. If a picture looks strange, press **Undo**.

## 4. Your first own part

There are two ways. **4A** needs no AI. **4B** lets you describe a new part in words.

### 4A. Without an AI: change an example

A **spacer** is a small tube that keeps two things apart, with a screw through the middle. It is a
good first part: it is small and quick to print.

1. Find the distance you need. Measure it with a ruler or a caliper (see below).
2. Press the name of the part at the top, then choose **Spacer** under **Examples**. If the program
   asks **Save your changes first?**, press **Open without saving**, or **Save and open** to keep
   the changes.
3. Type your distance into the box **Length**, for example `15`, and press Enter. Possible are 3 to
   80 mm.
4. If you want a thicker or thinner tube, change **Outer diameter** (the width of the tube).
5. The hole is for an **M5** screw, a screw whose thread is about 5 mm thick. This example can't be
   changed to another screw size without an AI.
6. Press the name at the top, then **Change the name**. Type a name and press **Save**.

**Strength** says **Could not check**. That is normal here: nobody said what load (weight) the spacer
must hold. Now you have your own part. Go on with [section 7](#7-print-it).

The other examples work the same way: a cable clip, a hook, a box, a knob and more.

### Measuring

Use millimeters (mm). 10 mm is 1 cm. A ruler is enough for rough sizes. A **caliper** is a cheap tool
with two jaws that measures thickness and holes more exactly.

Measure the thing that your part must hold or fit, not only the space around it. Measure twice.
Write the numbers down.

### 4B. With an AI: describe a new part

You need an AI for this. The free way is a program called Ollama. It needs a good graphics card
(about 8 GB of memory) and a download of about 6.6 GB. Set it up once, as described in
[Set up an AI](../README.md#set-up-an-ai-optional). Then press **Settings** at the top, choose
**On this computer, with Ollama**, press **Save and test**, and then **Save**. Until then the chat says
**Describing your own part needs an AI.**

**A good description says:**

1. What it is (a hook, a box, a bracket).
2. What it holds or fits, and how heavy that is.
3. The sizes that matter, with units (`40 mm`, `3 kg`).
4. How it is fixed (for example `two M4 screws`).
5. What must be true (for example `print without supports`, or a largest size).

A good first try:

> A wall hook for a bag of 3 kg, with two M4 screws. It must print without supports.

A poor one:

> a holder for my things

It does not say what to hold or how to fix it.

Now make the hook:

1. In the chat, mark **New part**.
2. Type the good sentence above and press **Send**. Wait. The chat counts the seconds. **Stop**
   ends the waiting.
3. Look at the part from all sides. The chat says what it made.
4. Make one change. Keep **Change this part** marked, type `Make it 40 mm wide` and send it.
5. Press **Save**. This is your own part. Now read [section 5](#5-read-the-result).

In our try with the free AI, this gave a hook that printed without supports by the calculation, and
the second message made it 40 mm wide. An AI does not always answer in the same way, so your hook can
look different.

More words are not always better. In another try, a longer description that also said how wide the bag
strap is gave a strange shape that needed supports. Start short. Then add one wish at a time.

**The program may ask questions.** It writes **One thing first.** or **Two things first.** and shows
buttons. This happens when something important is missing. For `a holder for my things` it asked
**What should it hold?** and **How should it be attached?** Press one button for each question. The
program then goes on by itself. If no button fits, write the whole description again with that
information, mark **New part** again and send it.

<!-- SCREENSHOT 3: chat panel with an AI set up, after sending "a holder for my things" as a new
part, showing the two questions "What should it hold?" and "How should it be attached?" with their
buttons. -->

A part that needs several pieces, real screw threads, gear teeth or a figure is not possible. The
program says so.

## 5. Read the result

### The table

**What you asked for, what you got** is on the tab **Results**. **Asked for** is your wish. **Got** is
what the program measured on the finished part. Each line says **Met**, **Look at this**, **Not met**,
**Could not check** or **Checking**. The table can't know what you forgot to say, or what the AI
misunderstood. So also look at the part yourself.

### The values

Each slider has a word next to it:

- **You said so:** your value. The chat will not change it.
- **Standard:** a usual value, such as the hole size for a screw.
- **Assumed:** the program chose it. **Check every one of these.** Is it what you need?

Below the sliders, **What PartWhisper assumed** lists the guesses in sentences, for example the
material.

### Strength

**Strength** says how the part did in a calculation: **Looks OK**, **Borderline**, **Likely too
weak**, **Could not check** or **Not rated**. The **safety factor** says how many times the load the
part could take, in this calculation.

**Looks OK does not mean that the part will hold.** The calculation leaves out, among other things:
your screws and your wall, knocks, loads that come again and again, heat, bad printing, and the slow
bending of plastic under a weight that stays on it. Read
[how the stress check works](HOW_THE_STRESS_CHECK_WORKS.md). Do not use it for parts that people
depend on.

<img src="visual/pictures/wall_bracket-stress.webp" alt="The wall bracket colored by stress: darker orange where the material has to work harder, gray strips at the inner corners, and the weakest spot marked beside the slanted wall" width="360">

*Darker orange means the material works harder. Gray areas are checked another way.*

The button **Stress** below the 3D view shows where the part works hardest. **Bending** shows how it
bends, drawn much larger than in reality. **Part** goes back to the normal view.

### Printing

**Printing** says for example **Prints without supports**, **Needs supports**, **Thin walls**,
**Could fall over** or **Too large for the printer**. It assumes a common printer. If yours is
different, change the numbers under **Settings**, **3D printer**. It is a calculation, not a test
print. It can't say that your printer will get it right.

## 6. Change, make lighter, save

- **By slider:** drag or type. No AI is needed.
- **By chat:** mark **Change this part** and write one wish, for example `Make it 80 mm wide` or
  `Round the inner corner`. This needs an AI. Read the answer and look at the part.
- **Lighter:** on the tab **Results**, under **Weight**, press **Make it lighter**. This works without
  an AI and can take a couple of minutes. It tries thinner versions and keeps one only if it passes
  the strength and print checks, with their limits. The chat then shows the weight before and after.
  Your **You said so** values stay. Try it on the wall bracket.
- **Undo** takes back the last change, also a lighter version. The button **Before, after** below the
  3D view shows the old shape as a transparent one.
- **Save:** press **Save**. Your part is then under **Your parts**, in the list that opens when you
  press the name at the top. It is stored on your computer only.

## 7. Print it

1. Wait until the checks are done. Then press **Export** and choose **3MF**. A 3MF file holds your
   part already turned the right way for printing. Your browser saves it, usually in your Downloads
   folder.
2. Open the file in a **slicer**. A slicer is a free program that turns a part into steps for your
   printer. Use the one that belongs to your printer.
3. **Set these by hand**, and check them even if they seem to be set:
   - the material (usually PLA),
   - **infill 100%** (a solid part). The strength check assumes this. Some slicers read it from the
     file, many do not.
   - supports, if the text under **3MF** asks for them.
4. Do not turn the part in the slicer. If **Printing** warned that it could fall over, add a *brim*
   in the slicer.

**Print one test part first.** Check that screws go through and that it fits what it should hold. A
printer is not exact. If it is too tight, make the opening 0.2 to 0.5 mm larger and print again. A
test part with less infill must not carry any weight.

**Print service:** send the 3MF file and tell them the material and 100% infill. If they take only
STL, export **STL** instead. If the text under **STL** says to turn the part, tell them that too.

<!-- SCREENSHOT 4: wall bracket example, checks finished, the Export menu open, so that the entry
"3MF" with its full sentence (print direction, material, 100% infill) and the entry "STL" with its
sentence are readable. -->

<img src="visual/pictures/wall_bracket-print.webp" alt="The wall bracket lying on its side on the flat plate of a 3D printer" width="360">

*The wall bracket as it should lie on the printer.*

## 8. When it goes wrong

| What you see | What to do |
| --- | --- |
| No page opens | Look in the terminal window for the address, usually `http://127.0.0.1:8765`, and open it in your browser. |
| **PartWhisper is not answering.** | Start the program again in the terminal. Your part stays while the page is open. |
| **This can't be built** | A size does not fit with another. Press **Undo the last change**. |
| The AI made something strange | Look from all sides. Press **Undo**, or describe it again with simpler words and fewer wishes. |
| The AI changed the wrong size | Press **Undo**. Use the names of the sliders in your message, or move the slider yourself. |
| **Ollama does not answer on this computer.** | Start the Ollama program, then try again. |
| **Likely too weak** | Read **What would help** under **Strength**. Often: thicker, or a rounded inner corner. Then look at the result again. |
| **Could not check** under **Strength** | Often no load is known. With an AI, write what it must hold, such as `it must hold 2 kg`. |
| **3MF** is grey | Wait for the checks. The text under it says why. |
| The printed part does not fit | Measure again. Change the slider a little and print again. |

**Be careful with a small AI on your own computer.** It does well with usual parts such as hooks and
boxes. With unusual parts it is often wrong. In a test with ten unusual parts, the free model got one
right (see [how well the AI does](../README.md#how-well-the-ai-does)). Use simple words, one wish at a
time, and look at every side.

You can also use a paid AI service with your own API key (a password for that service), under
**Settings**. The service charges you for each message, and your descriptions are sent to it. This way
was not yet tested with a real paid service. See
[Set up an AI](../README.md#set-up-an-ai-optional).

Found a problem in the program? Press **Send feedback**.

## Small dictionary

| Word | Meaning |
| --- | --- |
| **brim** | A thin, wide edge that the slicer prints around the foot, so that the part stays on the plate. You cut it off later. |
| **caliper** | A measuring tool with two jaws, for exact thickness and width. |
| **clearance** | A little extra room, so that one thing slides into or through another. |
| **fillet** | A rounded edge or corner. In an inner corner it makes the part stronger. |
| **filament** | The plastic thread on a roll that a 3D printer melts. |
| **infill** | How much of the inside of a print is filled with plastic. 100% is solid. |
| **layer** | A printer builds a part in thin layers, like a stack of paper. A part breaks more easily between two layers. |
| **load** | The weight or force that the part has to hold. |
| **overhang** | A piece that sticks out with nothing below it. A printer can't print into air. |
| **safety factor** | How many times the load the part could take, in this calculation. |
| **slicer** | The program that prepares a file for your 3D printer. |
| **supports** | Extra material printed under overhangs. You break it off afterwards. |
| **wall** | A thin side of a part, such as the side of a box. |

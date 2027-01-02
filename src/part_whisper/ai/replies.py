"""Fixed answers for what PartWhisper can't make (section 2 of the build prompt)."""

from __future__ import annotations

OUT_OF_SCOPE: dict[str, tuple[str, str]] = {
    "assembly": (
        "This needs more than one part, and PartWhisper makes one solid part at a time.",
        "Describe one of the parts on its own, for example the open box without its lid. "
        "You can make the next part afterwards.",
    ),
    "screw_thread": (
        "PartWhisper can't make real screw threads yet.",
        "I can make a plain hole for a screw that goes through, or a smaller hole into which a "
        "screw cuts its own thread. Describe the part with one of these holes.",
    ),
    "gear": (
        "PartWhisper can't make gear teeth.",
        "I can make a round disc with a bore, a hub and screw holes, such as a wheel or a pulley "
        "without teeth.",
    ),
    "organic_shape": (
        "PartWhisper can't make figures or free, organic shapes.",
        "I can make parts from plates, blocks, cylinders and drawn outlines with rounded edges, "
        "such as a flat plate with a simple outline.",
    ),
    "sheet_metal": (
        "PartWhisper can't make bent sheet metal with a flat pattern.",
        "I can make the same L, U or T shape as one solid part with an even thickness.",
    ),
    "cad_import": (
        "PartWhisper can't open or change existing CAD files.",
        "Describe the part with its main sizes, and I will build it new with sliders.",
    ),
}
FIRST = ("One thing first.", "Two things first.")
"""Above one question, and above two"""

NOT_A_PART = (
    "I did not find a part in this text. Describe one object, for example: a wall hook for 3 kg "
    "with two M4 screws."
)
UNCLEAR = (
    "I did not understand which part you need. Say what it is, what it holds or fits, and one or "
    "two sizes."
)
WHICH_LOAD = "Which load should the part hold? Write it as one number, such as 5 kg."
OWN_WEIGHT = (
    "PartWhisper shows the weight of the part in the table, but checks no limit for it. Nothing "
    "has changed. To save weight, use “Make it lighter”."
)
UNCLEAR_CHANGE = (
    "I did not understand what should change. Name the size or the feature, for example: make it "
    "80 mm wide, or round the front corners."
)
LOAD_TOO_LARGE = (
    "This load is too large for PartWhisper. It calculates with up to 10,000 kg or 100,000 N."
)
NO_LOAD = " You named no load, so the strength is not checked."
FIRST_TRY = (
    " PartWhisper has no tested design for this kind of part, and small AI models often get it "
    "wrong. Look at it from all sides before you print it."
)
LOOK_AT_IT = " Look at it from all sides before you print it."
NO_PART_YET = "There is no part yet. Describe one first, then I can make it lighter."
LIGHTER = "I am looking for a lighter version that still passes the strength and print checks."
NO_AI = (
    "No AI is connected, so I can only play the recorded chat of the wall bracket. Sliders, checks "
    "and exports work. To describe your own part, choose an AI in the settings."
)
NO_KEY = "No key is stored for this AI service. Add your key in the settings."

/** Technical words in plain language. Shown when a word is pointed at, focused or tapped. */
export const GLOSSARY: Record<string, string> = {
  overhang: 'A part of the shape that sticks out with nothing below it. A 3D printer can’t print into thin air.',
  supports: 'Extra material a 3D printer builds under overhangs. You break it off afterwards.',
  'print direction': 'Which side of the part lies on the printer. It decides where supports are needed and where the part is weaker.',
  layer: 'A 3D printer builds a part from thin layers, like a stack of paper. The part breaks more easily between two layers.',
  'print bed': 'The flat plate of a 3D printer on which the part is built.',
  nozzle: 'The small opening of a 3D printer through which the melted plastic comes out.',
  bridge: 'A short stretch printed from one side to the other with nothing below it.',
  'safety factor': 'How many times more the part could carry before the material gives way, in this calculation. 3 means three times the load.',
  stress: 'How hard the material is pulled or squeezed at one point.',
  MPa: 'Megapascal, the unit for stress. 1 MPa is about the weight of 100 grams on one square millimeter.',
  strength: 'The stress at which the material starts to give way.',
  load: 'The weight or force that the part has to hold.',
  newton: 'The unit for force. A weight of 1 kg pulls down with about 10 newtons.',
  fillet: 'A rounded edge or corner. In an inner corner it makes the part stronger.',
  chamfer: 'An edge that is cut off at an angle.',
  rib: 'A thin wall that stiffens the part, like a gusset under a shelf.',
  boss: 'A raised round pillar, often with a hole for a screw.',
  pocket: 'A recess that does not go all the way through.',
  slot: 'A long hole with round ends.',
  bore: 'The large hole in the middle, often for a shaft or a pipe.',
  hub: 'The raised middle of a round part.',
  flange: 'A flat ring with holes, used to bolt something on.',
  'bolt circle': 'The circle on which the centers of the bolt holes lie. Its diameter is given.',
  countersunk: 'A hole with a cone at the top, so a flat screw head sits flush.',
  counterbored: 'A hole with a wider round step at the top, so a screw head disappears in it.',
  clearance: 'A little extra room, so that a screw slides through its hole.',
  PLA: 'The most common plastic for 3D printing. Easy to print, but it gets soft above about 55 °C and bends slowly under a constant load.',
  PETG: 'A tough plastic for 3D printing. It takes more heat than PLA.',
  ABS: 'A tough plastic that takes heat well, but is harder to print.',
  AL6061: 'A common aluminum alloy for machined parts.',
  S235: 'A common and inexpensive structural steel.',
  STEP: 'A file with the exact shape. Use it to go on working in a CAD program or to have the part machined.',
  '3MF': 'A file for 3D printing. The part already lies in it the way it should be printed.',
  STL: 'A file with the surface as small triangles. Use it for 3D printing.',
  CadQuery: 'A free Python library that describes parts as code. The script builds the same part again.',
  parameter: 'One size of the part that you can change.',
}

const WORDS = Object.keys(GLOSSARY).sort((a, b) => b.length - a.length)
const FORMS = WORDS.map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + (/^[a-z ]+$/.test(word) ? 's?' : ''))
const PATTERN = new RegExp(`(?<![\\w-])(${FORMS.join('|')})(?![\\w-])`, 'gi')

export type Piece = string | { word: string; meaning: string }

/** Splits a text so that the first mention of each technical word can be explained. */
export function explainable(text: string): Piece[] {
  const pieces: Piece[] = []
  const seen = new Set<string>()
  let from = 0
  for (const match of text.matchAll(PATTERN)) {
    const found = match[0]
    const key = WORDS.find((word) => found.toLowerCase().replace(/s$/, '') === word.toLowerCase().replace(/s$/, ''))
    // Short names in capitals, such as ABS or STEP, must be written that way: "a step" is no file.
    if (!key || seen.has(key) || (/[A-Z]/.test(key) && found !== key)) continue
    seen.add(key)
    if (match.index > from) pieces.push(text.slice(from, match.index))
    pieces.push({ word: found, meaning: GLOSSARY[key]! })
    from = match.index + found.length
  }
  if (from < text.length) pieces.push(text.slice(from))
  return pieces
}

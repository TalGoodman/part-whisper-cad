import { language, type Language } from './i18n/language.ts'

/** Technical words in plain language. Shown when a word is pointed at, focused or tapped. */
export const GLOSSARY = {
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
} as const

export type Term = keyof typeof GLOSSARY
/** The forms of a word, as a regular expression, and what it means */
type Entry = readonly [forms: string, meaning: string]

const GERMAN: Record<Term, Entry> = {
  overhang: ['Überh[aä]nge?n?s?', 'Ein Stück der Form, das herausragt und nichts unter sich hat. Ein 3D-Drucker kann nicht in die Luft drucken.'],
  supports: ['Stützmaterials?', 'Zusätzliches Material, das ein 3D-Drucker unter Überhängen aufbaut. Man bricht es danach ab.'],
  'print direction': ['Druckrichtung(?:en)?', 'Welche Seite des Teils auf dem Drucker liegt. Davon hängt ab, wo Stützmaterial nötig ist und wo das Teil schwächer ist.'],
  layer: ['Schicht(?:en)?', 'Ein 3D-Drucker baut ein Teil aus dünnen Schichten, wie einen Stapel Papier. Zwischen zwei Schichten bricht das Teil leichter.'],
  'print bed': ['Druckbett(?:s|es|en)?', 'Die flache Platte eines 3D-Druckers, auf der das Teil entsteht.'],
  nozzle: ['Düsen?', 'Die kleine Öffnung eines 3D-Druckers, aus der der geschmolzene Kunststoff kommt.'],
  bridge: ['Brücken?', 'Ein kurzes Stück, das von einer Seite zur anderen gedruckt wird und nichts unter sich hat.'],
  'safety factor': ['Sicherheitsfaktors?', 'Wievielmal mehr das Teil in dieser Rechnung tragen könnte, bevor das Material nachgibt. 3 heißt: die dreifache Last.'],
  stress: ['Spannung(?:en)?', 'Wie stark das Material an einer Stelle gezogen oder gedrückt wird.'],
  MPa: ['MPa', 'Megapascal, die Einheit für Spannung. 1 MPa ist etwa das Gewicht von 100 Gramm auf einem Quadratmillimeter.'],
  strength: ['Festigkeit', 'Die Spannung, bei der das Material anfängt nachzugeben.'],
  load: ['Last(?:en)?', 'Das Gewicht oder die Kraft, die das Teil halten muss.'],
  newton: ['Newton', 'Die Einheit für Kraft. Ein Gewicht von 1 kg zieht mit etwa 10 Newton nach unten.'],
  fillet: ['Verrundung(?:en)?', 'Eine gerundete Kante oder Ecke. In einer inneren Ecke macht sie das Teil stärker.'],
  chamfer: ['Fasen?', 'Eine schräg abgeschnittene Kante.'],
  rib: ['(?:Versteifungs)?[Rr]ippen?', 'Eine dünne Wand, die das Teil versteift, wie ein Winkel unter einem Regalbrett.'],
  boss: ['Schraubdom(?:e|en|s)?', 'Ein runder Sockel, oft mit einem Loch für eine Schraube.'],
  pocket: ['Taschen?', 'Eine Vertiefung, die nicht ganz hindurchgeht.'],
  slot: ['Langl(?:o|ö)ch(?:er|ern|s)?', 'Ein längliches Loch mit runden Enden.'],
  bore: ['Bohrung(?:en)?', 'Das große Loch in der Mitte, oft für eine Welle oder ein Rohr.'],
  hub: ['Naben?', 'Die erhöhte Mitte eines runden Teils.'],
  flange: ['Flansch(?:e|en|es)?', 'Ein flacher Ring mit Löchern, mit dem man etwas anschraubt.'],
  'bolt circle': ['Lochkreis(?:e|es)?', 'Der Kreis, auf dem die Mitten der Schraubenlöcher liegen. Angegeben wird sein Durchmesser.'],
  countersunk: ['Senk(?:ung|ungen|löcher|löchern|loch)|[Gg]esenkte?[nrs]?', 'Ein Loch mit einem Kegel am oberen Rand, damit ein flacher Schraubenkopf bündig sitzt.'],
  counterbored: ['Flachsenkung(?:en)?', 'Ein Loch mit einer breiteren runden Stufe am oberen Rand, in der ein Schraubenkopf verschwindet.'],
  clearance: ['Spiel', 'Etwas mehr Platz, damit eine Schraube durch ihr Loch gleitet.'],
  PLA: ['PLA', 'Der häufigste Kunststoff für den 3D-Druck. Er lässt sich leicht drucken, wird aber über etwa 55 °C weich und biegt sich unter dauernder Last langsam.'],
  PETG: ['PETG', 'Ein zäher Kunststoff für den 3D-Druck. Er verträgt mehr Wärme als PLA.'],
  ABS: ['ABS', 'Ein zäher Kunststoff, der Wärme gut verträgt, aber schwerer zu drucken ist.'],
  AL6061: ['AL6061', 'Eine gängige Aluminiumlegierung für gefräste Teile.'],
  S235: ['S235', 'Ein gängiger und preiswerter Baustahl.'],
  STEP: ['STEP', 'Eine Datei mit der genauen Form. Damit können Sie in einem CAD-Programm weiterarbeiten oder das Teil fräsen lassen.'],
  '3MF': ['3MF', 'Eine Datei für den 3D-Druck. Das Teil liegt darin schon so, wie es gedruckt werden soll.'],
  STL: ['STL', 'Eine Datei mit der Oberfläche aus kleinen Dreiecken. Sie ist für den 3D-Druck.'],
  CadQuery: ['CadQuery', 'Eine freie Python-Bibliothek, die Teile als Code beschreibt. Das Skript baut dasselbe Teil noch einmal.'],
  parameter: ['Parameters?', 'Ein Maß des Teils, das Sie ändern können.'],
}

const HEBREW: Record<Term, Entry> = {
  overhang: ['בליט(?:ה|ות) באוויר', 'חלק מהצורה שבולט החוצה בלי שום דבר מתחתיו. מדפסת תלת־ממד לא יכולה להדפיס באוויר.'],
  supports: ['תמיכות', 'חומר נוסף שמדפסת תלת־ממד בונה מתחת לאזורים שבולטים באוויר. אחרי ההדפסה שוברים ומסירים אותו.'],
  'print direction': ['כיווני? ה?הדפסה', 'איזה צד של החלק מונח על המדפסת. זה קובע היכן צריך תמיכות והיכן החלק חלש יותר.'],
  layer: ['שכב(?:ה|ות)', 'מדפסת תלת־ממד בונה חלק משכבות דקות, כמו ערימת דפים. בין שתי שכבות החלק נשבר בקלות רבה יותר.'],
  'print bed': ['משטח ה?הדפסה', 'הלוח השטוח של מדפסת תלת־ממד שעליו נבנה החלק.'],
  nozzle: ['נחיר', 'הפתח הקטן של מדפסת תלת־ממד שממנו יוצא הפלסטיק המותך.'],
  bridge: ['גשר(?:ים)?', 'קטע קצר שמודפס מצד לצד בלי שום דבר מתחתיו.'],
  'safety factor': ['מקדם ה?ביטחון', 'פי כמה יותר החלק היה יכול לשאת בחישוב הזה לפני שהחומר נכנע. 3 פירושו פי שלושה מהעומס.'],
  stress: ['מאמץ', 'כמה חזק מושכים או לוחצים את החומר בנקודה אחת.'],
  MPa: ['MPa', 'מגה־פסקל, יחידת המידה של מאמץ. 1 MPa הוא בערך משקל של 100 גרם על מילימטר רבוע אחד.'],
  strength: ['חוזק', 'המאמץ שבו החומר מתחיל להיכנע.'],
  load: ['עומס', 'המשקל או הכוח שהחלק צריך להחזיק.'],
  newton: ['ניוטון', 'יחידת המידה של כוח. משקל של 1 ק"ג מושך למטה בכוח של 10 ניוטון בערך.'],
  fillet: ['עיגול(?: ה?(?:פינה|פינות|קצה|קצוות|שפה))?', 'קצה או פינה מעוגלים. בפינה פנימית זה מחזק את החלק.'],
  chamfer: ['קיטום', 'קצה שנחתך באלכסון.'],
  rib: ['צלע(?:ות)?', 'דופן דקה שמקשיחה את החלק, כמו משולש מתחת למדף.'],
  boss: ['עמודוני? ה?בורג', 'בליטה עגולה, לרוב עם חור לבורג.'],
  pocket: ['שקע(?:ים)?', 'שקע שלא עובר מצד לצד.'],
  slot: ['חור(?:ים)? מוארכי?ם?', 'חור ארוך עם קצוות עגולים.'],
  bore: ['קדח', 'החור הגדול באמצע, לרוב לציר או לצינור.'],
  hub: ['טבור', 'האמצע המוגבה של חלק עגול.'],
  flange: ['אוגן', 'טבעת שטוחה עם חורים, שמשמשת לחיבור בברגים.'],
  'bolt circle': ['מעגל ה?ברגים', 'המעגל שעליו נמצאים מרכזי חורי הברגים. מציינים את הקוטר שלו.'],
  countersunk: ['שקועי?ם? בצורת חרוט|חור(?:ים)? חרוטיי?ם?', 'חור עם חרוט בחלק העליון, כדי שראש בורג שטוח ישב בגובה המשטח.'],
  counterbored: ['שקע(?:ים)? לראשי? ה?בורג', 'חור עם מדרגה עגולה רחבה יותר בחלק העליון, שראש הבורג נעלם בה.'],
  clearance: ['מרווח', 'מעט מקום נוסף, כדי שבורג יעבור בחור שלו.'],
  PLA: ['PLA', 'הפלסטיק הנפוץ ביותר להדפסת תלת־ממד. קל להדפסה, אבל מתרכך מעל 55 °C בערך ומתכופף לאט תחת עומס קבוע.'],
  PETG: ['PETG', 'פלסטיק חזק להדפסת תלת־ממד. עומד בחום גבוה יותר מאשר PLA.'],
  ABS: ['ABS', 'פלסטיק חזק שעומד היטב בחום, אבל קשה יותר להדפסה.'],
  AL6061: ['AL6061', 'סגסוגת אלומיניום נפוצה לחלקים בעיבוד שבבי.'],
  S235: ['S235', 'פלדת מבנה נפוצה וזולה.'],
  STEP: ['STEP', 'קובץ עם הצורה המדויקת. מתאים להמשך עבודה בתוכנת CAD או לייצור החלק בעיבוד שבבי.'],
  '3MF': ['3MF', 'קובץ להדפסת תלת־ממד. החלק כבר מונח בו כפי שצריך להדפיס אותו.'],
  STL: ['STL', 'קובץ עם פני השטח כמשולשים קטנים. מיועד להדפסת תלת־ממד.'],
  CadQuery: ['CadQuery', 'ספריית Python חופשית שמתארת חלקים כקוד. הסקריפט בונה שוב את אותו החלק.'],
  parameter: ['פרמטר(?:ים)?', 'מידה אחת של החלק שאפשר לשנות.'],
}

const plainForm = (word: string): string => word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + (/^[a-z ]+$/.test(word) ? 's?' : '')
const ENGLISH = Object.fromEntries(Object.entries(GLOSSARY).map(([word, meaning]) => [word, [plainForm(word), meaning]])) as unknown as Record<Term, Entry>
export const GLOSSARIES: Record<Language, Record<Term, Entry>> = { en: ENGLISH, de: GERMAN, he: HEBREW }

/** One pattern per language, with a group for each word. Longer words come first. */
const made = new Map<Language, { pattern: RegExp; terms: Term[] }>()
function searchIn(now: Language) {
  const known = made.get(now)
  if (known) return known
  const entries = GLOSSARIES[now]
  const terms = (Object.keys(entries) as Term[]).sort((a, b) => entries[b][0].length - entries[a][0].length)
  // In Hebrew "the", "in" and the like are letters in front of the word.
  const before = now === 'he' ? '(?:[והבלמשכ]{1,2}־?)?' : ''
  const source = `(?<![\\p{L}\\p{N}_-])${before}(?:${terms.map((term) => `(${entries[term][0]})`).join('|')})(?![\\p{L}\\p{N}_-])`
  const search = { pattern: new RegExp(source, now === 'en' ? 'giu' : 'gu'), terms }
  made.set(now, search)
  return search
}

export type Piece = string | { word: string; meaning: string }

/** Splits a text so that the first mention of each technical word can be explained. */
export function explainable(text: string, now: Language = language()): Piece[] {
  const { pattern, terms } = searchIn(now)
  const pieces: Piece[] = []
  const seen = new Set<Term>()
  let from = 0
  for (const match of text.matchAll(pattern)) {
    const found = match[0]
    const term = terms.find((_, i) => match[i + 1] !== undefined)
    // Short names in capitals, such as ABS or STEP, must be written that way: "a step" is no file.
    if (!term || seen.has(term) || (now === 'en' && /[A-Z]/.test(term) && found !== term)) continue
    seen.add(term)
    if (match.index > from) pieces.push(text.slice(from, match.index))
    pieces.push({ word: found, meaning: GLOSSARIES[now][term][1] })
    from = match.index + found.length
  }
  if (from < text.length) pieces.push(text.slice(from))
  return pieces
}

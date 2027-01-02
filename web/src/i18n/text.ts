import { de } from './de.ts'
import { en } from './en.ts'
import { he } from './he.ts'
import { language, LANGUAGES, type Language } from './language.ts'
import { translated } from './answers.ts'
import { isTyped } from './typed.ts'

export type Key = keyof typeof en
export type Texts = Record<Key, string>

const CATALOGS: Record<Language, Texts> = { en, de, he }
/** German has one and many, Hebrew also has a form for two. */
export const FORMS: Record<Language, number> = { en: 2, de: 2, he: 3 }

/** The names in {…} of an English text. The compiler checks that every one of them gets a value. */
type Names<Text> = Text extends `${string}{${infer Hole}}${infer Rest}`
  ? (Hole extends `${infer Name}#${string}` ? Name : Hole) | Names<Rest>
  : never
/** Keys of texts without holes */
export type PlainKey = { [K in Key]: [Names<(typeof en)[K]>] extends [never] ? K : never }[Key]
type Values<K extends Key, Value> = Record<Names<(typeof en)[K]>, Value>
type Rest<K extends Key, Value> = [Names<(typeof en)[K]>] extends [never] ? [] : [values: Values<K, Value>]

/**
 * What can stand in a hole: words as they are, a number, a size in English writing such as
 * "4.5 mm", a file name or the like that always runs from left to right, or an English text of the
 * server or the name of a part, which are translated too.
 */
export type Value = string | number | { size: string } | { code: string } | { say: string } | { name: string }

/** A text that is kept, for example for the undo button. It is written out when it is shown. */
export interface Said {
  key: Key
  values: Record<string, Value>
}
/** A plain text comes from the server, from an AI or from a user. */
export type Words = string | Said

const LEFT_TO_RIGHT = '\u2066'
const OWN_DIRECTION = '\u2068'
const END = '\u2069'
const HEBREW = /[\u0590-\u08ff]/

/** Our own marks inside a piece stay. Marks that don't belong together could turn the rest around. */
function tidy(text: string): string {
  let open = 0
  for (const sign of text) {
    if (sign === LEFT_TO_RIGHT || sign === OWN_DIRECTION) open++
    else if (sign === END && --open < 0) break
  }
  const marks = open === 0 ? /[\u202a-\u202e\u2067]/g : /[\u202a-\u202e\u2066-\u2069]/g
  return text.replaceAll(marks, '')
}

/** For a field: the marks are not seen there, but they would be sent along. */
export const unmarked = (text: string): string => text.replaceAll(/[\u2060\u2066-\u2069]/g, '').replaceAll('\u00a0', ' ')

/** Keeps the direction of a piece apart from the text around it. */
const apart = (text: string, start: string): string => (text ? start + tidy(text) + END : text)

const WORDS: Record<Language, { under: string; inch: string }> = {
  en: { under: 'under ', inch: 'in' },
  de: { under: 'unter ', inch: 'Zoll' },
  he: { under: 'פחות מ־', inch: 'אינץ׳' },
}

/** "4.5 mm" as this language writes it: "4,5 mm" in German, and from left to right in Hebrew. */
export function local(size: string, to: Language = language()): string {
  if (to === 'en' || size === '') return size
  const under = size.startsWith('under ')
  let text = (under ? size.slice(6) : size).replace(/ in$/, ` ${WORDS[to].inch}`)
  if (to === 'de') text = text.replaceAll(/[.,]/g, (sign) => (sign === '.' ? ',' : '.')).replace(/%$/, ' %')
  else if (/\D/.test(text) && !HEBREW.test(text)) text = apart(text, LEFT_TO_RIGHT)
  // A number stays on one line with its unit. Apart, they are hard to read from right to left.
  text = text.replaceAll(' ', '\u00a0')
  return (under ? WORDS[to].under : '') + text
}

/** The unit behind a field */
export const unitWord = (unit: string): string => (unit === 'in' ? WORDS[language()].inch : unit)

/** An English text of the server in the language of the interface. Any other text stays as it is. */
export function say(text: string, to: Language = language()): string {
  if (to === 'en') return text
  const key = OWN.get(text)
  return key ? CATALOGS[to][key] : translated(text, to)
}
/** Texts without holes that the session puts where texts of the server stand. */
const OWN = new Map<string, Key>((Object.keys(en) as Key[]).filter((key) => !en[key].includes('{')).map((key) => [en[key], key]))

function written(value: Value, to: Language): string {
  if (typeof value === 'number') return local(String(value), to)
  if (typeof value === 'string') return to === 'he' || HEBREW.test(value) ? apart(value, OWN_DIRECTION) : value
  if ('size' in value) return local(value.size, to)
  if ('code' in value) return to === 'he' ? apart(value.code, LEFT_TO_RIGHT) : value.code
  const english = 'name' in value ? value.name : value.say
  const text = 'name' in value ? sayName(english, to) : say(english, to)
  return to === 'he' && text === english ? apart(text, OWN_DIRECTION) : text
}

const HOLE = /\{(\w+)(?:#([^{}]*))?\}/g

export function pickForm(forms: readonly string[], count: number): string {
  const at = count === 1 ? 0 : forms.length === 3 && count === 2 ? 1 : forms.length - 1
  return forms[at]!
}

function fill(text: string, values: Record<string, Value>, to: Language): string {
  return text.replaceAll(HOLE, (_, name: string, forms?: string) => {
    const value = values[name] ?? ''
    if (forms === undefined) return written(value, to)
    return pickForm(forms.split('|'), Number(value)).replaceAll('#', written(value, to))
  })
}

/**
 * The direction of a text that stands on its own, when it is another one than that of the page: an
 * English sentence of an AI on the Hebrew page, or a Hebrew name on an English page. "auto" of the
 * browser looks at the first letter only, and Hebrew sentences often start with "PLA" or "M4".
 */
export function direction(text: string): 'ltr' | 'rtl' | undefined {
  const first = /\p{L}/u.exec(text)?.[0]
  if (!first) return undefined
  if (language() === 'he') return HEBREW.test(text) ? undefined : 'ltr'
  return HEBREW.test(first) ? 'rtl' : undefined
}

/** A text of the interface in the chosen language. */
export const t = <K extends Key>(key: K, ...[values]: Rest<K, Value>): string => fill(CATALOGS[language()][key], values ?? {}, language())

export const said = <K extends Key>(key: K, ...[values]: Rest<K, Value>): Said => ({ key, values: values ?? {} })

/**
 * The name of a part. A part called "Save" is not our button, so the texts of the interface don't
 * count here. A name is translated when the server knows it as its own and the user did not type it.
 */
export const sayName = (name: string, to: Language = language()): string => (to === 'en' || isTyped(name) ? name : translated(name, to))

/** Writes out a kept text. */
export const tell = (words: Words, to: Language = language()): string =>
  typeof words === 'string' ? say(words, to) : fill(CATALOGS[to][words.key] ?? '', words.values, to)

/** The pieces of a text whose holes are filled with parts of the page, such as a bold word. */
export function pieces<K extends Key>(key: K, values: Values<K, unknown>): unknown[] {
  const found: unknown[] = []
  const text = CATALOGS[language()][key]
  let from = 0
  for (const match of text.matchAll(HOLE)) {
    if (match.index > from) found.push(text.slice(from, match.index))
    found.push((values as Record<string, unknown>)[match[1]!])
    from = match.index + match[0].length
  }
  if (from < text.length) found.push(text.slice(from))
  return found
}

export { CATALOGS, LANGUAGES }

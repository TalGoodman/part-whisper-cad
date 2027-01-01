/**
 * The server writes English. Its texts are compared, kept and given to the AI, so they stay English
 * inside. When an answer arrives in another language, its texts are fetched from /api/texts once and
 * remembered here, and `say` in text.ts puts them on the page.
 */
import { language, type Language } from './language.ts'

export type AskTexts = (language: Language, texts: string[]) => Promise<string[]>

/** The fields of the messages that hold texts for the user. */
const FIELDS = new Set([
  'message', 'label', 'group', 'name', 'summary', 'description', 'category', 'assumptions',
  'headline', 'reason', 'explanation', 'sentence', 'suggestion', 'warnings', 'not_checked',
  'asked', 'got', 'detail', 'text', 'reply', 'alternative', 'changes', 'problems',
  'checksError', 'notice', 'saveProblem', 'libraryProblem', 'say', 'names', 'labels',
])
/** Large number lists, and what is never shown */
const SKIPPED = new Set(['mesh', 'field', 'features', 'history', 'request', 'links', 'settings'])
/** More than one long session needs. The ones that were not shown for the longest time go first. */
const KEPT = 20_000
const AT_ONCE = 1000
const LONGEST = 10_000

const known: Record<Exclude<Language, 'en'>, Map<string, string>> = { de: new Map(), he: new Map() }

/** All texts for the user in an answer, or in everything that the page holds. */
export function textsIn(answer: unknown, found = new Set<string>(), field = ''): Set<string> {
  if (typeof answer === 'string') {
    if (FIELDS.has(field) && /\p{L}/u.test(answer) && answer.length <= LONGEST) found.add(answer)
  } else if (Array.isArray(answer)) {
    if (typeof answer[0] !== 'number') for (const item of answer) textsIn(item, found, field)
  } else if (answer !== null && typeof answer === 'object') {
    for (const [name, value] of Object.entries(answer)) if (!SKIPPED.has(name)) textsIn(value, found, name)
  }
  return found
}

/** Fetches what is not known yet. Without an answer the texts stay English, which is no reason to stop. */
export async function learn(answer: unknown, ask: AskTexts, to: Language = language()): Promise<void> {
  if (to === 'en') return
  const words = known[to]
  const missing = [...textsIn(answer)].filter((text) => !words.has(text))
  for (let i = 0; i < missing.length; i += AT_ONCE) {
    const some = missing.slice(i, i + AT_ONCE)
    try {
      const done = await ask(to, some)
      some.forEach((text, at) => words.set(text, done[at] ?? text))
    } catch {
      return
    }
  }
  for (const text of words.keys()) {
    if (words.size <= KEPT) break
    words.delete(text)
  }
}

export function translated(text: string, to: Exclude<Language, 'en'>): string {
  const words = known[to]
  const found = words.get(text)
  if (found === undefined) return text
  words.delete(text)
  words.set(text, found)
  return found
}

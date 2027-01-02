/**
 * The names that the user gave to parts. They are never translated, even when one of our own parts has
 * the same name. A saved part does not say who wrote its name, so this browser remembers it.
 */
const REMEMBERED = 'part-whisper.typed-names'
/** As many as there can be saved parts */
const KEPT = 200

function stored(): string[] {
  try {
    const found: unknown = JSON.parse(localStorage.getItem(REMEMBERED) ?? '[]')
    return Array.isArray(found) ? found.filter((name) => typeof name === 'string') : []
  } catch {
    return []
  }
}

let typed = new Set(stored())

export const isTyped = (name: string): boolean => typed.has(name)

export function rememberTyped(name: string): void {
  // Another window may have added some.
  typed = new Set([...stored(), ...typed].filter((other) => other !== name).slice(1 - KEPT)).add(name)
  try {
    localStorage.setItem(REMEMBERED, JSON.stringify([...typed]))
  } catch {
    // Without a storage it is known until this page is closed.
  }
}

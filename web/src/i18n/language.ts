import { useSyncExternalStore } from 'react'

export type Language = 'en' | 'de' | 'he'

/** Each one in its own words, so that everybody finds theirs. */
export const LANGUAGES: { id: Language; name: string }[] = [
  { id: 'en', name: 'English' },
  { id: 'he', name: 'עברית' },
  { id: 'de', name: 'Deutsch' },
]

const REMEMBERED = 'part-whisper.language'
const isLanguage = (text: unknown): text is Language => LANGUAGES.some(({ id }) => id === text)

let now: Language = 'en'
const listeners = new Set<() => void>()

/** The language that is shown. The gallery and the picture tools never change it. */
export const language = (): Language => now

export const isRightToLeft = (): boolean => now === 'he'

/** How far an arrow key moves in a row of buttons. Forward is to the left in Hebrew. */
export function arrowStep(key: string): number {
  const step = { ArrowRight: 1, ArrowLeft: -1 }[key] ?? 0
  return step && isRightToLeft() ? -step : step
}

export function setLanguage(next: Language): void {
  // The tests of the session run without a page.
  if (typeof document !== 'undefined') Object.assign(document.documentElement, { lang: next, dir: next === 'he' ? 'rtl' : 'ltr' })
  try {
    localStorage.setItem(REMEMBERED, next)
  } catch {
    // Without a storage the page starts in the language of the browser and changes a moment later.
  }
  if (next === now) return
  now = next
  for (const listener of listeners) listener()
}

/** The first language of the browser that PartWhisper speaks. */
export function browserLanguage(wanted: readonly string[] = navigator.languages ?? []): Language {
  for (const name of wanted) {
    const short = name.toLowerCase().split('-')[0]
    // Some browsers still use the old short name of Hebrew.
    const found = short === 'iw' ? 'he' : short
    if (isLanguage(found)) return found
  }
  return 'en'
}

/** What this browser showed last. The settings decide, but they arrive a moment after the page. */
export function firstLanguage(): Language {
  try {
    const known = localStorage.getItem(REMEMBERED)
    if (isLanguage(known)) return known
  } catch {
    // See setLanguage.
  }
  return browserLanguage()
}

const subscribe = (listener: () => void): (() => void) => {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

/** Draws the component again when the language changes. */
export const useLanguage = (): Language => useSyncExternalStore(subscribe, language)

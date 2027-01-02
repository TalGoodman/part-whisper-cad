import type { Recipe, SavedPartInfo } from '../api/schema.ts'

/**
 * All steps that came from one opened part. A new part from the chat starts another one, so "Save"
 * never writes it over the part before.
 */
export interface Work {
  /** Where "Save" writes to. Null until the first save. */
  saved: { id: string; version: number } | null
  /** The recipe as it was opened or saved last. Null for a new part that is kept nowhere yet. */
  base: Recipe | null
}

interface Steps {
  steps: { recipe: Recipe; work: number }[]
  at: number
  works: Record<number, Work>
}

const same = (one: Recipe, other: Recipe): boolean => one === other || JSON.stringify(one) === JSON.stringify(other)

export const currentWork = ({ steps, at, works }: Steps): Work | null => works[steps[at]?.work ?? -1] ?? null

/** True for an example that was opened, until it is saved as an own part. */
export const showsExample = (state: Steps & { example: unknown }): boolean => state.example !== null && !currentWork(state)?.saved

/** True when the part has changes, or is new, and is not saved like this. */
export function isUnsaved(state: Steps): boolean {
  const step = state.steps[state.at]
  return step !== undefined && differs(step, state.works)
}

const differs = (step: Steps['steps'][number], works: Steps['works']): boolean => {
  const base = works[step.work]?.base
  return !base || !same(step.recipe, base)
}

/**
 * The newest step of every part that would be lost when another one is opened. The part before a new
 * one from the chat counts too, because only the undo button still knows it. What the user took back
 * doesn't count.
 */
export function unsavedSteps<S extends Steps['steps'][number]>({ steps, at, works }: { steps: S[]; at: number; works: Steps['works'] }): S[] {
  const newest = new Map<number, S>()
  for (const step of steps.slice(0, at + 1)) newest.set(step.work, step)
  return [...newest.values()].filter((step) => differs(step, works))
}

/**
 * The steps around the current one, when there are too many. The newest step of a part that is not
 * saved is never dropped, because it may be the only place where that part still is.
 */
export function shorten<S extends Steps['steps'][number]>(state: { steps: S[]; at: number; works: Steps['works'] }, count: number): { steps: S[]; at: number } {
  const { steps, at } = state
  const from = Math.max(0, Math.min(at - Math.floor(count / 2), steps.length - count))
  const older = unsavedSteps(state).filter((step) => steps.indexOf(step) < from)
  return { steps: [...older, ...steps.slice(from, from + count)], at: at - from + older.length }
}

const simple = (text: string): string => text.normalize('NFD').replaceAll(/\p{M}/gu, '').toLowerCase()

/** True when every word that was typed is somewhere in the name or the description. */
export function matches({ name, description }: Pick<SavedPartInfo, 'name' | 'description'>, typed: string): boolean {
  const text = simple(`${name} ${description}`)
  return simple(typed).split(/\s+/).every((word) => text.includes(word))
}

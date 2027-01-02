import type { Recipe } from './api/schema.ts'

export type FeedbackKind = 'problem' | 'idea' | 'other'

export interface Feedback {
  kind: FeedbackKind
  message: string
  version: string
  /** Only when the user ticked the box */
  recipe: Recipe | null
}

export const MAX_MESSAGE = 2000
/** GitHub answers longer addresses with an error. */
export const MAX_ADDRESS = 7500

/** Exactly what is sent, field by field. The preview shows this, and nothing else leaves the app. */
export function githubFields({ kind, message, version, recipe }: Feedback): Record<string, string> {
  return {
    template: `${kind}.yml`,
    message,
    version,
    ...(recipe ? { recipe: JSON.stringify(recipe) } : {}),
  }
}

export interface GithubAddress {
  address: string
  /** What was too long for the address. The user copies it into the form. */
  recipeLeftOut: boolean
  messageLeftOut: boolean
}

/** Opens the issue form with filled-in fields. The ids are those of the forms in .github/ISSUE_TEMPLATE. */
export function githubAddress(base: string, feedback: Feedback): GithubAddress {
  const make = (fields: Record<string, string>) => {
    const url = new URL(base)
    for (const [name, text] of Object.entries(fields)) url.searchParams.set(name, text)
    return url.toString()
  }
  const full = make(githubFields(feedback))
  if (full.length <= MAX_ADDRESS) return { address: full, recipeLeftOut: false, messageLeftOut: false }
  // Letters that are not Latin take up to nine characters each in an address.
  const withoutPart = make(githubFields({ ...feedback, recipe: null }))
  const messageLeftOut = withoutPart.length > MAX_ADDRESS
  return {
    address: messageLeftOut ? make(githubFields({ ...feedback, recipe: null, message: '' })) : withoutPart,
    recipeLeftOut: feedback.recipe !== null,
    messageLeftOut,
  }
}

/**
 * The anonymous page gets its fields after the "#". Browsers never send that part to a server, so
 * nothing leaves this computer before the user presses "Send" on that page. It takes no recipe.
 */
export function anonymousAddress(base: string, { kind, message, version }: Feedback): string {
  const url = new URL(base)
  url.hash = new URLSearchParams({ type: kind, message, version }).toString()
  return url.toString()
}

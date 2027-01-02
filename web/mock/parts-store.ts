import type { SavedPart, SavedPartInfo, SavedParts, SavePartRequest } from '../src/api/schema.ts'

/** Why the made-up server refuses something, with the texts of the real one. */
export class Refused extends Error {
  readonly status: number
  readonly code: string
  constructor(status: number, message: string, code: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

interface Kept extends SavedPart {
  picture: string | null
  deleted: boolean
}

/** Saved parts in memory. The tests keep one of these over a restart of the made-up server. */
export class MadeUpParts {
  readonly #parts = new Map<string, Kept>()
  readonly limit: number
  problems: string[] = []
  #number = 0

  constructor(limit = 200) {
    this.limit = limit
  }

  #find(id: string): Kept {
    const part = this.#parts.get(id)
    if (!part || part.deleted) throw new Refused(404, 'This saved part does not exist any more.', 'not_found')
    return part
  }

  all(): SavedParts {
    const parts = [...this.#parts.values()].filter((part) => !part.deleted).map(({ info }) => info)
    return structuredClone({ parts: parts.sort((one, other) => Date.parse(other.saved_at) - Date.parse(one.saved_at)), problems: this.problems, limit: this.limit })
  }

  get(id: string): SavedPart {
    const { info, recipe } = this.#find(id)
    return structuredClone({ info, recipe })
  }

  picture(id: string): Buffer {
    const { picture } = this.#find(id)
    if (!picture) throw new Refused(404, 'This part has no picture.', 'not_found')
    return Buffer.from(picture, 'base64')
  }

  add(wish: SavePartRequest): SavedPartInfo {
    if (this.all().parts.length >= this.limit) throw new Refused(400, `You have ${this.limit} saved parts, and that is the most that fit. Delete one that you no longer need, then save again.`, 'library_full')
    return this.#write((++this.#number).toString(16).padStart(32, '0'), wish, 1)
  }

  update(id: string, wish: SavePartRequest): SavedPartInfo {
    const { version } = this.#find(id).info
    if (wish.version !== null && wish.version !== version) throw new Refused(409, 'This part was saved in another window.', 'changed')
    return this.#write(id, wish, version + 1)
  }

  delete(id: string): void {
    this.#find(id).deleted = true
  }

  restore(id: string): SavedPartInfo {
    const part = this.#parts.get(id)
    if (!part) throw new Refused(404, 'This part can\'t be brought back any more.', 'not_found')
    part.deleted = false
    return structuredClone(part.info)
  }

  #write(id: string, { recipe, picture, size_mm }: SavePartRequest, version: number): SavedPartInfo {
    const info: SavedPartInfo = { id, name: recipe.name, description: recipe.summary, display_unit: recipe.display_unit, size_mm, saved_at: new Date().toISOString(), version, has_picture: Boolean(picture) }
    this.#parts.set(id, { info, recipe: structuredClone(recipe), picture, deleted: false })
    return structuredClone(info)
  }
}

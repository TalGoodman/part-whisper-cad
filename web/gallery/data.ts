/** The data file next to the page. See docs/gallery/README.md for its fields. */
export interface GalleryPart {
  id: string
  name: string
  /** The sentence the part was made from */
  description: string
  /** Address of the STL file, relative to the page */
  stl: string
  material?: string
  weight_g?: number
  /** Short results, for example "Two M4 holes: 2 holes of 4.5 mm measured" */
  facts?: string[]
}

export interface GalleryData {
  parts: GalleryPart[]
  repository?: string
  feedback?: string
  /** Left out until the anonymous form is live */
  anonymous_feedback?: string
}

const isText = (value: unknown): value is string => typeof value === 'string' && value.length > 0
const webAddress = (value: unknown): string | undefined => (isText(value) && /^https:\/\//.test(value) ? value : undefined)

/** Keeps only what has the right form, so that one wrong entry can't hide the others. */
export function readData(data: unknown): GalleryData {
  const { parts, repository, feedback, anonymous_feedback } = (data ?? {}) as Record<string, unknown>
  const good = (Array.isArray(parts) ? parts : []).filter((part): part is GalleryPart => {
    const { id, name, description, stl } = (part ?? {}) as Record<string, unknown>
    // Only files next to the page, never an address on another site.
    return isText(id) && isText(name) && isText(description) && isText(stl) && /^[\w./-]+\.stl$/i.test(stl) && !stl.startsWith('/') && !stl.includes('..')
  })
  const links = { repository: webAddress(repository), feedback: webAddress(feedback), anonymous_feedback: webAddress(anonymous_feedback) }
  return { parts: good, ...Object.fromEntries(Object.entries(links).filter(([, value]) => value)) }
}

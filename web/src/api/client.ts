import { learn } from '../i18n/answers.ts'
import { en } from '../i18n/en.ts'
import { language, type Language } from '../i18n/language.ts'
import type {
  AppSettings,
  BuildResult,
  ChatRequest,
  ChatResult,
  Example,
  ExampleInfo,
  FeedbackLinks,
  Health,
  Job,
  ProviderStatus,
  Recipe,
  ReportPicture,
  SavedPart,
  SavedPartInfo,
  SavedParts,
  SavePartRequest,
  SettingsView,
  Texts,
} from './schema.ts'

export type ExportKind = 'step' | 'stl' | '3mf' | 'pdf' | 'script'
export type KeyProvider = 'anthropic' | 'openai_compatible'

/** An error in English words for the user, see `say`. `lost` means that the server did not answer at all. */
export class ApiError extends Error {
  readonly code: string
  constructor(message: string, code: string) {
    super(message)
    this.code = code
  }
  get lost(): boolean {
    return this.code === 'lost'
  }
}

export interface FileAnswer {
  name: string
  data: Blob
}

/** Everything the interface asks the local server. Tests replace it. */
export interface Api {
  health(): Promise<Health>
  examples(): Promise<ExampleInfo[]>
  example(id: string): Promise<Example>
  /** The saved parts of this computer, newest first */
  parts(): Promise<SavedParts>
  part(id: string): Promise<SavedPart>
  saveNewPart(part: SavePartRequest): Promise<SavedPartInfo>
  savePart(id: string, part: SavePartRequest): Promise<SavedPartInfo>
  deletePart(id: string): Promise<void>
  /** Brings back a part that was deleted a short time ago */
  restorePart(id: string): Promise<SavedPartInfo>
  build(recipe: Recipe, signal?: AbortSignal): Promise<BuildResult>
  startChecks(recipe: Recipe): Promise<Job>
  startLighter(recipe: Recipe): Promise<Job>
  job(id: string): Promise<Job>
  cancelJob(id: string): Promise<Job>
  chat(request: ChatRequest, signal?: AbortSignal): Promise<ChatResult>
  exportPart(kind: ExportKind, recipe: Recipe): Promise<FileAnswer>
  report(recipe: Recipe, pictures: ReportPicture[]): Promise<FileAnswer>
  settings(): Promise<SettingsView>
  saveSettings(settings: AppSettings): Promise<SettingsView>
  /** The address matters for an OpenAI-compatible service: the key is stored for it alone. */
  saveKey(provider: KeyProvider, key: string, address: string): Promise<void>
  deleteKey(provider: KeyProvider): Promise<void>
  provider(): Promise<ProviderStatus>
  feedbackLinks(): Promise<FeedbackLinks>
  /** English texts of earlier answers in another language, in the same order */
  texts(language: Language, texts: string[]): Promise<string[]>
}

/** Tells the server which work belongs to this tab, so that two tabs don't stop each other. */
const TAB = (() => {
  const made = Math.random().toString(36).slice(2, 12)
  try {
    const known = sessionStorage.getItem('part-whisper.tab')
    if (!known) sessionStorage.setItem('part-whisper.tab', made)
    return known ?? made
  } catch {
    return made
  }
})()

async function send(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<Response> {
  let response: Response
  try {
    response = await fetch(`/api/${path}`, {
      method,
      signal: signal ?? null,
      ...(body === undefined
        ? {}
        : { body: JSON.stringify(body), headers: { 'content-type': 'application/json', 'x-tab': TAB } }),
    })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new ApiError(en['error.lost'], 'lost')
  }
  if (response.ok) return response
  const answer = (await response.json().catch(() => null)) as { message?: unknown; code?: unknown } | null
  const code = typeof answer?.code === 'string' ? answer.code : 'error'
  const told = typeof answer?.message === 'string' ? answer.message : `The server answered with error ${response.status}.`
  // What is wrong with the input is a technical note in English. The sentence before it is not.
  const message = code === 'invalid' ? `PartWhisper could not read this input. Details: ${told}` : told
  await learn({ message }, texts)
  throw new ApiError(message, code)
}

const texts = async (to: Language, wanted: string[]): Promise<string[]> => {
  const response = await fetch('/api/texts', { method: 'POST', body: JSON.stringify({ language: to, texts: wanted }), headers: { 'content-type': 'application/json' } })
  if (!response.ok) throw new ApiError(en['error.unknown'], 'error')
  return ((await response.json()) as Texts).texts
}

async function json<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const response = await send(method, path, body, signal)
  const answer = (await response.json()) as T
  // Before the page gets it, so that no English sentence flashes up.
  // The user can choose another language in the meantime, and then its texts are needed too.
  for (let to = null as Language | null; to !== language(); ) await learn(answer, texts, (to = language()))
  return answer
}

async function file(path: string, body: unknown, fallback: string): Promise<FileAnswer> {
  const response = await send('POST', path, body)
  const name = /filename="([^"]+)"/.exec(response.headers.get('content-disposition') ?? '')?.[1]
  return { name: name ?? fallback, data: await response.blob() }
}

/** The version makes sure that no picture from before is shown. */
export const pictureAddress = ({ id, version }: SavedPartInfo): string => `/api/parts/${encodeURIComponent(id)}/picture?version=${version}`

const ENDINGS: Record<ExportKind, string> = { step: '.step', stl: '.stl', '3mf': '.3mf', pdf: '.pdf', script: '.py' }

export const api: Api = {
  health: () => json('GET', 'health'),
  examples: () => json('GET', 'examples'),
  example: (id) => json('GET', `examples/${encodeURIComponent(id)}`),
  parts: () => json('GET', 'parts'),
  part: (id) => json('GET', `parts/${encodeURIComponent(id)}`),
  saveNewPart: (part) => json('POST', 'parts', part),
  savePart: (id, part) => json('PUT', `parts/${encodeURIComponent(id)}`, part),
  deletePart: async (id) => void (await send('DELETE', `parts/${encodeURIComponent(id)}`)),
  restorePart: (id) => json('POST', `parts/${encodeURIComponent(id)}/restore`, {}),
  build: (recipe, signal) => json('POST', 'build', { recipe }, signal),
  startChecks: (recipe) => json('POST', 'checks', { recipe }),
  startLighter: (recipe) => json('POST', 'lighter', { recipe }),
  job: (id) => json('GET', `jobs/${encodeURIComponent(id)}`),
  cancelJob: (id) => json('DELETE', `jobs/${encodeURIComponent(id)}`),
  chat: (request, signal) => json('POST', 'chat', request, signal),
  exportPart: (kind, recipe) => file(`export/${kind}`, { recipe }, `part${ENDINGS[kind]}`),
  report: (recipe, pictures) => file('report', { recipe, pictures, language: language() }, 'part-report.html'),
  settings: () => json('GET', 'settings'),
  saveSettings: (settings) => json('PUT', 'settings', settings),
  saveKey: async (provider, key, address) => void (await send('PUT', `keys/${provider}`, { key, address })),
  deleteKey: async (provider) => void (await send('DELETE', `keys/${provider}`)),
  provider: () => json('GET', 'provider'),
  feedbackLinks: () => json('GET', 'feedback-links'),
  texts,
}

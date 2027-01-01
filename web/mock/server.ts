// A stand-in for the local server, with made-up answers. It follows the same addresses, message
// types and page policy as the real one. Start it with: npm run mock
import { createServer, type IncomingMessage, type Server, type ServerResponse } from 'node:http'
import { readFile } from 'node:fs/promises'
import { extname, join, normalize, sep } from 'node:path'
import { fileURLToPath } from 'node:url'
import type { AppSettings, ChatRequest, ErrorMessage, Job, ReportRequest, RecipeRequest, SavePartRequest, SettingsView, Texts, TextsRequest } from '../src/api/schema.ts'
import { build, chat, checks, hash, lighter, loadExamples } from './answers.ts'
import { MadeUpParts, Refused } from './parts-store.ts'
import { translate } from './texts.ts'

const WEB = fileURLToPath(new URL('../../src/part_whisper/web_dist', import.meta.url))
const TYPES: Record<string, string> = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.woff2': 'font/woff2', '.json': 'application/json', '.txt': 'text/plain; charset=utf-8', '.stl': 'model/stl' }
export const PAGE_POLICY =
  "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; worker-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"

export interface MockOptions {
  /** How long the made-up checks take */
  checksMs?: number
  chatMs?: number
  /** The server says "still starting" for so long */
  startMs?: number
  anonymousUrl?: string | null
  folder?: string
  /** Saved parts that are there from the start */
  parts?: MadeUpParts
}

const wait = (ms: number) => new Promise((done) => setTimeout(done, ms))

async function body<T>(request: IncomingMessage): Promise<T> {
  const parts: Buffer[] = []
  for await (const part of request) parts.push(part as Buffer)
  return JSON.parse(Buffer.concat(parts).toString('utf-8')) as T
}

export function mockServer(options: MockOptions = {}): Server {
  const { checksMs = 1200, chatMs = 500, startMs = 0, anonymousUrl = null, folder = WEB, parts = new MadeUpParts() } = options
  const examples = loadExamples()
  const born = Date.now()
  const jobs = new Map<string, Job>()
  const known = new Map<string, NonNullable<Job['checks']>>()
  let number = 0
  let settings: SettingsView = {
    provider: 'none', model: '', base_url: '', ask_above_usd: 0.15, price_input_usd: null, price_output_usd: null,
    checks: { safety_factor_plastic: 3, safety_factor_metal: 2, printer: { nozzle_mm: 0.4, min_wall_mm: 1.2, bed_mm: [220, 220, 250], overhang_deg: 45, unsupported_hole_mm: 8, bridge_mm: 10 } },
    has_key: { anthropic: false, openai_compatible: false },
  other_key_address: null, language: null,
  }

  const isReady = () => Date.now() - born >= startMs
  const ready = () => {
    if (!isReady()) throw new Refused(503, 'PartWhisper is still starting. Please wait a moment.', 'starting')
  }

  function startJob(kind: Job['kind'], recipe_hash: string, messages: string[], finish: (job: Job) => void): Job {
    for (const other of jobs.values()) if (other.kind === kind && other.state === 'running') other.state = 'cancelled'
    const job: Job = { id: `job-${++number}`, kind, recipe_hash, state: 'running', progress: 0, message: messages[0]!, checks: null, lighter: null }
    jobs.set(job.id, job)
    void (async () => {
      const steps = 10
      for (let i = 1; i <= steps; i++) {
        await wait(checksMs / steps)
        if (job.state !== 'running') return
        job.progress = i / steps
        job.message = messages[Math.min(messages.length - 1, Math.floor((i / steps) * messages.length))]!
      }
      try {
        finish(job)
        job.state = 'done'
        job.message = ''
      } catch {
        job.state = 'failed'
        job.message = 'This could not be calculated. Change the part a little and try again.'
      }
    })()
    return job
  }

  async function answer(request: IncomingMessage, path: string): Promise<unknown> {
    const [first = '', second = '', third = ''] = path.split('/')
    const call = `${request.method} ${first}`
    if (call === 'GET health') return { version: '0.1.0', ready: isReady() }
    if (call === 'GET examples' && !second) return examples.map((example) => example.info)
    if (call === 'GET examples') {
      const found = examples.find((example) => example.info.id === second)
      if (!found) throw new Refused(404, 'This example does not exist.', 'not_found')
      return found
    }
    if (first === 'parts') {
      if (call === 'GET parts') return !second ? parts.all() : third === 'picture' ? new FileAnswer('', parts.picture(second), 'image/png') : parts.get(second)
      if (call === 'DELETE parts') return parts.delete(second)
      if (call === 'PUT parts') return parts.update(second, await body<SavePartRequest>(request))
      return third === 'restore' ? parts.restore(second) : parts.add(await body<SavePartRequest>(request))
    }
    if (call === 'POST texts') {
      const { language, texts } = await body<TextsRequest>(request)
      return { texts: await translate(language, texts) } satisfies Texts
    }
    if (call === 'GET settings') return settings
    if (call === 'PUT settings') return (settings = { ...(await body<AppSettings>(request)), has_key: settings.has_key, other_key_address: null })
    if (call === 'GET feedback-links') return { version: '0.1.0', github_url: 'https://github.com/TalGoodman/part-whisper-cad/issues/new', anonymous_url: anonymousUrl }
    if (call === 'PUT keys' || call === 'DELETE keys') {
      // Keys are never kept here, not even in memory.
      await body<unknown>(request).catch(() => null)
      settings = { ...settings, has_key: { ...settings.has_key, [second]: request.method === 'PUT' } }
      return undefined
    }
    if (call === 'GET jobs' || call === 'DELETE jobs') {
      const job = jobs.get(second)
      if (!job) throw new Refused(404, 'This calculation is no longer known. Please start it again.', 'not_found')
      if (request.method === 'DELETE' && job.state === 'running') Object.assign(job, { state: 'cancelled', message: 'Stopped.' })
      return job
    }
    ready()
    if (call === 'GET provider') {
      const { provider } = settings
      if (provider === 'none') return { provider, reachable: false, message: 'No AI is connected.', models: [] }
      if (provider !== 'ollama' && !settings.has_key[provider]) return { provider, reachable: false, message: 'No key is stored for this AI service. Add your key in the settings.', models: [] }
      return { provider, reachable: true, message: provider === 'ollama' ? 'Connected with qwen3.5:9b.' : 'Connected with paid-model.', models: provider === 'ollama' ? ['qwen3.5:9b', 'granite4.2:8b'] : ['paid-model'] }
    }
    if (call === 'POST build') return build((await body<RecipeRequest>(request)).recipe)
    if (call === 'POST checks') {
      const { recipe } = await body<RecipeRequest>(request)
      const key = hash(recipe) + JSON.stringify(settings.checks)
      const before = known.get(key)
      if (before) {
        const job: Job = { id: `job-${++number}`, kind: 'checks', recipe_hash: hash(recipe), state: 'done', progress: 1, message: '', checks: before, lighter: null }
        jobs.set(job.id, job)
        return job
      }
      return startJob('checks', hash(recipe), ['Reading the part', 'Calculating the stress', 'Checking six print directions'], (job) => {
        job.checks = checks(recipe, settings)
        known.set(key, job.checks)
      })
    }
    if (call === 'POST lighter') {
      const { recipe } = await body<RecipeRequest>(request)
      return startJob('lighter', hash(recipe), ['Trying version 1', 'Trying version 2', 'Checking the lightest version completely'], (job) => (job.lighter = lighter(recipe)))
    }
    if (call === 'POST chat') {
      const wish = await body<ChatRequest>(request)
      await wait(chatMs)
      return chat(wish, settings, examples)
    }
    if (call === 'POST export') {
      const { recipe } = await body<RecipeRequest>(request)
      const ending = { step: '.step', stl: '.stl', '3mf': '.3mf', pdf: '.pdf', script: '.py' }[second]
      if (!ending) throw new Refused(404, 'This address does not exist.', 'not_found')
      return new FileAnswer(`${recipe.name.toLowerCase().replaceAll(/[^a-z0-9]+/g, '-')}${ending}`, 'made-up file', 'application/octet-stream')
    }
    if (call === 'POST report') {
      const { recipe, pictures } = await body<ReportRequest>(request)
      const views = pictures.map((picture) => `<figure><img alt="${picture.title}" width="460" src="data:image/png;base64,${picture.png}"><figcaption>${picture.title}</figcaption></figure>`)
      return new FileAnswer(`${recipe.name.toLowerCase().replaceAll(/[^a-z0-9]+/g, '-')}-report.html`, `<!doctype html><title>Made-up report</title><body>${views.join('')}</body>`, 'text/html; charset=utf-8')
    }
    throw new Refused(404, 'This address does not exist.', 'not_found')
  }

  class FileAnswer {
    readonly name: string
    readonly data: string | Buffer
    readonly type: string
    constructor(name: string, data: string | Buffer, type: string) {
      this.name = name
      this.data = data
      this.type = type
    }
  }

  async function files(path: string, response: ServerResponse): Promise<void> {
    const file = normalize(join(folder, path.endsWith('/') ? `${path}index.html` : path))
    if (!file.startsWith(normalize(folder) + sep)) throw new Refused(404, 'Not found.', 'not_found')
    const data = await readFile(file).catch(() => {
      throw new Refused(404, 'Not found.', 'not_found')
    })
    response.writeHead(200, { 'content-type': TYPES[extname(file)] ?? 'application/octet-stream', 'content-security-policy': PAGE_POLICY })
    response.end(data)
  }

  return createServer((request, response) => {
    const path = decodeURIComponent(new URL(request.url ?? '/', 'http://localhost').pathname)
    void (async () => {
      if (!path.startsWith('/api/')) return files(path, response)
      const result = await answer(request, path.slice(5))
      if (result instanceof FileAnswer) {
        response.writeHead(200, { 'content-type': result.type, ...(result.name ? { 'content-disposition': `attachment; filename="${result.name}"` } : {}) })
        response.end(result.data)
      } else if (result === undefined) response.writeHead(204).end()
      else response.writeHead(200, { 'content-type': 'application/json' }).end(JSON.stringify(result))
    })().catch((error: unknown) => {
      const refused = error instanceof Refused ? error : new Refused(500, 'Something went wrong inside the made-up server.', 'internal')
      if (refused.status === 500) console.error(error)
      const message: ErrorMessage = { message: refused.message, code: refused.code }
      response.writeHead(refused.status, { 'content-type': 'application/json' }).end(JSON.stringify(message))
    })
  })
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const port = Number(process.env.MOCK_PORT ?? 8799)
  mockServer({ checksMs: Number(process.env.MOCK_CHECKS_MS ?? 1200), startMs: Number(process.env.MOCK_START_MS ?? 0), anonymousUrl: process.env.MOCK_ANONYMOUS_URL ?? null }).listen(port, '127.0.0.1', () =>
    console.log(`Made-up server at http://127.0.0.1:${port}`),
  )
}

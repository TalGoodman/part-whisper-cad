// Draws the pictures for docs/visual/REPORT.md, and writes that page.
//
//   npm run pictures -- --url http://127.0.0.1:8765            all examples of a running PartWhisper
//   npm run pictures -- --url http://127.0.0.1:8765 --only flange,knob
//   npm run pictures -- --input folder                         from <id>.build.json, <id>.checks.json
//                                                            and, if there, <id>.recipe.json
//
// The page uses small WebP pictures, because they are stored in the repo. With --no-report they are PNG.
// Options: --output folder (../docs/visual), --no-report, --compare (keeps the old main picture and
// shows it beside the new one), --width and --height in pixels (800 x 600).
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { parseArgs } from 'node:util'
import { chromium } from '@playwright/test'
import { createServer } from 'vite'
import type { BuildResult, ChecksResult, Example, ExampleInfo, Job, Recipe } from '../src/api/schema.ts'
import type { PictureName } from '../src/view3d/pictures.ts'
import { reportPage, type ReportPart } from './report-page.ts'

const { values: options } = parseArgs({
  options: {
    url: { type: 'string' },
    input: { type: 'string' },
    output: { type: 'string', default: '../docs/visual' },
    only: { type: 'string' },
    width: { type: 'string', default: '800' },
    height: { type: 'string', default: '600' },
    compare: { type: 'boolean', default: false },
    'no-report': { type: 'boolean', default: false },
  },
})

const NAMES: PictureName[] = ['main', 'front', 'side', 'top', 'stress', 'bending', 'print']
const only = options.only?.split(',')
const kind = options['no-report'] ? 'png' : 'webp'
const wanted = (id: string) => !only || only.includes(id)

const latestStart = Date.now() + 120_000
async function ask<T>(path: string, body?: unknown): Promise<T> {
  const answer = await fetch(new URL(`/api/${path}`, options.url), body === undefined ? {} : { method: 'POST', body: JSON.stringify(body), headers: { 'content-type': 'application/json' } })
  const data = (await answer.json()) as T & { message?: string }
  if (answer.status === 503 && Date.now() < latestStart) {
    await new Promise((done) => setTimeout(done, 1000)) // PartWhisper is still starting
    return ask(path, body)
  }
  if (!answer.ok) throw new Error(`${path}: ${data.message ?? answer.status}`)
  return data
}

async function fromServer(): Promise<ReportPart[]> {
  const parts: ReportPart[] = []
  for (const info of (await ask<ExampleInfo[]>('examples')).filter(({ id }) => wanted(id))) {
    const { recipe } = await ask<Example>(`examples/${info.id}`)
    const build = await ask<BuildResult>('build', { recipe })
    let job = await ask<Job>('checks', { recipe })
    while (job.state === 'waiting' || job.state === 'running') {
      await new Promise((done) => setTimeout(done, 400))
      job = await ask<Job>(`jobs/${job.id}`)
    }
    if (!job.checks) console.warn(`${info.id}: the checks did not finish (${job.state}: ${job.message})`)
    parts.push({ id: info.id, name: info.name, description: info.description, recipe, build, checks: job.checks })
    console.log(`${info.id}: built and checked`)
  }
  return parts
}

function fromFolder(folder: string): ReportPart[] {
  const read = <T>(name: string) => JSON.parse(readFileSync(join(folder, name), 'utf-8')) as T
  return readdirSync(folder)
    .filter((name) => name.endsWith('.build.json'))
    .map((name) => name.slice(0, -'.build.json'.length))
    .filter(wanted)
    .map((id) => {
      const info = existsSync(join(folder, `${id}.info.json`)) ? read<{ name: string; description: string }>(`${id}.info.json`) : { name: id, description: '' }
      return { id, ...info, recipe: existsSync(join(folder, `${id}.recipe.json`)) ? read<Recipe>(`${id}.recipe.json`) : null, build: read<BuildResult>(`${id}.build.json`), checks: existsSync(join(folder, `${id}.checks.json`)) ? read<ChecksResult>(`${id}.checks.json`) : null }
    })
}

if (!options.url && !options.input) {
  console.error('Give --url of a running PartWhisper or --input with a folder.')
  process.exit(1)
}

const parts = options.url ? await fromServer() : fromFolder(options.input!)
const output = resolve(options.output)
mkdirSync(join(output, 'pictures'), { recursive: true })

const server = await createServer({ server: { port: 0, strictPort: false, proxy: {} }, logLevel: 'error' })
await server.listen()
const browser = await chromium.launch()
const page = await browser.newPage()
page.on('pageerror', (error) => console.error(error))
await page.goto(new URL('/pictures.html', server.resolvedUrls!.local[0]).toString())
await page.waitForFunction(() => 'drawPictures' in window)

/** Runs in the browser, which can write WebP. */
async function toWebp(png: string): Promise<string> {
  const picture = await createImageBitmap(await (await fetch(`data:image/png;base64,${png}`)).blob())
  const canvas = Object.assign(document.createElement('canvas'), { width: picture.width, height: picture.height })
  canvas.getContext('2d')!.drawImage(picture, 0, 0)
  return canvas.toDataURL('image/webp', 0.9).split(',')[1]!
}

for (const part of parts) {
  if (!part.build.ok) {
    console.error(`${part.id}: not built: ${part.build.problems.map((problem) => problem.message).join(' ')}`)
    process.exitCode = 1
    continue
  }
  const size = { width: Number(options.width), height: Number(options.height), recipe: part.recipe }
  const pictures = await page.evaluate(([build, checks, names, wish]) => window.drawPictures(build, checks, names, wish), [part.build, part.checks, NAMES, size] as const)
  for (const [name, png] of Object.entries(pictures)) {
    const file = join(output, 'pictures', `${part.id}-${name}.${kind}`)
    const data = Buffer.from(kind === 'webp' ? await page.evaluate(toWebp, png) : png, 'base64')
    if (name === 'main' && options.compare && existsSync(file)) {
      const old = readFileSync(file)
      if (!old.equals(data)) writeFileSync(join(output, 'pictures', `${part.id}-before.${kind}`), old)
    }
    writeFileSync(file, data)
  }
  console.log(`${part.id}: ${Object.keys(pictures).join(', ')}`)
}
await browser.close()
await server.close()

if (!options['no-report']) {
  const has = (name: string) => existsSync(join(output, 'pictures', name))
  writeFileSync(join(output, 'REPORT.md'), reportPage(parts.filter((part) => part.build.ok), has, options.compare))
  console.log('REPORT.md written')
}

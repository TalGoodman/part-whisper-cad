// Records the animation for the README: description, model, slider, stress view, export.
//
//   npm run record                                      with the made-up server
//   npm run record -- --url http://127.0.0.1:8765       with a running PartWhisper
//
// It writes numbered pictures and frames.json into web/output/frames. Then make the animation with:
//   uv run python web/tools/make_animation.py web/output/frames docs/visual/partwhisper.webp
//
// With an AI set up in the settings, the description is typed. Otherwise the recorded chat of the
// first example is played, which the picture shows as "Recorded".
import { mkdirSync, rmSync, writeFileSync } from 'node:fs'
import type { AddressInfo } from 'node:net'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { parseArgs } from 'node:util'
import { chromium, type Page } from '@playwright/test'
import { mockServer } from '../mock/server.ts'
import type { SettingsView } from '../src/api/schema.ts'

const { values: options } = parseArgs({
  options: {
    url: { type: 'string' },
    output: { type: 'string', default: fileURLToPath(new URL('../output/frames', import.meta.url)) },
    say: { type: 'string', default: 'A wall bracket holding 5 kg, with two M4 screw holes' },
    dark: { type: 'boolean', default: false },
  },
})

const mock = options.url ? null : mockServer({ checksMs: 900, chatMs: 900 })
if (mock) await new Promise<void>((done) => mock.listen(0, '127.0.0.1', done))
const url = options.url ?? `http://127.0.0.1:${(mock!.address() as AddressInfo).port}`
rmSync(options.output, { recursive: true, force: true })
mkdirSync(options.output, { recursive: true })

const frames: { file: string; ms: number }[] = []
/** One picture that stays for `ms` milliseconds in the animation. */
async function take(page: Page, ms: number): Promise<void> {
  const file = `${String(frames.length).padStart(4, '0')}.png`
  await page.screenshot({ path: join(options.output, file) })
  frames.push({ file, ms })
}

const settings = (await (await fetch(new URL('/api/settings', url))).json()) as SettingsView
if (mock) await fetch(new URL('/api/settings', url), { method: 'PUT', body: JSON.stringify({ ...settings, provider: 'ollama', has_key: undefined }), headers: { 'content-type': 'application/json' } })
const typed = mock !== null || settings.provider !== 'none'

const browser = await chromium.launch()
const page = await browser.newPage({ viewport: { width: 1280, height: 720 }, colorScheme: options.dark ? 'dark' : 'light' })
await page.goto(url)
const checked = () => page.locator('.summary .badge.wait').first().waitFor({ state: 'detached', timeout: 120_000 })
await checked()
await take(page, 1200)

if (typed) {
  const field = page.getByLabel('Describe a new part')
  for (let i = 4; i < options.say.length + 4; i += 4) {
    await field.fill(options.say.slice(0, i))
    await take(page, 90)
  }
  await take(page, 500)
  await field.press('Enter')
  await take(page, 900)
  await page.locator('.message.busy').waitFor({ state: 'detached', timeout: 300_000 })
} else await page.locator('.replay button').click()
await take(page, 700)
await checked()
await take(page, 1400)

// One slider, moved step by step.
const slider = page.getByRole('slider').first()
await slider.focus()
for (let i = 0; i < 20; i++) {
  await page.keyboard.press('ArrowRight')
  await page.locator('.stage-frame[data-current="true"]').waitFor()
  if (i % 2) await take(page, 90)
}
await take(page, 700)
await checked()
await take(page, 1100)

await page.getByRole('radio', { name: 'Stress' }).click()
await page.waitForTimeout(500)
await take(page, 1900)
await page.getByRole('radio', { name: 'Bending' }).click()
await page.waitForTimeout(500)
await take(page, 1500)
await page.getByRole('radio', { name: 'Part', exact: true }).click()
await page.getByRole('button', { name: 'Export the part' }).click()
await page.waitForTimeout(500)
await take(page, 1900)

writeFileSync(join(options.output, 'frames.json'), JSON.stringify(frames, null, 1))
console.log(`${frames.length} pictures, ${frames.reduce((sum, { ms }) => sum + ms, 0) / 1000} s`)
await browser.close()
mock?.close()
mock?.closeAllConnections()

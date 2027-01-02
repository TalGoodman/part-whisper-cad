// Takes the four pictures of docs/GUIDE.md from a running PartWhisper with an AI set up:
//
//   npm run guide -- --url http://127.0.0.1:8765
import { mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { parseArgs } from 'node:util'
import { chromium, type Page } from '@playwright/test'

const { values: options } = parseArgs({
  options: {
    url: { type: 'string', default: 'http://127.0.0.1:8765' },
    output: { type: 'string', default: fileURLToPath(new URL('../../docs/visual/guide', import.meta.url)) },
  },
})
mkdirSync(options.output, { recursive: true })

// A language that was chosen in the settings wins over the one of the browser, and the names of the
// buttons below are English.
const settings = await fetch(new URL('/api/settings', options.url)).then((answer) => answer.json() as Promise<{ language: string | null }>).catch(() => null)
if (!settings) {
  console.error(`PartWhisper does not answer at ${options.url}. Start it first.`)
  process.exit(1)
}
if (settings.language !== null && settings.language !== 'en') {
  console.error('PartWhisper is set to another language, and the pictures of the guide are English. Choose English in its settings, then start this again.')
  process.exit(1)
}

const browser = await chromium.launch()
const blank = await browser.newPage()

/** Saves the window as WebP, which is much smaller than PNG. */
async function take(page: Page, name: string): Promise<void> {
  await page.mouse.move(0, 0)
  await page.waitForTimeout(600)
  const png = (await page.screenshot()).toString('base64')
  const webp = await blank.evaluate(async (data) => {
    const image = await createImageBitmap(await (await fetch(`data:image/png;base64,${data}`)).blob())
    const canvas = Object.assign(document.createElement('canvas'), { width: image.width, height: image.height })
    canvas.getContext('2d')!.drawImage(image, 0, 0)
    return canvas.toDataURL('image/webp', 0.9).split(',')[1]!
  }, png)
  writeFileSync(join(options.output, `${name}.webp`), Buffer.from(webp, 'base64'))
}

async function open(): Promise<Page> {
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, colorScheme: 'light', locale: 'en-US' })
  await page.goto(options.url)
  await checked(page)
  return page
}

async function checked(page: Page): Promise<void> {
  await page.locator('.stage-frame[data-current="true"]').waitFor()
  await page.locator('.summary .badge.wait').first().waitFor({ state: 'detached', timeout: 120_000 })
}

const window_ = await open()
await take(window_, 'window')
await window_.getByRole('button', { name: 'Export the part' }).click()
await take(window_, 'export')
await window_.close()

const thin = await open()
const field = thin.getByRole('textbox', { name: /^Thickness/ }).or(thin.getByRole('spinbutton', { name: /^Thickness/ })).first()
await field.fill('3')
await field.press('Enter')
await thin.waitForTimeout(500)
await checked(thin)
await thin.getByRole('tab', { name: 'Results' }).click()
await take(thin, 'results')
await thin.close()

const chat = await open()
await chat.getByLabel('Describe a new part').fill('a holder for my things')
await chat.getByLabel('Describe a new part').press('Enter')
await chat.locator('.message.busy').waitFor({ state: 'attached' })
await chat.locator('.message.busy').waitFor({ state: 'detached', timeout: 300_000 })
await take(chat, 'questions')
await browser.close()
console.log(`Four pictures in ${options.output}`)

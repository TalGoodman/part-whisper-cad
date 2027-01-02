import type { Locator, Page } from '@playwright/test'
import type { Language } from '../../src/i18n/language.ts'
import { CATALOGS, type Key } from '../../src/i18n/text.ts'
import { translate } from '../../mock/texts.ts'
import { expect, onlyMade, test } from './app.ts'

// The same way through the app in every language. The names of buttons and fields come from the
// catalogs, so a text that is missing on the page is noticed here.
test.skip(...onlyMade)

/** Without the marks that only steer the direction */
const seen = (text: string) => text.replaceAll(/[\u2066-\u2069]/g, '').replaceAll('\u00a0', ' ').trim()
/** Finds this text, whatever marks are between its words */
const pattern = (text: string) => [...seen(text)].map((sign) => (sign === ' ' ? '\\s' : sign.replace(/[.*+?^${}()|[\]\\]/, '\\$&'))).join('[\\u2066-\\u2069]*')

/** Finds things by the words that this language has for them. */
class Words {
  readonly page: Page
  readonly to: Language
  constructor(page: Page, to: Language) {
    this.page = page
    this.to = to
  }
  /** A text of the page. Holes are left open. */
  text(key: Key, end = false): RegExp {
    const pieces = CATALOGS[this.to][key].split(/\{[^{}]*\}/).map(pattern)
    return new RegExp(`^\\s*${pieces.join('.*')}${end ? '\\s*$' : ''}`)
  }
  button(key: Key, end = false): Locator {
    return this.page.getByRole('button', { name: this.text(key, end) })
  }
  /** A text of the server */
  async server(text: string): Promise<RegExp> {
    return new RegExp(pattern((await translate(this.to, [text]))[0]!))
  }
}

/** Common English words that are no German ones */
const ENGLISH = /\b(?:the|is|are|of|with|for|this|and|not|part|you|your|from|to|hole|holes|prints?|without|looks)\b/i

/** Everything that is seen or read aloud. Only names that the catalog can't know stay English. */
const english = (page: Page) =>
  page.evaluate((source) => {
    const pattern = new RegExp(source, 'i')
    const found: string[] = []
    const look = (text: string | null) => text && pattern.test(text) && !/vent plate|flat plate|turned slots|fixed to the wall|with (?:screws|glue)/i.test(text) && found.push(text.trim())
    for (const element of document.body.querySelectorAll<HTMLElement>('*')) {
      // What the user typed stays as it is, and only the recorded messages are ours.
      if (element.closest('[lang="en"]:not(html), code, script, style, .message.user:not(:has(.recorded))') || !element.checkVisibility()) continue
      for (const node of element.childNodes) if (node.nodeType === Node.TEXT_NODE) look(node.textContent)
      for (const name of ['aria-label', 'aria-valuetext', 'title', 'placeholder', 'alt']) look(element.getAttribute(name))
    }
    return found
  }, ENGLISH.source)

/** No text is wider than its box, and nothing stands outside the window. */
const tooWide = (page: Page) =>
  page.evaluate(() => {
    const found: string[] = []
    if (document.documentElement.scrollWidth > innerWidth) found.push(`page ${document.documentElement.scrollWidth}`)
    for (const element of document.querySelectorAll<HTMLElement>('button, label, legend, h1, h2, h3, th, td, .badge, .part-facts, .summary')) {
      const style = getComputedStyle(element)
      const box = element.getBoundingClientRect()
      if (!box.width || !element.checkVisibility() || style.clipPath !== 'none') continue
      const name = (element.textContent || element.getAttribute('aria-label') || '').slice(0, 30)
      if (box.left < -1 || box.right > innerWidth + 1) found.push(`outside: ${name}`)
      if (style.display !== 'inline' && style.textOverflow !== 'ellipsis' && element.scrollWidth > element.clientWidth + 1) found.push(`cut off: ${name}`)
    }
    return found
  })

const LOCALES: Record<Language, string> = { en: 'en-US', de: 'de-AT', he: 'he-IL' }
const DECIMAL: Record<Language, string> = { en: '.', de: ',', he: '.' }

for (const to of ['en', 'de', 'he'] as const) {
  const clean = async (page: Page) => {
    if (to !== 'en') expect(await english(page), 'no English on the page').toEqual([])
    expect(await tooWide(page), 'every text fits').toEqual([])
  }

  test.describe(`in ${to}`, () => {
    test.use({ locale: LOCALES[to] })

    test('the main flow', async ({ app, page, address }) => {
      test.slow()
      const words = new Words(page, to)
      const view = (key: Key) => page.getByRole('radio', { name: words.text(key) })

      await test.step('the browser decides at the first start', async () => {
        await expect(page.locator('html')).toHaveAttribute('lang', to)
        await expect(page.locator('html')).toHaveAttribute('dir', to === 'he' ? 'rtl' : 'ltr')
        await app.checked()
        await expect(page.locator('.part-facts')).toContainText(await words.server('Wall bracket'))
        await expect(page.locator('.summary')).toContainText(await words.server('Looks OK'))
        await clean(page)
      })

      const width = page.locator('#slider-width')
      const field = width.locator('input[type=text]')
      const slider = width.locator('input[type=range]')

      await test.step('a slider follows the direction of the page, and results are outdated at once', async () => {
        const before = Number(await slider.inputValue())
        await slider.focus()
        // The end of the slider is on the left in Hebrew.
        await page.keyboard.press(to === 'he' ? 'ArrowLeft' : 'ArrowRight')
        expect(Number(await slider.inputValue())).toBeGreaterThan(before)
        await expect(page.locator('.summary .badge.wait').first()).toBeVisible()
        await app.checked()
      })

      await test.step('a number with a comma and one with a point', async () => {
        // Moves of the same slider within 1.2 seconds are one step, and this has to be another one.
        await page.waitForTimeout(1300)
        for (const typed of ['70,5', '71.5']) {
          await field.fill(typed)
          await field.press('Enter')
          await expect(field).toHaveValue(typed.replace(/[.,]/, DECIMAL[to]))
          await app.built()
        }
        await expect(app.size).toContainText(`71${DECIMAL[to]}5 x`)
        await clean(page)
      })

      await test.step('undo and redo', async () => {
        // Quick changes of the same slider are one step.
        await words.button('undo.what').click()
        await expect(field).toHaveValue('61')
        await clean(page)
        await words.button('redo.what').click()
        await expect(field).toHaveValue(`71${DECIMAL[to]}5`)
        await app.checked()
      })

      await test.step('every view', async () => {
        for (const mode of ['mode.stress', 'mode.bending', 'mode.print', 'mode.cut', 'mode.compare'] as const) {
          await view(mode).click()
          await expect(page.locator('.strip')).not.toBeEmpty()
          await clean(page)
        }
        await page.keyboard.press(to === 'he' ? 'ArrowLeft' : 'ArrowRight')
        await expect(app.stage).toHaveAttribute('data-mode', 'normal')
        await page.keyboard.press(to === 'he' ? 'ArrowLeft' : 'ArrowRight')
        await expect(app.stage).toHaveAttribute('data-mode', 'stress')
      })

      await test.step('the results', async () => {
        await page.getByRole('tab', { name: words.text('panel.results') }).click()
        await expect(page.getByRole('table').first()).toContainText(await words.server('Holds 5 kg'))
        await clean(page)
      })

      await test.step('the recorded chat', async () => {
        await page.locator('.replay button').click()
        await expect(page.locator('.message .recorded').first()).toContainText(words.text('recorded'))
        await app.checked()
        await clean(page)
      })

      await test.step('files and the report', async () => {
        await words.button('export.part').click()
        await clean(page)
        const [file] = await Promise.all([page.waitForEvent('download'), page.locator('.menu-panel').getByRole('button', { name: 'STEP' }).click()])
        expect(file.suggestedFilename()).toBe('wall-bracket.step')
        const [request] = await Promise.all([page.waitForRequest('**/api/report'), page.waitForEvent('download'), words.button('report.save').click()])
        const sent = request.postDataJSON() as { language: string; recipe: { name: string } }
        expect([sent.language, sent.recipe.name]).toEqual([to, 'Wall bracket'])
      })

      await test.step('saving and opening', async () => {
        await words.button('parts.saveThis').click()
        await expect(words.button('parts.isSaved')).toBeVisible()
        await words.button('parts.open').click()
        await clean(page)
        const flange = await words.server('Flange')
        await page.getByRole('region', { name: words.text('parts.examples') }).getByRole('button', { name: flange }).click()
        await app.checked()
        await expect(page.locator('.part-facts')).toContainText(flange)
        await page.getByRole('tab', { name: words.text('panel.results') }).click()
        await clean(page)
      })

      await test.step('the chat', async () => {
        const settings = (await (await page.request.get(`${address}api/settings`)).json()) as Record<string, unknown>
        expect(settings.language, 'nobody chose a language yet').toBeNull()
        await page.request.put(`${address}api/settings`, { data: { ...settings, provider: 'ollama' } })
        await page.reload()
        await app.built()
        await expect(page.locator('html')).toHaveAttribute('lang', to)
        const say = async (text: string, fresh: boolean) => {
          await page.getByLabel(words.text(fresh ? 'chat.new' : 'chat.change', true)).check()
          await page.locator('.compose textarea').fill(text)
          await page.keyboard.press('Enter')
        }
        const chat = page.locator('.chat')
        await say('A wall bracket', true)
        await expect(chat).toContainText(await words.server('Wall bracket, 60 x 50 x 60 mm, made of a floor, a wall and a rib, with 2 holes for M4 screws.'))
        await app.checked()
        await say('make it 90 mm wide', false)
        await expect(slider).toHaveValue('90')
        await app.built()
        await say('make it lighter', false)
        await expect(chat.getByText(words.text('lighter.tried'))).toBeVisible()
        await app.checked()
        await say('something expensive', false)
        await words.button('cost.no').click()
        await expect(chat).toContainText(new RegExp(pattern(CATALOGS[to]['chat.nothingSent'])))
        await say('A gear', true)
        await expect(words.button('chat.instead')).toBeVisible()
        // What the user wrote stays as it is.
        const own = page.locator('.message.user')
        await expect(own.last()).toContainText('A gear')
        await clean(page)
      })
    })

    test('the dialogs', async ({ app, page }) => {
      const words = new Words(page, to)
      await app.checked()
      await words.button('settings').click()
      await clean(page)
      await page.keyboard.press('Escape')
      await words.button('feedback').click()
      await page.locator('dialog textarea').fill('42')
      await clean(page)
    })

    test('a narrow window', async ({ app, page }) => {
      await page.setViewportSize({ width: 360, height: 800 })
      const words = new Words(page, to)
      await app.checked()
      for (const tab of ['panel.chat', 'panel.adjust', 'panel.results'] as const) {
        await page.getByRole('tab', { name: words.text(tab) }).click()
        await clean(page)
      }
      await words.button('settings').click()
      await clean(page)
    })
  })
}

test('another language is used at once and is still there after a reload', async ({ app, page }) => {
  await app.checked()
  await page.getByRole('button', { name: 'Settings' }).click()
  await page.getByLabel('עברית').click()
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
  const he = new Words(page, 'he')
  await expect(page.getByRole('heading', { name: he.text('settings') })).toBeVisible()
  await page.keyboard.press('Escape')
  expect(await english(page)).toEqual([])
  await page.reload()
  await app.checked()
  await expect(page.locator('html')).toHaveAttribute('lang', 'he')
  await he.button('settings').click()
  await page.getByLabel('English').click()
  await expect(page.locator('html')).toHaveAttribute('dir', 'ltr')
  await page.keyboard.press('Escape')
  await expect(page.locator('.summary')).toContainText('Looks OK')
})

for (const to of ['de', 'he'] as const)
  test.describe(`pictures in ${to}`, () => {
    test.use({ locale: LOCALES[to] })
    for (const [name, viewport] of [['wide', { width: 1280, height: 720 }], ['narrow', { width: 390, height: 844 }]] as const)
      test(name, async ({ app, page }) => {
        await page.setViewportSize(viewport)
        const words = new Words(page, to)
        await app.checked()
        await expect(page).toHaveScreenshot(`${to}-${name}.png`)
        await page.getByRole('tab', { name: words.text('panel.results') }).click()
        await page.mouse.move(0, 0)
        await expect(page).toHaveScreenshot(`${to}-${name}-results.png`)
        await page.locator('.results').evaluate((panel) => {
          for (let at: HTMLElement | null = panel as HTMLElement; at; at = at.parentElement) at.scrollTop = 560
        })
        await expect(page).toHaveScreenshot(`${to}-${name}-results-more.png`)
        await words.button('settings').click()
        await expect(page).toHaveScreenshot(`${to}-${name}-settings.png`)
      })
  })

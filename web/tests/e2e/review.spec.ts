import type { Page } from '@playwright/test'
import type { Recipe } from '../../src/api/schema.ts'
import { expect, onlyMade, test } from './app.ts'

test.skip(...onlyMade)

const width = (page: Page) => page.locator('#slider-width input[type=text]')
const widthIn = (recipe: Recipe) => recipe.parameters.find(({ id }) => id === 'width')!.value
const unsaved = (page: Page) => page.locator('.picker-state')

test.describe('a number that is still being typed', () => {
  test('is saved by the keyboard, and the field keeps the focus', async ({ app, page, address }) => {
    await app.checked()
    await width(page).fill('85')
    await page.keyboard.press('Control+s')
    await expect(page.locator('.save')).toHaveText('Saved')
    await expect(unsaved(page)).toHaveCount(0)
    await expect(width(page)).toBeFocused()
    await expect(width(page)).toHaveValue('85')
    const { parts } = await (await page.request.get(`${address}api/parts`)).json()
    const { recipe } = await (await page.request.get(`${address}api/parts/${parts[0].info?.id ?? parts[0].id}`)).json()
    expect(widthIn(recipe)).toBe(85)
  })

  test('is in the exported file and in the report', async ({ app, page }) => {
    await app.checked()
    await width(page).fill('85')
    const exported = page.waitForRequest(/api\/export\/step/)
    await page.getByRole('button', { name: 'Export the part' }).click()
    await page.getByRole('button', { name: /^STEP/ }).click()
    expect(widthIn((await exported).postDataJSON().recipe)).toBe(85)

    await width(page).fill('90')
    const reported = page.waitForRequest(/api\/report/)
    // The button waits for the new shape, so the first click can come too early.
    const report = page.getByRole('button', { name: 'Save a report' })
    await width(page).press('Tab')
    await report.click()
    expect(widthIn((await reported).postDataJSON().recipe)).toBe(90)
  })

  test('is undone letter by letter inside the field', async ({ app, page }) => {
    await app.checked()
    const before = await width(page).inputValue()
    await width(page).fill('85')
    await page.keyboard.press('Control+z')
    await expect(width(page)).toHaveValue(before)
    await expect(unsaved(page)).toHaveCount(0)
  })
})

test('closing the tab asks only while something is not saved', async ({ app, page }) => {
  const asked: string[] = []
  page.on('dialog', (dialog) => {
    asked.push(dialog.type())
    void dialog.accept()
  })
  await page.reload()
  await app.built()
  await width(page).fill('85')
  await width(page).press('Enter')
  await page.keyboard.press('Control+s')
  await expect(page.locator('.save')).toHaveText('Saved')
  await page.reload()
  await app.built()
  expect(asked).toEqual([])
  await width(page).fill('90')
  await width(page).press('Enter')
  await expect(unsaved(page)).toBeVisible()
  await page.reload()
  await app.built()
  expect(asked).toEqual(['beforeunload'])
})

test('closing the tab asks when a number is only typed so far', async ({ app, page }) => {
  const asked: string[] = []
  page.on('dialog', (dialog) => {
    asked.push(dialog.type())
    void dialog.accept()
  })
  await app.built()
  await width(page).fill('85')
  await page.reload()
  await app.built()
  expect(asked).toEqual(['beforeunload'])
  await expect(width(page)).toHaveValue('85')
})

test('the focus goes from one question into the next, and a failed save keeps the name', async ({ app, page }) => {
  await app.checked()
  await width(page).fill('85')
  await width(page).press('Enter')
  let broken = true
  await page.route('**/api/parts', (route) => (broken && route.request().method() === 'POST' ? route.fulfill({ status: 500, json: { code: 'error', message: 'The disk is full.' } }) : route.fallback()))
  await page.getByRole('button', { name: /^Open a part/ }).click()
  await page.getByRole('region', { name: 'Examples' }).getByRole('button', { name: 'Flange' }).click()
  await page.getByRole('button', { name: 'Save and open' }).click()
  const problem = page.getByRole('dialog', { name: 'The part was not saved' })
  await expect(problem).toBeVisible()
  expect(await problem.evaluate((dialog) => dialog.contains(document.activeElement))).toBe(true)
  await page.keyboard.press('Escape')

  await page.getByRole('button', { name: /^Open a part/ }).click()
  await page.getByRole('button', { name: 'Change the name' }).click()
  const name = page.getByLabel('Name', { exact: true })
  await name.fill('Shelf for the hall')
  await name.press('Enter')
  await expect(page.getByRole('alert')).toContainText('The disk is full.')
  await expect(name).toHaveValue('Shelf for the hall')
  broken = false
  await name.press('Enter')
  await expect(name).toHaveCount(0)
  await expect(page.locator('.picker-name')).toHaveText('Shelf for the hall')
})

test('nothing moves when a part is changed for the first time', async ({ app, page }) => {
  await app.checked()
  const top = () => page.locator('.stage-frame').evaluate((stage) => stage.getBoundingClientRect().top)
  for (const size of [1500, 1280, 940, 760, 390]) {
    await page.setViewportSize({ width: size, height: 800 })
    const before = await top()
    await page.locator('#slider-width input[type=range]').press('ArrowRight')
    await expect(unsaved(page)).toBeVisible()
    expect(await top(), `${size} px`).toBeCloseTo(before, 1)
    await page.keyboard.press('Control+z')
    await expect(unsaved(page)).toHaveCount(0)
  }
})

test('the list of parts closes when the Tab key leaves it', async ({ app, page }) => {
  await app.checked()
  const picker = page.getByRole('button', { name: /^Open a part/ })
  await picker.click()
  await expect(picker).toHaveAttribute('aria-expanded', 'true')
  await page.locator('.save').focus()
  await expect(picker).toHaveAttribute('aria-expanded', 'false')
  await expect(page.locator('.save')).toBeFocused()
})

test('the settings dialog shows what another window has changed', async ({ app, page, address }) => {
  await app.checked()
  const settings = await (await page.request.get(`${address}api/settings`)).json()
  const { provider, model, base_url, ask_above_usd, price_input_usd, price_output_usd, language, checks } = settings
  await page.request.put(`${address}api/settings`, { data: { provider, model, base_url, ask_above_usd, price_input_usd, price_output_usd, language, checks: { ...checks, safety_factor_plastic: 4.5 } } })
  await page.getByRole('button', { name: 'Settings' }).click()
  await expect(page.getByLabel(/plastic/i).first()).toHaveValue('4.5')
})

for (const [language, locale] of [['English', 'en-US'], ['German', 'de-AT'], ['Hebrew', 'he-IL']] as const) {
  test.describe(`the header in ${language}`, () => {
    test.use({ locale })
    test('keeps every button in the window, and the name readable', async ({ app, page, address }) => {
      const { recipe } = await (await page.request.get(`${address}api/examples/wall_bracket`)).json()
      await page.request.post(`${address}api/parts`, { data: { recipe: { ...recipe, name: 'A very long name for the flange of the garden pump' }, size_mm: null, picture: null, version: null } })
      await page.locator('.picker').click()
      await page.locator('.part-open').click()
      await app.built()
      await width(page).fill('85')
      await width(page).press('Enter')
      await expect(unsaved(page)).toBeVisible()
      for (const size of [1600, 1440, 1401, 1366, 1341, 1280, 1241, 996, 940, 901, 881, 821, 781, 760, 721, 520, 481, 480, 390, 360, 320]) {
        await page.setViewportSize({ width: size, height: 800 })
        const seen = await page.evaluate(() => {
          const buttons = [...document.querySelectorAll<HTMLElement>('.top button')]
          return {
            sideways: document.documentElement.scrollWidth - innerWidth,
            outside: buttons.filter((button) => button.getBoundingClientRect().left < 0 || button.getBoundingClientRect().right > innerWidth).map((button) => button.textContent),
            cut: buttons.filter((button) => button.scrollWidth > button.clientWidth + 1).map((button) => button.textContent),
          }
        })
        expect(seen, `${size} px`).toEqual({ sideways: 0, outside: [], cut: [] })
        expect((await page.locator('.picker-name').boundingBox())!.width, `${size} px`).toBeGreaterThan(110)
      }
    })
  })
}

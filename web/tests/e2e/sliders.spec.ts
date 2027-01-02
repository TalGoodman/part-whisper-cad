import { expect, onlyMade, test, type App } from './app.ts'

/** Pulls the hook of a slider with the mouse, from its value to a share of its length. */
async function pull(app: App, name: string, share: number): Promise<void> {
  const slider = app.slider(name)
  await slider.scrollIntoViewIfNeeded()
  const box = (await slider.boundingBox())!
  const [now, min, max] = await slider.evaluate((input: HTMLInputElement) => [input.value, input.min, input.max].map(Number))
  const at = (part: number) => box.x + 8 + (box.width - 16) * part
  const y = box.y + box.height / 2
  await app.page.mouse.move(at((now! - min!) / (max! - min!)), y)
  await app.page.mouse.down()
  await app.page.mouse.move(at(share), y, { steps: 8 })
  await app.page.mouse.up()
}

test('a length in millimeters, pulled with the mouse, is one step', async ({ app, page }) => {
  const width = page.getByLabel('Width, type a value')
  const before = await width.inputValue()
  await pull(app, 'Width', 0.8)
  await app.built()
  const value = await width.inputValue()
  expect(Number(value)).toBeGreaterThan(Number(before))
  await expect(app.size).toContainText(`${value} x`)
  await page.getByRole('button', { name: /^Undo: Width/ }).click()
  await expect(width).toHaveValue(before)
  await expect(page.getByRole('button', { name: 'Undo', exact: true })).toBeDisabled()
})

test('a value outside the range goes to the nearest possible one and says so', async ({ app, page }) => {
  const field = page.getByLabel('Width, type a value')
  await field.fill('9999')
  await field.press('Enter')
  await expect(page.locator('#slider-width')).toContainText('Possible from')
  await expect(field).toHaveValue((await app.slider('Width').getAttribute('max'))!)
  await field.fill('wide')
  await field.press('Enter')
  await expect(page.locator('#slider-width')).toContainText('Please type a number')
})

test('every slider of every example can be moved by one step', async ({ app, page }) => {
  await page.getByRole('button', { name: /^Open a part/ }).click()
  const names = await page.getByRole('region', { name: 'Examples' }).locator('strong').allTextContents()
  await page.keyboard.press('Escape')
  for (const name of names) {
    await app.open(name)
    const sliders = page.locator('.sliders input[type=range]')
    for (let i = 0; i < (await sliders.count()); i++) {
      const slider = sliders.nth(i)
      const before = await slider.inputValue()
      await slider.focus()
      await page.keyboard.press(before === (await slider.getAttribute('max')) ? 'ArrowLeft' : 'ArrowRight')
      await expect(slider).not.toHaveValue(before)
      await expect(page.locator('.stage-frame[data-current="true"], .stage-message.problem').first()).toBeVisible()
    }
  }
})

test.describe('the other kinds of sliders', () => {
  test.skip(...onlyMade)

  test('a length in inches', async ({ app, page }) => {
    await app.open('Vent plate')
    const field = page.getByLabel('Length, type a value')
    await expect(field).toHaveValue('4')
    await field.fill('5')
    await field.press('Enter')
    await app.built()
    await expect(app.size).toContainText('5 x 2 x 0.118 in')
    await field.fill('100 mm')
    await field.press('Enter')
    await expect(field).toHaveValue('3.937')
  })

  test('a count moves in whole steps', async ({ app, page }) => {
    await app.open('Vent plate')
    await app.slider('Number of slots').focus()
    await page.keyboard.press('ArrowLeft')
    await expect(page.getByLabel('Number of slots, type a value')).toHaveValue('6')
    await app.built()
  })

  test('an angle', async ({ app, page }) => {
    await app.open('Vent plate')
    await expect(app.slider('Slot angle')).toHaveAttribute('aria-valuetext', '15°')
    await app.slider('Slot angle').focus()
    await page.keyboard.press('End')
    await expect(page.getByLabel('Slot angle, type a value')).toHaveValue('30')
  })
})

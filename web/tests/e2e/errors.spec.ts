import { expect, onlyMade, test } from './app.ts'

test.skip(...onlyMade)

test('a part that can’t be built says why, and the last good one stays', async ({ app, page }) => {
  const size = await app.size.textContent()
  await page.route('**/api/build', async (route) => {
    const answer = (await (await route.fetch()).json()) as Record<string, unknown>
    await route.fulfill({ json: { ...answer, ok: false, mesh: null, problems: [{ level: 'error', code: 'x', message: 'The rib is thicker than the shelf.', feature: null, parameter: 'width' }] } })
  })
  await app.slider('Width').focus()
  await page.keyboard.press('ArrowRight')
  await expect(page.locator('.stage').getByRole('alert')).toContainText('The rib is thicker than the shelf.')
  await expect(page.locator('#slider-width')).toContainText('The rib is thicker')
  await expect(app.size).toHaveText(size!)
  await expect(page.locator('.summary')).not.toContainText('Looks OK')
  await page.locator('.stage').getByRole('button', { name: 'Undo the last change' }).click()
  await app.checked()
  await expect(page.locator('.stage').getByRole('alert')).toHaveCount(0)
})

test('a lost server is named, and the part goes on when it is back', async ({ app, page }) => {
  await page.route('**/api/**', (route) => route.abort())
  await app.slider('Width').focus()
  await page.keyboard.press('ArrowRight')
  await expect(page.locator('.server')).toContainText('PartWhisper is not answering')
  await page.unroute('**/api/**')
  await app.checked()
  await expect(page.locator('.server')).toHaveCount(0)
  await expect(app.size).toContainText('61 x')
})

test('checks that fail can be started again', async ({ app, page }) => {
  await app.checked()
  await page.route('**/api/checks', (route) => route.fulfill({ status: 500, json: { message: 'The checks could not run.', code: 'internal' } }))
  await app.slider('Width').focus()
  await page.keyboard.press('ArrowRight')
  await expect(page.locator('.summary')).toContainText('Could not check')
  await page.unroute('**/api/checks')
  await page.getByRole('tab', { name: 'Results' }).click()
  await page.getByRole('button', { name: /again/ }).click()
  await app.checked()
})

test.describe('slow start', () => {
  test.use({ made: { startMs: 2500 } })
  test('the page says that the program is starting', async ({ page, address }) => {
    await page.goto(address)
    await expect(page.locator('.server')).toContainText('PartWhisper is starting')
    await expect(page.locator('.stage-message')).toContainText('The CAD part is loading')
    await expect(page.locator('.part-facts')).toContainText('Wall bracket')
    await expect(page.locator('.server')).toHaveCount(0)
  })
})

test('without WebGL everything except the picture works', async ({ page, address }) => {
  await page.addInitScript(() => {
    const real = HTMLCanvasElement.prototype.getContext
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, kind: string, ...rest: unknown[]) {
      return kind.startsWith('webgl') ? null : (real as (...all: unknown[]) => unknown).call(this, kind, ...rest)
    } as typeof real
  })
  await page.goto(address)
  await expect(page.locator('.stage-message')).toContainText('The 3D view can’t start')
  await expect(page.locator('.summary')).toContainText('Looks OK')
  await expect(page.getByRole('slider', { name: 'Width', exact: true })).toBeVisible()
})

import type { Page } from '@playwright/test'
import { App, expect, onlyMade, test } from './app.ts'

// The part fills the free area over the mat, whatever order things arrive in. The picture is the one
// of a quiet start, see pictures.spec.ts.
test.skip(...onlyMade)

/** What the 3D view shows once the camera has arrived */
async function view(page: Page): Promise<string> {
  await page.waitForTimeout(700)
  return (await page.locator('.stage-frame').screenshot()).toString('base64')
}

test('the part fits when the bar of the start goes away after the first picture', async ({ page, address }) => {
  // The view hears late that it has more room, so the part is always drawn before that.
  await page.addInitScript(() => {
    const Real = window.ResizeObserver
    window.ResizeObserver = class extends Real {
      constructor(tell: ResizeObserverCallback) {
        super((entries, observer) => void setTimeout(() => tell(entries, observer), 500))
      }
    }
  })
  await page.goto(address)
  await new App(page).checked()
  await page.waitForTimeout(700)
  await expect(page).toHaveScreenshot('window.png')
})

test('the part fits when the fonts arrive late', async ({ page, address }) => {
  await page.route('**/*.woff2', async (route) => {
    await new Promise((done) => setTimeout(done, 900))
    await route.fallback()
  })
  await page.goto(address)
  await new App(page).checked()
  await page.waitForTimeout(700)
  await expect(page).toHaveScreenshot('window.png')
})

test('the part fits again when the window grows, also while the camera is moving', async ({ app, page }) => {
  await app.checked()
  const front = page.getByRole('button', { name: 'Front', exact: true })
  await front.click()
  const wanted = await view(page)
  await page.getByRole('button', { name: 'Show the whole part' }).click()
  await page.setViewportSize({ width: 1280, height: 600 })
  await page.waitForTimeout(700)
  await front.click()
  await page.setViewportSize({ width: 1280, height: 720 })
  expect(await view(page) === wanted).toBe(true)
})

test('a click without a movement chooses no view', async ({ app, page }) => {
  await app.checked()
  // The fitted picture of another window size. In the first size, a camera that stood still looks fitted too.
  await page.setViewportSize({ width: 1280, height: 600 })
  const smaller = await view(page)
  await page.setViewportSize({ width: 1280, height: 720 })
  const wanted = await view(page)
  await page.locator('.stage-frame').click({ position: { x: 40, y: 160 } })
  await page.setViewportSize({ width: 1280, height: 600 })
  expect(await view(page) === smaller).toBe(true)
  await page.setViewportSize({ width: 1280, height: 720 })
  // Turning with the mouse does choose one.
  const stage = (await page.locator('.stage-frame').boundingBox())!
  await page.mouse.move(stage.x + 40, stage.y + 160)
  await page.mouse.down()
  await page.mouse.move(stage.x + 140, stage.y + 210, { steps: 5 })
  await page.mouse.up()
  const chosen = await view(page)
  expect(chosen === wanted).toBe(false)
  await page.setViewportSize({ width: 1280, height: 600 })
  await page.waitForTimeout(300)
  await page.setViewportSize({ width: 1280, height: 720 })
  expect(await view(page) === chosen).toBe(true)
})

test('a view that the user has chosen stays', async ({ app, page }) => {
  await app.checked()
  const fitted = await view(page)
  await page.locator('.stage-frame').focus()
  for (const key of ['ArrowLeft', '+', '+']) await page.keyboard.press(key)
  const chosen = await view(page)
  expect(chosen === fitted).toBe(false)
  await page.setViewportSize({ width: 1280, height: 600 })
  await page.waitForTimeout(300)
  await page.setViewportSize({ width: 1280, height: 720 })
  expect(await view(page) === chosen).toBe(true)
})

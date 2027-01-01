import { expect, onlyMade, test } from './app.ts'

// Look at every changed picture before you store it with: npm run e2e -- --update-snapshots
test.skip(...onlyMade)

test('the whole window', async ({ app, page }) => {
  await app.checked()
  await expect(page).toHaveScreenshot('window.png')
})

test('the whole window in the dark', async ({ app, page }) => {
  await page.emulateMedia({ colorScheme: 'dark' })
  await app.checked()
  await page.getByRole('tab', { name: 'Results' }).click()
  await expect(page).toHaveScreenshot('window-dark.png')
})

test('a slider marks its dimension', async ({ app, page }) => {
  await app.checked()
  await app.slider('Shelf depth').focus()
  await page.keyboard.press('ArrowRight')
  await app.checked()
  await expect(page).toHaveScreenshot('slider.png')
})

for (const [name, file] of [['Stress', 'stress'], ['Bending', 'bending'], ['Printing', 'printing'], ['Cut open', 'cut'], ['Before, after', 'compare']] as const)
  test(`the view ${name}`, async ({ app, page }) => {
    await page.getByLabel('Width, type a value').fill('85')
    await page.keyboard.press('Enter')
    await app.checked()
    await app.view(name).click()
    await expect(page.locator('.strip')).not.toBeEmpty()
    if (name === 'Before, after') await expect(page.locator('.strip')).toContainText('Weight')
    await expect(page.locator('.stage')).toHaveScreenshot(`view-${file}.png`)
  })

for (const size of ['card', 'battery'])
  test(`a ${size} beside the part`, async ({ app, page }) => {
    await app.checked()
    await page.getByLabel('Show something beside').selectOption(size)
    await expect(page.locator('.stage')).toHaveScreenshot(`size-${size}.png`)
  })

test.describe('a narrow window', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  test('shows one panel at a time and never scrolls sideways', async ({ app, page }) => {
    await app.checked()
    await expect(page).toHaveScreenshot('narrow.png')
    for (const tab of ['Chat', 'Adjust', 'Results']) {
      await page.getByRole('tab', { name: tab }).click()
      await expect(page.locator(`#panel-${tab.toLowerCase()}`)).toBeVisible()
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
    }
    await page.getByRole('tab', { name: 'Chat' }).click()
    await expect(page).toHaveScreenshot('narrow-chat.png')
  })
})

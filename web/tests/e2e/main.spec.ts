import { expect, onlyMade, test } from './app.ts'

test('the first start shows a checked example without any AI', async ({ app, page }) => {
  await app.checked()
  await expect(page.locator('.part-facts')).toContainText('Wall bracket')
  await expect(page.locator('.summary')).toContainText('Strength')
  await expect(page.getByText('This is an example')).toBeVisible()
  await page.getByRole('tab', { name: 'Results' }).click()
  await expect(page.getByRole('table')).toContainText('5 kg')
  // The chat asks for an AI, but everything else works without one.
  await expect(page.getByText('Describing your own part needs an AI')).toBeVisible()
})

test('the results stay readable under the mouse', async ({ app, page }) => {
  await app.checked()
  const cover = page.locator('.summary button')
  await cover.hover()
  // The button lies over the text. With a background of its own, it would hide the strength.
  await expect(cover).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)')
  await cover.click()
  await expect(page.getByRole('tab', { name: 'Results' })).toHaveAttribute('aria-selected', 'true')
})

test('every example can be opened', async ({ app, page }) => {
  await page.getByRole('button', { name: /^Open a part/ }).click()
  const names = await page.getByRole('region', { name: 'Examples' }).locator('strong').allTextContents()
  await page.keyboard.press('Escape')
  expect(names.length).toBeGreaterThanOrEqual(3)
  for (const name of names) await app.open(name)
})

test('a slider changes the part, and results are outdated until they are checked again', async ({ app, page }) => {
  await app.checked()
  const slider = app.slider('Width')
  const before = await app.size.textContent()
  await slider.focus()
  await page.keyboard.press('ArrowRight')
  await expect(page.locator('.summary')).toContainText('Outdated')
  await app.checked()
  await expect(app.size).not.toHaveText(before!)
  await expect(page.locator('#slider-width').getByRole('button', { name: 'You said so' })).toBeVisible()
})

test('undo and redo, by button and by keyboard', async ({ app, page }) => {
  const field = page.getByLabel('Width, type a value')
  const before = await field.inputValue()
  await field.fill('85')
  await field.press('Enter')
  await app.built()
  await expect(app.size).toContainText('85 x')
  await page.getByRole('button', { name: /^Undo: Width/ }).click()
  await app.built()
  await expect(app.size).toContainText(`${before} x`)
  await expect(field).toHaveValue(before)
  await page.getByRole('button', { name: /^Redo: Width/ }).click()
  await expect(field).toHaveValue('85')
  await app.stage.focus()
  await page.keyboard.press('Control+z')
  await expect(field).toHaveValue(before)
  await page.keyboard.press('Control+Shift+z')
  await expect(field).toHaveValue('85')
})

test('all six views', async ({ app, page }) => {
  await app.checked()
  for (const [name, text] of [
    ['Stress', 'Most stress'],
    ['Bending', 'times larger'],
    ['Printing', 'Printed'],
    ['Cut open', 'Other side'],
    ['Before, after', 'no earlier version'],
  ] as const) {
    await app.view(name).click()
    await expect(app.view(name)).toBeChecked()
    await expect(page.locator('.strip')).toContainText(text)
  }
  await app.view('Part').click()
  await expect(page.locator('.strip')).toBeEmpty()
  // With the keyboard too.
  await page.keyboard.press('ArrowRight')
  await expect(app.view('Stress')).toBeFocused()
  await expect(app.stage).toHaveAttribute('data-mode', 'stress')
})

test('the before and after view compares the weights', async ({ app, page }) => {
  const field = page.getByLabel('Width, type a value')
  await field.fill('85')
  await field.press('Enter')
  await app.built()
  await app.view('Before, after').click()
  await expect(page.locator('.strip')).toContainText(/Weight: .+ before, .+ now/)
})

test('the recorded chat is marked and changes the part', async ({ app, page }) => {
  const play = page.locator('.replay button')
  await expect(page.locator('.replay')).toContainText('Recorded')
  await play.click()
  await expect(page.locator('.message .recorded').first()).toBeVisible()
  await app.built()
  await expect(page.getByRole('button', { name: /^Undo: Recorded chat/ })).toBeEnabled()
})

test('all files and the report can be saved', async ({ app, page }) => {
  await app.checked()
  for (const [name, ending] of [['3MF', '.3mf'], ['STL', '.stl'], ['STEP', '.step'], ['PDF drawing', '.pdf'], ['CadQuery script', '.py']] as const) {
    await page.getByRole('button', { name: 'Export the part' }).click()
    const [file] = await Promise.all([page.waitForEvent('download'), page.locator('.menu-panel').getByRole('button', { name }).click()])
    expect(file.suggestedFilename()).toMatch(new RegExp(`\\${ending}$`))
  }
  const [request, file] = await Promise.all([page.waitForRequest('**/api/report'), page.waitForEvent('download'), page.getByRole('button', { name: 'Save a report' }).click()])
  expect(file.suggestedFilename()).toMatch(/\.html$/)
  const { pictures } = request.postDataJSON() as { pictures: { title: string; png: string }[] }
  expect(pictures).toHaveLength(4)
  for (const { png } of pictures) expect(Buffer.from(png, 'base64').subarray(1, 4).toString()).toBe('PNG')
})

test('the part is still there after a reload', async ({ app, page }) => {
  const field = page.getByLabel('Width, type a value')
  await field.fill('85')
  await field.press('Enter')
  await app.built()
  await page.reload()
  await app.built()
  await expect(field).toHaveValue('85')
})

test('pointing at a label marks its slider', async ({ app, page }) => {
  await app.slider('Width').focus()
  await expect(page.locator('#slider-width')).toHaveClass(/active/)
  await app.slider('Height').focus()
  await expect(page.locator('#slider-width')).not.toHaveClass(/active/)
})

test('the menus work with the keyboard only', async ({ app, page }) => {
  await page.getByRole('button', { name: /^Open a part/ }).focus()
  await page.keyboard.press('Enter')
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('button', { name: /^Open a part/ })).toBeFocused()
  await expect(page.locator('.part-facts')).not.toContainText('Wall bracket')
  await app.built()
})

test.describe('with made-up answers', () => {
  test.skip(...onlyMade)
  test.use({ made: { anonymousUrl: 'https://example.com/feedback' } })

  test.beforeEach(async ({ app, page, address }) => {
    const settings = (await (await page.request.get(`${address}api/settings`)).json()) as Record<string, unknown>
    await page.request.put(`${address}api/settings`, { data: { ...settings, provider: 'ollama' } })
    await page.reload()
    await app.built()
  })

  const say = async (page: import('@playwright/test').Page, text: string) => {
    await page.locator('.compose textarea').fill(text)
    await page.keyboard.press('Enter')
  }

  test('questions are buttons, and the answers give a part', async ({ app, page }) => {
    await say(page, 'A hook for my coat')
    await page.getByRole('button', { name: '5 kg', exact: true }).click()
    await page.getByRole('button', { name: 'With screws' }).click()
    await expect(page.locator('.chat')).toContainText('Wall bracket, 60 x 50 x 60 mm')
    await app.checked()
    await expect(page.getByRole('button', { name: '2 kg', exact: true })).toBeDisabled()
  })

  test('a chat change is one step that can be undone', async ({ app, page }) => {
    await page.getByLabel('Change this part').check()
    await say(page, 'make it 90 mm wide')
    await expect(page.getByLabel('Width, type a value')).toHaveValue('90')
    await app.built()
    await expect(page.locator('.slider.changed')).toHaveCount(1)
    await page.getByRole('button', { name: /^Undo: Chat/ }).click()
    await expect(page.getByLabel('Width, type a value')).toHaveValue('60')
    await expect(page.locator('.slider.changed')).toHaveCount(0)
  })

  test('make it lighter shows both weights', async ({ app, page }) => {
    await page.getByLabel('Change this part').check()
    await say(page, 'make it lighter')
    await expect(page.locator('.chat')).toContainText(/\d+ g before, \d+ g now/)
    await app.checked()
  })

  test('costs are asked for first', async ({ app, page }) => {
    await page.getByLabel('Change this part').check()
    await say(page, 'something expensive')
    await page.getByRole('button', { name: 'Don’t send' }).click()
    await expect(page.locator('.chat')).toContainText('nothing was charged')
    await app.built()
  })

  test('what is not possible comes with an alternative', async ({ app, page }) => {
    await say(page, 'A gear')
    await page.getByRole('button', { name: /^Try instead/ }).click()
    await expect(page.locator('.compose textarea')).toHaveValue(/a round disc/)
    await app.built()
  })

  test('the feedback preview is exactly what the link holds', async ({ app, page }) => {
    await app.built()
    await page.getByRole('button', { name: 'Send feedback' }).click()
    await page.getByLabel('Your message').fill('The labels overlap.')
    const link = page.getByRole('link', { name: 'Open the form on GitHub' })
    await expect(page.getByText('GitHub is public.')).toBeVisible()
    await expect(page.getByTestId('preview')).toContainText('The labels overlap.')
    const fields = new URL((await link.getAttribute('href'))!).searchParams
    expect([...fields.keys()].sort()).toEqual(['message', 'template', 'version'])
    await page.getByLabel('Anonymously').check()
    const hidden = new URL((await page.getByRole('link', { name: 'Open the anonymous form' }).getAttribute('href'))!)
    expect(hidden.search).toBe('')
    expect(hidden.hash).toContain('labels')
    await page.keyboard.press('Escape')
    await expect(page.locator('dialog')).toHaveCount(0)
  })

  test('a key is sent once and kept nowhere in the browser', async ({ app, page }) => {
    await app.built()
    await page.getByRole('button', { name: 'Settings' }).click()
    await page.getByRole('radio', { name: /Anthropic/ }).check()
    // Made up for this test
    const key = 'made-up-test-value'
    await page.getByLabel('Key', { exact: true }).fill(key)
    await page.getByRole('button', { name: 'Save and test' }).click()
    await expect(page.locator('dialog')).toContainText('Works.')
    await expect(page.getByLabel('Key', { exact: true })).toHaveValue('')
    await expect(page.getByRole('button', { name: 'Delete key' })).toBeVisible()
    await page.getByRole('button', { name: 'Save', exact: true }).click()
    await expect(page.locator('dialog')).toHaveCount(0)
    const kept = await page.evaluate(() => JSON.stringify({ ...localStorage, ...sessionStorage }) + document.documentElement.outerHTML + location.href)
    expect(kept).not.toContain(key)
  })

  test('other limits start the checks again', async ({ app, page }) => {
    await app.checked()
    await page.getByRole('button', { name: 'Settings' }).click()
    await page.getByLabel(/Printed plastic/).fill('20')
    await page.getByRole('button', { name: 'Save', exact: true }).click()
    await expect(page.locator('dialog')).toHaveCount(0)
    await app.checked()
    await page.getByRole('tab', { name: 'Results' }).click()
    await expect(page.locator('.results')).toContainText('wanted 20')
  })
})

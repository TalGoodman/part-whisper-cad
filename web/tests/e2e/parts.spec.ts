import type { AddressInfo } from 'node:net'
import type { Server } from 'node:http'
import type { Page } from '@playwright/test'
import { MadeUpParts } from '../../mock/parts-store.ts'
import { mockServer } from '../../mock/server.ts'
import { App, expect, onlyMade, test } from './app.ts'

const picker = (page: Page) => page.getByRole('button', { name: /^Open a part/ })
const own = (page: Page) => page.getByRole('region', { name: 'Your parts' })
const rows = (page: Page) => own(page).locator('.part-row strong')
const saveButton = (page: Page) => page.getByRole('button', { name: /^(Save this part|This part is saved)$/ })
const width = (page: Page) => page.getByLabel('Width, type a value')

async function setWidth(page: Page, value: string): Promise<void> {
  await width(page).fill(value)
  await width(page).press('Enter')
}

test.describe('saved parts', () => {
  test.skip(...onlyMade)

  test('save, find, open, delete and bring back, also after a restart', async ({ browser }) => {
    const parts = new MadeUpParts()
    const start = async (port: number): Promise<Server> => {
      const server = mockServer({ checksMs: 300, parts })
      await new Promise<void>((done) => server.listen(port, '127.0.0.1', done))
      return server
    }
    const stop = async (server: Server) => {
      server.closeAllConnections()
      await new Promise((done) => server.close(done))
    }
    let server = await start(0)
    const { port } = server.address() as AddressInfo
    const address = `http://127.0.0.1:${port}/`
    const first = await (await browser.newContext()).newPage()
    await first.goto(address)
    await new App(first).built()

    // One click saves, and nothing was marked as not saved before.
    await expect(first.getByText('Not saved')).toHaveCount(0)
    await saveButton(first).click()
    await expect(saveButton(first)).toHaveText('Saved')
    await setWidth(first, '85')
    await expect(first.getByText('Not saved')).toBeVisible()
    await first.keyboard.press('Control+s')
    await expect(saveButton(first)).toHaveText('Saved')
    await expect(first.getByText('Not saved')).toHaveCount(0)
    expect(parts.all().parts).toMatchObject([{ name: 'Wall bracket', version: 2, has_picture: true }])
    expect(parts.all().parts[0]!.size_mm![0]).toBe(85)

    // A second one with its own name.
    await picker(first).click()
    await first.getByRole('button', { name: 'Save as a new part' }).click()
    await first.getByLabel('Name', { exact: true }).fill('Shelf for the hall')
    await first.keyboard.press('Enter')
    await expect(picker(first)).toContainText('Shelf for the hall')
    await expect(first.locator('.part-facts')).toContainText('Shelf for the hall')
    await first.context().close()

    // Another start of the program and another window: nothing is left but the saved parts.
    await stop(server)
    server = await start(port)
    const page = await (await browser.newContext()).newPage()
    await page.goto(address)
    const app = new App(page)
    await app.built()
    await expect(width(page)).toHaveValue('60')
    await picker(page).click()
    await expect(rows(page)).toHaveText(['Shelf for the hall', 'Wall bracket'])
    const picture = own(page).locator('img').first()
    await expect.poll(() => picture.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(100)
    await page.keyboard.type('hall')
    await expect(rows(page)).toHaveText(['Shelf for the hall'])
    await page.keyboard.press('Enter')
    await expect(page.locator('.menu-panel')).toHaveCount(0)
    await expect(picker(page)).toContainText('Shelf for the hall')
    await app.checked()
    await expect(width(page)).toHaveValue('85')
    await expect(page.getByText('This is your saved part')).toBeVisible()

    // Changes are not lost when another part is opened.
    await setWidth(page, '90')
    await app.built()
    await picker(page).click()
    await page.getByRole('region', { name: 'Examples' }).getByRole('button', { name: 'Flange' }).click()
    const question = page.getByRole('dialog', { name: 'Save your changes first?' })
    await expect(question).toContainText('Shelf for the hall')
    await page.keyboard.press('Escape')
    await expect(question).toHaveCount(0)
    await expect(width(page)).toHaveValue('90')
    await picker(page).click()
    await page.getByRole('region', { name: 'Examples' }).getByRole('button', { name: 'Flange' }).click()
    await question.getByRole('button', { name: 'Save and open' }).click()
    await expect(page.locator('.part-facts')).toContainText('Flange')
    expect(parts.all().parts.find(({ name }) => name === 'Shelf for the hall')!.size_mm![0]).toBe(90)

    // Delete with the keyboard, and bring it back.
    await picker(page).focus()
    await page.keyboard.press('Enter')
    await page.getByRole('button', { name: 'Delete “Shelf for the hall”' }).focus()
    await page.keyboard.press('Enter')
    await expect(own(page)).toContainText('“Shelf for the hall” was deleted.')
    await expect(own(page).getByRole('button', { name: 'Undo' })).toBeFocused()
    await expect(rows(page)).toHaveText(['Wall bracket'])
    await page.keyboard.press('Enter')
    await expect(rows(page)).toHaveText(['Shelf for the hall', 'Wall bracket'])
    await expect(own(page).getByRole('button', { name: /^Shelf for the hall/ })).toBeFocused()
    await page.getByRole('button', { name: 'Delete “Shelf for the hall”' }).click()
    await expect(rows(page)).toHaveText(['Wall bracket'])
    await page.reload()
    await app.built()
    await picker(page).click()
    await expect(rows(page)).toHaveText(['Wall bracket'])
    await page.context().close()
    await stop(server)
  })

  test('two windows that save the same part', async ({ app, page, context, address }) => {
    await saveButton(page).click()
    await expect(saveButton(page)).toHaveText('Saved')
    const other = await context.newPage()
    await other.goto(address)
    await picker(other).click()
    await rows(other).first().click()
    await expect(saveButton(other)).toHaveText('Saved')
    await setWidth(other, '85')
    await saveButton(other).click()
    await expect(saveButton(other)).toHaveText('Saved')
    await setWidth(page, '70')
    await saveButton(page).click()
    const question = page.getByRole('dialog', { name: 'Saved in another window' })
    await question.getByRole('button', { name: 'Keep both' }).click()
    await expect(saveButton(page)).toHaveText('Saved')
    await picker(page).click()
    await expect(rows(page)).toHaveCount(2)
    await page.keyboard.press('Escape')
    await app.built()
  })

  test.describe('a full library', () => {
    test.use({ made: { parts: new MadeUpParts(0) } })
    test('says what to do, and the part stays', async ({ app, page }) => {
      await setWidth(page, '85')
      await app.built()
      await saveButton(page).click()
      await expect(page.getByRole('dialog', { name: 'The part was not saved' })).toContainText('Delete one that you no longer need')
      await page.getByRole('button', { name: 'OK' }).click()
      await expect(page.getByText('Not saved')).toBeVisible()
      await expect(width(page)).toHaveValue('85')
    })
  })

  test.describe('a narrow window', () => {
    test.use({ viewport: { width: 390, height: 844 } })
    test('has everything too, and never scrolls sideways', async ({ app, page }) => {
      await setWidth(page, '85')
      await app.built()
      await expect(page.getByText('Not saved')).toBeVisible()
      await saveButton(page).click()
      await expect(page.getByText('Not saved')).toHaveCount(0)
      await picker(page).click()
      await expect(rows(page)).toHaveText(['Wall bracket'])
      const box = (await page.locator('.menu-panel').boundingBox())!
      expect(box.x).toBeGreaterThanOrEqual(0)
      expect(box.x + box.width).toBeLessThanOrEqual(390)
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
      await page.getByRole('button', { name: 'Delete “Wall bracket”' }).click()
      await own(page).getByRole('button', { name: 'Undo' }).click()
      await expect(rows(page)).toHaveText(['Wall bracket'])
    })
  })
})

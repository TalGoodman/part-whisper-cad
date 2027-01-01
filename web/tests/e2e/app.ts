import type { AddressInfo } from 'node:net'
import { test as base, expect, type Locator, type Page } from '@playwright/test'
import { mockServer, type MockOptions } from '../../mock/server.ts'

const REAL = process.env.PART_WHISPER_URL
export const onlyMade = [Boolean(REAL), 'Needs the made-up server'] as const

export class App {
  readonly page: Page
  readonly stage: Locator
  constructor(page: Page) {
    this.page = page
    this.stage = page.locator('.stage-frame')
  }

  /** The 3D view shows the part that the sliders describe. */
  async built(): Promise<void> {
    await expect(this.stage).toHaveAttribute('data-current', 'true')
  }

  /** The results belong to the part that is shown. */
  async checked(): Promise<void> {
    await this.built()
    await expect(this.page.locator('.summary .badge.wait')).toHaveCount(0)
  }

  async open(example: string): Promise<void> {
    await this.page.getByRole('button', { name: /^Open a part/ }).click()
    await this.page.getByRole('region', { name: 'Examples' }).getByRole('button', { name: example }).click()
    const shown = this.page.locator('.part-facts', { hasText: example })
    const question = this.page.getByRole('button', { name: 'Open without saving' })
    await expect(shown.or(question).first()).toBeVisible()
    if (await question.isVisible()) await question.click()
    await expect(shown).toBeVisible()
    await this.built()
  }

  slider(name: string): Locator {
    return this.page.getByRole('slider', { name, exact: true })
  }

  view(name: string): Locator {
    return this.page.getByRole('radiogroup', { name: 'View' }).getByRole('radio', { name })
  }

  get size(): Locator {
    return this.page.locator('.part-facts span')
  }
}

/** Set `made` in a file or a group to change the made-up server of each test. */
export const test = base.extend<{ made: MockOptions; app: App; address: string }>({
  made: [{}, { option: true }],
  address: async ({ made }, use) => {
    if (REAL) return use(REAL)
    const server = mockServer({ checksMs: 300, chatMs: 100, ...made })
    await new Promise<void>((done) => server.listen(0, '127.0.0.1', done))
    await use(`http://127.0.0.1:${(server.address() as AddressInfo).port}/`)
    server.closeAllConnections()
    server.close()
  },
  app: async ({ page, address }, use) => {
    const problems: string[] = []
    const outside: string[] = []
    page.on('pageerror', (error) => problems.push(error.message))
    page.on('console', (message) => message.type() === 'error' && !message.text().includes('Failed to load resource') && problems.push(message.text()))
    page.on('request', (request) => !/^(blob|data):/.test(request.url()) && !request.url().startsWith(new URL(address).origin) && outside.push(request.url()))
    await page.goto(address)
    const app = new App(page)
    await app.built()
    await use(app)
    expect(problems, 'no errors in the page').toEqual([])
    expect(outside, 'nothing is loaded from outside').toEqual([])
  },
})

export { expect }

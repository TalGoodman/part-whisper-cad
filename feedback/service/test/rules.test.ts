/**
 * Runs the Worker inside Node, with SQLite in place of D1. It needs no packages and no account, so
 * `uv run pytest tests/feedback` can start it everywhere. runtime.test.ts repeats it in workerd.
 */

import assert from 'node:assert/strict'
import { timingSafeEqual } from 'node:crypto'
import { readdirSync, readFileSync } from 'node:fs'
import { DatabaseSync, type SQLInputValue } from 'node:sqlite'
import { it } from 'node:test'
import worker from '../src/index.ts'
import { MAX_MESSAGE, network, senderHash } from '../src/rules.ts'
import { ORIGIN, suite, type Turnstile } from './suite.ts'

const folder = (path: string) => new URL(path, import.meta.url)
const read = (path: string) => readFileSync(folder(path), 'utf8')

// Cloudflare's runtime has this function in "subtle", Node has it elsewhere.
Object.assign(crypto.subtle, { timingSafeEqual: (a: ArrayBuffer, b: ArrayBuffer) => timingSafeEqual(Buffer.from(a), Buffer.from(b)) })

/** The few functions of D1 that the Worker uses. */
function database(sqlite: DatabaseSync) {
  const prepare = (command: string, values: SQLInputValue[] = []) => ({
    bind: (...next: SQLInputValue[]) => prepare(command, next),
    first: async () => sqlite.prepare(command).get(...values) ?? null,
    all: async () => ({ results: sqlite.prepare(command).all(...values) }),
    run: async () => ({ meta: { changes: Number(sqlite.prepare(command).run(...values).changes) } }),
  })
  return { prepare, batch: (all: ReturnType<typeof prepare>[]) => Promise.all(all.map((one) => one.run())) }
}

suite(async (settings, turnstile: Turnstile) => {
  const sqlite = new DatabaseSync(':memory:')
  for (const name of readdirSync(folder('../migrations/')).sort()) sqlite.exec(read(`../migrations/${name}`))
  const env = { ...settings, DATABASE: database(sqlite) }
  const realFetch = globalThis.fetch
  globalThis.fetch = async (address, init) => {
    assert.equal(String(address), 'https://challenges.cloudflare.com/turnstile/v0/siteverify')
    turnstile.asked.push(JSON.parse(String(init?.body)))
    return turnstile.answer()
  }
  const { fetch, scheduled } = worker as unknown as {
    fetch: (request: Request, env: object) => Promise<Response>
    scheduled: (event: { scheduledTime: number }, env: object) => Promise<void>
  }
  return {
    call: (path, init) => fetch(new Request(ORIGIN + path, init), env),
    cleanUp: (scheduledTime) => scheduled({ scheduledTime }, env),
    sql: async (command, ...values) => sqlite.prepare(command).all(...values),
    close: async () => {
      globalThis.fetch = realFetch
      if (sqlite.isOpen) sqlite.close()
    },
  }
})

it('changes the code of a sender every day, and never shows the address in it', async () => {
  const code = await senderHash('key', '2027-01-01', '192.0.2.1')
  assert.match(code, /^[0-9a-f]{64}$/)
  assert.equal(code, await senderHash('key', '2027-01-01', '192.0.2.1'))
  assert.notEqual(code, await senderHash('key', '2027-01-02', '192.0.2.1'))
  assert.notEqual(code, await senderHash('other key', '2027-01-01', '192.0.2.1'))
})

it('shortens IPv6 addresses to their network', () => {
  assert.equal(network('2001:DB8:1:2:3:4:5:6'), '2001:db8:1:2')
  assert.equal(network('2001:db8::1'), '2001:db8:0:0')
  assert.equal(network('::1'), '0:0:0:0')
  assert.equal(network('::ffff:192.0.2.7'), '192.0.2.7')
  assert.equal(network('192.0.2.7'), '192.0.2.7')
})

it('has a page without inline code, with the same limits and strict headers', () => {
  const page = read('../public/index.html')
  const script = read('../public/page.js')
  assert.ok(!/<script(?![^>]*\bsrc=)/.test(page) && !/\son\w+=|\sstyle=/.test(page))
  assert.ok(page.includes(`maxlength="${MAX_MESSAGE}"`))
  assert.ok(!/innerHTML|insertAdjacentHTML|document\.write|eval\(/.test(script))
  assert.ok(script.includes('location.hash') && !script.includes('location.search'))

  const rules = read('../public/_headers')
  const policy = /Content-Security-Policy: (.*)/.exec(rules)![1]!
  assert.ok(policy.startsWith("default-src 'none'") && !policy.includes('unsafe'))
  assert.deepEqual(
    [...new Set(policy.match(/https?:[^\s;]+/g))],
    ['https://challenges.cloudflare.com'],
  )
  for (const name of ['Strict-Transport-Security', 'X-Content-Type-Options', 'X-Frame-Options', 'Referrer-Policy', 'Permissions-Policy']) {
    assert.ok(rules.includes(`${name}:`), name)
  }
})

it('tells what happens with a message', () => {
  const page = read('../public/index.html')
  for (const words of ['90 days', 'IP address', 'Cloudflare', 'personal details', 'AI']) assert.ok(page.includes(words), words)
})

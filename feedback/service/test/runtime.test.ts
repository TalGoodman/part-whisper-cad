/** The tests of suite.ts in workerd, the runtime of Cloudflare, with a local D1. Needs `cf build` first. */

import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { it } from 'node:test'
import { fileURLToPath } from 'node:url'
import { convertV4MiniflareOptions, Miniflare, Response as LocalResponse } from 'miniflare'
import { ORIGIN, suite, type Settings, type Turnstile } from './suite.ts'

const path = (name: string) => fileURLToPath(new URL(name, import.meta.url))
const BUILT = path('../.cloudflare/output/v1/workers/default/')
const config = JSON.parse(readFileSync(`${BUILT}worker.config.json`, 'utf8'))

const run = (settings: Settings, turnstile: Turnstile) =>
  new Miniflare(convertV4MiniflareOptions({
    modules: true,
    scriptPath: `${BUILT}bundle/index.js`,
    compatibilityDate: config.compatibilityDate,
    bindings: { ...settings },
    d1Databases: ['DATABASE'],
    outboundService: async (request: { url: string; json(): Promise<unknown> }) => {
      assert.equal(request.url, 'https://challenges.cloudflare.com/turnstile/v0/siteverify')
      turnstile.asked.push((await request.json()) as Turnstile['asked'][number])
      const answer = turnstile.answer()
      return new LocalResponse(await answer.text(), { status: answer.status })
    },
  }))

suite(async (settings, turnstile) => {
  const local = run(settings, turnstile)
  const database = await local.getD1Database('DATABASE')
  for (const name of readdirSync(path('../migrations')).sort()) {
    const commands = readFileSync(path(`../migrations/${name}`), 'utf8').replace(/^--.*$/gm, '').split(';')
    for (const command of commands) if (command.trim()) await database.prepare(command).run()
  }
  const worker = await local.getWorker()
  return {
    call: async (where, init) => (await local.dispatchFetch(ORIGIN + where, init as never)) as unknown as Response,
    cleanUp: async (time) => void (await worker.scheduled({ scheduledTime: new Date(time), cron: '17 3 * * *' })),
    sql: async (command, ...values) => (await database.prepare(command).bind(...values).all()).results,
    close: () => local.dispose(),
  }
})

it('is set up without stored logs, with one cron trigger and with secrets that have no value', () => {
  const { enabled, logs, traces } = config.observability
  assert.deepEqual([enabled, logs.enabled, logs.invocationLogs, traces.enabled], [false, false, false, false])
  assert.equal(config.previewUrls, false)
  assert.deepEqual(config.triggers, [{ type: 'scheduled', schedule: '17 3 * * *' }])
  for (const name of ['TURNSTILE_SECRET', 'READ_TOKEN', 'SENDER_KEY']) assert.deepEqual(config.env[name], { type: 'secret' })
})

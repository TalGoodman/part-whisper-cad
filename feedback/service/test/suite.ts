/** The same tests for both ways to run the Worker: inside Node, and in Cloudflare's own runtime. */

import assert from 'node:assert/strict'
import { afterEach, beforeEach, it } from 'node:test'

export const SETTINGS = {
  HOSTNAME: 'form.example',
  SITEKEY: 'made-up-site-key',
  TURNSTILE_SECRET: 'made-up-turnstile-secret',
  READ_TOKEN: 'made-up-read-token-that-is-long-enough',
  SENDER_KEY: 'made-up-sender-key',
}
export const ORIGIN = 'https://form.example'

export type Settings = Record<keyof typeof SETTINGS, string>
export interface Service {
  call(path: string, init?: RequestInit): Promise<Response>
  /** The cron trigger */
  cleanUp(time: number): Promise<void>
  sql(command: string, ...values: (string | number)[]): Promise<Record<string, unknown>[]>
  close(): Promise<void>
}
/** What the made-up Turnstile answers, and what it was asked. */
export interface Turnstile {
  answer: () => Response
  asked: { secret: string; response: string; remoteip?: string }[]
}
export type Start = (settings: Settings, turnstile: Turnstile) => Promise<Service>

const today = () => new Date().toISOString().slice(0, 10)
const GOOD = { success: true, action: 'feedback', hostname: 'form.example', 'error-codes': [] }

export function suite(start: Start) {
  let service: Service
  let turnstile: Turnstile

  beforeEach(async () => {
    turnstile = { answer: () => Response.json(GOOD), asked: [] }
    service = await start(SETTINGS, turnstile)
  })
  afterEach(() => service.close())

  const post = (fields: object | string, headers: Record<string, string> = {}, sender = '192.0.2.1') =>
    service.call('/api/messages', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Origin: ORIGIN, 'CF-Connecting-IP': sender, ...headers },
      body: typeof fields === 'string' ? fields : JSON.stringify(fields),
    })
  const text = { type: 'idea', message: 'Hallo שלום 👋', version: '0.1.0', token: 'fresh' }
  const reader = { Authorization: `Bearer ${SETTINGS.READ_TOKEN}` }
  const stored = () => service.sql('SELECT * FROM messages')

  it('stores the three fields and the day, and nothing about the sender', async () => {
    const response = await post(text, { 'User-Agent': 'browser-of-the-sender' })
    assert.equal(response.status, 201)
    const [row, ...more] = await stored()
    assert.equal(more.length, 0)
    const { id, ...rest } = row!
    assert.match(String(id), /^[0-9a-f-]{36}$/)
    assert.deepEqual({ ...rest }, { day: today(), type: 'idea', message: text.message, version: '0.1.0', handled: 0 })
    const everything = JSON.stringify([await stored(), await service.sql('SELECT * FROM counters')])
    for (const secret of ['192.0.2.1', 'browser-of-the-sender', 'fresh']) assert.ok(!everything.includes(secret))
  })

  it('asks Turnstile with the secret and the token, without the address of the sender', async () => {
    await post(text)
    assert.deepEqual(turnstile.asked, [{ secret: SETTINGS.TURNSTILE_SECRET, response: 'fresh' }])
  })

  const refusals: Record<string, () => Response> = {
    'no success': () => Response.json({ success: false, 'error-codes': ['timeout-or-duplicate'] }),
    'success as text': () => Response.json({ ...GOOD, success: 'true' }),
    'another action': () => Response.json({ ...GOOD, action: 'login' }),
    'no action': () => Response.json({ ...GOOD, action: undefined }),
    'another host': () => Response.json({ ...GOOD, hostname: 'evil.example' }),
    'a host that only ends the same': () => Response.json({ ...GOOD, hostname: 'x.form.example' }),
    'an error': () => new Response('down', { status: 500 }),
    'no JSON': () => new Response('<html>'),
  }
  for (const [name, reply] of Object.entries(refusals)) {
    it(`refuses when Turnstile answers with ${name}`, async () => {
      turnstile.answer = reply
      assert.equal((await post(text)).status, 403)
      assert.deepEqual(await stored(), [])
    })
  }

  it('takes only the known fields, in their limits', async () => {
    const wrong: (object | string)[] = [
      'not json', '[]', 'null', '"text"',
      { ...text, email: 'x' },
      { ...text, token: undefined },
      { ...text, type: 'spam' },
      { ...text, message: '' },
      { ...text, message: ' \n\u0000\t ' },
      { ...text, message: 'x'.repeat(2001) },
      { ...text, message: { toString: 'x' } },
      { ...text, version: '<b>1</b>' },
      { ...text, version: '1'.repeat(21) },
      { ...text, token: '' },
      { ...text, token: 'x'.repeat(2049) },
    ]
    for (const fields of wrong) assert.equal((await post(fields)).status, 400, JSON.stringify(fields).slice(0, 80))
    assert.deepEqual(turnstile.asked, [])
    assert.equal((await post({ ...text, message: 'ש'.repeat(2000), version: '' })).status, 201)
    assert.equal((await stored())[0]!.version, 'unknown')
  })

  it('stops reading a body that is too long', async () => {
    assert.equal((await post('x'.repeat(40_000))).status, 413)
  })

  it('takes messages only from its own page', async () => {
    assert.equal((await post(text, { Origin: 'https://evil.example' })).status, 403)
    assert.equal((await post(text, { Origin: 'null' })).status, 403)
    assert.equal((await post(text, { 'Content-Type': 'text/plain' })).status, 415)
    assert.deepEqual(await stored(), [])
  })

  it('stores hostile text as plain text', async () => {
    const message = "'); DROP TABLE messages; -- <script>alert(1)</script>"
    assert.equal((await post({ ...text, message })).status, 201)
    assert.equal((await stored())[0]!.message, message)
  })

  it('takes ten requests a day from one sender, also when they fail or come at once', async () => {
    turnstile.answer = () => Response.json({ success: false })
    await Promise.all(Array.from({ length: 4 }, () => post(text)))
    turnstile.answer = () => Response.json(GOOD)
    const answers = await Promise.all(Array.from({ length: 9 }, () => post(text)))
    assert.deepEqual(answers.map((answer) => answer.status).sort(), [...Array<number>(6).fill(201), 429, 429, 429])
    assert.equal((await stored()).length, 6)
    assert.equal((await post(text, {}, '192.0.2.2')).status, 201)
  })

  it('counts one IPv6 network as one sender', async () => {
    for (let number = 1; number <= 10; number++) await post(text, {}, `2001:db8:0:1::${number}`)
    assert.equal((await post(text, {}, '2001:0db8:0000:0001:ffff::1')).status, 429)
    assert.equal((await post(text, {}, '2001:db8:0:2::1')).status, 201)
  })

  it('takes 200 messages a day, also after some of them were deleted', async () => {
    await service.sql("INSERT INTO counters VALUES (?, 'all', 199)", today())
    const answers = await Promise.all([1, 2, 3].map((number) => post(text, {}, `192.0.2.${number}`)))
    assert.deepEqual(answers.map((answer) => answer.status).sort(), [201, 429, 429])
    await service.sql('DELETE FROM messages')
    assert.equal((await post(text, {}, '192.0.2.9')).status, 429)
  })

  it('deletes messages after 90 days, and the sender codes after one', async () => {
    const day = (ago: number) => new Date(Date.now() - ago * 86_400_000).toISOString().slice(0, 10)
    for (const ago of [0, 89, 90, 91, 400]) {
      await service.sql("INSERT INTO messages (id, day, type, message, version) VALUES (?, ?, 'idea', 'x', '1')", String(ago), day(ago))
    }
    for (const ago of [0, 1, 2]) await service.sql("INSERT INTO counters VALUES (?, 'code', 1)", day(ago))
    await service.cleanUp(Date.now())
    assert.deepEqual((await stored()).map((row) => row.id).sort(), ['0', '89'])
    assert.deepEqual((await service.sql('SELECT day FROM counters')).map((row) => row.day), [day(0)])
  })

  it('lets only the secret token read and delete', async () => {
    await post(text)
    const id = String((await stored())[0]!.id)
    const wrong = [undefined, '', 'Bearer', 'Bearer ', `Bearer ${SETTINGS.READ_TOKEN}x`, SETTINGS.READ_TOKEN, 'Basic x', 'Bearer undefined']
    for (const Authorization of wrong) {
      const headers = Authorization === undefined ? undefined : { Authorization }
      for (const [path, method] of [
        ['/api/messages', 'GET'],
        [`/api/messages/${id}`, 'DELETE'],
        [`/api/messages/${id}/handled`, 'POST'],
      ] as const) {
        const response = await service.call(path, { method, headers })
        assert.equal(response.status, 401)
        const body = await response.text()
        assert.ok(!body.includes(SETTINGS.READ_TOKEN) && !body.includes('Hallo'))
      }
    }
    assert.equal((await stored()).length, 1)
  })

  it('lists what is not handled yet, marks and deletes', async () => {
    await post(text)
    await post({ ...text, message: 'second' })
    const list = async () => {
      const { messages } = (await (await service.call('/api/messages', { headers: reader })).json()) as { messages: Record<string, string>[] }
      return messages
    }
    const [first, second] = await list()
    assert.deepEqual(Object.keys(first!).sort(), ['day', 'id', 'message', 'type', 'version'])
    assert.equal(second!.message, 'second')

    const change = (path: string, method: string) => service.call(`/api/messages/${path}`, { method, headers: reader })
    assert.equal((await change(`${first!.id}/handled`, 'POST')).status, 200)
    assert.deepEqual((await list()).map((row) => row.id), [second!.id])
    assert.equal((await change(second!.id!, 'DELETE')).status, 200)
    assert.equal((await change(second!.id!, 'DELETE')).status, 404)
    assert.deepEqual((await stored()).map((row) => row.id), [first!.id])
    assert.equal((await change('1%20OR%201=1', 'DELETE')).status, 404)
    assert.equal((await change(first!.id!, 'PUT')).status, 405)
  })

  it('answers with strict headers, also for errors', async () => {
    for (const response of [await service.call('/api/settings'), await service.call('/nothing'), await post('x')]) {
      assert.match(response.headers.get('Content-Security-Policy')!, /default-src 'none'.*frame-ancestors 'none'/)
      assert.equal(response.headers.get('Cache-Control'), 'no-store')
      assert.equal(response.headers.get('X-Content-Type-Options'), 'nosniff')
      assert.equal(response.headers.get('Access-Control-Allow-Origin'), null)
      assert.equal(response.headers.get('Set-Cookie'), null)
      assert.match(response.headers.get('Content-Type')!, /^application\/json/)
    }
  })

  it('hides the cause of an error', async () => {
    await service.sql('DROP TABLE messages')
    const response = await post(text)
    assert.equal(response.status, 500)
    assert.ok(!/table|sql|d1/i.test(await response.text()))
  })

  for (const missing of ['HOSTNAME', 'SITEKEY', 'TURNSTILE_SECRET', 'SENDER_KEY'] as const) {
    it(`stays closed without ${missing}`, async () => {
      await service.close()
      service = await start({ ...SETTINGS, [missing]: '' }, turnstile)
      assert.deepEqual(await (await service.call('/api/settings')).json(), { open: false })
      assert.equal((await post(text)).status, 503)
      assert.deepEqual(await stored(), [])
    })
  }

  it('lets nobody read when there is no token or a short one', async () => {
    for (const READ_TOKEN of ['', 'short']) {
      await service.close()
      service = await start({ ...SETTINGS, READ_TOKEN }, turnstile)
      const response = await service.call('/api/messages', { headers: { Authorization: `Bearer ${READ_TOKEN}` } })
      assert.equal(response.status, 401)
    }
  })
}

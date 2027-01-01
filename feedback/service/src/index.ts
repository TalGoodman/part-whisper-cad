import { ACTION, dayOf, firstKeptDay, isReader, LIST_SIZE, MAX_BODY, PER_DAY, PER_SENDER, readSubmission, senderHash } from './rules.ts'

const SITEVERIFY = 'https://challenges.cloudflare.com/turnstile/v0/siteverify'

/** For the answers of this code. The page itself gets its headers from public/_headers. */
const HEADERS = {
  'Cache-Control': 'no-store',
  'Content-Security-Policy': "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
  'Cross-Origin-Resource-Policy': 'same-origin',
  'Referrer-Policy': 'no-referrer',
  'Strict-Transport-Security': 'max-age=31536000',
  'X-Content-Type-Options': 'nosniff',
  'X-Frame-Options': 'DENY',
}

const answer = (status: number, body: object, more: Record<string, string> = {}) =>
  Response.json(body, { status, headers: { ...HEADERS, ...more } })
const refuse = (status: number, message: string) => answer(status, { message })

/** Until the host name and the site key are filled in, nobody can send anything. */
const isOpen = (env: Env) => Boolean(env.HOSTNAME && env.SITEKEY && env.TURNSTILE_SECRET && env.SENDER_KEY)

export default {
  async fetch(request, env): Promise<Response> {
    try {
      return await route(request, env)
    } catch (error) {
      // Only the kind of error: its text could hold a part of the message.
      console.error(JSON.stringify({ failed: error instanceof Error ? error.name : 'unknown' }))
      return refuse(500, 'Something went wrong here. Nothing was stored. Please try again later.')
    }
  },

  async scheduled(controller, env): Promise<void> {
    await env.DATABASE.batch([
      env.DATABASE.prepare('DELETE FROM messages WHERE day < ?').bind(firstKeptDay(controller.scheduledTime)),
      env.DATABASE.prepare('DELETE FROM counters WHERE day < ?').bind(dayOf(controller.scheduledTime)),
    ])
  },
} satisfies ExportedHandler<Env>

async function route(request: Request, env: Env): Promise<Response> {
  const { pathname } = new URL(request.url)
  const { method } = request
  if (pathname === '/api/settings' && method === 'GET') {
    return answer(200, isOpen(env) ? { open: true, sitekey: env.SITEKEY } : { open: false })
  }
  if (pathname === '/api/messages' && method === 'POST') return submit(request, env)

  const item = /^\/api\/messages\/([0-9a-f-]{36})(\/handled)?$/.exec(pathname)
  if (pathname !== '/api/messages' && !item) return refuse(404, 'There is nothing here.')
  if (!(await isReader(request.headers.get('Authorization'), env.READ_TOKEN))) {
    return answer(401, { message: 'Only the project can read and delete messages.' }, { 'WWW-Authenticate': 'Bearer' })
  }
  if (!item) return method === 'GET' ? list(env) : refuse(405, 'This is not possible.')
  const [, id, handled] = item
  if (handled && method === 'POST') return change(env, 'UPDATE messages SET handled = 1 WHERE id = ?', id!)
  if (!handled && method === 'DELETE') return change(env, 'DELETE FROM messages WHERE id = ?', id!)
  return refuse(405, 'This is not possible.')
}

async function submit(request: Request, env: Env): Promise<Response> {
  if (!isOpen(env)) return refuse(503, 'This form is not open yet. Please use GitHub.')
  if (request.headers.get('Origin') !== new URL(request.url).origin) return refuse(403, 'Please use the form on this page.')
  if (request.headers.get('Content-Type')?.split(';')[0]?.trim() !== 'application/json') return refuse(415, 'This could not be read.')
  const body = await readBody(request)
  if (body === null) return refuse(413, 'This is too long.')
  const sent = readSubmission(body)
  if (typeof sent === 'string') return refuse(400, sent)

  const day = dayOf(Date.now())
  const sender = await senderHash(env.SENDER_KEY, day, request.headers.get('CF-Connecting-IP') ?? '')
  if (!(await count(env, day, sender, PER_SENDER))) return refuse(429, 'That was a lot for one day. Please come back tomorrow.')
  if (!(await isHuman(sent.token, env))) return refuse(403, 'The check against bots did not work. Please try it again.')
  if (!(await count(env, day, 'all', PER_DAY))) {
    return refuse(429, 'This form takes no more messages today. Please come back tomorrow or use GitHub.')
  }
  await env.DATABASE.prepare('INSERT INTO messages (id, day, type, message, version) VALUES (?, ?, ?, ?, ?)')
    .bind(crypto.randomUUID(), day, sent.type, sent.message, sent.version)
    .run()
  return answer(201, { message: 'Thank you. Your message has arrived.' })
}

/** Reads at most MAX_BODY bytes, whatever the sender says about the length. */
async function readBody(request: Request): Promise<string | null> {
  if (!request.body) return ''
  const parts: Uint8Array[] = []
  let size = 0
  for await (const part of request.body) {
    size += part.byteLength
    if (size > MAX_BODY) return null
    parts.push(part)
  }
  return new Blob(parts).text()
}

/** Counts one more in a single step, so that requests at the same moment can't pass the limit. */
async function count(env: Env, day: string, name: string, limit: number): Promise<boolean> {
  const row = await env.DATABASE.prepare(
    `INSERT INTO counters (day, name, count) VALUES (?1, ?2, 1)
     ON CONFLICT (day, name) DO UPDATE SET count = count + 1 WHERE count < ?3 RETURNING count`,
  )
    .bind(day, name, limit)
    .first()
  return row !== null
}

/** Asks Cloudflare. Every doubt and every error counts as "no". The address of the sender is not passed on. */
async function isHuman(token: string, env: Env): Promise<boolean> {
  try {
    const response = await fetch(SITEVERIFY, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ secret: env.TURNSTILE_SECRET, response: token }),
      signal: AbortSignal.timeout(10_000),
    })
    if (!response.ok) return false
    const result: { success?: unknown; action?: unknown; hostname?: unknown } = await response.json()
    return result.success === true && result.action === ACTION && result.hostname === env.HOSTNAME
  } catch {
    return false
  }
}

async function list(env: Env): Promise<Response> {
  const { results } = await env.DATABASE.prepare(
    'SELECT id, day, type, message, version FROM messages WHERE handled = 0 ORDER BY day, rowid LIMIT ?',
  )
    .bind(LIST_SIZE)
    .all()
  return answer(200, { messages: results })
}

async function change(env: Env, command: string, id: string): Promise<Response> {
  const { meta } = await env.DATABASE.prepare(command).bind(id).run()
  return meta.changes ? answer(200, { message: 'Done.' }) : refuse(404, 'There is no such message.')
}

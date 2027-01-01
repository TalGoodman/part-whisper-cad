/** The fixed rules of the service, without any access to the database or the network. */

export const MAX_MESSAGE = 2000
export const MAX_BODY = 32_768
export const PER_SENDER = 10
export const PER_DAY = 200
export const KEEP_DAYS = 90
export const LIST_SIZE = 250
export const ACTION = 'feedback'

const TYPES = ['problem', 'idea', 'other'] as const
const FIELDS = ['message', 'token', 'type', 'version']
/** Everything but line breaks and tabs. */
// eslint-disable-next-line no-control-regex
const CONTROL = /[\u0000-\u0008\u000b-\u001f\u007f]/g

export interface Submission {
  type: (typeof TYPES)[number]
  message: string
  version: string
  token: string
}

/** The checked fields, or a sentence for the sender. */
export function readSubmission(body: string): Submission | string {
  let data: unknown
  try {
    data = JSON.parse(body)
  } catch {
    return 'This could not be read.'
  }
  if (typeof data !== 'object' || data === null || Array.isArray(data)) return 'This could not be read.'
  const fields = data as Record<string, unknown>
  if (Object.keys(fields).sort().join() !== FIELDS.join()) return 'Only type, message and version can be sent.'

  const type = TYPES.find((known) => known === fields.type)
  if (!type) return 'Choose what it is about.'
  if (typeof fields.message !== 'string') return 'Write a message first.'
  const message = fields.message.replace(/\r\n?/g, '\n').replace(CONTROL, '').toWellFormed().trim()
  if (!message) return 'Write a message first.'
  if (message.length > MAX_MESSAGE) return `The message is longer than ${MAX_MESSAGE} characters.`
  if (typeof fields.version !== 'string' || !/^[0-9A-Za-z.+-]{0,20}$/.test(fields.version)) {
    return 'The app version looks wrong. You can leave it empty.'
  }
  if (typeof fields.token !== 'string' || !fields.token || fields.token.length > 2048) {
    return 'Wait until the check against bots is done.'
  }
  return { type, message, version: fields.version || 'unknown', token: fields.token }
}

export function dayOf(time: number): string {
  return new Date(time).toISOString().slice(0, 10)
}

/** The first day that is kept. Everything older is deleted. */
export function firstKeptDay(time: number): string {
  return dayOf(time - (KEEP_DAYS - 1) * 86_400_000)
}

/** One home or office usually has a whole IPv6 network, so only its first half counts. */
export function network(address: string): string {
  if (address.includes('.')) return address.slice(address.lastIndexOf(':') + 1)
  if (!address.includes(':')) return address
  const [start = '', end] = address.toLowerCase().split('::')
  const first = start ? start.split(':') : []
  const last = end ? end.split(':') : []
  const middle = end === undefined ? [] : Array<string>(Math.max(0, 8 - first.length - last.length)).fill('0')
  return [...first, ...middle, ...last]
    .slice(0, 4)
    .map((part) => part.replace(/^0+(?=.)/, ''))
    .join(':')
}

const bytes = (text: string) => new TextEncoder().encode(text)

/** Stands for a sender during one day. Without the secret key it can't be traced back. */
export async function senderHash(key: string, day: string, address: string): Promise<string> {
  const secret = await crypto.subtle.importKey('raw', bytes(key), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign'])
  const hash = await crypto.subtle.sign('HMAC', secret, bytes(`${day}|${network(address)}`))
  return Array.from(new Uint8Array(hash), (byte) => byte.toString(16).padStart(2, '0')).join('')
}

/** Takes the same time for every wrong token. An empty or short expected token never matches. */
export async function isReader(header: string | null, expected: string | undefined): Promise<boolean> {
  const given = header?.startsWith('Bearer ') ? header.slice(7) : ''
  const [a, b] = await Promise.all([given, expected ?? ''].map((text) => crypto.subtle.digest('SHA-256', bytes(text))))
  return crypto.subtle.timingSafeEqual(a!, b!) && (expected ?? '').length >= 32
}

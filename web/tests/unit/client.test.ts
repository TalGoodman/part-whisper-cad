import { afterEach, expect, it, vi } from 'vitest'
import { api, ApiError } from '../../src/api/client.ts'
import { setLanguage } from '../../src/i18n/language.ts'
import { say } from '../../src/i18n/text.ts'
import { bracket } from './examples.ts'

const answer = (body: BodyInit | null, init: ResponseInit = {}) => vi.stubGlobal('fetch', vi.fn(async () => new Response(body, init)))

afterEach(() => setLanguage('en'))

it('sends JSON to addresses of this computer only', async () => {
  answer('{}')
  await api.build(bracket())
  const [address, options] = vi.mocked(fetch).mock.calls[0]!
  expect(address).toBe('/api/build')
  expect(options).toMatchObject({ method: 'POST', headers: { 'content-type': 'application/json' } })
  expect(JSON.parse(options!.body as string)).toEqual({ recipe: bracket() })
})

it('shows the message of the server', async () => {
  answer('{"message": "Still starting.", "code": "starting"}', { status: 503 })
  await expect(api.health()).rejects.toMatchObject({ message: 'Still starting.', code: 'starting', lost: false })
})

it('has its own words for an answer that is no JSON', async () => {
  answer('<html>', { status: 500 })
  await expect(api.health()).rejects.toThrow('error 500')
})

it('says when nobody answers', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new TypeError('failed'))))
  const error = await api.health().catch((problem: unknown) => problem)
  expect(error).toBeInstanceOf(ApiError)
  expect((error as ApiError).lost).toBe(true)
})

it('takes the file name from the server', async () => {
  answer('data', { headers: { 'content-disposition': 'attachment; filename="wall-bracket.step"' } })
  expect((await api.exportPart('step', bracket())).name).toBe('wall-bracket.step')
  answer('data')
  expect((await api.exportPart('pdf', bracket())).name).toBe('part.pdf')
  answer('data')
  expect((await api.exportPart('script', bracket())).name).toBe('part.py')
  answer('data')
  expect((await api.exportPart('3mf', bracket())).name).toBe('part.3mf')
})

it('fetches the texts of an answer in the language of the page before the answer is used', async () => {
  setLanguage('he')
  const calls: [string, unknown][] = []
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const sent = init?.body ? JSON.parse(init.body as string) : null
    calls.push([url, sent])
    return new Response(JSON.stringify(url.endsWith('texts') ? { texts: (sent.texts as string[]).map(() => 'נבדק') } : { id: '1', message: 'Checking a thing' }))
  }))
  const job = await api.job('1')
  expect(job.message).toBe('Checking a thing')
  expect(say(job.message)).toBe('נבדק')
  expect(calls.at(-1)).toEqual(['/api/texts', { language: 'he', texts: ['Checking a thing'] }])
})

it('asks for the report in the language of the page', async () => {
  answer('<html>')
  setLanguage('de')
  await api.report(bracket(), [])
  expect(JSON.parse(vi.mocked(fetch).mock.calls[0]![1]!.body as string)).toMatchObject({ language: 'de' })
})

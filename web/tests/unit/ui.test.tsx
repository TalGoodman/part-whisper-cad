// @vitest-environment happy-dom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { Api } from '../../src/api/client.ts'
import { build, checks } from '../../mock/answers.ts'
import type { SettingsView } from '../../src/api/schema.ts'
import { SessionContext } from '../../src/state/context.ts'
import { partKey } from '../../src/state/recipe.ts'
import type { State } from '../../src/state/session.ts'
import { Chat } from '../../src/ui/Chat.tsx'
import { Explained } from '../../src/ui/explain.tsx'
import { FeedbackDialog } from '../../src/ui/FeedbackDialog.tsx'
import { Results, summary } from '../../src/ui/Results.tsx'
import { SettingsDialog } from '../../src/ui/SettingsDialog.tsx'
import { Sliders } from '../../src/ui/Sliders.tsx'
import { Session } from '../../src/state/session.ts'
import { example, examples } from './examples.ts'

const SETTINGS: SettingsView = {
  provider: 'none', model: '', base_url: '', ask_above_usd: 0.15, price_input_usd: null, price_output_usd: null,
  checks: { safety_factor_plastic: 3, safety_factor_metal: 2, printer: { nozzle_mm: 0.4, min_wall_mm: 1.2, bed_mm: [220, 220, 250], overhang_deg: 45, unsupported_hole_mm: 8, bridge_mm: 10 } },
  has_key: { anthropic: false, openai_compatible: false },
}

const shown = example('wall_bracket')
const key = partKey(shown.recipe)
const ready = (change: Partial<State> = {}): State => ({
  ...new Session({} as Api).getState(),
  server: 'ready', version: '0.1.0', examples: examples.map(({ info }) => info), example: shown,
  steps: [{ id: 1, recipe: shown.recipe, note: '', at: 0 }], at: 0, live: shown.recipe,
  built: { key, recipe: shown.recipe, result: build(shown.recipe) },
  checks: { key, result: checks(shown.recipe, SETTINGS) },
  settings: SETTINGS,
  links: { version: '0.1.0', github_url: 'https://github.com/x/y/issues/new', anonymous_url: null },
  ...change,
})

/** The interface with a fixed state. Every action is recorded instead of done. */
function show(element: React.ReactNode, state = ready()) {
  const actions = { setParameter: vi.fn(), setLocked: vi.fn(), playRecorded: vi.fn(), chat: vi.fn(), answer: vi.fn(), makeLighter: vi.fn(), checkAgain: vi.fn(), confirmCost: vi.fn(), saveSettings: vi.fn(), refreshSettings: vi.fn() }
  const session = { ...actions, getState: () => state, subscribe: () => () => undefined } as unknown as Session
  return { ...render(<SessionContext value={session}>{element}</SessionContext>), ...actions }
}

beforeEach(() => {
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
    this.open = true
  }
})
afterEach(cleanup)

const sliders = (recipe = shown.recipe) => <Sliders recipe={recipe} active={null} changed={[]} problems={[]} onPoint={() => undefined} />

it('has a slider for every parameter, in its group, with where the value came from', () => {
  show(sliders())
  expect(screen.getAllByRole('slider')).toHaveLength(shown.recipe.parameters.length)
  for (const { group, label } of shown.recipe.parameters) expect(within(screen.getByRole('region', { name: group })).getByRole('slider', { name: label })).toBeTruthy()
  expect(screen.getAllByText('Standard').length + screen.getAllByText('Assumed').length + screen.queryAllByText('You said so').length).toBe(shown.recipe.parameters.length)
})

it('takes typed values, moves them to an allowed one and says so', () => {
  const { setParameter } = show(sliders())
  const field = screen.getByLabelText('Width, type a value')
  fireEvent.change(field, { target: { value: '9999' } })
  fireEvent.keyDown(field, { key: 'Enter' })
  const width = shown.recipe.parameters.find(({ id }) => id === 'width')!
  expect(setParameter).toHaveBeenCalledWith('width', width.max, true)
  expect(screen.getByRole('status').textContent).toContain(`Possible from ${width.min} mm`)
  setParameter.mockClear()
  fireEvent.change(field, { target: { value: 'wide' } })
  fireEvent.keyDown(field, { key: 'Enter' })
  expect(setParameter).not.toHaveBeenCalled()
  expect(screen.getByRole('status').textContent).toContain('type a number')
})

it('locks a value by its tag', () => {
  const { setLocked } = show(sliders())
  const row = document.getElementById('slider-height')!
  fireEvent.click(within(row).getByRole('button', { name: 'Assumed' }))
  expect(setLocked).toHaveBeenCalledWith('height', true)
})

it('says every status in words, not only by color', () => {
  show(<Results onMode={() => undefined} />)
  const table = screen.getByRole('table')
  for (const row of within(table).getAllByRole('row').slice(1)) expect(row.textContent).toMatch(/Met|Not met|Look|Could not check|Checking/i)
})

it('never shows old results as current', () => {
  const now = summary(ready())
  expect(now.strength.word).not.toContain('Outdated')
  const changed = structuredClone(shown.recipe)
  changed.parameters[0]!.value += 1
  const old = summary(ready({ live: changed }))
  expect(old.strength).toEqual({ tone: 'wait', word: 'Outdated, checking again' })
  expect(old.printing).toEqual(old.strength)
  expect(old.wishes.tone).toBe('wait')
  const wrongHash = ready()
  wrongHash.checks!.result = { ...wrongHash.checks!.result, recipe_hash: 'other' }
  expect(summary(wrongHash).strength.tone).toBe('wait')
})

it('marks the recorded chat and plays it without an AI', () => {
  const { playRecorded } = show(<Chat onSettings={() => undefined} />)
  expect(screen.getByText('Recorded')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: new RegExp(shown.recorded_chat[0]!.message) }))
  expect(playRecorded).toHaveBeenCalled()
})

it('opens the settings when no AI is set up', () => {
  const onSettings = vi.fn()
  const { chat } = show(<Chat onSettings={onSettings} />)
  const field = screen.getByRole('textbox')
  fireEvent.change(field, { target: { value: 'A hook' } })
  fireEvent.keyDown(field, { key: 'Enter' })
  expect(onSettings).toHaveBeenCalled()
  expect(chat).not.toHaveBeenCalled()
  expect((field as HTMLTextAreaElement).value).toBe('A hook')
})

it('sends the answers once every question has one', () => {
  const questions = [
    { id: 'a', text: 'How heavy?', choices: [{ id: '1', label: 'Light' }, { id: '2', label: 'Heavy' }] },
    { id: 'b', text: 'How fixed?', choices: [{ id: '3', label: 'Glue' }] },
  ]
  const request = { message: 'x', recipe: null, history: [], answers: {}, cost_confirmed: false }
  const { answer } = show(<Chat onSettings={() => undefined} />, ready({ chat: [{ id: 7, kind: 'questions', text: 'Two things.', questions, request, done: false }] }))
  fireEvent.click(screen.getByRole('button', { name: 'Heavy' }))
  expect(answer).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'Glue' }))
  expect(answer).toHaveBeenCalledWith(7, { a: '2', b: '3' })
})

it('shows texts as text, never as a page', () => {
  const evil = '<img src=x onerror="alert(1)"><b>bold</b>'
  show(<Chat onSettings={() => undefined} />, ready({ chat: [{ id: 1, kind: 'answer', text: evil }] }))
  expect(screen.getByText(evil)).toBeTruthy()
  expect(document.querySelector('img, b')).toBeNull()
})

it('previews exactly what the feedback link holds', () => {
  show(<FeedbackDialog onClose={() => undefined} />)
  expect(screen.queryByRole('link')).toBeNull()
  fireEvent.change(screen.getByRole('textbox'), { target: { value: 'The labels overlap.' } })
  const preview = () => screen.getByTestId('preview').textContent!
  const fields = () => new URL(screen.getByRole('link').getAttribute('href')!).searchParams
  expect(preview()).toContain('The labels overlap.')
  expect(preview()).not.toContain('"parameters"')
  expect([...fields().keys()].sort()).toEqual(['message', 'template', 'version'])
  expect(screen.getByText('GitHub is public.')).toBeTruthy()
  fireEvent.click(screen.getByRole('checkbox'))
  expect(preview()).toContain('"parameters"')
})

it('explains a word by keyboard', () => {
  show(<Explained text="No supports needed" />)
  const word = screen.getByRole('button', { name: 'supports' })
  fireEvent.focus(word)
  expect(screen.getByRole('tooltip').textContent).toContain('3D printer')
  fireEvent.keyDown(window, { key: 'Escape' })
  expect(screen.queryByRole('tooltip')).toBeNull()
})

it('takes the price of an unknown model, and keeps an empty field as unknown', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 503 })))
  const { saveSettings } = show(<SettingsDialog onClose={() => undefined} />, ready({ settings: { ...SETTINGS, provider: 'openai_compatible', base_url: 'https://example.com/v1', model: 'm' } }))
  fireEvent.change(screen.getByLabelText(/Price for input/), { target: { value: '0.25' } })
  fireEvent.change(screen.getByLabelText(/Price for output/), { target: { value: '2' } })
  fireEvent.change(screen.getByLabelText(/Price for output/), { target: { value: '' } })
  const button = screen.getByRole<HTMLButtonElement>('button', { name: 'Save and test' })
  fireEvent.click(button)
  expect(button.disabled).toBe(true)
  await vi.waitFor(() => expect(button.disabled).toBe(false))
  expect(saveSettings.mock.calls[0]![0]).toMatchObject({ price_input_usd: 0.25, price_output_usd: null })
  vi.unstubAllGlobals()
})

it('asks for the key again when the address of the service changes', async () => {
  const sent: { url: string; body: unknown }[] = []
  vi.stubGlobal('fetch', vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === 'PUT') sent.push({ url: String(url), body: JSON.parse(String(init.body)) })
    return new Response(JSON.stringify({ provider: 'openai_compatible', reachable: true, message: 'Connected.', models: [] }), { headers: { 'content-type': 'application/json' } })
  }))
  show(<SettingsDialog onClose={() => undefined} />, ready({ settings: { ...SETTINGS, provider: 'openai_compatible', base_url: 'https://one.example.com/v1', model: 'm', has_key: { anthropic: false, openai_compatible: true } } }))
  const key = screen.getByLabelText<HTMLInputElement>('Key')
  expect(key.placeholder).toContain('A key is stored')
  // Another path on the same computer keeps the key, another computer does not.
  fireEvent.change(screen.getByLabelText('Address'), { target: { value: 'https://one.example.com/v2' } })
  expect(key.placeholder).toContain('A key is stored')
  fireEvent.change(screen.getByLabelText('Address'), { target: { value: 'https://two.example.com/v1' } })
  expect(key.placeholder).toBe('')
  expect(screen.getByText(/belongs to the old address/)).toBeTruthy()
  fireEvent.change(key, { target: { value: 'made-up-key' } })
  const button = screen.getByRole<HTMLButtonElement>('button', { name: 'Save and test' })
  fireEvent.click(button)
  await vi.waitFor(() => expect(button.disabled).toBe(false))
  expect(sent).toEqual([{ url: expect.stringContaining('keys/openai_compatible'), body: { key: 'made-up-key', address: 'https://two.example.com/v1' } }])
  expect(key.placeholder).toContain('A key is stored')
  vi.unstubAllGlobals()
})

it('never fills in a model that the user did not choose', async () => {
  const status = { provider: 'ollama', reachable: true, message: 'Connected with qwen3.5:9b.', models: ['another:8b', 'qwen3.5:9b'] }
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(status), { headers: { 'content-type': 'application/json' } })))
  show(<SettingsDialog onClose={() => undefined} />, ready({ settings: { ...SETTINGS, provider: 'ollama' } }))
  const button = screen.getByRole<HTMLButtonElement>('button', { name: 'Save and test' })
  fireEvent.click(button)
  await vi.waitFor(() => expect(button.disabled).toBe(false))
  expect(screen.getByText(/Connected with qwen3.5:9b/)).toBeTruthy()
  expect(screen.getByLabelText<HTMLInputElement>('Model').value).toBe('')
  vi.unstubAllGlobals()
})

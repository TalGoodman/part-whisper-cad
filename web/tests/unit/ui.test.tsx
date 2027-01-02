// @vitest-environment happy-dom
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api, type Api } from '../../src/api/client.ts'
import { build, checks } from '../../mock/answers.ts'
import { learn } from '../../src/i18n/answers.ts'
import { setLanguage } from '../../src/i18n/language.ts'
import { said } from '../../src/i18n/text.ts'
import { NumberInput } from '../../src/ui/number.tsx'
import type { ChecksResult, SavedPartInfo, SettingsView } from '../../src/api/schema.ts'
import { SessionContext } from '../../src/state/context.ts'
import { partKey, withParameter } from '../../src/state/recipe.ts'
import type { State } from '../../src/state/session.ts'
import { Chat } from '../../src/ui/Chat.tsx'
import { Explained } from '../../src/ui/explain.tsx'
import { FeedbackDialog } from '../../src/ui/FeedbackDialog.tsx'
import { Header } from '../../src/ui/Header.tsx'
import { NameDialog, PartsMenu, SaveButton, SaveDialogs } from '../../src/ui/Parts.tsx'
import { Results, summary, SummaryStrip, tableRows } from '../../src/ui/Results.tsx'
import { SettingsDialog } from '../../src/ui/SettingsDialog.tsx'
import { Sliders } from '../../src/ui/Sliders.tsx'
import { Session } from '../../src/state/session.ts'
import { example, examples } from './examples.ts'

const SETTINGS: SettingsView = {
  provider: 'none', model: '', base_url: '', ask_above_usd: 0.15, price_input_usd: null, price_output_usd: null,
  checks: { safety_factor_plastic: 3, safety_factor_metal: 2, printer: { nozzle_mm: 0.4, min_wall_mm: 1.2, bed_mm: [220, 220, 250], overhang_deg: 45, unsupported_hole_mm: 8, bridge_mm: 10 } },
  has_key: { anthropic: false, openai_compatible: false },
  other_key_address: null,
  language: null,
}

const shown = example('wall_bracket')
const key = partKey(shown.recipe)
const ready = (change: Partial<State> = {}): State => ({
  ...new Session({} as Api).getState(),
  server: 'ready', version: '0.1.0', examples: examples.map(({ info }) => info), example: shown,
  steps: [{ id: 1, recipe: shown.recipe, note: '', at: 0, work: 1 }], at: 0, live: shown.recipe,
  built: { key, recipe: shown.recipe, result: build(shown.recipe) },
  checks: { key, result: checks(shown.recipe, SETTINGS) },
  works: { 1: { saved: null, base: shown.recipe } },
  settings: SETTINGS,
  links: { version: '0.1.0', github_url: 'https://github.com/x/y/issues/new', anonymous_url: null },
  ...change,
})

/** The interface with a fixed state. Every action is recorded instead of done. */
function show(element: React.ReactNode, state = ready()) {
  const actions = { setParameter: vi.fn(), setLocked: vi.fn(), playRecorded: vi.fn(), chat: vi.fn(async () => true), answer: vi.fn(), makeLighter: vi.fn(), checkAgain: vi.fn(), confirmCost: vi.fn(), saveSettings: vi.fn(), refreshSettings: vi.fn(), refreshParts: vi.fn(async () => undefined), open: vi.fn(async () => undefined), save: vi.fn(async () => true), deletePart: vi.fn(async () => undefined), restorePart: vi.fn(async () => undefined), leave: vi.fn(async () => undefined), resolve: vi.fn(async () => undefined), closeSaveProblem: vi.fn(), notify: vi.fn() }
  const session = { ...actions, getState: () => state, subscribe: () => () => undefined } as unknown as Session
  return { ...render(<SessionContext value={session}>{element}</SessionContext>), ...actions }
}

beforeEach(() => {
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
    this.open = true
  }
})
afterEach(() => {
  cleanup()
  setLanguage('en')
})

const sliders = (recipe = shown.recipe) => <Sliders recipe={recipe} active={null} changed={[]} problems={[]} onPoint={() => undefined} />

it('marks the wishes and the material that the last answer has changed', () => {
  const { container } = show(<Results onMode={() => undefined} changed={['load', 'material']} />)
  const marked = [...container.querySelectorAll('.changed')].map((element) => element.textContent)
  expect(marked).toHaveLength(2)
  expect(marked[0]).toContain('Holds 5 kg')
  expect(marked[1]).toBe(shown.recipe.requirements.material)
})

it('gives the real reason for an uncertain result, once', () => {
  const result = checks(shown.recipe, SETTINGS)
  const reason = 'Uncertain: only one calculation was possible for this part.'
  show(<Results onMode={() => undefined} />, ready({ checks: { key, result: { ...result, stress: { ...result.stress, uncertain: true, warnings: [reason, 'Another warning.'] } } } }))
  expect(screen.getAllByText(reason)).toHaveLength(1)
  expect(screen.getByText('Another warning.')).toBeTruthy()
  expect(screen.queryByText(/This result is uncertain/)).toBeNull()
})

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
  const request = { message: 'x', recipe: null, history: [], answers: {}, cost_confirmed: false, confirmed_usd: null }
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

it('keeps written feedback until the page is closed, and gives the focus back', () => {
  const button = document.body.appendChild(document.createElement('button'))
  button.focus()
  const onClose = vi.fn()
  const first = show(<FeedbackDialog onClose={onClose} />)
  fireEvent.change(screen.getByRole('textbox'), { target: { value: 'ש'.repeat(2000) } })
  expect(screen.getByRole('button', { name: 'Copy the text' })).toBeTruthy()
  fireEvent.pointerDown(screen.getByRole('dialog'))
  expect(onClose).not.toHaveBeenCalled()
  first.unmount()
  expect(document.activeElement).toBe(button)
  show(<FeedbackDialog onClose={onClose} />)
  expect(screen.getByRole<HTMLTextAreaElement>('textbox').value).toHaveLength(2000)
  button.remove()
})

it('puts a message without an answer back into the field', async () => {
  const { chat } = show(<Chat onSettings={() => undefined} />, ready({ settings: { ...SETTINGS, provider: 'ollama' } }))
  chat.mockResolvedValue(false)
  const field = screen.getByRole<HTMLTextAreaElement>('textbox')
  fireEvent.change(field, { target: { value: 'make it 80 mm wide' } })
  fireEvent.click(screen.getByRole('button', { name: 'Send' }))
  expect(field.value).toBe('')
  await vi.waitFor(() => expect(field.value).toBe('make it 80 mm wide'))
})

it('does not promise new results for a part that can’t be built', () => {
  const live = withParameter(shown.recipe, 'width', { value: 90 })
  const stuck = ready({ live, failed: partKey(live) })
  show(<Results onMode={() => undefined} />, stuck)
  expect(document.body.textContent).not.toMatch(/on the way|checking again|Measuring|Not checked yet/)
  expect(screen.getAllByText(/can’t be built with these sizes/).length).toBeGreaterThan(1)
  cleanup()
  show(<SummaryStrip onOpen={() => undefined} />, stuck)
  expect(screen.getAllByRole('listitem')).toHaveLength(3)
  expect(document.querySelector('.badge.wait')).toBeNull()
  expect(screen.getByRole('button', { name: 'Open the results' }).textContent).toBe('')
})

it('names the print direction at the STL file, when it is not the drawn one', () => {
  const checked = checks(shown.recipe, SETTINGS)
  const first = show(<Header onSettings={() => undefined} onFeedback={() => undefined} onNaming={() => undefined} />, ready({ checks: { key, result: { ...checked, printing: { ...checked.printing, chosen: 'x+' } } } }))
  fireEvent.click(screen.getByRole('button', { name: 'Export the part' }))
  expect(screen.getByRole('button', { name: /^STL/ }).textContent).toContain('the checks count for a part that is printed')
  first.unmount()
  show(<Header onSettings={() => undefined} onFeedback={() => undefined} onNaming={() => undefined} />, ready({ checks: { key, result: { ...checked, printing: { ...checked.printing, chosen: 'z+' } } } }))
  fireEvent.click(screen.getByRole('button', { name: 'Export the part' }))
  expect(screen.getByRole('button', { name: /^STL/ }).textContent).not.toContain('the checks count')
})

it('saves a PDF drawing without waiting for the checks', async () => {
  const make = vi.spyOn(api, 'exportPart').mockResolvedValue({ name: 'wall-bracket.pdf', data: new Blob() })
  const save = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockReturnValue()
  const { notify } = show(<Header onSettings={() => undefined} onFeedback={() => undefined} onNaming={() => undefined} />, ready({ checks: null }))
  fireEvent.click(screen.getByRole('button', { name: 'Export the part' }))
  const drawing = screen.getByRole<HTMLButtonElement>('button', { name: /^PDF drawing/ })
  expect(drawing.disabled).toBe(false)
  expect(drawing.textContent).toBe('PDF drawingOne page to print, with three views and the sizes.')
  fireEvent.click(drawing)
  await waitFor(() => expect(notify).toHaveBeenCalledWith(said('export.done', { file: { code: 'wall-bracket.pdf' } })))
  expect(make).toHaveBeenCalledWith('pdf', shown.recipe)
  expect(save).toHaveBeenCalledOnce()
  vi.restoreAllMocks()
})

describe('the 3MF file', () => {
  const checked = checks(shown.recipe, SETTINGS)
  const button = (change: Partial<State>) => {
    show(<Header onSettings={() => undefined} onFeedback={() => undefined} onNaming={() => undefined} />, ready(change))
    fireEvent.click(screen.getByRole('button', { name: 'Export the part' }))
    return screen.getByRole<HTMLButtonElement>('button', { name: /^3MF/ })
  }
  const with3mf = (printing: Partial<ChecksResult['printing']>) => button({ checks: { key, result: { ...checked, printing: { ...checked.printing, ...printing } } } })

  it('says which settings to choose by hand', () => {
    const ready3mf = with3mf({ directions: checked.printing.directions.map((one) => ({ ...one, needs_supports: false })) })
    expect(ready3mf.disabled).toBe(false)
    expect(ready3mf.textContent).toBe('3MFFor 3D printing. The part already lies the right way. In your slicer, choose PLA and 100% infill.')
    cleanup()
    const supported = with3mf({ directions: checked.printing.directions.map((one) => ({ ...one, needs_supports: true })) })
    expect(supported.textContent).toMatch(/choose PLA, 100% infill and supports\.$/)
  })

  it('waits for the checks of the shown part', () => {
    const waiting = button({ checks: null })
    expect(waiting.disabled).toBe(true)
    expect(waiting.textContent).toContain('Possible as soon as the checks are done.')
    expect(screen.getByRole<HTMLButtonElement>('button', { name: /^STL/ }).disabled).toBe(false)
    cleanup()
    const outdated = button({ checks: { key: 'another part', result: checked } })
    expect(outdated.disabled).toBe(true)
  })

  it('says why there is none', () => {
    for (const [change, reason] of [
      [{ status: 'not_printed', chosen: null }, 'its material is not printed'],
      [{ status: 'could_not_check', chosen: null }, 'the checks found no print direction'],
    ] as const) {
      const off = with3mf({ ...change, directions: [] })
      expect(off.disabled).toBe(true)
      expect(off.textContent).toContain(reason)
      cleanup()
    }
    const failed = button({ checks: null, checksError: 'The checks were stopped.' })
    expect(failed.disabled).toBe(true)
    expect(failed.textContent).toContain('the checks did not work')
  })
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
  expect(screen.getByText(/belongs to https:\/\/one.example.com and is not sent/)).toBeTruthy()
  fireEvent.change(key, { target: { value: 'made-up-key' } })
  const button = screen.getByRole<HTMLButtonElement>('button', { name: 'Save and test' })
  fireEvent.click(button)
  await vi.waitFor(() => expect(button.disabled).toBe(false))
  expect(sent).toEqual([{ url: expect.stringContaining('keys/openai_compatible'), body: { key: 'made-up-key', address: 'https://two.example.com/v1' } }])
  expect(key.placeholder).toContain('A key is stored')
  vi.unstubAllGlobals()
})

it('names the load that is calculated with, not the words of the user', () => {
  const state = ready({ checks: null })
  const load = { ...state.live!.requirements.load!, said: 'holds 50 kg for many years', mass_kg: 0.5, force_n: null }
  const rows = tableRows({ ...state, live: { ...state.live!, requirements: { ...state.live!.requirements, load } } })
  expect(rows.find((row) => row.id === 'load')?.asked).toBe('Holds 0.5 kg')
})

it('can remove a key that is still stored for an earlier address', async () => {
  const deleted: string[] = []
  vi.stubGlobal('fetch', vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === 'DELETE') deleted.push(String(url))
    return init?.method === 'DELETE' ? new Response(null, { status: 204 }) : new Response(JSON.stringify({ provider: 'openai_compatible', reachable: false, message: 'No key.', models: [] }), { headers: { 'content-type': 'application/json' } })
  }))
  show(<SettingsDialog onClose={() => undefined} />, ready({ settings: { ...SETTINGS, provider: 'openai_compatible', base_url: 'https://two.example.com/v1', model: 'm', other_key_address: 'https://one.example.com:443' } }))
  expect(screen.getByLabelText<HTMLInputElement>('Key').placeholder).toBe('')
  expect(screen.getByText(/belongs to https:\/\/one.example.com and is not sent/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Delete key' }))
  await vi.waitFor(() => expect(screen.queryByRole('button', { name: 'Delete key' })).toBeNull())
  expect(deleted).toEqual([expect.stringContaining('keys/openai_compatible')])
  expect(screen.queryByText(/belongs to/)).toBeNull()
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

const part = (id: string, name: string, saved_at: string, description = 'Holds something'): SavedPartInfo => ({ id, name, description, display_unit: 'mm', size_mm: [60, 50, 60], saved_at, version: 1, has_picture: false })
const library = {
  parts: [part('a', 'Coat hook', '2027-01-02T10:00:00Z'), part('b', 'Shelf', '2027-01-01T10:00:00Z', 'For the books')],
  problems: ['The file x.json is damaged, so this part is not shown. The file was not changed.'],
  limit: 200,
}
const changedPart = (): Partial<State> => {
  const recipe = withParameter(shown.recipe, 'width', { value: 85 })
  return { live: recipe, steps: [{ id: 1, recipe: shown.recipe, note: '', at: 0, work: 1 }, { id: 2, recipe, note: '', at: 0, work: 1 }], at: 1 }
}

it('shows in words whether the part is saved', () => {
  const first = show(<><PartsMenu onNaming={() => undefined} /><SaveButton /></>)
  expect(screen.queryByText('Not saved')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Save this part' }))
  expect(first.save).toHaveBeenCalledOnce()
  first.unmount()

  const second = show(<PartsMenu onNaming={() => undefined} />, ready(changedPart()))
  expect(screen.getByText('Not saved')).toBeTruthy()
  second.unmount()

  const third = show(<SaveButton />, ready({ works: { 1: { saved: { id: 'a', version: 1 }, base: shown.recipe } } }))
  const button = screen.getByRole('button', { name: 'This part is saved' })
  expect(button.getAttribute('aria-disabled')).toBe('true')
  fireEvent.click(button)
  expect(third.save).not.toHaveBeenCalled()
})

it('lists saved parts beside the examples, finds them, and opens, deletes and brings back', () => {
  const actions = show(<PartsMenu onNaming={() => undefined} />, ready({ library, deleted: [{ info: part('c', 'Old knob', '2027-01-01T12:00:00Z'), at: Date.now() }] }))
  const openMenu = () => fireEvent.click(screen.getByRole('button', { name: 'Open a part' }))
  openMenu()
  const own = screen.getByRole('region', { name: 'Your parts' })
  expect([...own.querySelectorAll('.examples > li')].map((row) => /Coat hook|Old knob|Shelf/.exec(row.textContent!)![0])).toEqual(['Coat hook', 'Old knob', 'Shelf'])
  expect(own.textContent).toContain('60 x 50 x 60 mm')
  expect(own.textContent).toMatch(/2 Jan 2027/)
  expect(own.textContent).toContain('x.json is damaged')
  expect(within(screen.getByRole('region', { name: 'Examples' })).getAllByRole('button')).toHaveLength(examples.length)

  const field = screen.getByLabelText('Find a part by its name or description')
  expect(document.activeElement).toBe(field)
  fireEvent.change(field, { target: { value: 'book' } })
  expect(screen.queryByText('Coat hook')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Delete “Shelf”' }))
  expect(actions.deletePart).toHaveBeenCalledWith(library.parts[1])
  fireEvent.keyDown(field, { key: 'Enter' })
  expect(actions.open).toHaveBeenCalledWith({ kind: 'saved', id: 'b' })

  openMenu()
  fireEvent.click(screen.getByRole('button', { name: 'Undo' }))
  expect(actions.restorePart).toHaveBeenCalledWith('c')
  fireEvent.change(screen.getByLabelText('Find a part by its name or description'), { target: { value: 'zzz' } })
  expect(screen.getByRole('status').textContent).toContain('No part has these words')
})

it('asks before changes are lost', () => {
  const one = show(<SaveDialogs />, ready({ leaving: { target: { kind: 'saved', id: 'a' }, names: ['Shelf'] } }))
  for (const [name, choice] of [['Save and open', 'save'], ['Open without saving', 'drop'], ['Cancel', 'stay'], ['Close', 'stay']]) {
    fireEvent.click(screen.getByRole('button', { name: name! }))
    expect(one.leave).toHaveBeenLastCalledWith(choice)
  }
  one.unmount()
  const two = show(<SaveDialogs />, ready({ conflict: { step: ready().steps[0]!, name: 'Shelf' } }))
  fireEvent.click(screen.getByRole('button', { name: 'Keep both' }))
  expect(two.resolve).toHaveBeenCalledWith('new')
  two.unmount()
  show(<SaveDialogs />, ready({ saveProblem: 'The disk is full.' }))
  expect(screen.getByRole('dialog', { name: 'The part was not saved' }).textContent).toContain('The disk is full.')
})

it('saves under the name that was typed', () => {
  const { save } = show(<NameDialog what="copy" onClose={() => undefined} />)
  const field = screen.getByLabelText<HTMLInputElement>('Name')
  expect(field.value).toBe('Wall bracket')
  fireEvent.change(field, { target: { value: '  ' } })
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Save' }).disabled).toBe(true)
  fireEvent.change(field, { target: { value: ' Shelf ' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  expect(save).toHaveBeenCalledWith({ name: 'Shelf', asNew: true })
})

it('keeps the typed name when saving failed', async () => {
  const onClose = vi.fn()
  const { save, rerender } = show(<NameDialog what="name" onClose={onClose} />, ready({ saveProblem: 'The disk is full.' }))
  save.mockResolvedValue(false)
  const field = screen.getByLabelText<HTMLInputElement>('Name')
  fireEvent.change(field, { target: { value: 'Shelf' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await save.mock.results[0]!.value
  await Promise.resolve()
  expect(onClose).not.toHaveBeenCalled()
  expect(field.value).toBe('Shelf')
  expect(screen.getByRole('alert').textContent).toContain('The disk is full.')
  save.mockResolvedValue(true)
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await vi.waitFor(() => expect(onClose).toHaveBeenCalledOnce())
  rerender(<></>)
})

it('closes no other dialog when a save ends after "Cancel"', async () => {
  const onClose = vi.fn()
  const { save, unmount } = show(<NameDialog what="name" onClose={onClose} />)
  let end: (saved: boolean) => void = () => undefined
  save.mockReturnValue(new Promise<boolean>((done) => (end = done)))
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  unmount()
  end(true)
  await save.mock.results[0]!.value
  await Promise.resolve()
  expect(onClose).not.toHaveBeenCalled()
})

it('takes over newer settings, but not in a field that was already changed', () => {
  let state = ready()
  const listeners = new Set<() => void>()
  const session = { getState: () => state, subscribe: (listener: () => void) => (listeners.add(listener), () => listeners.delete(listener)) } as unknown as Session
  render(
    <SessionContext value={session}>
      <SettingsDialog onClose={() => undefined} />
    </SessionContext>,
  )
  const nozzle = screen.getByLabelText<HTMLInputElement>(/nozzle/i)
  const plastic = screen.getByLabelText<HTMLInputElement>(/plastic/i)
  fireEvent.change(nozzle, { target: { value: '0.6' } })
  fireEvent.blur(nozzle)
  const { printer } = SETTINGS.checks
  act(() => {
    state = { ...state, settings: { ...SETTINGS, checks: { ...SETTINGS.checks, safety_factor_plastic: 4.5, printer: { ...printer, nozzle_mm: 0.8 } } } }
    for (const listener of listeners) listener()
  })
  expect([plastic.value, nozzle.value]).toEqual(['4.5', '0.6'])
})

it('never keeps a typed key when another window chooses another service', () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 503 })))
  let state = ready()
  const listeners = new Set<() => void>()
  const session = { getState: () => state, subscribe: (listener: () => void) => (listeners.add(listener), () => listeners.delete(listener)) } as unknown as Session
  const change = (settings: Partial<typeof SETTINGS>) =>
    act(() => {
      state = { ...state, settings: { ...SETTINGS, ...settings } }
      for (const listener of listeners) listener()
    })
  change({ provider: 'anthropic' })
  render(
    <SessionContext value={session}>
      <SettingsDialog onClose={() => undefined} />
    </SessionContext>,
  )
  const key = () => screen.getByLabelText<HTMLInputElement>('Key')
  const type = () => fireEvent.change(key(), { target: { value: 'made-up-key' } })
  type()
  change({ provider: 'anthropic', ask_above_usd: 2 })
  expect(key().value).toBe('made-up-key')
  change({ provider: 'openai_compatible', base_url: 'https://one.example/v1' })
  expect(key().value).toBe('')
  type()
  change({ provider: 'openai_compatible', base_url: 'https://two.example/v1' })
  expect(key().value).toBe('')
  vi.unstubAllGlobals()
})

it('closes the list of parts when the focus goes elsewhere, but not without a next place', () => {
  show(
    <>
      <PartsMenu onNaming={() => undefined} />
      <SaveButton />
    </>,
  )
  const button = screen.getByRole('button', { name: /^Open a part/ })
  fireEvent.click(button)
  const inside = screen.getByRole('button', { name: /^Flange/ })
  fireEvent.blur(inside, { relatedTarget: null })
  fireEvent.blur(inside, { relatedTarget: button })
  expect(button.getAttribute('aria-expanded')).toBe('true')
  fireEvent.blur(inside, { relatedTarget: screen.getByRole('button', { name: /^Save this part|^This part is saved/ }) })
  expect(button.getAttribute('aria-expanded')).toBe('false')
})

describe('in other languages', () => {
  it('the page has the language and the direction', () => {
    setLanguage('he')
    expect([document.documentElement.lang, document.documentElement.dir]).toEqual(['he', 'rtl'])
    setLanguage('de')
    expect([document.documentElement.lang, document.documentElement.dir]).toEqual(['de', 'ltr'])
  })

  it('every language is offered in its own words, and a choice counts at once', () => {
    const chooseLanguage = vi.fn(async () => undefined)
    setLanguage('de')
    const state = ready()
    const session = { getState: () => state, subscribe: () => () => undefined, chooseLanguage } as unknown as Session
    render(
      <SessionContext value={session}>
        <SettingsDialog onClose={() => undefined} />
      </SessionContext>,
    )
    expect(screen.getByLabelText<HTMLInputElement>('Deutsch').checked).toBe(true)
    fireEvent.click(screen.getByLabelText('עברית'))
    expect(chooseLanguage).toHaveBeenCalledWith('he')
    expect(screen.getByText('English').lang).toBe('en')
  })

  it('a slider takes 4,5 and shows it that way in German', () => {
    setLanguage('de')
    const { container, setParameter } = show(sliders())
    const field = container.querySelector<HTMLInputElement>('#slider-thickness input[type=text]')!
    fireEvent.change(field, { target: { value: '4,5' } })
    fireEvent.keyDown(field, { key: 'Enter' })
    fireEvent.blur(field)
    expect(setParameter).toHaveBeenCalledWith('thickness', 4.5, true)
  })

  it('a slider asks back instead of changing a value silently', () => {
    const { container, setParameter } = show(sliders())
    const field = container.querySelector<HTMLInputElement>('#slider-width input[type=text]')!
    fireEvent.change(field, { target: { value: '1,250' } })
    fireEvent.keyDown(field, { key: 'Enter' })
    fireEvent.blur(field)
    expect(setParameter).not.toHaveBeenCalled()
    expect(container.querySelector('#slider-width')?.textContent).toMatch(/1\.25\b.*1250/)
  })

  describe('a number in a form', () => {
    const field = (onValue: (value: number | null) => void, value: number | null = 2.5) =>
      render(<NumberInput value={value} min={0} max={2000} onValue={onValue} />).container.querySelector('input')!

    it('is shown and read with a comma in German', () => {
      setLanguage('de')
      const onValue = vi.fn()
      const input = field(onValue)
      expect(input.value).toBe('2,5')
      fireEvent.change(input, { target: { value: '3,75' } })
      fireEvent.change(input, { target: { value: '3.75' } })
      expect(onValue.mock.calls).toEqual([[3.75], [3.75]])
    })

    it.each(['1,250', 'wide', '-3', '9999', ''])('does not let the form be sent with "%s"', (typed) => {
      const onValue = vi.fn()
      const input = field(onValue)
      fireEvent.change(input, { target: { value: typed } })
      expect(input.checkValidity()).toBe(false)
      expect(onValue.mock.calls[0]![0] || NaN).toBeNaN()
    })
  })
})

it.each([
  ['de', 'Das Teil selbst darf höchstens 200 g wiegen'],
  ['he', 'לחלק עצמו מותר לשקול לכל היותר 200 g'],
] as const)('sends the English words of a load when its choice is clicked in %s', async (to, translation) => {
  const english = 'It may weigh at most 200 g itself'
  const questions = [{ id: 'load', text: 'Which load should the part hold?', choices: ['200 g in all', english].map((text) => ({ id: text, label: text })) }]
  const request = { message: 'Max weight 200 g', recipe: shown.recipe, history: [], answers: {}, cost_confirmed: false, confirmed_usd: null }
  await learn({ questions }, async (_, texts) => texts.map((text) => (text === english ? translation : text)), to)
  setLanguage(to)
  const { answer } = show(<Chat onSettings={() => undefined} />, ready({ chat: [{ id: 7, kind: 'questions', text: 'One thing first.', questions, request, done: false }] }))
  fireEvent.click(screen.getByText(translation))
  expect(answer).toHaveBeenCalledWith(7, { load: english })
})

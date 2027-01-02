import { afterEach, describe, expect, it, vi } from 'vitest'
import { build, chat, checks, hash, lighter } from '../../mock/answers.ts'
import { MadeUpParts, Refused } from '../../mock/parts-store.ts'
import { ApiError, type Api } from '../../src/api/client.ts'
import type { ChatRequest, ChatResult, Job, Recipe, SettingsView } from '../../src/api/schema.ts'
import { language, setLanguage } from '../../src/i18n/language.ts'
import { say, sayName, tell } from '../../src/i18n/text.ts'
import { currentWork, isUnsaved, matches, unsavedSteps } from '../../src/state/library.ts'
import { sameFeatures, withParameter } from '../../src/state/recipe.ts'
import { cannotBeBuilt, checksAreCurrent, partIsCurrent, Session } from '../../src/state/session.ts'
import { examples, valueOf } from './examples.ts'

const SETTINGS: SettingsView = {
  provider: 'ollama', model: 'm', base_url: '', ask_above_usd: 0.15, price_input_usd: null, price_output_usd: null,
  checks: { safety_factor_plastic: 3, safety_factor_metal: 2, printer: { nozzle_mm: 0.4, min_wall_mm: 1.2, bed_mm: [220, 220, 250], overhang_deg: 45, unsupported_hole_mm: 8, bridge_mm: 10 } },
  has_key: { anthropic: false, openai_compatible: false },
  other_key_address: null,
  language: 'en',
}
const TIMES = { checksAfter: 1, poll: 1, health: 1, sameMove: 1000 }

/** The errors of the made-up parts look like those that the real client makes. */
function partsApi(parts: MadeUpParts): Pick<Api, 'parts' | 'part' | 'saveNewPart' | 'savePart' | 'deletePart' | 'restorePart'> {
  const ask = async <T>(work: () => T): Promise<T> => {
    try {
      return work()
    } catch (error) {
      throw error instanceof Refused ? new ApiError(error.message, error.code) : error
    }
  }
  return {
    parts: () => ask(() => parts.all()),
    part: (id) => ask(() => parts.get(id)),
    saveNewPart: (part) => ask(() => parts.add(part)),
    savePart: (id, part) => ask(() => parts.update(id, part)),
    deletePart: (id) => ask(() => parts.delete(id)),
    restorePart: (id) => ask(() => parts.restore(id)),
  }
}

/** A server in this process. `gate` lets a test decide when a build is ready. */
function fake(change: Partial<Api> = {}, parts = new MadeUpParts()) {
  const jobs = new Map<string, Job>()
  const builds: Recipe[] = []
  let gate: Promise<void> | null = null
  const start = (kind: Job['kind'], recipe: Recipe): Job => {
    const job: Job = { id: `${jobs.size + 1}`, kind, recipe_hash: hash(recipe), state: 'running', progress: 0, message: 'Working', checks: null, lighter: null }
    jobs.set(job.id, job)
    queueMicrotask(() => {
      if (job.state !== 'running') return
      Object.assign(job, { state: 'done', [kind]: kind === 'checks' ? checks(recipe, SETTINGS) : lighter(recipe) })
    })
    return { ...job }
  }
  const api: Api = {
    health: async () => ({ version: '0.1.0', ready: true }),
    examples: async () => examples.map(({ info }) => info),
    texts: async (_, texts) => texts,
    example: async (id) => structuredClone(examples.find(({ info }) => info.id === id)!),
    ...partsApi(parts),
    build: async (recipe) => {
      builds.push(recipe)
      await gate
      return build(recipe)
    },
    startChecks: async (recipe) => start('checks', recipe),
    startLighter: async (recipe) => start('lighter', recipe),
    job: async (id) => ({ ...jobs.get(id)! }),
    cancelJob: async (id) => Object.assign(jobs.get(id)!, { state: 'cancelled' }),
    chat: async (request) => chat(request, SETTINGS, examples),
    exportPart: async () => ({ name: 'x', data: new Blob() }),
    report: async () => ({ name: 'x', data: new Blob() }),
    settings: async () => SETTINGS,
    saveSettings: async (settings) => ({ ...settings, has_key: SETTINGS.has_key, other_key_address: null }),
    saveKey: async () => undefined,
    deleteKey: async () => undefined,
    provider: async () => ({ provider: 'ollama', reachable: true, message: '', models: [] }),
    feedbackLinks: async () => ({ version: '0.1.0', github_url: 'https://github.com/x/y/issues/new', anonymous_url: null }),
    ...change,
  }
  return {
    api, builds, jobs, parts,
    hold() {
      let open: () => void = () => undefined
      gate = new Promise((done) => (open = done))
      return () => {
        gate = null
        open()
      }
    },
  }
}

const sessions: Session[] = []
async function started(server = fake(), storage: Storage | null = null, times = TIMES) {
  const session = new Session(server.api, { times, storage })
  sessions.push(session)
  await session.start()
  return { session, server, state: () => session.getState() }
}
const settled = (session: Session) => vi.waitFor(() => expect(partIsCurrent(session.getState()) && checksAreCurrent(session.getState())).toBe(true))
afterEach(() => sessions.splice(0).forEach((session) => session.stop()))

describe('first start', () => {
  it('shows and checks an example without any AI', async () => {
    const chatCall = vi.fn()
    const { session, state } = await started(fake({ chat: chatCall }))
    await settled(session)
    expect(state().example?.info.id).toBe('wall_bracket')
    expect(state().checks?.result.stress.verdict).toBeTruthy()
    expect(chatCall).not.toHaveBeenCalled()
  })

  it('waits while the server starts and comes back after it was lost', async () => {
    let calls = 0
    const server = fake({
      health: async () => {
        calls++
        if (calls < 3) throw new ApiError('gone', 'lost')
        return { version: '1', ready: calls > 5 }
      },
    })
    const seen = new Set<string>()
    const session = new Session(server.api, { times: TIMES })
    sessions.push(session)
    session.subscribe(() => seen.add(session.getState().server))
    await session.start()
    expect([...seen]).toEqual(expect.arrayContaining(['lost', 'starting', 'ready']))
    await settled(session)
  })

  it('keeps the part when the server is lost during a build', async () => {
    let fail = false
    const inner = fake()
    const server = fake({
      build: async (recipe) => {
        if (fail) {
          fail = false
          throw new ApiError('gone', 'lost')
        }
        return inner.api.build(recipe)
      },
    })
    const { session, state } = await started(server)
    await settled(session)
    fail = true
    session.setParameter('width', 75, true)
    await settled(session)
    expect(valueOf(state().built!.recipe, 'width')).toBe(75)
    expect(state().server).toBe('ready')
  })
})

describe('sliders', () => {
  it('marks results as outdated at once and checks again', async () => {
    const { session, state } = await started()
    await settled(session)
    session.setParameter('width', 75, true)
    expect(partIsCurrent(state())).toBe(false)
    expect(checksAreCurrent(state())).toBe(false)
    expect(state().checks).not.toBeNull()
    await settled(session)
    expect(valueOf(state().live, 'width')).toBe(75)
  })

  it('makes a moved value the word of the user', async () => {
    const { session, state } = await started()
    session.setParameter('height', 75, true)
    expect(state().live?.parameters.find(({ id }) => id === 'height')?.source).toBe('user')
    session.setLocked('height', false)
    expect(state().live?.parameters.find(({ id }) => id === 'height')?.source).toBe('assumed')
  })

  it('builds only the first and the newest of many quick moves', async () => {
    const { session, server, state } = await started()
    await settled(session)
    server.builds.length = 0
    const open = server.hold()
    for (const value of [61, 62, 63, 64, 65]) session.setParameter('width', value, false)
    open()
    await vi.waitFor(() => expect(partIsCurrent(state())).toBe(true))
    expect(server.builds.map((recipe) => valueOf(recipe, 'width'))).toEqual([61, 65])
  })

  it('never shows a result of an older move as the current one', async () => {
    const { session, server, state } = await started()
    await settled(session)
    const open = server.hold()
    session.setParameter('width', 70, true)
    session.setParameter('height', 90, true)
    expect(partIsCurrent(state())).toBe(false)
    open()
    await settled(session)
    expect(valueOf(state().built!.recipe, 'height')).toBe(90)
  })

  it('goes back when a slider is dragged and returned', async () => {
    const { session, state } = await started()
    await settled(session)
    const before = state().live
    session.setParameter('width', 80, false)
    session.setParameter('width', 60, true)
    expect(state().live).toBe(before)
    expect(state().steps).toHaveLength(1)
  })

  it('shows why a part can’t be built and keeps the last good one', async () => {
    const inner = fake()
    const server = fake({
      build: async (recipe) =>
        valueOf(recipe, 'width') === 90
          ? { ...(await inner.api.build(recipe)), ok: false, mesh: null, problems: [{ level: 'error', code: 'x', message: 'Too wide.', feature: null, parameter: 'width' }] }
          : inner.api.build(recipe),
    })
    const { session, state } = await started(server)
    await settled(session)
    session.setParameter('width', 90, true)
    await vi.waitFor(() => expect(state().buildProblems[0]?.message).toBe('Too wide.'))
    expect(valueOf(state().built!.recipe, 'width')).toBe(60)
    session.undo()
    await settled(session)
    expect(state().buildProblems).toEqual([])
  })
})

it('knows that no result is on the way for a part that can’t be built, and tries again later', async () => {
  let broken = true
  const calls: number[] = []
  const inner = fake()
  const server = fake({
    build: async (recipe) => {
      calls.push(valueOf(recipe, 'width')!)
      const result = await inner.api.build(recipe)
      return broken && valueOf(recipe, 'width') === 90 ? { ...result, ok: false, mesh: null, problems: [{ level: 'error', code: 'crashed', message: 'The engine stopped.', feature: null, parameter: null }] } : result
    },
  })
  const { session, state } = await started(server)
  await settled(session)
  expect(cannotBeBuilt(state())).toBe(false)
  session.setParameter('width', 90, true)
  expect(cannotBeBuilt(state())).toBe(false)
  await vi.waitFor(() => expect(cannotBeBuilt(state())).toBe(true))
  session.undo()
  expect(cannotBeBuilt(state())).toBe(false)
  broken = false
  session.redo()
  await settled(session)
  expect(calls.filter((width) => width === 90)).toHaveLength(2)
})

describe('undo and redo', () => {
  it('goes back and forth, and a new change ends the redo list', async () => {
    const { session, state } = await started(fake(), null, { ...TIMES, sameMove: 0 })
    session.setParameter('width', 70, true)
    session.setParameter('height', 80, true)
    session.undo()
    expect([valueOf(state().live, 'width'), valueOf(state().live, 'height')]).toEqual([70, 60])
    session.undo()
    expect(valueOf(state().live, 'width')).toBe(60)
    session.undo()
    expect(state().at).toBe(0)
    session.redo()
    session.redo()
    session.redo()
    expect(valueOf(state().live, 'height')).toBe(80)
    session.undo()
    session.setParameter('width', 90, true)
    expect(state().steps).toHaveLength(3)
    session.redo()
    expect(valueOf(state().live, 'width')).toBe(90)
    await settled(session)
  })

  it('makes one step of quick moves of the same slider', async () => {
    const { session, state } = await started()
    for (const value of [61, 62, 63]) session.setParameter('width', value, true)
    expect(state().steps).toHaveLength(2)
    expect(tell(state().steps[1]!.note)).toBe('Width: 60 mm to 63 mm')
  })

  it('shows the right shape after an undo while the changed part is still being built', async () => {
    const { session, server, state } = await started()
    await settled(session)
    const open = server.hold()
    session.setParameter('width', 90, true)
    session.undo()
    expect(valueOf(state().built!.recipe, 'width')).toBe(60)
    open()
    await vi.waitFor(() => expect(state().building).toBe(false))
    expect(valueOf(state().built!.recipe, 'width')).toBe(60)
    await settled(session)
  })

  it('needs no new build and no new check for a known part', async () => {
    const { session, server, state } = await started()
    await settled(session)
    session.setParameter('width', 70, true)
    await settled(session)
    const before = [server.builds.length, server.jobs.size]
    session.undo()
    await settled(session)
    expect([server.builds.length, server.jobs.size]).toEqual(before)
    expect(valueOf(state().built!.recipe, 'width')).toBe(60)
  })
})

describe('chat', () => {
  it('asks questions as choices and sends the answers with the same message', async () => {
    const seen: ChatRequest[] = []
    const { session, state } = await started(fake({ chat: async (request) => (seen.push(request), chat(request, SETTINGS, examples)) }))
    await session.chat('A hook', true)
    const item = state().chat.at(-1)!
    expect(item.kind).toBe('questions')
    await session.answer(item.id, { size: 'medium', fix: 'screws' })
    expect(seen[1]).toMatchObject({ message: 'A hook', recipe: null, answers: { size: 'medium', fix: 'screws' } })
    expect(state().chat.at(-1)?.kind).toBe('answer')
    expect(state().example).toBeNull()
    await session.answer(item.id, { size: 'light', fix: 'glue' })
    expect(seen).toHaveLength(2)
  })

  it('asks before a message that costs more than the limit', async () => {
    const seen: ChatRequest[] = []
    const { session, state } = await started(fake({ chat: async (request) => (seen.push(request), chat(request, SETTINGS, examples)) }))
    await session.chat('something expensive')
    const item = state().chat.at(-1)!
    expect(item.kind).toBe('cost')
    await session.confirmCost(item.id, false)
    expect(seen).toHaveLength(1)
    await session.chat('something expensive')
    await session.confirmCost(state().chat.at(-1)!.id, true)
    expect(seen.map(({ cost_confirmed, confirmed_usd }) => [cost_confirmed, confirmed_usd])).toEqual([[false, null], [false, null], [true, 0.12]])
    expect(valueOf(state().live, 'width')).toBe(80)
  })

  it('says honestly what a stopped request has already used, and asks anew after a question', async () => {
    const seen: ChatRequest[] = []
    const usage = { provider: 'anthropic' as const, model: 'paid-model', input_tokens: 9000, output_tokens: 4000, estimated_usd: 0.9, seconds: 3 }
    const question = { id: 'size', text: 'How heavy?', choices: [{ id: 'light', label: 'Light' }, { id: 'heavy', label: 'Heavy' }] }
    const reply = async (request: ChatRequest): Promise<ChatResult> => {
      seen.push(request)
      const answer = { ...chat(request, SETTINGS, examples), usage }
      return request.cost_confirmed ? { ...answer, kind: 'questions', questions: [question] } : { ...answer, kind: 'confirm_cost' }
    }
    const { session, state } = await started(fake({ chat: reply }))
    await session.chat('a hook', true)
    await session.confirmCost(state().chat.at(-1)!.id, false)
    expect(state().chat.at(-1)).toMatchObject({ kind: 'answer', text: expect.stringContaining('Nothing more was sent') })
    await session.chat('a hook', true)
    await session.confirmCost(state().chat.at(-1)!.id, true)
    await session.answer(state().chat.at(-1)!.id, { size: 'light' })
    expect(seen.at(-2)).toMatchObject({ cost_confirmed: true, confirmed_usd: 0.9 })
    expect(seen.at(-1)).toMatchObject({ cost_confirmed: false, confirmed_usd: null, answers: { size: 'light' } })
  })

  it('remembers which wishes a change has changed, and asks back when a load is not clear', async () => {
    const question = { id: 'load', text: 'Which load should the part hold?', choices: [{ id: '5 kg', label: '5 kg' }, { id: '50 kg', label: '50 kg' }] }
    const seen: ChatRequest[] = []
    const reply = async (request: ChatRequest): Promise<ChatResult> => {
      seen.push(request)
      const answer = chat(request, SETTINGS, examples)
      if (!request.answers.load) return { ...answer, kind: 'questions', questions: [question] }
      const recipe = structuredClone(request.recipe!)
      recipe.requirements.load!.mass_kg = 50
      return { ...answer, kind: 'recipe', message: 'The load is now 50 kg.', recipe, changed_requirements: ['load'] }
    }
    const { session, state } = await started(fake({ chat: reply }))
    await session.chat('it holds 5 or rather 50 kg')
    const item = state().chat.at(-1)!
    expect(item.kind).toBe('questions')
    await session.answer(item.id, { load: '50 kg' })
    expect(seen.at(-1)).toMatchObject({ message: 'it holds 5 or rather 50 kg', answers: { load: '50 kg' } })
    expect(seen.at(-1)?.recipe).not.toBeNull()
    expect(state().live?.requirements.load?.mass_kg).toBe(50)
    expect(state().chat.at(-1)).toMatchObject({ kind: 'answer', changed: [], changedWishes: ['load'] })
  })

  it('keeps a slider that was moved while the AI was writing', async () => {
    let finish: (result: ChatResult) => void = () => undefined
    const { session, state } = await started(fake({ chat: () => new Promise((done) => (finish = done)) }))
    const request = { message: 'make it 80 mm wide', recipe: state().live, history: [], answers: {}, cost_confirmed: false, confirmed_usd: null }
    const running = session.chat(request.message)
    session.setParameter('height', 90, true)
    finish(chat(request, SETTINGS, examples))
    await running
    expect([valueOf(state().live, 'width'), valueOf(state().live, 'height')]).toEqual([80, 90])
    session.undo()
    expect([valueOf(state().live, 'width'), valueOf(state().live, 'height')]).toEqual([60, 90])
  })

  const slowly = async () => {
    let finish: (result: ChatResult) => void = () => undefined
    const { session, state } = await started(fake({ chat: () => new Promise((done) => (finish = done)) }), null, { ...TIMES, sameMove: 0 })
    return { session, state, finish: (result: ChatResult) => finish(result) }
  }

  it('keeps a lock that was set while the AI was writing', async () => {
    const { session, state, finish } = await slowly()
    const asked = state().live!
    session.setLocked('width', false)
    const running = session.chat('make it 80 mm wide')
    session.setLocked('width', true)
    finish(chat({ message: 'make it 80 mm wide', recipe: asked, history: [], answers: {}, cost_confirmed: false, confirmed_usd: null }, SETTINGS, examples))
    expect(await running).toBe(true)
    expect(state().live?.parameters.find(({ id }) => id === 'width')).toMatchObject({ value: 60, source: 'user' })
  })

  it('does not bring back a feature that was undone while the AI was writing', async () => {
    const first = structuredClone(examples[0]!)
    const withFillet = { ...first.recipe, features: [...first.recipe.features, { ...first.recipe.features.at(-1)!, id: 'one_more' }] }
    first.recorded_chat = [{ message: 'Round the corner', reply: 'Done.', changed_parameters: [], action: 'none', recipe: withFillet }]
    let finish: (result: ChatResult) => void = () => undefined
    const { session, state } = await started(fake({ example: async () => first, chat: () => new Promise((done) => (finish = done)) }))
    session.playRecorded()
    const running = session.chat('make it 80 mm wide')
    session.undo()
    const undone = state().live
    expect(sameFeatures(undone!, withFillet)).toBe(false)
    finish(chat({ message: 'make it 80 mm wide', recipe: withFillet, history: [], answers: {}, cost_confirmed: false, confirmed_usd: null }, SETTINGS, examples))
    expect(await running).toBe(false)
    expect(state().live).toBe(undone)
    expect(state().chat.at(-1)).toMatchObject({ kind: 'answer', problem: true, text: expect.stringContaining('was not used') })
  })

  it('changes nothing when it is stopped or fails', async () => {
    const { session, state } = await started(
      fake({ chat: (_, signal) => new Promise((_done, fail) => signal?.addEventListener('abort', () => fail(new Error('aborted')))) }),
    )
    const before = state().live
    const running = session.chat('make it 80 mm wide')
    session.stopChat()
    expect(await running).toBe(false)
    expect(state().live).toBe(before)
    expect(state().chat.at(-1)).toMatchObject({ kind: 'answer', text: 'Stopped. The part stays as it was.' })
    expect(state().chatBusySince).toBeNull()
  })

  it('plays a recorded chat without an AI and marks it', async () => {
    const call = vi.fn()
    const { session, state } = await started(fake({ chat: call }))
    session.playRecorded()
    session.playRecorded()
    session.playRecorded()
    expect(state().chat).toHaveLength(4)
    expect(state().chat.every((item) => 'recorded' in item && item.recorded)).toBe(true)
    expect(call).not.toHaveBeenCalled()
  })
})

describe('a recorded chat with a search', () => {
  const recorded = () => {
    const first = structuredClone(examples[0]!)
    const [recipe, fillet] = [withParameter(first.recipe, 'width', { value: 64 }), withParameter(first.recipe, 'width', { value: 64 })]
    const step = { reply: 'Done.', changed_parameters: [], action: 'none' as const }
    first.recorded_chat = [
      { ...step, message: 'A bracket', recipe },
      { ...step, message: 'use less plastic', action: 'make_lighter', recipe },
      { ...step, message: 'make it higher', recipe: withParameter(fillet, 'height', { value: 70 }) },
    ]
    return first
  }

  it('really searches, and keeps the result in the next step', async () => {
    const { session, state } = await started(fake({ example: async () => recorded() }))
    session.playRecorded()
    session.playRecorded()
    await vi.waitFor(() => expect(valueOf(state().live, 'thickness')).toBe(4))
    const steps = state().steps.length
    session.playRecorded()
    expect(['width', 'height', 'thickness'].map((id) => valueOf(state().live, id))).toEqual([64, 70, 4])
    expect(state().steps).toHaveLength(steps + 1)
  })
})

describe('make it lighter', () => {
  it('shows the weight before and after and can be undone', async () => {
    const { session, state } = await started()
    await session.chat('make it lighter')
    await vi.waitFor(() => expect(state().chat.at(-1)?.kind).toBe('lighter'))
    expect(valueOf(state().live, 'thickness')).toBe(4)
    session.undo()
    expect(valueOf(state().live, 'thickness')).toBe(5)
  })

  it('ends for the right reason when the part was changed meanwhile', async () => {
    const inner = fake()
    let state_: Job['state'] = 'running'
    const server = fake({ startLighter: async (recipe) => ({ ...(await inner.api.startLighter(recipe)), state: 'running' }), job: async (id) => (inner.jobs.get(id)?.kind === 'lighter' ? { ...inner.jobs.get(id)!, state: state_ } : server.jobs.has(id) ? { ...server.jobs.get(id)! } : inner.api.job(id)) })
    const { session, state } = await started(server)
    await settled(session)
    const search = session.makeLighter()
    session.setParameter('width', 75, true)
    state_ = 'cancelled'
    await search
    expect(state().chat.at(-1)).toMatchObject({ text: expect.stringContaining('You changed the part') })
    expect(valueOf(state().live, 'width')).toBe(75)
  })

  it('does not end a search that was started again right after a stop', async () => {
    const { session, state } = await started(fake(), null, { ...TIMES, poll: 30 })
    await settled(session)
    const first = session.makeLighter()
    void session.cancelLighter()
    const second = session.makeLighter()
    await Promise.all([first, second])
    expect(state().chat.filter((item) => item.kind === 'lighter')).toHaveLength(1)
    expect(valueOf(state().live, 'thickness')).toBe(4)
  })

  it('says so when nothing lighter passes', async () => {
    const { session, state } = await started()
    session.setParameter('thickness', 4, true)
    const before = state().live
    await session.makeLighter()
    const last = state().chat.at(-1)
    expect(last?.kind === 'lighter' && last.result.found).toBe(false)
    expect(state().live).toBe(before)
  })
})

it('throws old results away when the limits change', async () => {
  const { session, state } = await started()
  await settled(session)
  await session.saveSettings({ ...SETTINGS, checks: { ...SETTINGS.checks, safety_factor_plastic: 20 } })
  expect(state().checks).toBeNull()
  await settled(session)
})

it('reports checks that failed and can start them again', async () => {
  let broken = true
  const inner = fake()
  const server = fake({ startChecks: async (recipe) => (broken ? { ...(await inner.api.startChecks(recipe)), state: 'failed' as const, message: 'No result.' } : inner.api.startChecks(recipe)), job: inner.api.job, cancelJob: inner.api.cancelJob })
  const { session, state } = await started(server)
  await vi.waitFor(() => expect(state().checksError).toBe('No result.'))
  expect(checksAreCurrent(state())).toBe(false)
  broken = false
  session.checkAgain()
  await settled(session)
})

describe('after a reload', () => {
  const memory = (): Storage => {
    const items = new Map<string, string>()
    return { getItem: (key) => items.get(key) ?? null, setItem: (key, value) => void items.set(key, value), removeItem: (key) => void items.delete(key), clear: () => items.clear(), key: () => null, length: 0 }
  }

  it('has the same part, steps and chat', async () => {
    const storage = memory()
    const first = await started(fake(), storage)
    first.session.setParameter('width', 75, true)
    await first.session.chat('gear')
    const second = await started(fake(), storage)
    expect(valueOf(second.state().live, 'width')).toBe(75)
    expect(second.state().chat).toEqual(first.state().chat)
    second.session.undo()
    expect(valueOf(second.state().live, 'width')).toBe(60)
  })

  it('says that a message got no answer', async () => {
    const storage = memory()
    const first = await started(fake({ chat: () => new Promise(() => undefined) }), storage)
    void first.session.chat('make it 80 mm wide')
    const second = await started(fake(), storage)
    expect(second.state().chat.map((item) => item.kind)).toEqual(['user', 'answer'])
    expect(second.state().chat.at(-1)).toMatchObject({ problem: true, text: expect.stringContaining('before the answer came') })
  })

  it('starts with the example when the stored data is broken', async () => {
    const storage = memory()
    storage.setItem('part-whisper.session.1', '{"steps": [1, 2')
    const { state } = await started(fake(), storage)
    expect(valueOf(state().live, 'width')).toBe(60)
  })
})

it('does not mix up two parts with the same sizes but other names', async () => {
  const { session, state } = await started()
  await settled(session)
  const key = state().built?.key
  await session.open({ kind: 'example', id: 'flange' })
  await settled(session)
  expect(state().built?.key).not.toBe(key)
  expect(withParameter(state().live!, 'nothing', { value: 1 })).toEqual(state().live)
})

describe('saved parts', () => {
  const width = (state: () => ReturnType<Session['getState']>) => valueOf(state().live, 'width')
  const ready = async (server = fake(), storage: Storage | null = null) => {
    const made = await started(server, storage)
    await settled(made.session)
    return { ...made, unsaved: () => isUnsaved(made.state()), names: () => server.parts.all().parts.map(({ name }) => name) }
  }
  const saved = (state: () => ReturnType<Session['getState']>) => currentWork(state())?.saved ?? null

  it('saves with one click, and saving again updates the same part', async () => {
    const draw = vi.fn(async () => 'picture')
    const server = fake()
    const session = new Session(server.api, { times: TIMES, draw })
    sessions.push(session)
    await session.start()
    const state = () => session.getState()
    await settled(session)
    expect(isUnsaved(state())).toBe(false)
    expect(saved(state)).toBeNull()
    expect(await session.save()).toBe(true)
    const first = saved(state)!
    session.setParameter('width', 85, true)
    expect(isUnsaved(state())).toBe(true)
    expect(await session.save()).toBe(true)
    expect(isUnsaved(state())).toBe(false)
    expect(saved(state)).toEqual({ id: first.id, version: 2 })
    expect(server.parts.all().parts).toHaveLength(1)
    const info = server.parts.all().parts[0]!
    expect(info.size_mm?.[0]).toBe(85)
    expect(info.has_picture).toBe(true)
    expect(valueOf(server.parts.get(first.id).recipe, 'width')).toBe(85)
    session.undo()
    expect(isUnsaved(state())).toBe(true)
    session.redo()
    expect(isUnsaved(state())).toBe(false)
  })

  it('opens a saved part like an example, and builds and checks it again', async () => {
    const { session, state, server, unsaved } = await ready()
    session.setParameter('width', 85, true)
    await session.save()
    const { id } = saved(state)!
    await session.open({ kind: 'example', id: 'flange' })
    await settled(session)
    await session.open({ kind: 'saved', id })
    expect(state()).toMatchObject({ example: null, chat: [], at: 0 })
    expect(state().steps).toHaveLength(1)
    expect(width(state)).toBe(85)
    expect(unsaved()).toBe(false)
    await settled(session)
    expect(JSON.stringify(server.parts.get(id))).not.toContain('safety_factor')
    session.setParameter('width', 90, true)
    session.undo()
    expect(width(state)).toBe(85)
  })

  it('never throws changes away when another part is opened', async () => {
    const { session, state, names } = await ready()
    session.setParameter('width', 85, true)
    await session.open({ kind: 'example', id: 'flange' })
    expect(state().leaving).toEqual({ target: { kind: 'example', id: 'flange' }, names: ['Wall bracket'] })
    expect(width(state)).toBe(85)
    await session.leave('stay')
    expect(state().leaving).toBeNull()
    expect(width(state)).toBe(85)

    await session.open({ kind: 'example', id: 'flange' })
    await session.leave('save')
    expect(names()).toEqual(['Wall bracket'])
    expect(state().example?.info.id).toBe('flange')

    session.setParameter(state().live!.parameters[0]!.id, state().live!.parameters[0]!.max, true)
    await session.open({ kind: 'saved', id: state().library!.parts[0]!.id })
    await session.leave('drop')
    expect(width(state)).toBe(85)
    expect(names()).toEqual(['Wall bracket'])
  })

  it('stays when saving before opening does not work', async () => {
    const { session, state } = await ready(fake({ saveNewPart: async () => { throw new ApiError('The disk is full.', 'no_folder') } }))
    session.setParameter('width', 85, true)
    await session.open({ kind: 'example', id: 'flange' })
    await session.leave('save')
    expect(state()).toMatchObject({ saveProblem: 'The disk is full.', leaving: null, saving: false })
    expect(width(state)).toBe(85)
  })

  it('asks again when the part changes while another one is being fetched', async () => {
    let answer: () => void = () => undefined
    const slow = new Promise<void>((done) => (answer = done))
    const inner = fake()
    const { session, state } = await ready(fake({ example: async (id) => { if (id === 'flange') await slow; return inner.api.example(id) } }))
    const opening = session.open({ kind: 'example', id: 'flange' })
    session.setParameter('width', 85, true)
    answer()
    await opening
    expect(state().leaving?.names).toEqual(['Wall bracket'])
    expect(width(state)).toBe(85)
  })

  it('does not save a new part from the chat over the part before', async () => {
    const { session, state, server, unsaved } = await ready(fake({ chat: async () => ({ kind: 'recipe', message: 'Here.', recipe: examples.find(({ info }) => info.id === 'flange')!.recipe, questions: [], alternative: null, usage: null, changed_parameters: [], changed_requirements: [], action: 'none' }) as unknown as ChatResult }))
    await session.save()
    const first = saved(state)!
    session.setParameter('width', 85, true)
    await session.chat('a flange', true)
    expect(saved(state)).toBeNull()
    expect(unsaved()).toBe(true)
    await session.save()
    expect(server.parts.all().parts).toHaveLength(2)
    expect(server.parts.get(first.id).recipe.name).toBe('Wall bracket')
    // The changes of the part before are only known to the undo button, so they count as well.
    await session.open({ kind: 'example', id: 'flange' })
    expect(state().leaving?.names).toEqual(['Wall bracket'])
    await session.leave('save')
    expect(valueOf(server.parts.get(first.id).recipe, 'width')).toBe(85)
    expect(state().example?.info.id).toBe('flange')
  })

  it('goes back to the saved part of a step by undo', async () => {
    const { session, state } = await ready(fake({ chat: async () => ({ kind: 'recipe', message: 'Here.', recipe: examples.find(({ info }) => info.id === 'flange')!.recipe, questions: [], alternative: null, usage: null, changed_parameters: [], changed_requirements: [], action: 'none' }) as unknown as ChatResult }))
    await session.save()
    const first = saved(state)
    await session.chat('a flange', true)
    session.undo()
    expect(saved(state)).toEqual(first)
  })

  it('changes the name, also for the undo button, and saves as a new part', async () => {
    const { session, state, names, unsaved } = await ready()
    await session.save({ name: 'Shelf in the hall' })
    expect(state().live?.name).toBe('Shelf in the hall')
    expect(unsaved()).toBe(false)
    await vi.waitFor(() => expect(state().built?.recipe.name).toBe('Shelf in the hall'))
    const first = saved(state)!
    session.setParameter('width', 85, true)
    await session.save({ name: 'Wider shelf', asNew: true })
    expect(names().sort()).toEqual(['Shelf in the hall', 'Wider shelf'])
    expect(saved(state)!.id).not.toBe(first.id)
    session.undo()
    expect(state().live?.name).toBe('Shelf in the hall')
    expect(unsaved()).toBe(true)
  })

  it('keeps a new name when an answer of the AI comes later', async () => {
    let answer: (result: ChatResult) => void = () => undefined
    const { session, state } = await ready(fake({ chat: () => new Promise<ChatResult>((done) => (answer = done)) }))
    const asked = session.chat('wider')
    await session.save({ name: 'My shelf' })
    answer({ kind: 'recipe', message: 'Done.', recipe: withParameter(examples[0]!.recipe, 'width', { value: 90 }), questions: [], alternative: null, usage: null, changed_parameters: ['width'], changed_requirements: [], action: 'none' } as unknown as ChatResult)
    await asked
    expect(state().live?.name).toBe('My shelf')
    expect(width(state)).toBe(90)
  })

  it('asks when another window has saved the same part', async () => {
    const one = await ready()
    await one.session.save()
    const two = await ready(fake({}, one.server.parts))
    const { id } = saved(one.state)!
    await two.session.open({ kind: 'saved', id })
    one.session.setParameter('width', 80, true)
    await one.session.save()
    two.session.setParameter('width', 90, true)
    expect(await two.session.save()).toBe(false)
    expect(two.state().conflict?.name).toBe('Wall bracket')
    expect(valueOf(one.server.parts.get(id).recipe, 'width')).toBe(80)
    await two.session.resolve('new')
    expect(one.server.parts.all().parts).toHaveLength(2)
    expect(two.unsaved()).toBe(false)
    await one.session.save()
    // The user may also decide that the own version counts.
    await two.session.open({ kind: 'saved', id })
    one.session.setParameter('width', 81, true)
    await one.session.save()
    two.session.setParameter('width', 91, true)
    await two.session.save()
    await two.session.resolve('replace')
    expect(valueOf(one.server.parts.get(id).recipe, 'width')).toBe(91)
    expect(two.state().conflict).toBeNull()
  })

  it('deletes a part and brings it back, while the open part stays', async () => {
    const { session, state, names } = await ready()
    session.setParameter('width', 85, true)
    await session.save()
    const before = saved(state)
    const [info] = state().library?.parts ?? (await session.refreshParts(), state().library!.parts)
    await session.deletePart(info!)
    expect(names()).toEqual([])
    expect(state().deleted.map((gone) => gone.info.id)).toEqual([info!.id])
    expect(width(state)).toBe(85)
    expect(saved(state)).toBeNull()
    // It is kept nowhere else now, and the page says so.
    expect(isUnsaved(state())).toBe(true)
    await session.restorePart(info!.id)
    expect(isUnsaved(state())).toBe(false)
    expect(names()).toEqual(['Wall bracket'])
    expect(state().deleted).toEqual([])
    expect(saved(state)).toEqual(before)
  })

  it('saves a part as a new one when it was deleted in another window', async () => {
    const { session, state, server, names } = await ready()
    await session.save()
    server.parts.delete(saved(state)!.id)
    session.setParameter('width', 85, true)
    expect(await session.save()).toBe(true)
    expect(names()).toEqual(['Wall bracket'])
    expect(tell(state().notice!)).toContain('was deleted before')
  })

  it('remembers after a reload where the part is saved', async () => {
    const items = new Map<string, string>()
    const storage: Storage = { getItem: (key) => items.get(key) ?? null, setItem: (key, value) => void items.set(key, value), removeItem: (key) => void items.delete(key), clear: () => items.clear(), key: () => null, length: 0 }
    const first = await ready(fake(), storage)
    await first.session.save()
    first.session.setParameter('width', 85, true)
    const second = await ready(fake({}, first.server.parts), storage)
    expect(saved(second.state)).toEqual(saved(first.state))
    expect(second.unsaved()).toBe(true)
    await second.session.save()
    expect(first.server.parts.all().parts).toHaveLength(1)

    // A page from before there were saved parts.
    const old = JSON.parse(items.get('part-whisper.session.1')!) as { works?: unknown; steps: { work?: number }[] }
    delete old.works
    for (const step of old.steps) delete step.work
    items.set('part-whisper.session.1', JSON.stringify(old))
    const third = await ready(fake(), storage)
    expect(width(third.state)).toBe(85)
    expect(third.unsaved()).toBe(true)
  })

  it('finds parts by a few letters', () => {
    const part = { name: 'Étagère hook', description: 'Holds a coat, 5 kg' }
    for (const typed of ['', ' ', 'hoo', 'ETAG', 'coat hook', '5 kg']) expect(matches(part, typed), typed).toBe(true)
    for (const typed of ['hoax', 'coat shelf']) expect(matches(part, typed), typed).toBe(false)
  })
})

describe('the language', () => {
  afterEach(() => setLanguage('en'))
  const german = (settings = {}) =>
    fake({
      texts: vi.fn(async (to: string, texts: string[]) => texts.map((text) => `${to}: ${text}`)),
      settings: async () => ({ ...SETTINGS, ...settings }),
    })

  it('of the settings is used from the first moment', async () => {
    const { session, state } = await started(german({ language: 'de' }))
    await settled(session)
    expect(language()).toBe('de')
    // Inside, everything stays English. Only the page shows the translation.
    expect(state().live?.name).toBe('Wall bracket')
    expect(say(state().live!.name)).toBe('de: Wall bracket')
  })

  it('changes at once for everything that is on the page, and is kept in the settings', async () => {
    const saveSettings = vi.fn(async (settings) => ({ ...settings, has_key: SETTINGS.has_key, other_key_address: null }))
    const server = german()
    server.api.saveSettings = saveSettings
    const { session, state } = await started(server)
    await settled(session)
    expect(server.api.texts).not.toHaveBeenCalled()
    await session.chooseLanguage('he')
    expect(language()).toBe('he')
    expect(saveSettings).toHaveBeenCalledWith(expect.objectContaining({ language: 'he' }))
    expect(saveSettings.mock.calls[0]![0]).not.toHaveProperty('has_key')
    expect(state().settings?.language).toBe('he')
    expect(say(state().checks!.result.stress.headline)).toBe(`he: ${state().checks!.result.stress.headline}`)
  })

  it('does not change what is sent to be built', async () => {
    const { session, state, server } = await started(german({ language: 'he' }))
    await settled(session)
    session.setParameter('width', 75, true)
    await settled(session)
    expect(server.builds.at(-1)?.parameters.map(({ label }) => label)).toEqual(examples[0]!.recipe.parameters.map(({ label }) => label))
    expect(tell(state().steps.at(-1)!.note, 'en')).toBe('Width: 60 mm to 75 mm')
  })
})

describe('texts in another language', () => {
  const texts: Api['texts'] = async (to, wanted) => wanted.map((text) => `${to} ${text}`)
  const moves = { ...TIMES, sameMove: 0 }
  /** Texts stay known for all tests of this file, so each test here gets verdicts of its own. */
  const own = (test: string, api: Partial<Api>) => {
    const server = fake(api)
    const { job } = server.api
    server.api.job = async (id) => {
      const answer = structuredClone(await job(id))
      if (answer.checks) answer.checks.stress.headline += ` (${test})`
      return answer
    }
    return server
  }
  afterEach(() => setLanguage('en'))

  it('knows the results that an undo brings back after a change of the language', async () => {
    const { session, state } = await started(own('undo', { texts }), null, moves)
    await settled(session)
    const headline = () => state().checks!.result.stress.headline
    session.setParameter('thickness', 2, true)
    await settled(session)
    const weak = headline()
    session.setParameter('thickness', 8, true)
    await settled(session)
    expect(headline()).not.toBe(weak)
    await session.chooseLanguage('de')
    session.undo()
    await settled(session)
    expect(headline()).toBe(weak)
    expect(say(weak)).toBe(`de ${weak}`)
    expect(say(state().built!.result.rows[0]!.asked)).toBe(`de ${state().built!.result.rows[0]!.asked}`)
  })

  it('knows the results that arrive while the texts are still being fetched', async () => {
    let open: () => void = () => undefined
    const gate = new Promise<void>((done) => (open = done))
    let asked = 0
    const slow: Api['texts'] = async (to, wanted) => {
      if (++asked === 1) await gate
      return texts(to, wanted)
    }
    const { session, state } = await started(own('slow', { texts: slow }), null, moves)
    await settled(session)
    const before = state().checks!.result.stress.headline
    const choosing = session.chooseLanguage('he')
    await vi.waitFor(() => expect(asked).toBe(1))
    session.setParameter('thickness', 2, true)
    await settled(session)
    const { headline } = state().checks!.result.stress
    expect(headline).not.toBe(before)
    open()
    await choosing
    expect([language(), say(headline)]).toEqual(['he', `he ${headline}`])
  })

  it('never sends what the user wrote', async () => {
    const sent: string[] = []
    const { session, state } = await started(own('words', { texts: async (to, wanted) => (sent.push(...wanted), texts(to, wanted)) }))
    await settled(session)
    await session.chat('make it 10 mm wider for my cellar')
    await session.save({ name: 'Hook', asNew: true })
    await session.chooseLanguage('de')
    session.setParameter('width', 62, true)
    await settled(session)
    expect(tell(state().steps.find(({ note }) => typeof note === 'object' && note.key === 'note.chat')!.note)).toContain('my cellar')
    expect(sent).toContain(state().chat.at(-1)!.kind === 'answer' ? (state().chat.at(-1) as { text: string }).text : '')
    expect(sent.filter((text) => /cellar|Hook/.test(text))).toEqual([])
    expect(sayName('Hook')).toBe('Hook')
  })

  it('keeps the newest of two quick choices', async () => {
    let open: () => void = () => undefined
    const gate = new Promise<void>((done) => (open = done))
    const { session } = await started(fake({ texts: async (to, wanted) => (to === 'de' && (await gate), texts(to, wanted)) }))
    const first = session.chooseLanguage('de')
    await new Promise((done) => setTimeout(done, 5))
    await session.chooseLanguage('he')
    open()
    await first
    expect(language()).toBe('he')
  })
})

describe('settings of another window', () => {
  const strict = { ...SETTINGS, ask_above_usd: 0.5, checks: { ...SETTINGS.checks, safety_factor_plastic: 5 } }
  afterEach(() => setLanguage('en'))

  it('a choice of the language changes nothing else', async () => {
    let now: SettingsView = SETTINGS
    const saveSettings = vi.fn<Api['saveSettings']>(async (settings) => (now = { ...now, ...settings }))
    const { session, state } = await started(fake({ settings: async () => now, saveSettings }))
    now = strict
    await session.chooseLanguage('de')
    expect(saveSettings.mock.calls[0]![0]).toMatchObject({ language: 'de', ask_above_usd: 0.5, checks: { safety_factor_plastic: 5 } })
    expect(state().settings).toMatchObject({ language: 'de', checks: { safety_factor_plastic: 5 } })
  })

  it('other limits start the checks again when the settings are read', async () => {
    let now: SettingsView = SETTINGS
    const { session, server } = await started(fake({ settings: async () => now }))
    await settled(session)
    const before = server.jobs.size
    await session.refreshSettings()
    await settled(session)
    expect(server.jobs.size).toBe(before)
    now = strict
    await session.refreshSettings()
    await vi.waitFor(() => expect(server.jobs.size).toBe(before + 1))
    await settled(session)
  })
})

describe('what a reload keeps', () => {
  const memory = (): Storage => {
    const items = new Map<string, string>()
    return { getItem: (key: string) => items.get(key) ?? null, setItem: (key: string, value: string) => void items.set(key, value), removeItem: (key: string) => void items.delete(key) } as unknown as Storage
  }
  const slow = { ...TIMES, checksAfter: 10_000, sameMove: 0 }
  const change = (session: Session, count: number) => {
    for (let i = 0; i < count; i++) session.setParameter('width', 60 + i, true)
  }

  it('40 changes and 32 undos', async () => {
    const storage = memory()
    const { session, state } = await started(fake(), storage, slow)
    change(session, 40)
    for (let i = 0; i < 32; i++) session.undo()
    const width = valueOf(state().live, 'width')!
    const after = await started(fake(), storage, slow)
    expect(valueOf(after.state().live!, 'width')).toBe(width)
    after.session.undo()
    expect(valueOf(after.state().live!, 'width')).not.toBe(width)
    after.session.redo()
    after.session.redo()
    expect(valueOf(after.state().live!, 'width')).toBe(width + 1)
  })

  it.each([35, 120])('an unsaved part from before a new one, after %i more changes', async (count) => {
    const storage = memory()
    const recipe = examples.find(({ info }) => info.id === 'flange')!.recipe
    const chat = async () => ({ kind: 'recipe', message: 'Here.', recipe, questions: [], alternative: null, usage: null, changed_parameters: [], changed_requirements: [], action: 'none' }) as unknown as ChatResult
    const { session, state } = await started(fake({ chat }), storage, slow)
    change(session, 2)
    const old = state().steps[state().at]!
    await session.chat('a flange', true)
    expect(state().steps[state().at]!.work).not.toBe(old.work)
    for (let i = 0; i < count; i++) session.setParameter('plate_diameter', 100 + (i % 2), true)
    const after = await started(fake(), storage, slow)
    expect(unsavedSteps(after.state()).find(({ work }) => work === old.work)?.recipe).toEqual(old.recipe)
    expect(after.state().live?.name).toBe(recipe.name)
  })
})

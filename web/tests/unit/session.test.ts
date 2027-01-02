import { afterEach, describe, expect, it, vi } from 'vitest'
import { build, chat, checks, hash, lighter } from '../../mock/answers.ts'
import { ApiError, type Api } from '../../src/api/client.ts'
import type { ChatRequest, ChatResult, Job, Recipe, SettingsView } from '../../src/api/schema.ts'
import { sameFeatures, withParameter } from '../../src/state/recipe.ts'
import { cannotBeBuilt, checksAreCurrent, partIsCurrent, Session } from '../../src/state/session.ts'
import { examples, valueOf } from './examples.ts'

const SETTINGS: SettingsView = {
  provider: 'ollama', model: 'm', base_url: '', ask_above_usd: 0.15, price_input_usd: null, price_output_usd: null,
  checks: { safety_factor_plastic: 3, safety_factor_metal: 2, printer: { nozzle_mm: 0.4, min_wall_mm: 1.2, bed_mm: [220, 220, 250], overhang_deg: 45, unsupported_hole_mm: 8, bridge_mm: 10 } },
  has_key: { anthropic: false, openai_compatible: false },
  other_key_address: null,
}
const TIMES = { checksAfter: 1, poll: 1, health: 1, sameMove: 1000 }

/** A server in this process. `gate` lets a test decide when a build is ready. */
function fake(change: Partial<Api> = {}) {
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
    example: async (id) => structuredClone(examples.find(({ info }) => info.id === id)!),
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
    api, builds, jobs,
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
    expect(state().steps[1]?.note).toBe('Width: 60 mm to 63 mm')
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
  await session.openExample('flange')
  await settled(session)
  expect(state().built?.key).not.toBe(key)
  expect(withParameter(state().live!, 'nothing', { value: 1 })).toEqual(state().live)
})

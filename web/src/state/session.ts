import { ApiError, type Api } from '../api/client.ts'
import type {
  AppSettings,
  BuildResult,
  ChatMessage,
  ChatRequest,
  ChatResult,
  ChecksResult,
  Example,
  ExampleInfo,
  FeedbackLinks,
  Job,
  LighterResult,
  Problem,
  Question,
  Recipe,
  SavedPartInfo,
  SavedParts,
  SavePartRequest,
  SettingsView,
  Usage,
} from '../api/schema.ts'
import { learn } from '../i18n/answers.ts'
import { en } from '../i18n/en.ts'
import { browserLanguage, language, setLanguage, type Language } from '../i18n/language.ts'
import { said, type Words } from '../i18n/text.ts'
import { rememberTyped } from '../i18n/typed.ts'
import { valueText } from '../units.ts'
import { shorten, unsavedSteps, type Work } from './library.ts'
import { changedParameters, keepNewerValues, partKey, sameFeatures, withParameter } from './recipe.ts'

export interface Step {
  id: number
  recipe: Recipe
  /** What this step did, for the undo button: "Width: 60 mm to 80 mm" */
  note: Words
  /** Slider that was moved, so that quick moves of one slider become one step */
  slider?: string
  at: number
  /** The opened part that this step belongs to, see `State.works` */
  work: number
}

/** A part that the user wants to open. */
export type Target = { kind: 'example' | 'saved'; id: string }

export interface SaveWish {
  /** A name that the user typed */
  name?: string
  /** Leaves the saved part as it is and makes another one. */
  asNew?: boolean
  /** Replaces the saved part, even when another window has changed it. */
  replace?: boolean
}

export type ChatItem =
  | {
      id: number
      kind: 'user'
      text: string
      recorded?: boolean
      /** The chosen answers to questions, which are texts of the server */
      labels?: string[]
    }
  | {
      id: number
      kind: 'answer'
      text: string
      recorded?: boolean
      problem?: boolean
      alternative?: string | null
      usage?: Usage | null
      changed?: string[]
      /** Rows of the table, and "material" */
      changedWishes?: string[]
    }
  | { id: number; kind: 'questions'; text: string; questions: Question[]; request: ChatRequest; done: boolean; usage?: Usage | null }
  | { id: number; kind: 'cost'; text: string; usage: Usage | null; request: ChatRequest; done: boolean }
  | { id: number; kind: 'lighter'; result: LighterResult }

export type ServerState = 'connecting' | 'starting' | 'ready' | 'lost'

export interface Built {
  key: string
  recipe: Recipe
  result: BuildResult
}

export interface State {
  server: ServerState
  version: string
  examples: ExampleInfo[]
  example: Example | null
  recordedAt: number
  steps: Step[]
  at: number
  /** The recipe that the sliders show. During a drag it is ahead of the last step. */
  live: Recipe | null
  /** The part in the 3D view: the last one that could be built. */
  built: Built | null
  building: boolean
  /** Why the newest recipe could not be built. Empty when it could. */
  buildProblems: Problem[]
  /** The part that could not be built. Nothing is measured or checked for it. */
  failed: string | null
  checks: { key: string; result: ChecksResult } | null
  checksJob: { progress: number; message: string } | null
  checksError: string | null
  lighterJob: { id: string; progress: number; message: string } | null
  chat: ChatItem[]
  chatBusySince: number | null
  settings: SettingsView | null
  links: FeedbackLinks | null
  /** Changes when another part is loaded, so that the camera is set again. */
  partNumber: number
  notice: Words | null
  works: Record<number, Work>
  /** The saved parts of this computer. Null until they were read. */
  library: SavedParts | null
  /** Why the saved parts can't be shown. */
  libraryProblem: string | null
  /** Parts that were deleted in this window a short time ago and can come back. */
  deleted: { info: SavedPartInfo; at: number }[]
  saving: boolean
  /** Why the last save failed. It stays until the user has read it. */
  saveProblem: string | null
  /** Another window saved the same part. The user decides what happens. */
  conflict: { step: Step; name: string } | null
  /** The user wants to open another part, but these ones have changes that are not saved. */
  leaving: { target: Target; names: string[] } | null
}

const EMPTY: State = {
  server: 'connecting',
  version: '',
  examples: [],
  example: null,
  recordedAt: 0,
  steps: [],
  at: -1,
  live: null,
  built: null,
  building: false,
  buildProblems: [],
  failed: null,
  checks: null,
  checksJob: null,
  checksError: null,
  lighterJob: null,
  chat: [],
  chatBusySince: null,
  settings: null,
  links: null,
  partNumber: 0,
  notice: null,
  works: {},
  library: null,
  libraryProblem: null,
  deleted: [],
  saving: false,
  saveProblem: null,
  conflict: null,
  leaving: null,
}

const MAX_STEPS = 100
/** How many of them are kept for a reload of the page */
const KEPT_STEPS = 30
const KEEP_RESULTS = 40
const SAVED = 'part-whisper.session.1'
/** The server keeps a deleted part longer than this. */
const KEEP_DELETED = 10 * 60_000

/** A small picture of a finished part for the list, as base64. */
export type DrawPart = (build: BuildResult, recipe: Recipe) => Promise<string | null>

export interface Times {
  checksAfter: number
  poll: number
  health: number
  sameMove: number
}

const TIMES: Times = { checksAfter: 450, poll: 350, health: 700, sameMove: 1200 }

const wait = (ms: number) => new Promise<void>((done) => setTimeout(done, ms))
const words = (error: unknown) =>
  error instanceof Error ? error.message : en['error.unknown']

/** Keeps the newest entries only. */
class Recent<T> {
  readonly #items = new Map<string, T>()
  get(key: string): T | undefined {
    return this.#items.get(key)
  }
  set(key: string, item: T): void {
    this.#items.delete(key)
    this.#items.set(key, item)
    if (this.#items.size > KEEP_RESULTS) this.#items.delete(this.#items.keys().next().value!)
  }
  all(): T[] {
    return [...this.#items.values()]
  }
  clear(): void {
    this.#items.clear()
  }
}

/** True when the 3D view shows exactly the part that the sliders describe. */
export const partIsCurrent = (state: State): boolean =>
  state.live !== null && state.built?.key === partKey(state.live)

/** True when the sliders describe a part that can't be built, so no new result is on the way. */
export const cannotBeBuilt = (state: State): boolean =>
  state.live !== null && state.failed === partKey(state.live)

/** Results of another part are outdated, no matter how small the change was. */
export const checksAreCurrent = (state: State): boolean =>
  state.checks !== null &&
  state.live !== null &&
  state.checks.key === partKey(state.live) &&
  (state.built?.key !== state.checks.key || state.built.result.recipe_hash === state.checks.result.recipe_hash)

/**
 * Holds everything the interface shows. The server keeps no part, so undo is a list of recipes here.
 */
export class Session {
  readonly #api: Api
  readonly #times: Times
  readonly #storage: Storage | null
  readonly #draw: DrawPart | null
  /** Where the steps of a deleted part were saved, in case the part comes back. */
  readonly #cut = new Map<string, { work: number; before: Work }[]>()
  #openRun = 0
  #speakRun = 0
  readonly #listeners = new Set<() => void>()
  readonly #builds = new Recent<BuildResult>()
  readonly #checks = new Recent<ChecksResult>()
  #state: State = EMPTY
  #nextId = 1
  #nextBuild: Recipe | null = null
  #checksTimer: ReturnType<typeof setTimeout> | undefined
  #checksRun = 0
  #checksJobId: string | null = null
  #chatStop: AbortController | null = null
  #lighterRun = 0
  #watching = false
  #stopped = false

  constructor(api: Api, options: { times?: Partial<Times>; storage?: Storage | null; draw?: DrawPart } = {}) {
    this.#api = api
    this.#times = { ...TIMES, ...options.times }
    this.#storage = options.storage ?? null
    this.#draw = options.draw ?? null
  }

  getState = (): State => this.#state

  subscribe = (listener: () => void): (() => void) => {
    this.#listeners.add(listener)
    return () => this.#listeners.delete(listener)
  }

  #set(change: Partial<State>): void {
    this.#state = { ...this.#state, ...change }
    for (const listener of this.#listeners) listener()
  }

  stop(): void {
    this.#stopped = true
    clearTimeout(this.#checksTimer)
    this.#chatStop?.abort()
  }

  // ------------------------------------------------------------------ start

  async start(): Promise<void> {
    await this.#watch()
  }

  /** Asks until the server answers and its CAD part is ready. Runs again when the server is lost. */
  async #watch(): Promise<void> {
    if (this.#watching) return
    this.#watching = true
    while (!this.#stopped) {
      try {
        const health = await this.#api.health()
        if (this.#state.live === null) await this.#loadFirst()
        this.#set({ server: health.ready ? 'ready' : 'starting', version: health.version })
        if (health.ready) break
      } catch {
        this.#set({ server: 'lost' })
      }
      await wait(this.#times.health)
    }
    this.#watching = false
    if (this.#stopped || !this.#state.live) return
    if (!partIsCurrent(this.#state)) void this.#build(this.#state.live)
    else if (!checksAreCurrent(this.#state)) this.#startChecksSoon()
  }

  async #loadFirst(): Promise<void> {
    const [examples, settings, links] = await Promise.all([
      this.#api.examples(),
      this.#api.settings().catch(() => null),
      this.#api.feedbackLinks().catch(() => null),
    ])
    // The page starts in the language that this browser showed last. The settings decide.
    if (settings) await this.#speak(settings.language ?? browserLanguage(), { examples })
    this.#set({ examples, settings, links })
    void this.refreshParts()
    if (await this.#restore()) return
    const first = examples.find((example) => example.id === 'wall_bracket') ?? examples[0]
    if (first) await this.#load({ kind: 'example', id: first.id })
  }

  #lost(error: unknown): boolean {
    if (!(error instanceof ApiError) || (!error.lost && error.code !== 'starting')) return false
    this.#set({ server: error.lost ? 'lost' : 'starting' })
    void this.#watch()
    return true
  }

  // ------------------------------------------------------------------ keeping the work after a reload

  #keep(): void {
    const { chat, example, recordedAt, works } = this.#state
    try {
      this.#storage?.setItem(SAVED, JSON.stringify({ ...shorten(this.#state, KEPT_STEPS), chat, example, recordedAt, works }))
    } catch {
      // The storage is full or turned off. The work is then only kept until the page is closed.
    }
  }

  async #restore(): Promise<boolean> {
    try {
      const saved = JSON.parse(this.#storage?.getItem(SAVED) ?? 'null') as Pick<
        State,
        'steps' | 'at' | 'chat' | 'example' | 'recordedAt' | 'works'
      > | null
      const live = saved?.steps[saved.at]?.recipe
      if (!saved || !live?.parameters?.length || !Array.isArray(saved.chat)) return false
      // A page from before there were saved parts. What it holds counts as not saved.
      saved.works ??= { 0: { saved: null, base: saved.example?.recipe ?? null } }
      for (const step of saved.steps) step.work ??= 0
      this.#nextId = Math.max(0, ...Object.keys(saved.works).map(Number), ...saved.steps.map((step) => step.id), ...saved.chat.map((item) => item.id)) + 1
      await learn(saved, this.#api.texts)
      this.#set({ ...saved, live, partNumber: this.#state.partNumber + 1 })
      const last = saved.chat.at(-1)
      if (last?.kind === 'user') this.#say({ kind: 'answer', problem: true, text: en['chat.reloaded'] })
      return true
    } catch {
      return false
    }
  }

  // ------------------------------------------------------------------ parts and steps

  /** Opens another part. When something would be lost, the user is asked first, see `leave`. */
  async open(target: Target): Promise<void> {
    const names = unsavedSteps(this.#state).map(({ recipe }) => recipe.name)
    if (names.length) this.#set({ leaving: { target, names } })
    else await this.#load(target)
  }

  /** The answer to the question before another part is opened. */
  async leave(choice: 'save' | 'drop' | 'stay'): Promise<void> {
    const { leaving } = this.#state
    if (!leaving || this.#state.saving) return
    if (choice === 'save') for (const step of unsavedSteps(this.#state)) if (!(await this.#store(step))) break
    const done = choice === 'drop' || (choice === 'save' && unsavedSteps(this.#state).length === 0)
    this.#set({ leaving: null })
    if (done) await this.#load(leaving.target)
  }

  async #load(target: Target): Promise<void> {
    const run = ++this.#openRun
    const { steps, at } = this.#state
    let example: Example | null = null
    let recipe: Recipe
    let saved: Work['saved'] = null
    try {
      if (target.kind === 'example') {
        example = await this.#api.example(target.id)
        recipe = example.recipe
      } else {
        const part = await this.#api.part(target.id)
        recipe = part.recipe
        saved = { id: part.info.id, version: part.info.version }
      }
    } catch (error) {
      if (!this.#lost(error)) this.#set({ notice: words(error) })
      if (target.kind === 'saved') void this.refreshParts()
      return
    }
    if (run !== this.#openRun) return
    // The user went on working while the part was on its way.
    if (steps !== this.#state.steps || at !== this.#state.at) return this.open(target)
    this.#chatStop?.abort()
    void this.cancelLighter()
    const work = this.#nextId++
    this.#set({
      example,
      recordedAt: 0,
      chat: [],
      steps: [{ id: this.#nextId++, recipe, note: '', at: 0, work }],
      at: 0,
      works: { [work]: { saved, base: recipe } },
      partNumber: this.#state.partNumber + 1,
    })
    this.#show(recipe)
    this.#keep()
  }

  /** Adds a step that can be undone. */
  #commit(recipe: Recipe, note: Words, { slider, newWork }: { slider?: string; newWork?: number } = {}): void {
    const now = Date.now()
    const { steps, at } = this.#state
    const last = steps[at]
    const work = newWork ?? last?.work ?? 0
    const kept = steps.slice(0, at + 1)
    const step: Step = { id: this.#nextId++, recipe, note, at: now, work, ...(slider ? { slider } : {}) }
    const before = kept.at(-2)
    if (slider && before && last?.slider === slider && now - last.at < this.#times.sameMove) {
      kept[kept.length - 1] = { ...step, note: this.#moveNote(before.recipe, recipe, slider) }
    } else kept.push(step)
    this.#set(shorten({ steps: kept, at: kept.length - 1, works: this.#state.works }, MAX_STEPS))
    this.#show(recipe)
    this.#keep()
  }

  #moveNote(before: Recipe, after: Recipe, id: string): Words {
    const old = before.parameters.find((parameter) => parameter.id === id)
    const now = after.parameters.find((parameter) => parameter.id === id)
    if (!old || !now) return ''
    const unit = after.display_unit
    return said('note.moved', { name: { say: now.label }, before: { size: valueText(old.value, old, unit) }, after: { size: valueText(now.value, now, unit) } })
  }

  /** `done` is false while the slider is still held. */
  setParameter(id: string, value: number, done: boolean): void {
    const { live, steps, at } = this.#state
    const before = steps[at]?.recipe
    const parameter = live?.parameters.find((other) => other.id === id)
    if (!live || !before || !parameter) return
    const moved = parameter.value !== value
    // A value that the user sets is their own word from now on.
    const recipe = moved ? withParameter(live, id, { value, source: 'user' }) : live
    if (!done) {
      if (moved) this.#show(recipe)
    } else if (changedParameters(before, recipe).length) this.#commit(recipe, this.#moveNote(before, recipe, id), { slider: id })
    else if (live !== before) this.#show(before)
  }

  /** Locked values can't be changed by the chat. */
  setLocked(id: string, locked: boolean): void {
    const { live } = this.#state
    const parameter = live?.parameters.find((other) => other.id === id)
    if (!live || !parameter) return
    this.#commit(withParameter(live, id, { source: locked ? 'user' : 'assumed' }), said(locked ? 'note.locked' : 'note.unlocked', { name: { say: parameter.label } }))
  }

  undo(): void {
    this.#go(this.#state.at - 1)
  }

  redo(): void {
    this.#go(this.#state.at + 1)
  }

  #go(at: number): void {
    const step = this.#state.steps[at]
    if (!step) return
    this.#set({ at })
    this.#show(step.recipe)
    this.#keep()
  }

  /** Makes a recipe the current one. Everything known about the one before is outdated from here on. */
  #show(recipe: Recipe): void {
    this.#stopChecks()
    const key = partKey(recipe)
    const known = this.#checks.get(key)
    this.#set({
      live: recipe,
      checksError: null,
      checksJob: null,
      ...(known ? { checks: { key, result: known } } : {}),
    })
    void this.#build(recipe)
  }

  // ------------------------------------------------------------------ saved parts

  async refreshParts(): Promise<void> {
    try {
      const library = await this.#api.parts()
      const deleted = this.#state.deleted.filter(({ info, at }) => Date.now() - at < KEEP_DELETED && !library.parts.some(({ id }) => id === info.id))
      this.#set({ library, deleted, libraryProblem: null })
    } catch (error) {
      this.#set({ libraryProblem: words(error) })
      this.#lost(error)
    }
  }

  /** Saves the part that is open. Returns false when it was not saved. */
  async save(wish: SaveWish = {}): Promise<boolean> {
    if (wish.name !== undefined) rememberTyped(wish.name)
    const step = this.#state.steps[this.#state.at]
    return step !== undefined && this.#store(step, wish)
  }

  async #store(step: Step, { name = step.recipe.name, asNew = false, replace = false }: SaveWish = {}): Promise<boolean> {
    const known = asNew ? null : (this.#state.works[step.work]?.saved ?? null)
    if (this.#state.saving) return false
    this.#set({ saving: true, saveProblem: null })
    const recipe = name === step.recipe.name ? step.recipe : { ...step.recipe, name }
    try {
      const request: SavePartRequest = { recipe, version: replace || !known ? null : known.version, ...(await this.#likeness(recipe)) }
      let text = said('save.done', { name: { name } })
      let info: SavedPartInfo
      try {
        info = known ? await this.#api.savePart(known.id, request) : await this.#api.saveNewPart(request)
      } catch (error) {
        if (!known || !(error instanceof ApiError) || error.code !== 'not_found') throw error
        info = await this.#api.saveNewPart({ ...request, version: null })
        text = said('save.wasDeleted', { name: { name } })
      }
      // The sliders may have moved in the meantime. The base is what was really saved.
      this.#set({ works: { ...this.#state.works, [step.work]: { saved: { id: info.id, version: info.version }, base: recipe } }, notice: text })
      const now = this.#state.steps[this.#state.at]
      if (now?.work === step.work && now.recipe.name !== name) this.#commit({ ...now.recipe, name }, said('note.name', { before: { name: now.recipe.name }, after: { name } }))
      this.#keep()
      void this.refreshParts()
      return true
    } catch (error) {
      if (error instanceof ApiError && error.code === 'changed') this.#set({ conflict: { step, name } })
      else {
        this.#set({ saveProblem: words(error) })
        this.#lost(error)
      }
      return false
    } finally {
      this.#set({ saving: false })
    }
  }

  /** The answer when another window has saved the same part. */
  async resolve(choice: 'new' | 'replace' | 'cancel'): Promise<void> {
    const { conflict } = this.#state
    this.#set({ conflict: null })
    if (!conflict || choice === 'cancel') return
    await this.#store(conflict.step, { name: conflict.name, asNew: choice === 'new', replace: choice === 'replace' })
  }

  closeSaveProblem(): void {
    this.#set({ saveProblem: null })
  }

  /** Picture and size for the list. A part that can't be built, or not yet, is saved without them. */
  async #likeness(recipe: Recipe): Promise<Pick<SavePartRequest, 'picture' | 'size_mm'>> {
    const key = partKey(recipe)
    for (let i = 0; i < 50 && !this.#builds.get(key) && this.#state.building; i++) await wait(this.#times.poll / 3)
    const { built } = this.#state
    const build = this.#builds.get(key) ?? (built?.key === key ? built.result : undefined)
    const picture = build ? await this.#draw?.(build, recipe).catch(() => null) : null
    return { picture: picture ?? null, size_mm: build?.measurements?.size ?? null }
  }

  async deletePart(info: SavedPartInfo): Promise<void> {
    try {
      await this.#api.deletePart(info.id)
      this.#set({ deleted: [...this.#state.deleted, { info, at: Date.now() }] })
    } catch (error) {
      if (!(error instanceof ApiError) || error.code !== 'not_found') {
        this.#set({ notice: words(error) })
        this.#lost(error)
        return
      }
    }
    // The part may still be open. It stays, but now it is kept nowhere else, and "Save" makes a new one.
    const works = { ...this.#state.works }
    const cut = Object.entries(works).flatMap(([work, before]) => (before.saved?.id === info.id ? [{ work: Number(work), before }] : []))
    for (const { work } of cut) works[work] = { saved: null, base: null }
    this.#cut.set(info.id, cut)
    this.#set({ works })
    this.#keep()
    await this.refreshParts()
  }

  async restorePart(id: string): Promise<void> {
    try {
      await this.#api.restorePart(id)
    } catch (error) {
      this.#set({ notice: words(error) })
      this.#lost(error)
      return
    }
    const works = { ...this.#state.works }
    for (const { work, before } of this.#cut.get(id) ?? []) if (works[work]?.saved === null) works[work] = before
    this.#cut.delete(id)
    this.#set({ works })
    this.#keep()
    await this.refreshParts()
  }

  // ------------------------------------------------------------------ building

  /** One build at a time. While it runs, only the newest wish is remembered. */
  async #build(recipe: Recipe): Promise<void> {
    const ready = this.#builds.get(partKey(recipe))
    if (ready) {
      this.#nextBuild = null
      this.#built(recipe, ready)
      return
    }
    this.#nextBuild = recipe
    if (this.#state.building || this.#state.server !== 'ready') return
    this.#set({ building: true })
    while (this.#nextBuild && !this.#stopped) {
      const wanted: Recipe = this.#nextBuild
      this.#nextBuild = null
      try {
        const result = await this.#api.build(wanted)
        // A failure is not kept: it can come from a crash or a time limit, and is tried again.
        if (result.ok) this.#builds.set(partKey(wanted), result)
        this.#built(wanted, result)
      } catch (error) {
        if (this.#lost(error)) break
        if (partKey(wanted) === this.#liveKey()) this.#set({ failed: partKey(wanted), buildProblems: [{ level: 'error', code: 'failed', message: words(error), feature: null, parameter: null }] })
      }
    }
    this.#set({ building: false })
  }

  #liveKey(): string {
    return this.#state.live ? partKey(this.#state.live) : ''
  }

  #built(recipe: Recipe, result: BuildResult): void {
    const key = partKey(recipe)
    const wanted = key === this.#liveKey()
    // A build that took longer must not replace the right shape that is already shown.
    if (result.ok && result.mesh && (wanted || !partIsCurrent(this.#state))) this.#set({ built: { key, recipe, result } })
    if (!wanted) return
    this.#set({ failed: result.ok && result.mesh ? null : key })
    const reason: Problem = { level: 'error', code: 'failed', message: en['build.failed'], feature: null, parameter: null }
    const problems = result.problems
    this.#set({ buildProblems: result.ok && result.mesh ? problems.filter((problem) => problem.level !== 'info') : problems.length ? problems : [reason] })
    if (result.ok && result.mesh && !checksAreCurrent(this.#state)) this.#startChecksSoon()
  }

  /** The version before the newest step, for the before/after view. */
  async before(): Promise<Built | null> {
    const { steps, at } = this.#state
    const recipe = steps[at - 1]?.recipe
    if (!recipe) return null
    const key = partKey(recipe)
    try {
      const result = this.#builds.get(key) ?? (await this.#api.build(recipe))
      if (result.ok) this.#builds.set(key, result)
      return result.ok && result.mesh ? { key, recipe, result } : null
    } catch {
      return null
    }
  }

  // ------------------------------------------------------------------ checks

  #stopChecks(): void {
    clearTimeout(this.#checksTimer)
    this.#checksRun++
    const id = this.#checksJobId
    this.#checksJobId = null
    if (id) this.#api.cancelJob(id).catch(() => undefined)
  }

  #startChecksSoon(): void {
    this.#stopChecks()
    this.#set({ checksError: null, checksJob: { progress: 0, message: en['checks.waiting'] } })
    this.#checksTimer = setTimeout(() => void this.#runChecks(), this.#times.checksAfter)
  }

  checkAgain(): void {
    this.#startChecksSoon()
  }

  async #runChecks(): Promise<void> {
    const recipe = this.#state.live
    // While a slider is held, the checks wait for the final value.
    if (!recipe || !partIsCurrent(this.#state)) return
    const run = ++this.#checksRun
    const key = partKey(recipe)
    try {
      const job = await this.#follow(await this.#api.startChecks(recipe), (now) => {
        if (run !== this.#checksRun) return false
        this.#checksJobId = now.id
        this.#set({ checksJob: { progress: now.progress, message: now.message } })
        return true
      })
      if (!job || run !== this.#checksRun) return
      this.#checksJobId = null
      if (job.state === 'done' && job.checks) {
        this.#checks.set(key, job.checks)
        this.#set({ checks: { key, result: job.checks }, checksJob: null })
      } else this.#set({ checksJob: null, checksError: job.message || en['checks.stopped'] })
    } catch (error) {
      if (run !== this.#checksRun) return
      this.#set({ checksJob: null, checksError: words(error) })
      this.#lost(error)
    }
  }

  /** Asks for a job until it ends. Returns null when `report` says that nobody waits any more. */
  async #follow(first: Job, report: (job: Job) => boolean): Promise<Job | null> {
    let job = first
    for (;;) {
      if (!report(job)) {
        if (job.state === 'waiting' || job.state === 'running') this.#api.cancelJob(job.id).catch(() => undefined)
        return null
      }
      if (job.state !== 'waiting' && job.state !== 'running') return job
      await wait(this.#times.poll)
      if (this.#stopped) return null
      job = await this.#api.job(job.id)
    }
  }

  // ------------------------------------------------------------------ make it lighter

  async makeLighter(): Promise<void> {
    const recipe = this.#state.live
    if (!recipe || this.#state.lighterJob) return
    const run = ++this.#lighterRun
    this.#set({ lighterJob: { id: '', progress: 0, message: en['lighter.start'] } })
    try {
      const job = await this.#follow(await this.#api.startLighter(recipe), (now) => {
        if (run !== this.#lighterRun) return false
        this.#set({ lighterJob: { id: now.id, progress: now.progress, message: now.message } })
        return true
      })
      if (!job || run !== this.#lighterRun) return
      this.#set({ lighterJob: null })
      if (partKey(recipe) !== this.#liveKey()) this.#say({ kind: 'answer', text: en['lighter.changed'] })
      else if (job.state === 'cancelled') this.#say({ kind: 'answer', text: en['lighter.stopped'] })
      else if (job.state !== 'done' || !job.lighter) this.#say({ kind: 'answer', problem: true, text: job.message || en['lighter.failed'] })
      else {
        this.#say({ kind: 'lighter', result: job.lighter })
        if (job.lighter.found && job.lighter.recipe) this.#commit({ ...job.lighter.recipe, name: this.#state.live!.name }, said('note.lighter'))
      }
    } catch (error) {
      if (run !== this.#lighterRun) return
      this.#set({ lighterJob: null })
      this.#say({ kind: 'answer', problem: true, text: words(error) })
      this.#lost(error)
    }
    this.#keep()
  }

  async cancelLighter(): Promise<void> {
    const job = this.#state.lighterJob
    if (!job) return
    this.#lighterRun++
    this.#set({ lighterJob: null })
    if (job.id) await this.#api.cancelJob(job.id).catch(() => undefined)
  }

  // ------------------------------------------------------------------ chat

  #say(item: ChatItemWithoutId): void {
    this.#set({ chat: [...this.#state.chat, { ...item, id: this.#nextId++ } as ChatItem] })
  }

  #history(): ChatMessage[] {
    const messages: ChatMessage[] = []
    for (const item of this.#state.chat) {
      if (item.kind === 'user') messages.push({ role: 'user', text: item.text })
      else if (item.kind === 'lighter') messages.push({ role: 'assistant', text: item.result.explanation.slice(0, 4000) })
      else if (item.kind !== 'answer' || !item.problem) messages.push({ role: 'assistant', text: item.text.slice(0, 4000) })
    }
    return messages.slice(-40)
  }

  /**
   * `fresh` describes a new part. Otherwise the message changes the part that is open.
   * Returns false when the message got no answer, so that it can go back into the field.
   */
  async chat(text: string, fresh = false): Promise<boolean> {
    const message = text.trim().slice(0, 4000)
    if (!message || this.#state.chatBusySince !== null) return false
    const request: ChatRequest = {
      message,
      recipe: fresh ? null : this.#state.live,
      history: fresh ? [] : this.#history(),
      answers: {},
      cost_confirmed: false,
      confirmed_usd: null,
    }
    this.#closeQuestions()
    this.#say({ kind: 'user', text: message })
    this.#keep()
    return this.#ask(request)
  }

  /** Open questions of an earlier message can't be answered any more. */
  #closeQuestions(): void {
    this.#set({
      chat: this.#state.chat.map((item) => (item.kind === 'questions' || item.kind === 'cost' ? { ...item, done: true } : item)),
    })
  }

  async answer(itemId: number, answers: Record<string, string>): Promise<void> {
    const item = this.#state.chat.find((other) => other.id === itemId)
    if (item?.kind !== 'questions' || item.done || this.#state.chatBusySince !== null) return
    const labels = item.questions.flatMap((question) => question.choices.find((choice) => choice.id === answers[question.id])?.label ?? [])
    this.#closeQuestions()
    this.#say({ kind: 'user', text: labels.join(', '), labels })
    // A yes to the cost was for the message before. This one is counted anew.
    await this.#ask({ ...item.request, answers: { ...item.request.answers, ...answers }, cost_confirmed: false, confirmed_usd: null })
  }

  async confirmCost(itemId: number, yes: boolean): Promise<void> {
    const item = this.#state.chat.find((other) => other.id === itemId)
    if (item?.kind !== 'cost' || item.done) return
    this.#closeQuestions()
    if (yes) await this.#ask({ ...item.request, cost_confirmed: true, confirmed_usd: item.usage?.estimated_usd ?? null })
    else {
      const used = (item.usage?.input_tokens ?? 0) + (item.usage?.output_tokens ?? 0) > 0
      this.#say({ kind: 'answer', text: used ? en['chat.usedBefore'] : en['chat.nothingSent'] })
    }
  }

  stopChat(): void {
    this.#chatStop?.abort()
  }

  async #ask(request: ChatRequest): Promise<boolean> {
    const stop = new AbortController()
    this.#chatStop = stop
    this.#set({ chatBusySince: Date.now() })
    let result: ChatResult | null = null
    try {
      result = await this.#api.chat(request, stop.signal)
    } catch (error) {
      if (!stop.signal.aborted) {
        this.#say({ kind: 'answer', problem: true, text: words(error) })
        this.#lost(error)
      } else if (this.#chatStop === stop && this.#state.chat.length) this.#say({ kind: 'answer', text: en['chat.stopped'] })
    }
    if (this.#chatStop === stop) this.#chatStop = null
    this.#set({ chatBusySince: null })
    const used = result !== null && !stop.signal.aborted && this.#answered(request, result)
    this.#keep()
    return used
  }

  /** Returns false when the answer could not be used. */
  #answered(request: ChatRequest, result: ChatResult): boolean {
    const { usage } = result
    const now = this.#state.live
    const isChange = request.recipe !== null && now !== null
    if (isChange && result.recipe && !sameFeatures(request.recipe!, now)) {
      // For example an undo. The answer would bring back what the user just took away.
      this.#say({ kind: 'answer', problem: true, usage, text: en['chat.changedMeanwhile'] })
      return false
    }
    if (result.kind === 'questions' && result.questions.length) {
      this.#say({ kind: 'questions', text: result.message, questions: result.questions, request, done: false, usage })
      return true
    }
    if (result.kind === 'confirm_cost') {
      this.#say({ kind: 'cost', text: result.message, usage, request, done: false })
      return true
    }
    const changed = result.recipe ? result.changed_parameters : []
    const changedWishes = result.recipe ? result.changed_requirements : []
    this.#say({ kind: 'answer', recorded: usage?.provider === 'recorded', text: result.message, problem: result.kind !== 'recipe', alternative: result.alternative, usage, changed, changedWishes })
    if (result.action === 'make_lighter') void this.makeLighter()
    else if (result.kind === 'recipe' && result.recipe) {
      const recipe = isChange ? keepNewerValues(request.recipe!, now, result.recipe) : result.recipe
      const note = said('note.chat', { text: request.message.slice(0, 60) })
      if (isChange) this.#commit(recipe, note)
      else {
        const work = this.#nextId++
        this.#set({ partNumber: this.#state.partNumber + 1, example: null, recordedAt: 0, works: { ...this.#state.works, [work]: { saved: null, base: null } } })
        this.#commit(recipe, note, { newWork: work })
      }
    }
    return true
  }

  /**
   * Plays one step of a recorded chat. No AI is asked. Values that were changed since the step before
   * stay, like in a real chat.
   */
  playRecorded(): void {
    const { example, recordedAt } = this.#state
    const step = example?.recorded_chat[recordedAt]
    const now = this.#state.live
    if (!example || !step || !now) return
    const before = example.recorded_chat[recordedAt - 1]?.recipe
    this.#say({ kind: 'user', text: step.message, recorded: true })
    this.#say({ kind: 'answer', text: step.reply, recorded: true, changed: step.changed_parameters })
    this.#set({ recordedAt: recordedAt + 1 })
    // The search is real, only the message is recorded.
    if (step.action === 'make_lighter') {
      void this.makeLighter()
      this.#keep()
      return
    }
    const recipe = before ? keepNewerValues(before, now, step.recipe) : step.recipe
    const renamed = now.name !== example.recipe.name
    this.#commit(renamed ? { ...recipe, name: now.name } : recipe, said('note.recorded', { text: { say: step.message } }))
  }

  // ------------------------------------------------------------------ settings

  /**
   * Everything inside stays English. What the page shows is fetched in the new language, and so are the
   * results that an undo brings back. New answers can arrive in the meantime, so it looks again.
   */
  async #speak(next: Language, more: object = {}): Promise<void> {
    const run = ++this.#speakRun
    const fetchTexts = () => learn([this.#state, more, this.#builds.all(), this.#checks.all()], this.#api.texts, next)
    if (next !== language()) for (let i = 0; i < 5 && (await fetchTexts()); i++);
    if (run !== this.#speakRun) return
    setLanguage(next)
    // An answer that was under way during the change did not know the new language yet.
    await wait(0)
    if (run === this.#speakRun && (await fetchTexts())) this.#set({})
  }

  /**
   * Keeps the choice and shows it at once. Another window may have changed the other settings, so they
   * are read first.
   */
  async chooseLanguage(next: Language): Promise<void> {
    const { provider, model, base_url, ask_above_usd, price_input_usd, price_output_usd, checks } = await this.#api.settings()
    await this.saveSettings({ provider, model, base_url, ask_above_usd, price_input_usd, price_output_usd, checks, language: next })
    await this.#speak(next)
  }

  async saveSettings(settings: AppSettings): Promise<void> {
    this.#useSettings(await this.#api.saveSettings(settings))
  }

  /** Reads what another window may have changed. */
  async refreshSettings(): Promise<void> {
    this.#useSettings(await this.#api.settings())
  }

  #useSettings(saved: SettingsView): void {
    const before = this.#state.settings
    if (JSON.stringify(before) === JSON.stringify(saved)) return
    this.#set({ settings: saved })
    if (JSON.stringify(before?.checks) !== JSON.stringify(saved.checks)) {
      // Other limits give other results, so nothing that was checked before counts any more.
      this.#checks.clear()
      this.#set({ checks: null })
      if (partIsCurrent(this.#state)) this.#startChecksSoon()
    }
  }

  notify(notice: Words | null): void {
    this.#set({ notice })
  }
}

type ChatItemWithoutId = ChatItem extends infer Item ? (Item extends { id: number } ? Omit<Item, 'id'> : never) : never

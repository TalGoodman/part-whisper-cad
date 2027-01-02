import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { arrowStep, useLanguage } from '../i18n/language.ts'
import { direction as directionOf, local, say, sayName, t, type PlainKey } from '../i18n/text.ts'
import { useSession, useSessionState } from '../state/context.ts'
import { showsExample } from '../state/library.ts'
import { cannotBeBuilt, checksAreCurrent, partIsCurrent, type Built } from '../state/session.ts'
import { lengthText, plain, sizeText, weightText } from '../units.ts'
import { LEFT_OUT, STRESS_STEPS } from '../view3d/colors.ts'
import { partShape, stressShape, type Vec3 } from '../view3d/mesh.ts'
import type { SizeObject } from '../view3d/props.ts'
import { chosenDirection, dimensionWishes, overhangTriangles } from '../view3d/scene.ts'
import { EMPTY_SCENE, FIRST_VIEW, Viewer, type Scene, type ViewMode } from '../view3d/viewer.ts'
import { Explained, Hint } from './explain.tsx'
import { Icon } from './icons.tsx'

const MODES: { id: ViewMode; icon: string }[] = [
  { id: 'normal', icon: 'part' },
  { id: 'stress', icon: 'stress' },
  { id: 'bending', icon: 'bending' },
  { id: 'print', icon: 'print' },
  { id: 'cut', icon: 'cut' },
  { id: 'compare', icon: 'compare' },
]

const VIEWS: { label: PlainKey; way: Vec3 }[] = [
  { label: 'view.front', way: [0, -1, 0] },
  { label: 'view.side', way: [1, 0, 0] },
  { label: 'view.top', way: [0, 0, 1] },
]

const AXES = ['axis.x', 'axis.y', 'axis.z'] as const satisfies PlainKey[]
const sized = (size: string) => ({ size })

interface Props {
  mode: ViewMode
  onMode: (mode: ViewMode) => void
  active: string | null
  changed: readonly string[]
  onPoint: (id: string | null, click: boolean) => void
}

export function Stage({ mode, onMode, active, changed, onPoint }: Props) {
  const language = useLanguage()
  const session = useSession()
  const state = useSessionState()
  const { built, live, checks, buildProblems, server, partNumber, steps, at } = state
  const frame = useRef<HTMLDivElement>(null)
  const controls = useRef<HTMLDivElement>(null)
  const [viewer, setViewer] = useState<Viewer | null>(null)
  const [broken, setBroken] = useState(false)
  const [withDimensions, setWithDimensions] = useState(true)
  const [size, setSize] = useState<SizeObject>('none')
  const [cut, setCut] = useState<Scene['cut']>({ axis: 0, share: 0.5, flip: false })
  const [larger, setLarger] = useState(1)
  const [before, setBefore] = useState<Built | null>(null)

  const current = partIsCurrent(state)
  const checked = checksAreCurrent(state)
  const field = checked ? checks!.result.stress.field : null
  const direction = checked ? chosenDirection(checks!.result) : null
  const unit = live?.display_unit ?? 'mm'
  const canCompare = at > 0

  useEffect(() => {
    const element = frame.current
    if (!element) return
    let made: Viewer
    try {
      made = new Viewer()
    } catch {
      // No WebGL on this computer. Everything except the picture still works.
      setBroken(true)
      return
    }
    made.canvas.className = 'view-3d'
    made.overlay.className = 'view-lines'
    element.append(made.canvas, made.overlay)
    const fit = () => made.resize(element.clientWidth, element.clientHeight)
    fit()
    const watch = new ResizeObserver(fit)
    watch.observe(element)
    // Text is measured for the labels, so they are drawn again once the font is there.
    void document.fonts?.ready.then(() => made.draw())
    setViewer(made)
    return () => {
      watch.disconnect()
      made.canvas.remove()
      made.overlay.remove()
      made.dispose()
      setViewer(null)
    }
  }, [])

  useEffect(() => {
    if (viewer) viewer.onPick = onPoint
  }, [viewer, onPoint])

  useEffect(() => {
    if (mode !== 'compare') return
    let old = false
    void session.before().then((found) => !old && setBefore(found))
    return () => {
      old = true
    }
  }, [mode, session, steps, at])

  const scene = useMemo((): Scene => {
    // The labels in the picture are written in this language.
    void language
    if (!built?.result.mesh) return EMPTY_SCENE
    const wishes = dimensionWishes(built.result, unit, built.recipe)
    const marked = new Set(active ? [active] : changed)
    const faces = new Set(active ? wishes.flatMap(({ line }) => (line.parameter === active ? line.faces : [])) : [])
    const drawsSizes = mode === 'normal' || mode === 'cut' || mode === 'compare'
    return {
      ...EMPTY_SCENE,
      part: partShape(built.result.mesh),
      mode,
      before: mode === 'compare' && before?.result.mesh && before.key !== built.key ? partShape(before.result.mesh) : null,
      stress: field ? stressShape(field) : null,
      exaggeration: (field?.suggested_exaggeration ?? 1) * larger,
      printUp: direction?.up ?? null,
      overhang: direction ? overhangTriangles(checks!.result) : null,
      bed: state.settings?.checks.printer.bed_mm ?? [220, 220, 250],
      cut,
      faces,
      dimensions: drawsSizes ? (withDimensions ? wishes : wishes.filter(({ line }) => line.parameter === active)) : [],
      active: marked,
      weakSpot: checked ? (checks!.result.stress.weak_spot?.position ?? null) : null,
      size,
      faded: !current && buildProblems.length > 0,
    }
  }, [built, unit, active, changed, mode, before, field, larger, direction, checks, state.settings, cut, withDimensions, checked, size, current, buildProblems, language])

  useEffect(() => {
    viewer?.show(scene)
  }, [viewer, scene])

  // The camera is set again for another part, another kind of view or a much larger part. Otherwise
  // it stays where the user put it. The viewer itself fits the part again when the free area changes.
  const shownSize = built?.result.measurements?.size
  const large = shownSize ? Math.round(Math.log(Math.hypot(...shownSize)) / Math.log(1.3)) : 0
  const layout = [mode === 'print' && direction !== null, size].join()
  const seen = useRef('')
  useEffect(() => {
    if (!viewer || !scene.part) return
    const next = [partNumber, large, layout].join('|')
    if (seen.current === next) return
    const isNew = !seen.current.startsWith(`${partNumber}|`)
    viewer.lookFrom(isNew ? FIRST_VIEW : null, !isNew)
    seen.current = next
  }, [viewer, scene, partNumber, large, layout])

  // The controls over the picture grow and shrink with the view mode.
  useEffect(() => {
    const element = controls.current
    if (!viewer || !element) return
    const measure = () => viewer.setRoom(56, element.offsetHeight)
    measure()
    const watch = new ResizeObserver(measure)
    watch.observe(element)
    return () => watch.disconnect()
  }, [viewer])

  const keys = (event: KeyboardEvent) => {
    const turn: Record<string, [number, number, number?]> = {
      ArrowLeft: [-0.15, 0], ArrowRight: [0.15, 0], ArrowUp: [0, 0.12], ArrowDown: [0, -0.12], '+': [0, 0, 0.88], '=': [0, 0, 0.88], '-': [0, 0, 1.14],
    }
    const move = turn[event.key]
    if (!move || event.ctrlKey || event.metaKey) return
    event.preventDefault()
    viewer?.turn(...move)
  }

  const measured = built?.result.measurements
  const problem = buildProblems.find((other) => other.level === 'error')
  // An example keeps its translated name, also when the user gave the same name to an own part.
  const ours = showsExample(state)
  const name = built && (ours ? say(built.recipe.name) : sayName(built.recipe.name))
  const description = measured
    ? t('stage.label', { name: ours ? { say: built.recipe.name } : { name: built.recipe.name }, size: sized(sizeText(measured.size, unit)) })
    : t('stage.building')

  return (
    <main className="stage" aria-label={t('stage')}>
      <div className="stage-top">
        <div className="part-facts">
          {measured && (
            <>
              <strong dir={directionOf(name!)}>{name}</strong>
              <span>
                {local(sizeText(measured.size, unit))}
                {built.result.weight_g !== null && `, ${local(weightText(built.result.weight_g))}`}
              </span>
            </>
          )}
        </div>
        <div className="view-buttons" role="group" aria-label={t('camera')}>
          <button type="button" className="on-stage icon-only" onClick={() => viewer?.lookFrom(FIRST_VIEW, true)} title={t('view.all')} aria-label={t('view.all')}>
            <Icon name="home" size={16} />
          </button>
          {VIEWS.map(({ label, way }) => (
            <button key={label} type="button" className="on-stage" onClick={() => viewer?.lookFrom(way, true)}>
              {t(label)}
            </button>
          ))}
        </div>
      </div>

      <div
        ref={frame}
        className="stage-frame"
        tabIndex={0}
        role="img"
        aria-label={description}
        onKeyDown={keys}
        data-mode={mode}
        data-current={current}
      />

      {broken && (
        <div className="stage-message">
          <strong>{t('stage.broken')}</strong>
          <p>{t('stage.brokenText')}</p>
        </div>
      )}
      {!built && !broken && !problem && (
        <div className="stage-message" role="status">
          <strong>{server === 'lost' ? t('stage.waiting') : t('stage.ready')}</strong>
          <p>{server === 'starting' ? t('stage.starting') : server === 'lost' ? t('stage.lost') : t('stage.first')}</p>
        </div>
      )}
      {problem && (
        <div className="stage-message problem" role="alert">
          <strong>
            <Icon name="warning" size={16} /> {t('stage.cant')}
          </strong>
          <p>
            <Explained text={say(problem.message)} />
          </p>
          {built && <p>{t('stage.pale')}</p>}
          {at > 0 && (
            <button type="button" onClick={() => session.undo()}>
              <Icon name="undo" size={16} /> {t('stage.undo')}
            </button>
          )}
        </div>
      )}

      <div className="stage-bottom" ref={controls}>
        <div className="strip" aria-live="polite">
          <ModeStrip
            {...{ mode, checked, cut, setCut, larger, setLarger, canCompare, before, unit }}
          />
        </div>
        <div className="stage-tools">
          {(mode === 'normal' || mode === 'cut' || mode === 'compare') && (
            <button type="button" className="on-stage" aria-pressed={withDimensions} onClick={() => setWithDimensions(!withDimensions)}>
              <Icon name="ruler" size={16} /> {t('dimensions')}
            </button>
          )}
          {mode !== 'print' && (
          <label className="on-stage size-choice">
            <Icon name="size" size={16} />
            {t('beside')}
            <select value={size} onChange={(event) => setSize(event.target.value as SizeObject)} aria-label={t('beside.label')}>
              <option value="none">{t('beside.none')}</option>
              <option value="card">{t('beside.card')}</option>
              <option value="battery">{t('beside.battery')}</option>
            </select>
          </label>
          )}
          <span className="grid-note">{!viewer || !built ? '' : mode === 'print' && direction ? t('grid.bed', { bed: sized(`${plain(scene.bed[0])} x ${plain(scene.bed[1])} mm`), step: sized(`${viewer.gridStep} mm`) }) : t('grid', { step: sized(`${viewer.gridStep} mm`) })}</span>
        </div>
        <div className="modes" role="radiogroup" aria-label={t('mode')}>
          {MODES.map(({ id, icon }, i) => (
            <button
              key={id}
              type="button"
              role="radio"
              aria-checked={mode === id}
              tabIndex={mode === id ? 0 : -1}
              title={t(`mode.${id}Text`)}
              onClick={() => onMode(id)}
              onKeyDown={(event) => {
                const step = arrowStep(event.key)
                if (!step) return
                event.preventDefault()
                const next = (i + step + MODES.length) % MODES.length
                onMode(MODES[next]!.id)
                ;(event.currentTarget.parentElement?.children[next] as HTMLElement).focus()
              }}
            >
              <Icon name={icon} size={20} />
              {t(`mode.${id}`)}
            </button>
          ))}
        </div>
      </div>
    </main>
  )
}

/** What the chosen view means, and its own controls. */
function ModeStrip({ mode, checked, cut, setCut, larger, setLarger, canCompare, before, unit }: {
  mode: ViewMode
  checked: boolean
  cut: Scene['cut']
  setCut: (cut: Scene['cut']) => void
  larger: number
  setLarger: (factor: number) => void
  canCompare: boolean
  before: Built | null
  unit: 'mm' | 'in'
}) {
  const state = useSessionState()
  const { checks, checksJob, checksError, built } = state
  const impossible = cannotBeBuilt(state)
  if (mode === 'normal') return null
  if (mode === 'cut')
    return (
      <div className="strip-row">
        <label>
          {t('cut')}{' '}
          <select value={cut.axis} onChange={(event) => setCut({ ...cut, axis: Number(event.target.value) as 0 | 1 | 2 })}>
            {AXES.map((name, axis) => (
              <option key={name} value={axis}>
                {t(name)}
              </option>
            ))}
          </select>
        </label>
        <input type="range" className="plain-range" min={2} max={98} value={Math.round(cut.share * 100)} dir="ltr" aria-label={t('cut.position')} onChange={(event) => setCut({ ...cut, share: Number(event.target.value) / 100 })} />
        <button type="button" className="on-stage" onClick={() => setCut({ ...cut, flip: !cut.flip })}>
          <Icon name="flip" size={16} /> {t('cut.flip')}
        </button>
      </div>
    )
  if (mode === 'compare') {
    if (!canCompare) return <p>{t('compare.none')}</p>
    const [old, now] = [before?.result.weight_g, built?.result.weight_g]
    return (
      <p>
        <span className="ghost-sample" />
        <span>
          {t('compare.text')}
          {typeof old === 'number' && typeof now === 'number' && ` ${t('compare.weight', { before: sized(weightText(old)), after: sized(weightText(now)) })}`}
        </span>
      </p>
    )
  }
  if (!checked) {
    if (impossible) return <p>{t('strip.cant')}</p>
    if (checksError) return <p><strong>{t('couldNotCheckDot')}</strong> {say(checksError)}</p>
    return (
      <p>
        <Icon name="wait" size={16} /> {checks ? t('strip.changed') : t('strip.running')} {checksJob && t('percent', { share: Math.round(checksJob.progress * 100) })}
      </p>
    )
  }
  const { stress, printing } = checks!.result
  if (mode === 'print') {
    const direction = chosenDirection(checks!.result)
    if (!direction) return <p>{say(printing.headline)}. {say(printing.reason ?? '')}</p>
    return (
      <p>
        {direction.overhang_mm2 > 0.5 && <span className="overhang-sample" />}
        <span>
          <strong>{t('strip.printed', { direction: { say: direction.label } })}</strong>{' '}
          {direction.overhang_mm2 > 0.5 ? (
            <Explained text={t(direction.needs_supports ? 'strip.supports' : 'strip.overhangs', { area: sized(`${plain(direction.overhang_mm2, 0)} mm²`) })} />
          ) : (
            <Explained text={t('strip.noOverhangs')} />
          )}{' '}
          {t('strip.high', { height: sized(lengthText(direction.height_mm, unit)) })}
        </span>
      </p>
    )
  }
  if (!stress.field) return <p><strong>{say(stress.headline)}.</strong> {say(stress.reason ?? '')}</p>
  if (mode === 'bending') {
    const factor = Math.round(stress.field.suggested_exaggeration * larger)
    return (
      <div className="strip-row">
        <p>
          <strong>{t('bending.factor', { factor })}</strong> {t('bending.text', { length: sized(lengthText(stress.max_bending_mm ?? 0, unit)) })}
        </p>
        <input type="range" className="plain-range" min={0} max={2} step={0.05} value={larger} aria-label={t('bending.slider')} aria-valuetext={t('times', { count: factor })} onChange={(event) => setLarger(Number(event.target.value))} />
      </div>
    )
  }
  const top = stress.field.color_max
  const limit = stress.strength !== null && stress.required_factor ? stress.strength / stress.required_factor : null
  return (
    <div>
      <div className="legend" role="img" aria-label={t('legend.label', { top: sized(plain(top, 1)) })}>
        <span>{t('legend.little')}</span>
        <div className="legend-bar">
          {STRESS_STEPS.map((color, i) => (
            <span key={color} style={{ background: color }}>
              {i % 2 === 0 && <small>{local(plain((top * i) / STRESS_STEPS.length, 1))}</small>}
            </span>
          ))}
          <small className="legend-end">{local(`${plain(top, 1)} MPa`)}</small>
        </div>
        <span>{t('legend.most')}</span>
      </div>
      <p className="legend-notes">
        {limit !== null && <span className="legend-limit">{t('legend.wanted', { limit: sized(`${plain(limit, 1)} MPa`) })}</span>}
        {stressShape(stress.field).leavesOut && (
          <Hint text={t('legend.leftOutText')}>
            <span className="left-out-sample" style={{ background: LEFT_OUT }} /> {t('legend.leftOut')}
          </Hint>
        )}
      </p>
    </div>
  )
}

import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { useSession, useSessionState } from '../state/context.ts'
import { cannotBeBuilt, checksAreCurrent, partIsCurrent, type Built } from '../state/session.ts'
import { lengthText, plain, weightText } from '../units.ts'
import { LEFT_OUT, STRESS_STEPS } from '../view3d/colors.ts'
import { partShape, stressShape, type Vec3 } from '../view3d/mesh.ts'
import type { SizeObject } from '../view3d/props.ts'
import { chosenDirection, dimensionWishes, overhangTriangles } from '../view3d/scene.ts'
import { EMPTY_SCENE, FIRST_VIEW, Viewer, type Scene, type ViewMode } from '../view3d/viewer.ts'
import { Explained, Hint } from './explain.tsx'
import { Icon } from './icons.tsx'

const MODES: { id: ViewMode; label: string; icon: string; text: string }[] = [
  { id: 'normal', label: 'Part', icon: 'part', text: 'The part as it is' },
  { id: 'stress', label: 'Stress', icon: 'stress', text: 'Where the material is under stress' },
  { id: 'bending', label: 'Bending', icon: 'bending', text: 'How the part bends, drawn much larger than it is' },
  { id: 'print', label: 'Printing', icon: 'print', text: 'How the part lies on the printer' },
  { id: 'cut', label: 'Cut open', icon: 'cut', text: 'Look inside the part' },
  { id: 'compare', label: 'Before, after', icon: 'compare', text: 'The version before the last change, as a transparent shape' },
]

const VIEWS: { label: string; way: Vec3 }[] = [
  { label: 'Front', way: [0, -1, 0] },
  { label: 'Side', way: [1, 0, 0] },
  { label: 'Top', way: [0, 0, 1] },
]

const AXES = ['Left to right', 'Front to back', 'Bottom to top'] as const

interface Props {
  mode: ViewMode
  onMode: (mode: ViewMode) => void
  active: string | null
  changed: readonly string[]
  onPoint: (id: string | null, click: boolean) => void
}

export function Stage({ mode, onMode, active, changed, onPoint }: Props) {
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
  }, [built, unit, active, changed, mode, before, field, larger, direction, checks, state.settings, cut, withDimensions, checked, size, current, buildProblems])

  useEffect(() => {
    viewer?.show(scene)
  }, [viewer, scene])

  // The camera is set again for another part, another kind of view or a much larger part. Otherwise
  // it stays where the user put it.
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
  const description = measured
    ? `3D view of ${built.recipe.name}, ${measured.size.map((value) => lengthText(value, unit)).join(' by ')}. Arrow keys turn it, plus and minus zoom.`
    : '3D view. The part is still being built.'

  return (
    <main className="stage" aria-label="3D view">
      <div className="stage-top">
        <div className="part-facts">
          {measured && (
            <>
              <strong>{built.recipe.name}</strong>
              <span>
                {measured.size.map((value) => lengthText(value, unit).replace(/ (mm|in)$/, '')).join(' x ')} {unit}
                {built.result.weight_g !== null && `, ${weightText(built.result.weight_g)}`}
              </span>
            </>
          )}
        </div>
        <div className="view-buttons" role="group" aria-label="Camera">
          <button type="button" className="on-stage icon-only" onClick={() => viewer?.lookFrom(FIRST_VIEW, true)} title="Show the whole part" aria-label="Show the whole part">
            <Icon name="home" size={16} />
          </button>
          {VIEWS.map(({ label, way }) => (
            <button key={label} type="button" className="on-stage" onClick={() => viewer?.lookFrom(way, true)}>
              {label}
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
          <strong>The 3D view can’t start</strong>
          <p>This browser has no WebGL. Turn on hardware acceleration in its settings, or try another browser. Sliders, checks and exports still work.</p>
        </div>
      )}
      {!built && !broken && !problem && (
        <div className="stage-message" role="status">
          <strong>{server === 'lost' ? 'Waiting for PartWhisper' : 'Getting ready'}</strong>
          <p>{server === 'starting' ? 'The CAD part is loading. The first start can take a minute.' : server === 'lost' ? 'The part appears as soon as the program answers again.' : 'Building the first part.'}</p>
        </div>
      )}
      {problem && (
        <div className="stage-message problem" role="alert">
          <strong>
            <Icon name="warning" size={16} /> This can’t be built
          </strong>
          <p>
            <Explained text={problem.message} />
          </p>
          {built && <p>The pale shape is the last one that worked.</p>}
          {at > 0 && (
            <button type="button" onClick={() => session.undo()}>
              <Icon name="undo" size={16} /> Undo the last change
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
              <Icon name="ruler" size={16} /> Dimensions
            </button>
          )}
          {mode !== 'print' && (
          <label className="on-stage size-choice">
            <Icon name="size" size={16} />
            Beside it:
            <select value={size} onChange={(event) => setSize(event.target.value as SizeObject)} aria-label="Show something beside the part for size">
              <option value="none">nothing</option>
              <option value="card">a bank card</option>
              <option value="battery">an AA battery</option>
            </select>
          </label>
          )}
          <span className="grid-note">{!viewer || !built ? '' : mode === 'print' && direction ? `Print bed ${scene.bed[0]} x ${scene.bed[1]} mm, 1 square = ${viewer.gridStep} mm` : `1 square = ${viewer.gridStep} mm`}</span>
        </div>
        <div className="modes" role="radiogroup" aria-label="View">
          {MODES.map(({ id, label, icon, text }, i) => (
            <button
              key={id}
              type="button"
              role="radio"
              aria-checked={mode === id}
              tabIndex={mode === id ? 0 : -1}
              title={text}
              onClick={() => onMode(id)}
              onKeyDown={(event) => {
                const step = { ArrowRight: 1, ArrowLeft: MODES.length - 1 }[event.key]
                if (!step) return
                event.preventDefault()
                const next = MODES[(i + step) % MODES.length]!
                onMode(next.id)
                ;(event.currentTarget.parentElement?.children[(i + step) % MODES.length] as HTMLElement).focus()
              }}
            >
              <Icon name={icon} size={20} />
              {label}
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
          Cut{' '}
          <select value={cut.axis} onChange={(event) => setCut({ ...cut, axis: Number(event.target.value) as 0 | 1 | 2 })}>
            {AXES.map((name, axis) => (
              <option key={name} value={axis}>
                {name.toLowerCase()}
              </option>
            ))}
          </select>
        </label>
        <input type="range" className="plain-range" min={2} max={98} value={Math.round(cut.share * 100)} aria-label="Position of the cut" onChange={(event) => setCut({ ...cut, share: Number(event.target.value) / 100 })} />
        <button type="button" className="on-stage" onClick={() => setCut({ ...cut, flip: !cut.flip })}>
          <Icon name="flip" size={16} /> Other side
        </button>
      </div>
    )
  if (mode === 'compare') {
    if (!canCompare) return <p>There is no earlier version yet. Move a slider, then come back.</p>
    const [old, now] = [before?.result.weight_g, built?.result.weight_g]
    return (
      <p>
        <span className="ghost-sample" />
        <span>
          The transparent shape is the part before the last change.
          {typeof old === 'number' && typeof now === 'number' && ` Weight: ${weightText(old)} before, ${weightText(now)} now.`}
        </span>
      </p>
    )
  }
  if (!checked) {
    if (impossible) return <p>This part can’t be built with these sizes, so nothing was checked.</p>
    if (checksError) return <p><strong>Could not check.</strong> {checksError}</p>
    return (
      <p>
        <Icon name="wait" size={16} /> {checks ? 'The part has changed. The checks run again.' : 'The checks are running.'} {checksJob && `${Math.round(checksJob.progress * 100)}%`}
      </p>
    )
  }
  const { stress, printing } = checks!.result
  if (mode === 'print') {
    const direction = chosenDirection(checks!.result)
    if (!direction) return <p>{printing.headline}. {printing.reason}</p>
    return (
      <p>
        {direction.overhang_mm2 > 0.5 && <span className="overhang-sample" />}
        <span>
          <strong>Printed {direction.label}.</strong>{' '}
          {direction.overhang_mm2 > 0.5 ? (
            <Explained text={`The striped areas hang over, ${plain(direction.overhang_mm2, 0)} mm² in total${direction.needs_supports ? ', and need supports' : '. They print without supports'}.`} />
          ) : (
            <Explained text="Nothing hangs over, so no supports are needed." />
          )}{' '}
          {lengthText(direction.height_mm, unit)} high.
        </span>
      </p>
    )
  }
  if (!stress.field) return <p><strong>{stress.headline}.</strong> {stress.reason}</p>
  if (mode === 'bending') {
    const factor = Math.round(stress.field.suggested_exaggeration * larger)
    return (
      <div className="strip-row">
        <p>
          <strong>Drawn {plain(factor, 0)} times larger.</strong> It really bends {lengthText(stress.max_bending_mm ?? 0, unit)}. The thin lines show the part without load.
        </p>
        <input type="range" className="plain-range" min={0} max={2} step={0.05} value={larger} aria-label="How much the bending is exaggerated" aria-valuetext={`${factor} times`} onChange={(event) => setLarger(Number(event.target.value))} />
      </div>
    )
  }
  const top = stress.field.color_max
  const limit = stress.strength !== null && stress.required_factor ? stress.strength / stress.required_factor : null
  return (
    <div>
      <div className="legend" role="img" aria-label={`Color scale from 0 to ${plain(top, 1)} megapascal. Darker means more stress.`}>
        <span>Little stress</span>
        <div className="legend-bar">
          {STRESS_STEPS.map((color, i) => (
            <span key={color} style={{ background: color }}>
              {i % 2 === 0 && <small>{plain((top * i) / STRESS_STEPS.length, 1)}</small>}
            </span>
          ))}
          <small className="legend-end">{plain(top, 1)} MPa</small>
        </div>
        <span>Most stress</span>
      </div>
      <p className="legend-notes">
        {limit !== null && <span className="legend-limit">Wanted: below {plain(limit, 1)} MPa</span>}
        {stressShape(stress.field).leavesOut && (
          <Hint text="Right next to inner corners and held surfaces the calculated color can’t be trusted. There the app checks the force through the whole wall instead, and that counts in the result.">
            <span className="left-out-sample" style={{ background: LEFT_OUT }} /> Gray: checked another way
          </Hint>
        )}
      </p>
    </div>
  )
}

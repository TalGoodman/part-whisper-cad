import { useEffect, useRef, useState } from 'react'
import type { Parameter, Problem, Recipe } from '../api/schema.ts'
import { groups } from '../state/recipe.ts'
import { useSession } from '../state/context.ts'
import { allowedValue, readNumber, shownNumber, typedValue, unitName, valueText, type DisplayUnit } from '../units.ts'
import { Explained, Hint } from './explain.tsx'
import { Icon } from './icons.tsx'

const SOURCES: Record<Parameter['source'], { word: string; text: string }> = {
  user: { word: 'You said so', text: 'You chose this value. The chat will not change it. Press to let the chat change it again.' },
  standard: { word: 'Standard', text: 'This value comes from a standard, such as the usual hole size for a screw.' },
  assumed: { word: 'Assumed', text: 'PartWhisper chose this value. Change it if it doesn’t fit. Press to lock it, so that the chat leaves it alone.' },
}

/** Distance of the long lines on the tape: about ten, at round values. Five short ones lie between. */
function tickShare({ min, max }: Parameter): number {
  const range = max - min
  const rough = range / 12
  const power = 10 ** Math.floor(Math.log10(rough))
  const step = [1, 2, 5, 10].map((k) => k * power).find((size) => size >= rough) ?? rough
  return (step / range) * 100
}

interface RowProps {
  parameter: Parameter
  unit: DisplayUnit
  active: boolean
  changed: boolean
  problem: string | null
  onPoint: (id: string | null) => void
}

function Slider({ parameter, unit, active, changed, problem, onPoint }: RowProps) {
  const session = useSession()
  const { id, label, value, min, max, step, source } = parameter
  const [typed, setTyped] = useState<string | null>(null)
  const [note, setNote] = useState<string | null>(null)
  const row = useRef<HTMLDivElement>(null)
  const range = useRef<HTMLInputElement>(null)
  const share = max > min ? ((value - min) / (max - min)) * 100 : 0

  // The browser's own "change" event says that the slider was let go. React only reports "input".
  useEffect(() => {
    const input = range.current
    if (!input) return
    const done = () => session.setParameter(id, allowedValue(Number(input.value), parameter), true)
    input.addEventListener('change', done)
    return () => input.removeEventListener('change', done)
  }, [session, id, parameter])

  const typedIn = () => {
    if (typed === null) return
    const number = readNumber(typed, parameter, unit)
    setTyped(null)
    if (number === null) {
      setNote('Please type a number.')
      return
    }
    const allowed = typedValue(number, parameter)
    setNote(number < min - 1e-9 || number > max + 1e-9 ? `Possible from ${valueText(min, parameter, unit)} to ${valueText(max, parameter, unit)}.` : null)
    session.setParameter(id, allowed, true)
  }

  return (
    <div
      ref={row}
      id={`slider-${id}`}
      className={`slider${active ? ' active' : ''}${changed ? ' changed' : ''}${problem ? ' wrong' : ''}`}
      onPointerEnter={(event) => event.pointerType === 'mouse' && onPoint(id)}
      onPointerLeave={(event) => event.pointerType === 'mouse' && !row.current?.contains(document.activeElement) && onPoint(null)}
      onFocus={() => onPoint(id)}
      onBlur={(event) => !row.current?.contains(event.relatedTarget) && onPoint(null)}
    >
      <div className="slider-head">
        <span className="slider-label">
          <Explained text={label} />
        </span>
        {source === 'standard' ? (
          <Hint className="source" text={SOURCES.standard.text}>
            {SOURCES.standard.word}
          </Hint>
        ) : (
          <Hint className={`source ${source}`} text={SOURCES[source].text} onPress={() => session.setLocked(id, source !== 'user')}>
            {source === 'user' && <Icon name="lock" size={12} />}
            {SOURCES[source].word}
          </Hint>
        )}
        <span className="value">
          <input
            type="text"
            inputMode="decimal"
            aria-label={`${label}, type a value`}
            value={typed ?? shownNumber(value, parameter, unit)}
            onChange={(event) => setTyped(event.target.value)}
            onFocus={(event) => event.target.select()}
            onBlur={typedIn}
            onKeyDown={(event) => {
              if (event.key === 'Enter') typedIn()
              if (event.key === 'Escape') setTyped(null)
            }}
          />
          <span className="unit">{unitName(parameter, unit)}</span>
        </span>
      </div>
      <div className="tape" style={{ '--share': share / 100, '--tick': `${tickShare(parameter)}%` } as React.CSSProperties}>
        <span className="tape-strip" />
        <span className="tape-hook" />
        <input
          ref={range}
          type="range"
          min={min}
          max={max}
          step={step}
          value={value}
          aria-label={label}
          aria-valuetext={valueText(value, parameter, unit)}
          onChange={(event) => {
            setNote(null)
            session.setParameter(id, allowedValue(Number(event.target.value), parameter), false)
          }}
        />
      </div>
      {(problem ?? note) && (
        <p className="slider-note" role="status">
          <Icon name="warning" size={14} /> {problem ?? note}
        </p>
      )}
    </div>
  )
}

export function Sliders({ recipe, active, changed, problems, onPoint }: {
  recipe: Recipe
  active: string | null
  changed: readonly string[]
  problems: Problem[]
  onPoint: (id: string | null) => void
}) {
  return (
    <div className="sliders">
      {groups(recipe).map(([name, parameters]) => (
        <section key={name} aria-label={name}>
          <h3>{name}</h3>
          {parameters.map((parameter) => (
            <Slider
              key={parameter.id}
              parameter={parameter}
              unit={recipe.display_unit}
              active={active === parameter.id}
              changed={changed.includes(parameter.id)}
              problem={problems.find((problem) => problem.parameter === parameter.id)?.message ?? null}
              onPoint={onPoint}
            />
          ))}
        </section>
      ))}
      {recipe.assumptions.length > 0 && (
        <section className="assumptions" aria-label="Assumptions">
          <h3>What PartWhisper assumed</h3>
          <p className="muted small">Written when the part was made. If you have changed a size since then, the slider is right.</p>
          <ul>
            {recipe.assumptions.map((text) => (
              <li key={text}>
                <Explained text={text} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}

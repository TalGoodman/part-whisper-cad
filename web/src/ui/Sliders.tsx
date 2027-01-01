import { useEffect, useRef, useState } from 'react'
import type { Parameter, Problem, Recipe } from '../api/schema.ts'
import { direction, local, say, t, unitWord, type Key } from '../i18n/text.ts'
import { groups } from '../state/recipe.ts'
import { useSession } from '../state/context.ts'
import { allowedValue, fieldText, readNumber, shownNumber, typedValue, unitName, valueText, type DisplayUnit } from '../units.ts'
import { Explained, Hint } from './explain.tsx'
import { Icon } from './icons.tsx'

const SOURCES = {
  user: { word: 'source.user', text: 'source.userText' },
  standard: { word: 'source.standard', text: 'source.standardText' },
  assumed: { word: 'source.assumed', text: 'source.assumedText' },
} as const satisfies Record<Parameter['source'], { word: Key; text: Key }>

/** Distance of the long lines on the tape: about ten, at round values. Five short ones lie between. */
function tickShare({ min, max }: Parameter): number {
  const range = max - min
  const rough = range / 12
  const power = 10 ** Math.floor(Math.log10(rough))
  const step = [1, 2, 5, 10].map((k) => k * power).find((size) => size >= rough) ?? rough
  return (step / range) * 100
}

function problemAt(problems: Problem[], id: string): string | null {
  const found = problems.find((problem) => problem.parameter === id)
  return found ? say(found.message) : null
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
  const { id, value, min, max, step, source } = parameter
  const label = say(parameter.label)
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
      setNote(t('slider.noNumber'))
      return
    }
    if (typeof number !== 'number') {
      setNote(t('slider.unclear', { ...number }))
      return
    }
    const allowed = typedValue(number, parameter)
    setNote(number < min - 1e-9 || number > max + 1e-9 ? t('slider.range', { min: { size: valueText(min, parameter, unit) }, max: { size: valueText(max, parameter, unit) } }) : null)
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
          <Hint className="source" text={t(SOURCES.standard.text)}>
            {t(SOURCES.standard.word)}
          </Hint>
        ) : (
          <Hint className={`source ${source}`} text={t(SOURCES[source].text)} onPress={() => session.setLocked(id, source !== 'user')}>
            {source === 'user' && <Icon name="lock" size={12} />}
            {t(SOURCES[source].word)}
          </Hint>
        )}
        <span className="value" dir="ltr">
          <input
            type="text"
            inputMode="decimal"
            aria-label={t('slider.type', { name: label })}
            value={typed ?? fieldText(shownNumber(value, parameter, unit))}
            onChange={(event) => setTyped(event.target.value)}
            onFocus={(event) => event.target.select()}
            onBlur={typedIn}
            onKeyDown={(event) => {
              if (event.key === 'Enter') typedIn()
              if (event.key === 'Escape') setTyped(null)
            }}
          />
          <span className="unit">{unitWord(unitName(parameter, unit))}</span>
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
          aria-valuetext={local(valueText(value, parameter, unit))}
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
        <section key={name} aria-label={say(name)}>
          <h3><bdi dir={direction(say(name))}>{say(name)}</bdi></h3>
          {parameters.map((parameter) => (
            <Slider
              key={parameter.id}
              parameter={parameter}
              unit={recipe.display_unit}
              active={active === parameter.id}
              changed={changed.includes(parameter.id)}
              problem={problemAt(problems, parameter.id)}
              onPoint={onPoint}
            />
          ))}
        </section>
      ))}
      {recipe.assumptions.length > 0 && (
        <section className="assumptions" aria-label={t('assumptions')}>
          <h3>{t('assumptions.title')}</h3>
          <p className="muted small">{t('assumptions.note')}</p>
          <ul>
            {recipe.assumptions.map((text) => (
              <li key={text} dir={direction(say(text))}>
                <Explained text={say(text)} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}

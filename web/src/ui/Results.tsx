import type { RequirementRow } from '../api/schema.ts'
import { useSession, useSessionState } from '../state/context.ts'
import { cannotBeBuilt, checksAreCurrent, partIsCurrent, type State } from '../state/session.ts'
import { amountText, factorText, lengthText, plain, weightText } from '../units.ts'
import type { ViewMode } from '../view3d/viewer.ts'
import { Explained } from './explain.tsx'
import { Icon } from './icons.tsx'
import { Badge, PRINT_TONE, ROW_STATUS, STRENGTH_TONE, type Tone } from './status.tsx'

interface Summary {
  strength: { tone: Tone; word: string }
  printing: { tone: Tone; word: string }
  wishes: { tone: Tone; word: string }
}

/** Rows of the table. Rows that a check must fill in wait, as long as no check fits this part. */
export function tableRows(state: State): RequirementRow[] {
  const { live, built, checks } = state
  if (!live) return []
  const impossible = cannotBeBuilt(state)
  const measured = partIsCurrent(state) ? (built?.result.rows ?? []) : (built?.result.rows ?? []).map(impossible ? unmeasured : waiting)
  if (checksAreCurrent(state)) return [...measured, ...checks!.result.rows]
  const rows = [...measured]
  const { load, no_supports } = live.requirements
  const status: RequirementRow['status'] = impossible || state.checksError ? 'could_not_check' : 'checking'
  const got = impossible ? NOT_BUILT : (state.checksError ?? 'Not checked yet for the changed part')
  const add = (id: string, asked: string) => rows.push({ id, asked, got, status, detail: null, target: null, measured: null })
  // The number that is calculated with, never the words of the user, which may name another one.
  if (load) add('load', load.mass_kg ? `Holds ${amount(load.mass_kg)} kg` : `Holds ${amount(load.force_n ?? 0)} newtons`)
  if (no_supports) add('no_supports', '3D-printable without supports')
  return rows
}

const amount = (value: number) => (value < 0.01 ? String(Number(value.toPrecision(2))) : plain(value))
const NOT_BUILT = 'Nothing to check, because this part can’t be built with these sizes'
const unmeasured = (row: RequirementRow): RequirementRow => ({ ...row, got: NOT_BUILT, detail: null, status: 'could_not_check' })
const waiting = (row: RequirementRow): RequirementRow => ({ ...row, got: 'Measuring the changed part', detail: null, status: 'checking' })

function wishes(rows: RequirementRow[]): Summary['wishes'] {
  const count = (status: RequirementRow['status']) => rows.filter((row) => row.status === status).length
  if (!rows.length) return { tone: 'none', word: 'Nothing special asked for' }
  const met = `${count('met')} of ${rows.length} met`
  if (count('not_met')) return { tone: 'bad', word: met }
  if (count('warning')) return { tone: 'warn', word: met }
  if (count('could_not_check')) return { tone: 'unknown', word: met }
  if (count('checking')) return { tone: 'wait', word: `${met} so far` }
  return { tone: 'good', word: met }
}

export function summary(state: State): Summary {
  const rows = wishes(tableRows(state))
  if (checksAreCurrent(state)) {
    const { stress, printing } = state.checks!.result
    return {
      strength: { tone: STRENGTH_TONE[stress.verdict], word: stress.headline + (stress.uncertain ? ' (uncertain)' : '') },
      printing: { tone: PRINT_TONE[printing.status], word: printing.headline },
      wishes: rows,
    }
  }
  const open: { tone: Tone; word: string } = cannotBeBuilt(state)
    ? { tone: 'unknown', word: 'Not checked, can’t be built' }
    : state.checksError
    ? { tone: 'unknown', word: 'Could not check' }
    : state.checks
      ? { tone: 'wait', word: 'Outdated, checking again' }
      : { tone: 'wait', word: 'Checking' }
  return { strength: open, printing: open, wishes: rows }
}

export function SummaryStrip({ onOpen }: { onOpen: () => void }) {
  const state = useSessionState()
  const { strength, printing, wishes: wish } = summary(state)
  const progress = state.checksJob && !checksAreCurrent(state) ? state.checksJob.progress : null
  const line = (name: string, { tone, word }: { tone: Tone; word: string }) => (
    <li>
      <Badge tone={tone} />
      <span>
        {name}: <strong>{word}</strong>
      </span>
    </li>
  )
  return (
    <div className="summary">
      <ul aria-live="polite">
        {line('Strength', strength)}
        {line('Printing', printing)}
        {line('What you asked for', wish)}
      </ul>
      <span className="progress" style={{ '--done': `${Math.round((progress ?? 0) * 100)}%` } as React.CSSProperties} hidden={progress === null} />
      {/* It covers the whole strip. The list stays outside, so that a screen reader can read it. */}
      <button type="button" onClick={onOpen} aria-label="Open the results" />
    </div>
  )
}

const MATERIALS: Record<string, string> = { AL6061: 'aluminum 6061', S235: 'steel S235' }

function Facts({ items }: { items: [string, string | null][] }) {
  return (
    <dl className="facts">
      {items
        .filter((item): item is [string, string] => item[1] !== null)
        .map(([name, text]) => (
          <div key={name}>
            <dt>
              <Explained text={name} />
            </dt>
            <dd>{text}</dd>
          </div>
        ))}
    </dl>
  )
}

export function Results({ onMode, changed = [] }: { onMode: (mode: ViewMode) => void; changed?: readonly string[] }) {
  const session = useSession()
  const state = useSessionState()
  const { checks, checksJob, checksError, built, live, lighterJob } = state
  const current = checksAreCurrent(state)
  const rows = tableRows(state)
  const unit = live?.display_unit ?? 'mm'
  const stress = checks?.result.stress
  const printing = checks?.result.printing
  const reasons = stress?.warnings.filter((warning) => warning.startsWith('Uncertain:')) ?? []
  const doubts = stress?.uncertain && !reasons.length ? ['This result is uncertain.'] : reasons
  const show = summary(state)
  const old = current ? '' : ' outdated'
  const impossible = cannotBeBuilt(state)

  return (
    <div className="results">
      {!current && checks && (
        <p className="banner" role="status">
          <Icon name="wait" size={16} />
          <span>
            <strong>Outdated.</strong> The part has changed since these checks. {impossible ? 'It can’t be built with these sizes, so there are no new ones.' : checksError ? '' : 'New ones are on the way.'}
          </span>
        </p>
      )}
      {!current && checksJob && <p className="muted">{checksJob.message} ({Math.round(checksJob.progress * 100)}%)</p>}
      {!current && checksError && (
        <p className="banner">
          <Icon name="question" size={16} />
          <span>
            <strong>Could not check.</strong> {checksError}{' '}
            <button type="button" className="link" onClick={() => session.checkAgain()}>
              Check again
            </button>
          </span>
        </p>
      )}

      <section>
        <h3>What you asked for, what you got</h3>
        {rows.length === 0 ? (
          <p className="muted">Nothing special was asked for. Sizes that you set yourself are compared here.</p>
        ) : (
          <table className="asked">
            <thead>
              <tr>
                <th scope="col">Asked for</th>
                <th scope="col">Got</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                const { tone, word } = ROW_STATUS[row.status]
                return (
                  <tr key={row.id} className={changed.includes(row.id) ? 'changed' : undefined}>
                    <td>
                      <Explained text={row.asked.charAt(0).toUpperCase() + row.asked.slice(1)} />
                    </td>
                    <td>
                      <span className="got">
                        <Badge tone={tone} />
                        <span>
                          <strong className={`word ${tone}`}>{word}.</strong> <Explained text={row.got} />
                          {row.detail && <span className="muted detail">{row.detail}</span>}
                        </span>
                      </span>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        )}
      </section>

      {stress && (
        <section className={old}>
          <h3>Strength</h3>
          <p className="verdict">
            <Badge tone={show.strength.tone} />
            <strong>{current ? show.strength.word : `Outdated: ${stress.headline}`}</strong>
          </p>
          {stress.reason && <p><Explained text={stress.reason} /></p>}
          {doubts.map((doubt) => (
            <p key={doubt}><Explained text={doubt} /></p>
          ))}
          <Facts
            items={[
              ['Load', stress.load_n === null ? null : `${plain(stress.load_n, 1)} N`],
              ['Bends', stress.max_bending_mm === null ? null : lengthText(stress.max_bending_mm, unit)],
              ['Safety factor', stress.safety_factor === null ? null : `${factorText(stress.safety_factor)}, wanted ${plain(stress.required_factor ?? 0)}`],
              ['Stress', stress.judged_stress === null ? null : amountText(stress.judged_stress, 1, 'MPa')],
              ['Strength', stress.strength === null ? null : `${plain(stress.strength, 1)} MPa, ${MATERIALS[stress.material] ?? stress.material}`],
              ['Single highest value', stress.peak_stress === null ? null : amountText(stress.peak_stress, 1, 'MPa')],
            ]}
          />
          {stress.weak_spot && (
            <p>
              <Explained text={`${stress.weak_spot.sentence} ${stress.weak_spot.suggestion}`} />
            </p>
          )}
          {stress.field && current && (
            <p className="buttons">
              <button type="button" onClick={() => onMode('stress')}>Show stress</button>
              <button type="button" onClick={() => onMode('bending')}>Show bending</button>
            </p>
          )}
          {stress.warnings.filter((warning) => !doubts.includes(warning)).map((warning) => (
            <p key={warning} className="banner warn">
              <Icon name="warning" size={16} />
              <span><Explained text={warning} /></span>
            </p>
          ))}
          {stress.not_checked.length > 0 && (
            <>
              <h4>Not checked</h4>
              <ul className="plain">
                {stress.not_checked.map((text) => (
                  <li key={text}>{text}</li>
                ))}
              </ul>
            </>
          )}
          <p className="muted">This is a rough guide. It can’t prove that the part is strong enough for real use.</p>
        </section>
      )}

      {printing && (
        <section className={old}>
          <h3>3D printing</h3>
          <p className="verdict">
            <Badge tone={show.printing.tone} />
            <strong>{current ? show.printing.word : `Outdated: ${printing.headline}`}</strong>
          </p>
          {printing.reason && <p><Explained text={printing.reason} /></p>}
          {printing.explanation && <p><Explained text={printing.explanation} /></p>}
          {printing.problems.map((problem) => (
            <p key={problem.code + problem.message} className={`banner ${problem.level === 'info' ? '' : 'warn'}`}>
              <Icon name={problem.level === 'info' ? 'question' : 'warning'} size={16} />
              <span><Explained text={problem.message} /></span>
            </p>
          ))}
          <Facts
            items={[
              ['Print direction', printing.directions.find((direction) => direction.id === printing.chosen)?.label ?? null],
              ['Thinnest wall', printing.thinnest_wall_mm === null ? null : lengthText(printing.thinnest_wall_mm, unit)],
            ]}
          />
          {printing.chosen && current && (
            <p className="buttons">
              <button type="button" onClick={() => onMode('print')}>Show on the printer</button>
            </p>
          )}
        </section>
      )}

      <section>
        <h3>Weight</h3>
        {impossible && <p>Not known, because this part can’t be built with these sizes.</p>}
        {!impossible && typeof built?.result.weight_g === 'number' && (
          <p>
            <strong>{partIsCurrent(state) ? weightText(built.result.weight_g) : 'Measuring the changed part'}</strong> of{' '}
            <span className={changed.includes('material') ? 'changed' : undefined}>
              <Explained text={MATERIALS[built.recipe.requirements.material] ?? built.recipe.requirements.material} />
            </span>
            , as a full solid part.
          </p>
        )}
        {lighterJob ? (
          <div className="job" role="status">
            <progress value={lighterJob.progress} max={1} aria-label="Search for a lighter version" />
            <span>{lighterJob.message}</span>
            <button type="button" onClick={() => void session.cancelLighter()}>Stop</button>
          </div>
        ) : (
          <button type="button" onClick={() => void session.makeLighter()} disabled={!partIsCurrent(state) || state.server !== 'ready'}>
            <Icon name="lighter" size={16} /> Make it lighter
          </button>
        )}
      </section>
    </div>
  )
}

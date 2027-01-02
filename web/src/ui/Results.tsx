import type { RequirementRow } from '../api/schema.ts'
import { en } from '../i18n/en.ts'
import { local, say, t, type PlainKey } from '../i18n/text.ts'
import { useSession, useSessionState } from '../state/context.ts'
import { cannotBeBuilt, checksAreCurrent, partIsCurrent, type State } from '../state/session.ts'
import { amountText, factorText, lengthText, plain, weightText } from '../units.ts'
import type { ViewMode } from '../view3d/viewer.ts'
import { Explained } from './explain.tsx'
import { Icon } from './icons.tsx'
import { Rich } from './rich.tsx'
import { Badge, PRINT_TONE, ROW_STATUS, STRENGTH_TONE, type Tone } from './status.tsx'

interface Summary {
  strength: { tone: Tone; word: string }
  printing: { tone: Tone; word: string }
  wishes: { tone: Tone; word: string }
}

/** Rows of the table, in English like those of the server. Rows that a check must fill in wait, as long as no check fits this part. */
export function tableRows(state: State): RequirementRow[] {
  const { live, built, checks } = state
  if (!live) return []
  const impossible = cannotBeBuilt(state)
  const measured = partIsCurrent(state) ? (built?.result.rows ?? []) : (built?.result.rows ?? []).map(impossible ? unmeasured : waiting)
  if (checksAreCurrent(state)) return [...measured, ...checks!.result.rows]
  const rows = [...measured]
  const { load, no_supports } = live.requirements
  const status: RequirementRow['status'] = impossible || state.checksError ? 'could_not_check' : 'checking'
  const got = impossible ? en['row.notBuilt'] : (state.checksError ?? en['row.notChecked'])
  const add = (id: string, asked: string) => rows.push({ id, asked, got, status, detail: null, target: null, measured: null })
  // The number that is calculated with, never the words of the user, which may name another one.
  if (load) add('load', load.mass_kg ? `Holds ${amount(load.mass_kg)} kg` : `Holds ${amount(load.force_n ?? 0)} newtons`)
  if (no_supports) add('no_supports', '3D-printable without supports')
  return rows
}

const amount = (value: number) => (value < 0.01 ? String(Number(value.toPrecision(2))) : plain(value))
const unmeasured = (row: RequirementRow): RequirementRow => ({ ...row, got: en['row.notBuilt'], detail: null, status: 'could_not_check' })
const waiting = (row: RequirementRow): RequirementRow => ({ ...row, got: en['row.measuring'], detail: null, status: 'checking' })

const capital = (text: string): string => text.charAt(0).toUpperCase() + text.slice(1)

function wishes(rows: RequirementRow[]): Summary['wishes'] {
  const count = (status: RequirementRow['status']) => rows.filter((row) => row.status === status).length
  if (!rows.length) return { tone: 'none', word: t('asked.nothing') }
  const numbers = { met: count('met'), all: rows.length }
  const met = t('asked.met', numbers)
  if (count('not_met')) return { tone: 'bad', word: met }
  if (count('warning')) return { tone: 'warn', word: met }
  if (count('could_not_check')) return { tone: 'unknown', word: met }
  if (count('checking')) return { tone: 'wait', word: t('asked.metSoFar', numbers) }
  return { tone: 'good', word: met }
}

export function summary(state: State): Summary {
  const rows = wishes(tableRows(state))
  if (checksAreCurrent(state)) {
    const { stress, printing } = state.checks!.result
    return {
      strength: { tone: STRENGTH_TONE[stress.verdict], word: stress.uncertain ? t('strip.uncertain', { text: say(stress.headline) }) : say(stress.headline) },
      printing: { tone: PRINT_TONE[printing.status], word: say(printing.headline) },
      wishes: rows,
    }
  }
  const open: { tone: Tone; word: string } = cannotBeBuilt(state)
    ? { tone: 'unknown', word: t('strip.notBuilt') }
    : state.checksError
    ? { tone: 'unknown', word: t('couldNotCheck') }
    : state.checks
      ? { tone: 'wait', word: t('strip.outdated') }
      : { tone: 'wait', word: t('checking') }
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
        {line(t('strength'), strength)}
        {line(t('printing'), printing)}
        {line(t('asked'), wish)}
      </ul>
      <span className="progress" style={{ '--done': `${Math.round((progress ?? 0) * 100)}%` } as React.CSSProperties} hidden={progress === null} />
      {/* It covers the whole strip. The list stays outside, so that a screen reader can read it. */}
      <button type="button" onClick={onOpen} aria-label={t('results.open')} />
    </div>
  )
}

const MATERIALS: Record<string, PlainKey> = { AL6061: 'material.al', S235: 'material.steel' }
const materialName = (id: string): string => (MATERIALS[id] ? t(MATERIALS[id]) : id)
const size = (text: string) => ({ size: text })

function Facts({ items }: { items: [PlainKey, string | null][] }) {
  return (
    <dl className="facts">
      {items
        .filter((item): item is [PlainKey, string] => item[1] !== null)
        .map(([name, text]) => (
          <div key={name}>
            <dt>
              <Explained text={t(name)} />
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
  const doubts = stress?.uncertain && !reasons.length ? [en.unsure] : reasons
  const show = summary(state)
  const old = current ? '' : ' outdated'
  const impossible = cannotBeBuilt(state)

  return (
    <div className="results">
      {!current && checks && (
        <p className="banner" role="status">
          <Icon name="wait" size={16} />
          <span>
            <strong>{t('outdated')}</strong> {t('outdated.text')} {impossible ? t('outdated.notBuilt') : checksError ? '' : t('outdated.coming')}
          </span>
        </p>
      )}
      {!current && checksJob && <p className="muted">{t('withPercent', { text: { say: checksJob.message }, share: Math.round(checksJob.progress * 100) })}</p>}
      {!current && checksError && (
        <p className="banner">
          <Icon name="question" size={16} />
          <span>
            <strong>{t('couldNotCheckDot')}</strong> {say(checksError)}{' '}
            <button type="button" className="link" onClick={() => session.checkAgain()}>
              {t('check.again')}
            </button>
          </span>
        </p>
      )}

      <section>
        <h3>{t('asked.title')}</h3>
        {rows.length === 0 ? (
          <p className="muted">{t('asked.none')}</p>
        ) : (
          <table className="asked">
            <thead>
              <tr>
                <th scope="col">{t('asked.for')}</th>
                <th scope="col">{t('asked.got')}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                const { tone, word } = ROW_STATUS[row.status]
                return (
                  <tr key={row.id} className={changed.includes(row.id) ? 'changed' : undefined}>
                    <td>
                      <Explained text={capital(say(row.asked))} />
                    </td>
                    <td>
                      <span className="got">
                        <Badge tone={tone} />
                        <span>
                          <strong className={`word ${tone}`}>{t(word)}.</strong> <Explained text={say(row.got)} />
                          {row.detail && <span className="muted detail">{say(row.detail)}</span>}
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
          <h3>{t('strength')}</h3>
          <p className="verdict">
            <Badge tone={show.strength.tone} />
            <strong>{current ? show.strength.word : t('outdated.what', { text: say(stress.headline) })}</strong>
          </p>
          {stress.reason && <p><Explained text={say(stress.reason)} /></p>}
          {doubts.map((doubt) => (
            <p key={doubt}><Explained text={say(doubt)} /></p>
          ))}
          <Facts
            items={[
              ['fact.load', stress.load_n === null ? null : local(`${plain(stress.load_n, 1)} N`)],
              ['fact.bends', stress.max_bending_mm === null ? null : local(lengthText(stress.max_bending_mm, unit))],
              ['fact.factor', stress.safety_factor === null ? null : t('fact.factorText', { factor: size(factorText(stress.safety_factor)), wanted: size(plain(stress.required_factor ?? 0)) })],
              ['fact.stress', stress.judged_stress === null ? null : local(amountText(stress.judged_stress, 1, 'MPa'))],
              ['strength', stress.strength === null ? null : t('fact.strength', { strength: size(`${plain(stress.strength, 1)} MPa`), material: materialName(stress.material) })],
              ['fact.peak', stress.peak_stress === null ? null : local(amountText(stress.peak_stress, 1, 'MPa'))],
            ]}
          />
          {stress.weak_spot && (
            <p>
              <Explained text={`${say(stress.weak_spot.sentence)} ${say(stress.weak_spot.suggestion)}`} />
            </p>
          )}
          {stress.field && current && (
            <p className="buttons">
              <button type="button" onClick={() => onMode('stress')}>{t('show.stress')}</button>
              <button type="button" onClick={() => onMode('bending')}>{t('show.bending')}</button>
            </p>
          )}
          {stress.warnings.filter((warning) => !doubts.includes(warning)).map((warning) => (
            <p key={warning} className="banner warn">
              <Icon name="warning" size={16} />
              <span><Explained text={say(warning)} /></span>
            </p>
          ))}
          {stress.not_checked.length > 0 && (
            <>
              <h4>{t('notChecked')}</h4>
              <ul className="plain">
                {stress.not_checked.map((text) => (
                  <li key={text}>{say(text)}</li>
                ))}
              </ul>
            </>
          )}
          <p className="muted">{t('careful')}</p>
        </section>
      )}

      {printing && (
        <section className={old}>
          <h3>{t('print3d')}</h3>
          <p className="verdict">
            <Badge tone={show.printing.tone} />
            <strong>{current ? show.printing.word : t('outdated.what', { text: say(printing.headline) })}</strong>
          </p>
          {printing.reason && <p><Explained text={say(printing.reason)} /></p>}
          {printing.explanation && <p><Explained text={say(printing.explanation)} /></p>}
          {printing.problems.map((problem) => (
            <p key={problem.code + problem.message} className={`banner ${problem.level === 'info' ? '' : 'warn'}`}>
              <Icon name={problem.level === 'info' ? 'question' : 'warning'} size={16} />
              <span><Explained text={say(problem.message)} /></span>
            </p>
          ))}
          <Facts
            items={[
              ['fact.direction', say(printing.directions.find((direction) => direction.id === printing.chosen)?.label ?? '') || null],
              ['fact.thinnest', printing.thinnest_wall_mm === null ? null : local(lengthText(printing.thinnest_wall_mm, unit))],
            ]}
          />
          {printing.chosen && current && (
            <p className="buttons">
              <button type="button" onClick={() => onMode('print')}>{t('show.print')}</button>
            </p>
          )}
        </section>
      )}

      <section>
        <h3>{t('weight')}</h3>
        {impossible && <p>{t('weight.unknown')}</p>}
        {!impossible && typeof built?.result.weight_g === 'number' && (
          <p>
            {partIsCurrent(state) ? (
              <Rich
                text="weight.text"
                values={{
                  weight: <strong>{local(weightText(built.result.weight_g))}</strong>,
                  material: (
                    <span className={changed.includes('material') ? 'changed' : undefined}>
                      <Explained text={materialName(built.recipe.requirements.material)} />
                    </span>
                  ),
                }}
              />
            ) : (
              <strong>{t('row.measuring')}</strong>
            )}
          </p>
        )}
        {lighterJob ? (
          <div className="job" role="status">
            <progress value={lighterJob.progress} max={1} aria-label={t('lighter.search')} />
            <span>{say(lighterJob.message)}</span>
            <button type="button" onClick={() => void session.cancelLighter()}>{t('stop')}</button>
          </div>
        ) : (
          <button type="button" onClick={() => void session.makeLighter()} disabled={!partIsCurrent(state) || state.server !== 'ready'}>
            <Icon name="lighter" size={16} /> {t('weight.button')}
          </button>
        )}
      </section>
    </div>
  )
}

import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { pictureAddress } from '../api/client.ts'
import type { SavedPartInfo } from '../api/schema.ts'
import { direction, local, say, sayName, t, unmarked } from '../i18n/text.ts'
import { useSession, useSessionState } from '../state/context.ts'
import { currentWork, isUnsaved, matches, showsExample } from '../state/library.ts'
import { dateText, sizeText } from '../units.ts'
import { Dialog } from './dialog.tsx'
import { Icon } from './icons.tsx'
import { Menu } from './menu.tsx'

export type Naming = 'name' | 'copy'

/** The name of the open part, and below it everything that can be opened instead. */
export function PartsMenu({ onNaming }: { onNaming: (what: Naming) => void }) {
  const state = useSessionState()
  const { example, live } = state
  const isExample = example !== null && showsExample(state)
  const unsaved = isUnsaved(state)
  return (
    <Menu
      className="picker"
      size="wide"
      label={unsaved ? t('parts.openUnsaved') : t('parts.open')}
      button={
        <>
          <span className="picker-text">
            <span className="picker-name">
              {isExample && <span className="picker-kind">{t('parts.example')}</span>}
              <bdi>{live ? (isExample ? say(example.info.name) : sayName(live.name)) : t('parts.title')}</bdi>
            </span>
            {unsaved && (
              <span className="picker-state">
                <Icon name="edit" size={13} /> {t('parts.unsaved')}
              </span>
            )}
          </span>
          <Icon name="down" size={16} />
        </>
      }
    >
      {(close) => <PartsList close={close} onNaming={onNaming} />}
    </Menu>
  )
}

export function SaveButton() {
  const session = useSession()
  const state = useSessionState()
  const saved = Boolean(currentWork(state)?.saved) && !isUnsaved(state)
  const off = saved || state.saving || !state.live || state.server === 'lost' || state.server === 'connecting'
  const label = saved ? t('parts.saved') : t('save')
  return (
    // Not "disabled", because the button would then lose the keyboard focus after every save.
    <button
      type="button"
      className={`quiet save${saved ? ' done' : ''}`}
      aria-disabled={off}
      aria-label={saved ? t('parts.isSaved') : t('parts.saveThis')}
      title={saved ? t('parts.isSavedNow') : t('parts.saveHint')}
      onClick={() => !off && void session.save()}
    >
      <Icon name={saved ? 'check' : 'save'} /> <span className="save-word">{label}</span>
    </button>
  )
}

function PartsList({ close, onNaming }: { close: () => void; onNaming: (what: Naming) => void }) {
  const session = useSession()
  const state = useSessionState()
  const { examples, example, library, libraryProblem, deleted, live } = state
  const openName = live ? sayName(live.name) : ''
  const [typed, setTyped] = useState('')
  const saved = currentWork(state)?.saved ?? null
  /** What gets the keyboard focus once it is there, because the button before it is gone. */
  const next = useRef<string | null>(null)

  useEffect(() => void session.refreshParts(), [session])
  useEffect(() => {
    const element = next.current && document.getElementById(next.current)
    if (!element) return
    element.focus()
    next.current = null
  })

  const all = library?.parts ?? []
  const gone = new Set(deleted.map(({ info }) => info.id))
  const rows = [...all.filter(({ id }) => !gone.has(id)), ...deleted.map(({ info }) => info)]
    .filter((part) => matches(inBoth(part), typed))
    .sort((one, other) => Date.parse(other.saved_at) - Date.parse(one.saved_at))
  const shownExamples = examples.filter((info) => matches(inBoth(info), typed))
  const open = (kind: 'saved' | 'example', id: string) => {
    close()
    void session.open({ kind, id })
  }

  return (
    <div className="parts">
      {live && (
        <section className="parts-now" aria-labelledby="parts-now">
          <h3 id="parts-now">{t('parts.now')}</h3>
          <p dir={direction(openName)}>{openName}</p>
          <div className="parts-actions">
            <button
              type="button"
              className="quiet no-arrows"
              onClick={() => {
                close()
                onNaming('name')
              }}
            >
              <Icon name="edit" size={16} /> {t('changeName')}
            </button>
            {saved && (
              <button
                type="button"
                className="quiet no-arrows"
                onClick={() => {
                  close()
                  onNaming('copy')
                }}
              >
                <Icon name="copy" size={16} /> {t('saveAsNew')}
              </button>
            )}
          </div>
        </section>
      )}

      {all.length + deleted.length > 0 && (
        <label className="find">
          <Icon name="search" size={16} />
          <input
            type="search"
            value={typed}
            maxLength={100}
            placeholder={t('parts.find')}
            aria-label={t('parts.findLabel')}
            onChange={(event) => setTyped(event.target.value)}
            onKeyDown={(event) => {
              if (event.key !== 'Enter' || !typed.trim()) return
              // Otherwise the same key press also reaches the button that gets the focus now.
              event.preventDefault()
              const part = rows.find(({ id }) => !gone.has(id))
              if (part) open('saved', part.id)
              else if (shownExamples[0]) open('example', shownExamples[0].id)
            }}
          />
        </label>
      )}

      <section aria-labelledby="parts-own">
        <h3 id="parts-own">{t('parts.yours')}</h3>
        {rows.length > 0 && (
          <ul className="examples">
            {rows.map((part) =>
              gone.has(part.id) ? (
                <li key={part.id} className="part-gone">
                  <span>{t('parts.deleted', { name: { name: part.name } })}</span>
                  <button
                    type="button"
                    id={`part-undo-${part.id}`}
                    onClick={() => {
                      next.current = `part-open-${part.id}`
                      void session.restorePart(part.id)
                    }}
                  >
                    <Icon name="undo" size={16} /> {t('undo')}
                  </button>
                </li>
              ) : (
                <li key={part.id} className="part-row">
                  <button type="button" id={`part-open-${part.id}`} className="part-open" aria-current={saved?.id === part.id} onClick={() => open('saved', part.id)}>
                    <PartPicture part={part} />
                    <span className="part-text">
                      <strong dir={direction(sayName(part.name))}>{sayName(part.name)}</strong>
                      <span className="one-line" dir={direction(say(part.description))} title={say(part.description)}>
                        {say(part.description)}
                      </span>
                      <span className="part-facts-small">
                        {part.size_mm && <span>{local(sizeText(part.size_mm, part.display_unit))}</span>}
                        <time dateTime={part.saved_at}>{dateText(part.saved_at)}</time>
                      </span>
                    </span>
                  </button>
                  <button
                    type="button"
                    className="quiet icon-only no-arrows"
                    aria-label={t('parts.delete', { name: { name: part.name } })}
                    title={t('delete')}
                    onClick={() => {
                      next.current = `part-undo-${part.id}`
                      void session.deletePart(part)
                    }}
                  >
                    <Icon name="trash" size={16} />
                  </button>
                </li>
              ),
            )}
          </ul>
        )}
        {libraryProblem ? (
          <p className="banner warn">
            <Icon name="warning" size={16} /> <span>{t('parts.problem')} {say(libraryProblem)}</span>
          </p>
        ) : library && all.length === 0 && deleted.length === 0 ? (
          <p className="muted">{t('parts.empty')}</p>
        ) : null}
        {library?.problems.map((problem) => (
          <p key={problem} className="banner warn">
            <Icon name="warning" size={16} /> <span>{say(problem)}</span>
          </p>
        ))}
      </section>

      {shownExamples.length > 0 && (
        <section aria-labelledby="parts-examples">
          <h3 id="parts-examples">{t('parts.examples')}</h3>
          <ul className="examples">
            {shownExamples.map((info) => (
              <li key={info.id}>
                <button type="button" aria-current={!saved && example?.info.id === info.id} onClick={() => open('example', info.id)}>
                  <strong>{say(info.name)}</strong>
                  <span>{say(info.description)}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      <p className="muted" role="status">
        {typed.trim() && rows.length + shownExamples.length === 0 ? t('parts.noMatch') : ''}
      </p>
    </div>
  )
}

/** Somebody may look for the words on the page or for the ones in the file. */
const inBoth = ({ name, description }: Pick<SavedPartInfo, 'name' | 'description'>) => ({ name: `${sayName(name)} ${name}`, description: `${say(description)} ${description}` })

function PartPicture({ part }: { part: SavedPartInfo }) {
  const [broken, setBroken] = useState(false)
  return (
    <span className="part-picture">
      {part.has_picture && !broken ? <img src={pictureAddress(part)} alt="" width={88} height={66} loading="lazy" onError={() => setBroken(true)} /> : <Icon name="part" size={24} />}
    </span>
  )
}

/** Asks for the name, for the same saved part or for a new one. */
export function NameDialog({ what, onClose }: { what: Naming; onClose: () => void }) {
  const session = useSession()
  const { steps, at, saving, saveProblem } = useSessionState()
  const before = unmarked(sayName(steps[at]?.recipe.name ?? ''))
  const [name, setName] = useState(before)
  const field = useRef<HTMLInputElement>(null)
  const help = useId()
  useEffect(() => field.current?.select(), [])
  // After "Cancel" the save goes on. Its end must not close the dialog that is open by then.
  const open = useRef(false)
  useEffect(() => {
    open.current = true
    return () => void (open.current = false)
  }, [])
  const copy = what === 'copy'
  const save = (event: FormEvent) => {
    event.preventDefault()
    const text = name.trim()
    if (!text || saving) return
    // A name of ours that was only translated for the page stays the same name.
    void session.save({ ...(text === before ? {} : { name: text }), asNew: copy }).then((saved) => {
      // After a problem the name that was typed stays here. A question about another window knows it too.
      if (open.current && (saved || session.getState().conflict)) onClose()
    })
  }
  const close = () => {
    session.closeSaveProblem()
    onClose()
  }
  return (
    <Dialog title={copy ? t('saveAsNew') : t('changeName')} onClose={close}>
      <form onSubmit={save}>
        <div className="stacked">
          <label htmlFor={`${help}-name`}>{t('name')}</label>
          <input id={`${help}-name`} ref={field} value={name} maxLength={80} dir={name ? 'auto' : undefined} autoComplete="off" aria-describedby={help} onChange={(event) => setName(event.target.value)} />
          <p id={help} className="muted">
            {copy ? t('name.copyHelp') : t('name.help')}
          </p>
        </div>
        {saveProblem !== null && (
          <p className="banner warn" role="alert">
            <Icon name="warning" size={18} />{' '}
            <span>
              <strong>{t('save.failed')}.</strong> {say(saveProblem)}
            </span>
          </p>
        )}
        <p className="buttons end">
          <button type="button" onClick={close}>
            {t('cancel')}
          </button>
          <button type="submit" className="main" disabled={!name.trim() || saving}>
            <Icon name="save" size={16} /> {t('save')}
          </button>
        </p>
      </form>
    </Dialog>
  )
}

/**
 * Questions and problems around saving. At most one is open at a time. Each one has a key, so that the
 * keyboard focus goes into the next one.
 */
export function SaveDialogs() {
  const session = useSession()
  const { leaving, conflict, saveProblem, saving } = useSessionState()
  if (saveProblem !== null)
    return (
      <Dialog key="problem" title={t('save.failed')} onClose={() => session.closeSaveProblem()}>
        <p className="banner warn">
          <Icon name="warning" size={18} /> <span>{say(saveProblem)}</span>
        </p>
        <p>{t('save.stillOpen')}</p>
        <p className="buttons end">
          <button type="button" className="main" onClick={() => session.closeSaveProblem()}>
            {t('ok')}
          </button>
        </p>
      </Dialog>
    )
  if (conflict)
    return (
      <Dialog key="conflict" title={t('save.otherWindow')} onClose={() => void session.resolve('cancel')}>
        <p>{t('save.otherWindowText', { name: { name: conflict.name } })}</p>
        <p>{t('save.keepBothText')}</p>
        <p className="buttons end">
          <button type="button" onClick={() => void session.resolve('cancel')}>
            {t('cancel')}
          </button>
          <button type="button" onClick={() => void session.resolve('replace')}>
            {t('save.replace')}
          </button>
          <button type="button" className="main" onClick={() => void session.resolve('new')}>
            {t('save.keepBoth')}
          </button>
        </p>
      </Dialog>
    )
  if (leaving) {
    const several = leaving.names.length > 1
    return (
      <Dialog key="leaving" title={t('leave.title')} onClose={() => void session.leave('stay')}>
        {several ? <p>{t('leave.several')}</p> : <p>{t('leave.one', { name: { name: leaving.names[0]! } })} {t('leave.warning')}</p>}
        {several && (
          <>
            <ul>
              {leaving.names.map((name, i) => (
                <li key={i} dir={direction(sayName(name))}>{sayName(name)}</li>
              ))}
            </ul>
            <p>{t('leave.warning')}</p>
          </>
        )}
        <p className="buttons end">
          <button type="button" onClick={() => void session.leave('stay')}>
            {t('cancel')}
          </button>
          <button type="button" disabled={saving} onClick={() => void session.leave('drop')}>
            {t('leave.drop')}
          </button>
          <button type="button" className="main" disabled={saving} onClick={() => void session.leave('save')}>
            <Icon name="save" size={16} /> {several ? t('leave.saveAll') : t('leave.saveOne')}
          </button>
        </p>
      </Dialog>
    )
  }
  return null
}

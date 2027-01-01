import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { pictureAddress } from '../api/client.ts'
import type { SavedPartInfo } from '../api/schema.ts'
import { useSession, useSessionState } from '../state/context.ts'
import { currentWork, isUnsaved, matches } from '../state/library.ts'
import { dateText, sizeText } from '../units.ts'
import { Dialog } from './dialog.tsx'
import { Icon } from './icons.tsx'
import { Menu } from './menu.tsx'

export type Naming = 'name' | 'copy'

/** The name of the open part, and below it everything that can be opened instead. */
export function PartsMenu({ onNaming }: { onNaming: (what: Naming) => void }) {
  const state = useSessionState()
  const { example, live } = state
  const isExample = example !== null && !currentWork(state)?.saved
  const unsaved = isUnsaved(state)
  return (
    <Menu
      className="picker"
      size="wide"
      label={unsaved ? 'Open a part. The part that is open now is not saved.' : 'Open a part'}
      button={
        <>
          <span className="picker-text">
            <span className="picker-name">
              {isExample && <span className="picker-kind">Example: </span>}
              {(isExample ? example.info.name : live?.name) ?? 'Parts'}
            </span>
            {unsaved && (
              <span className="picker-state">
                <Icon name="edit" size={13} /> Not saved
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
  const label = saved ? 'Saved' : 'Save'
  return (
    // Not "disabled", because the button would then lose the keyboard focus after every save.
    <button
      type="button"
      className={`quiet save${saved ? ' done' : ''}`}
      aria-disabled={off}
      aria-label={saved ? 'This part is saved' : 'Save this part'}
      title={saved ? 'This part is saved as it is now' : 'Keep this part on this computer (Ctrl+S)'}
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
    .filter((part) => matches(part, typed))
    .sort((one, other) => Date.parse(other.saved_at) - Date.parse(one.saved_at))
  const shownExamples = examples.filter((info) => matches(info, typed))
  const open = (kind: 'saved' | 'example', id: string) => {
    close()
    void session.open({ kind, id })
  }

  return (
    <div className="parts">
      {live && (
        <section className="parts-now" aria-labelledby="parts-now">
          <h3 id="parts-now">Open now</h3>
          <p dir="auto">{live.name}</p>
          <div className="parts-actions">
            <button
              type="button"
              className="quiet no-arrows"
              onClick={() => {
                close()
                onNaming('name')
              }}
            >
              <Icon name="edit" size={16} /> Change the name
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
                <Icon name="copy" size={16} /> Save as a new part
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
            placeholder="Find by name or description"
            aria-label="Find a part by its name or description"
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
        <h3 id="parts-own">Your parts</h3>
        {rows.length > 0 && (
          <ul className="examples">
            {rows.map((part) =>
              gone.has(part.id) ? (
                <li key={part.id} className="part-gone">
                  <span>“{part.name}” was deleted.</span>
                  <button
                    type="button"
                    id={`part-undo-${part.id}`}
                    onClick={() => {
                      next.current = `part-open-${part.id}`
                      void session.restorePart(part.id)
                    }}
                  >
                    <Icon name="undo" size={16} /> Undo
                  </button>
                </li>
              ) : (
                <li key={part.id} className="part-row">
                  <button type="button" id={`part-open-${part.id}`} className="part-open" aria-current={saved?.id === part.id} onClick={() => open('saved', part.id)}>
                    <PartPicture part={part} />
                    <span className="part-text">
                      <strong dir="auto">{part.name}</strong>
                      <span className="one-line" dir="auto" title={part.description}>
                        {part.description}
                      </span>
                      <span className="part-facts-small">
                        {part.size_mm && <span>{sizeText(part.size_mm, part.display_unit)}</span>}
                        <time dateTime={part.saved_at}>{dateText(part.saved_at)}</time>
                      </span>
                    </span>
                  </button>
                  <button
                    type="button"
                    className="quiet icon-only no-arrows"
                    aria-label={`Delete “${part.name}”`}
                    title="Delete"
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
            <Icon name="warning" size={16} /> <span>Your parts can’t be shown right now. {libraryProblem}</span>
          </p>
        ) : library && all.length === 0 && deleted.length === 0 ? (
          <p className="muted">Nothing is saved yet. “Save” keeps the open part on this computer.</p>
        ) : null}
        {library?.problems.map((problem) => (
          <p key={problem} className="banner warn">
            <Icon name="warning" size={16} /> <span>{problem}</span>
          </p>
        ))}
      </section>

      {shownExamples.length > 0 && (
        <section aria-labelledby="parts-examples">
          <h3 id="parts-examples">Examples</h3>
          <ul className="examples">
            {shownExamples.map((info) => (
              <li key={info.id}>
                <button type="button" aria-current={!saved && example?.info.id === info.id} onClick={() => open('example', info.id)}>
                  <strong>{info.name}</strong>
                  <span>{info.description}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      <p className="muted" role="status">
        {typed.trim() && rows.length + shownExamples.length === 0 ? 'No part has these words in its name or description.' : ''}
      </p>
    </div>
  )
}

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
  const { steps, at, saving } = useSessionState()
  const [name, setName] = useState(steps[at]?.recipe.name ?? '')
  const field = useRef<HTMLInputElement>(null)
  const help = useId()
  useEffect(() => field.current?.select(), [])
  const copy = what === 'copy'
  const save = (event: FormEvent) => {
    event.preventDefault()
    const text = name.trim()
    if (!text || saving) return
    void session.save({ name: text, asNew: copy }).then(onClose)
  }
  return (
    <Dialog title={copy ? 'Save as a new part' : 'Change the name'} onClose={onClose}>
      <form onSubmit={save}>
        <div className="stacked">
          <label htmlFor={`${help}-name`}>Name</label>
          <input id={`${help}-name`} ref={field} value={name} maxLength={80} dir="auto" autoComplete="off" aria-describedby={help} onChange={(event) => setName(event.target.value)} />
          <p id={help} className="muted">
            {copy ? 'The saved part from before stays as it is. You go on with the new one.' : 'The part is saved under this name, with all changes you made.'}
          </p>
        </div>
        <p className="buttons end">
          <button type="button" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="main" disabled={!name.trim() || saving}>
            <Icon name="save" size={16} /> Save
          </button>
        </p>
      </form>
    </Dialog>
  )
}

/** Questions and problems around saving. At most one is open at a time. */
export function SaveDialogs() {
  const session = useSession()
  const { leaving, conflict, saveProblem, saving } = useSessionState()
  if (saveProblem !== null)
    return (
      <Dialog title="The part was not saved" onClose={() => session.closeSaveProblem()}>
        <p className="banner warn">
          <Icon name="warning" size={18} /> <span>{saveProblem}</span>
        </p>
        <p>Your part is still open here, with all its changes.</p>
        <p className="buttons end">
          <button type="button" className="main" onClick={() => session.closeSaveProblem()}>
            OK
          </button>
        </p>
      </Dialog>
    )
  if (conflict)
    return (
      <Dialog title="Saved in another window" onClose={() => void session.resolve('cancel')}>
        <p>“{conflict.name}” was saved in another window after you opened it here. Nothing was replaced.</p>
        <p>You can keep both versions, or replace the other one with yours.</p>
        <p className="buttons end">
          <button type="button" onClick={() => void session.resolve('cancel')}>
            Cancel
          </button>
          <button type="button" onClick={() => void session.resolve('replace')}>
            Replace the other one
          </button>
          <button type="button" className="main" onClick={() => void session.resolve('new')}>
            Keep both
          </button>
        </p>
      </Dialog>
    )
  if (leaving) {
    const several = leaving.names.length > 1
    return (
      <Dialog title="Save your changes first?" onClose={() => void session.leave('stay')}>
        {several ? <p>These parts are not saved as they are now:</p> : <p>“{leaving.names[0]}” is not saved as it is now. Opening another part removes what you changed.</p>}
        {several && (
          <>
            <ul>
              {leaving.names.map((name, i) => (
                <li key={i}>{name}</li>
              ))}
            </ul>
            <p>Opening another part removes what you changed.</p>
          </>
        )}
        <p className="buttons end">
          <button type="button" onClick={() => void session.leave('stay')}>
            Cancel
          </button>
          <button type="button" disabled={saving} onClick={() => void session.leave('drop')}>
            Open without saving
          </button>
          <button type="button" className="main" disabled={saving} onClick={() => void session.leave('save')}>
            <Icon name="save" size={16} /> {several ? 'Save them and open' : 'Save and open'}
          </button>
        </p>
      </Dialog>
    )
  }
  return null
}

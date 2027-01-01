import { useState } from 'react'
import { api, type ExportKind, type FileAnswer } from '../api/client.ts'
import { useSession, useSessionState } from '../state/context.ts'
import { checksAreCurrent, partIsCurrent } from '../state/session.ts'
import { reportPictures } from '../view3d/pictures.ts'
import { chosenDirection } from '../view3d/scene.ts'
import { Icon, Mark } from './icons.tsx'
import { Menu } from './menu.tsx'

const EXPORTS: { kind: ExportKind; name: string; text: string }[] = [
  { kind: 'stl', name: 'STL', text: 'For 3D printing. Open it in your slicer.' },
  { kind: 'step', name: 'STEP', text: 'The exact shape, for CAD programs and workshops.' },
  { kind: 'script', name: 'CadQuery script', text: 'A Python file that builds the same part.' },
]

function save({ name, data }: FileAnswer): void {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(data)
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 10_000)
}

export function Header({ onSettings, onFeedback }: { onSettings: () => void; onFeedback: () => void }) {
  const session = useSession()
  const state = useSessionState()
  const { examples, example, steps, at, live, built } = state
  const [busy, setBusy] = useState(false)
  const ready = live !== null && partIsCurrent(state) && state.server === 'ready' && !busy
  // The file holds the part as it is drawn. Strength and supports were checked for one direction.
  const direction = checksAreCurrent(state) ? chosenDirection(state.checks!.result) : null
  const turn = direction && direction.id !== 'z+' ? ` Turn it there: the checks count for a part that is printed ${direction.label}.` : ''
  const undone = steps[at]?.note
  const redone = steps[at + 1]?.note

  const run = async (work: () => Promise<FileAnswer>) => {
    setBusy(true)
    try {
      const file = await work()
      save(file)
      session.notify(`Saved ${file.name}`)
    } catch (error) {
      session.notify(error instanceof Error ? error.message : 'This file could not be made.')
    }
    setBusy(false)
  }

  return (
    <header className="top">
      <div className="brand">
        <Mark />
        <h1>PartWhisper</h1>
      </div>
      <Menu
        className="picker"
        label="Choose an example part"
        button={
          <>
            <span className="picker-name">
              {example && <span className="picker-kind">Example: </span>}
              {example?.info.name ?? live?.name ?? 'Examples'}
            </span>
            <Icon name="down" size={16} />
          </>
        }
      >
        {(close) => (
          <ul className="examples">
            {examples.map((info) => (
              <li key={info.id}>
                <button
                  type="button"
                  aria-current={example?.info.id === info.id}
                  onClick={() => {
                    close()
                    void session.openExample(info.id)
                  }}
                >
                  <strong>{info.name}</strong>
                  <span>{info.description}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </Menu>
      <div className="undo">
        <button type="button" className="quiet" disabled={at < 1} onClick={() => session.undo()} title={undone ? `Undo: ${undone}` : 'Nothing to undo'} aria-label={undone && at > 0 ? `Undo: ${undone}` : 'Undo'}>
          <Icon name="undo" /> <span className="wide-only">Undo</span>
        </button>
        <button type="button" className="quiet" disabled={at >= steps.length - 1} onClick={() => session.redo()} title={redone ? `Redo: ${redone}` : 'Nothing to redo'} aria-label={redone ? `Redo: ${redone}` : 'Redo'}>
          <Icon name="redo" /> <span className="wide-only">Redo</span>
        </button>
      </div>
      <div className="end">
        <button type="button" className="quiet" onClick={onFeedback} aria-label="Send feedback" title="Send feedback">
          <Icon name="feedback" /> <span className="wide-only">Send feedback</span>
        </button>
        <button type="button" className="quiet" onClick={onSettings} aria-label="Settings" title="Settings">
          <Icon name="settings" /> <span className="wide-only">Settings</span>
        </button>
        <button type="button" className="quiet" disabled={!ready} aria-label="Save a report" title="One page with views, table, checks and assumptions" onClick={() => void run(async () => api.report(live!, await reportPictures(built!.result, live!)))}>
          <Icon name="report" /> <span className="wide-only">Report</span>
        </button>
        <Menu
          className="main"
          align="right"
          label="Export the part"
          button={
            <>
              <Icon name="export" /> <span className="export-word">Export</span>
            </>
          }
        >
          {(close) => (
            <ul className="examples">
              {EXPORTS.map(({ kind, name, text }) => (
                <li key={kind}>
                  <button
                    type="button"
                    disabled={!ready}
                    onClick={() => {
                      close()
                      void run(() => api.exportPart(kind, live!))
                    }}
                  >
                    <strong>{name}</strong>
                    <span>{kind === 'stl' ? text + turn : text}</span>
                  </button>
                </li>
              ))}
              {!ready && <li className="muted">{busy ? 'One file is being made.' : 'Possible as soon as the part is built.'}</li>}
            </ul>
          )}
        </Menu>
      </div>
    </header>
  )
}

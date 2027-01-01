import { useState } from 'react'
import { api, type ExportKind, type FileAnswer } from '../api/client.ts'
import { en } from '../i18n/en.ts'
import { said, t, tell, type Key } from '../i18n/text.ts'
import { useSession, useSessionState } from '../state/context.ts'
import { checksAreCurrent, partIsCurrent, type State } from '../state/session.ts'
import { reportPictures } from '../view3d/pictures.ts'
import { chosenDirection } from '../view3d/scene.ts'
import { Icon, Mark } from './icons.tsx'
import { Menu } from './menu.tsx'
import { PartsMenu, SaveButton, type Naming } from './Parts.tsx'

const EXPORTS = [
  { kind: '3mf', name: '3MF', text: 'export.3mf' },
  { kind: 'stl', name: 'STL', text: 'export.stl' },
  { kind: 'step', name: 'STEP', text: 'export.step' },
  { kind: 'pdf', name: null, text: 'export.pdf' },
  { kind: 'script', name: null, text: 'export.script' },
] as const satisfies { kind: ExportKind; name: string | null; text: Key }[]

/**
 * The 3MF file lies in the print direction that the checks chose, so it waits for them.
 * Few slicers take the infill from the file, and none takes the material or the supports.
 */
function printFile(state: State): { possible: boolean; text: string } {
  if (!checksAreCurrent(state)) {
    return { possible: false, text: state.checksError ? t('export.noChecks') : t('export.afterChecks') }
  }
  const { result } = state.checks!
  if (result.printing.status === 'not_printed') return { possible: false, text: t('export.notPrinted') }
  const direction = chosenDirection(result)
  if (!direction) return { possible: false, text: t('export.noDirection') }
  const material = state.live!.requirements.material
  return { possible: true, text: t(direction.needs_supports ? 'export.slicerSupports' : 'export.slicer', { material }) }
}

function save({ name, data }: FileAnswer): void {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(data)
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 10_000)
}

export function Header({ onSettings, onFeedback, onNaming }: { onSettings: () => void; onFeedback: () => void; onNaming: (what: Naming) => void }) {
  const session = useSession()
  const state = useSessionState()
  const { steps, at, live, built } = state
  const [busy, setBusy] = useState(false)
  const ready = live !== null && partIsCurrent(state) && state.server === 'ready' && !busy
  // The file holds the part as it is drawn. Strength and supports were checked for one direction.
  const direction = checksAreCurrent(state) ? chosenDirection(state.checks!.result) : null
  const turn = direction && direction.id !== 'z+' ? t('export.turn', { direction: { say: direction.label } }) : ''
  const print = printFile(state)
  const more: Partial<Record<ExportKind, string>> = { stl: turn, '3mf': print.text }
  const undone = tell(steps[at]?.note ?? '')
  const redone = tell(steps[at + 1]?.note ?? '')

  const run = async (work: () => Promise<FileAnswer>) => {
    setBusy(true)
    try {
      const file = await work()
      save(file)
      session.notify(said('export.done', { file: { code: file.name } }))
    } catch (error) {
      session.notify(error instanceof Error ? error.message : en['error.file'])
    }
    setBusy(false)
  }

  return (
    <header className="top">
      <div className="brand">
        <Mark />
        <h1>PartWhisper</h1>
      </div>
      <PartsMenu onNaming={onNaming} />
      <SaveButton />
      <div className="undo">
        <button type="button" className="quiet" disabled={at < 1} onClick={() => session.undo()} title={undone ? t('undo.what', { note: undone }) : t('undo.none')} aria-label={undone && at > 0 ? t('undo.what', { note: undone }) : t('undo')}>
          <Icon name="undo" /> <span className="wide-only">{t('undo')}</span>
        </button>
        <button type="button" className="quiet" disabled={at >= steps.length - 1} onClick={() => session.redo()} title={redone ? t('redo.what', { note: redone }) : t('redo.none')} aria-label={redone ? t('redo.what', { note: redone }) : t('redo')}>
          <Icon name="redo" /> <span className="wide-only">{t('redo')}</span>
        </button>
      </div>
      <div className="end">
        <button type="button" className="quiet" onClick={onFeedback} aria-label={t('feedback')} title={t('feedback')}>
          <Icon name="feedback" /> <span className="wide-only">{t('feedback')}</span>
        </button>
        <button type="button" className="quiet" onClick={onSettings} aria-label={t('settings')} title={t('settings')}>
          <Icon name="settings" /> <span className="wide-only">{t('settings')}</span>
        </button>
        <button type="button" className="quiet" disabled={!ready} aria-label={t('report.save')} title={t('report.hint')} onClick={() => void run(async () => api.report(live!, await reportPictures(built!.result, live!)))}>
          <Icon name="report" /> <span className="wide-only">{t('report')}</span>
        </button>
        <Menu
          className="main"
          align="end"
          label={t('export.part')}
          button={
            <>
              <Icon name="export" /> <span className="export-word">{t('export')}</span>
            </>
          }
        >
          {(close) => (
            <ul className="examples">
              {EXPORTS.map(({ kind, name, text }) => (
                <li key={kind}>
                  <button
                    type="button"
                    disabled={!ready || (kind === '3mf' && !print.possible)}
                    onClick={() => {
                      close()
                      void run(() => api.exportPart(kind, live!))
                    }}
                  >
                    <strong>{name === null ? t(`export.${kind}Name`) : name}</strong>
                    <span>{[t(text), more[kind]].filter(Boolean).join(' ')}</span>
                  </button>
                </li>
              ))}
              {!ready && <li className="muted">{busy ? t('export.busy') : t('export.afterBuild')}</li>}
            </ul>
          )}
        </Menu>
      </div>
    </header>
  )
}

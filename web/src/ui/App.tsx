import { useCallback, useEffect, useMemo, useState } from 'react'
import { useSession, useSessionState } from '../state/context.ts'
import { currentWork, isUnsaved } from '../state/library.ts'
import { partIsCurrent } from '../state/session.ts'
import type { ViewMode } from '../view3d/viewer.ts'
import { Chat } from './Chat.tsx'
import { FeedbackDialog } from './FeedbackDialog.tsx'
import { Header } from './Header.tsx'
import { Icon } from './icons.tsx'
import { NameDialog, SaveDialogs, type Naming } from './Parts.tsx'
import { Results, SummaryStrip } from './Results.tsx'
import { SettingsDialog } from './SettingsDialog.tsx'
import { Sliders } from './Sliders.tsx'
import { Stage } from './Stage.tsx'

type Panel = 'chat' | 'adjust' | 'results'

const PANELS: { id: Panel; label: string }[] = [
  { id: 'chat', label: 'Chat' },
  { id: 'adjust', label: 'Adjust' },
  { id: 'results', label: 'Results' },
]

const NONE: readonly string[] = []

export function App() {
  const session = useSession()
  const state = useSessionState()
  const { live, server, notice, chat, buildProblems, steps, at } = state
  const [panel, setPanel] = useState<Panel>('adjust')
  const [mode, setMode] = useState<ViewMode>('normal')
  const [active, setActive] = useState<string | null>(null)
  const [dialog, setDialog] = useState<'settings' | 'feedback' | Naming | null>(null)
  const closeDialog = useCallback(() => setDialog(null), [])

  // What the last answer changed stays marked until the next step, or until it is undone.
  const [changed, changedWishes] = useMemo(() => {
    const last = chat.at(-1)
    return last?.kind === 'answer' && at === steps.length - 1 && steps[at]?.slider === undefined ? [last.changed ?? NONE, last.changedWishes ?? NONE] : [NONE, NONE]
  }, [chat, steps, at])

  const point = useCallback((id: string | null, click = false) => {
    setActive(id)
    if (!id || !click) return
    setPanel('adjust')
    requestAnimationFrame(() => {
      const row = document.getElementById(`slider-${id}`)
      row?.scrollIntoView({ block: 'nearest' })
      row?.querySelector<HTMLElement>('input[type="range"]')?.focus()
    })
  }, [])

  useEffect(() => {
    const keys = (event: KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey)) return
      const key = event.key.toLowerCase()
      const inDialog = document.querySelector('dialog[open]') !== null
      if (key === 's' && !event.shiftKey && !event.altKey) {
        // The browser would save this page, which is never what somebody wants here.
        event.preventDefault()
        const now = session.getState()
        if (!inDialog && (isUnsaved(now) || !currentWork(now)?.saved)) void session.save()
        return
      }
      if (inDialog) return
      const { target } = event
      if (target instanceof HTMLTextAreaElement || (target instanceof HTMLInputElement && target.type !== 'range')) return
      if (key === 'z' && !event.shiftKey) session.undo()
      else if (key === 'y' || (key === 'z' && event.shiftKey)) session.redo()
      else return
      event.preventDefault()
    }
    window.addEventListener('keydown', keys)
    return () => window.removeEventListener('keydown', keys)
  }, [session])

  useEffect(() => {
    if (!notice) return
    const timer = setTimeout(() => session.notify(null), 5000)
    return () => clearTimeout(timer)
  }, [notice, session])

  const general = buildProblems.filter((problem) => problem.level === 'warning')
  const showMode = (next: ViewMode) => {
    setMode(next)
    document.querySelector('.stage')?.scrollIntoView({ block: 'nearest' })
  }

  return (
    <div className="app" data-panel={panel}>
      <Header onSettings={() => setDialog('settings')} onFeedback={() => setDialog('feedback')} onNaming={setDialog} />
      {server !== 'ready' && (
        <p className={`server ${server}`} role="status">
          <Icon name={server === 'lost' ? 'warning' : 'wait'} size={16} />
          {server === 'lost' ? (
            <span>
              <strong>PartWhisper is not answering.</strong> Start it again with <code>uv run --no-dev part-whisper</code>. Your part is kept as long as this page is open.
            </span>
          ) : (
            <span>PartWhisper is starting. This can take a minute the first time.</span>
          )}
        </p>
      )}
      <Stage mode={mode} onMode={setMode} active={active} changed={changed} onPoint={point} />
      <div className="tabs" role="tablist" aria-label="Panel">
        {PANELS.map(({ id, label }, i) => (
          <button
            key={id}
            id={`tab-${id}`}
            type="button"
            role="tab"
            className={`tab-${id}`}
            aria-selected={panel === id}
            aria-controls={`panel-${id}`}
            tabIndex={panel === id ? 0 : -1}
            onClick={() => setPanel(id)}
            onKeyDown={(event) => {
              const step = { ArrowRight: 1, ArrowLeft: PANELS.length - 1 }[event.key]
              if (!step) return
              const next = PANELS[(i + step) % PANELS.length]!.id
              setPanel(next)
              document.getElementById(`tab-${next}`)?.focus()
            }}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="panel-chat" id="panel-chat">
        <Chat onSettings={() => setDialog('settings')} />
      </div>
      <div className="side">
        <SummaryStrip onOpen={() => setPanel('results')} />
        <div className="panel-adjust" id="panel-adjust" role="tabpanel" aria-labelledby="tab-adjust">
          {general.map((problem) => (
            <p key={problem.code + problem.message} className="banner warn">
              <Icon name="warning" size={16} /> <span>{problem.message}</span>
            </p>
          ))}
          {live ? <Sliders recipe={live} active={active} changed={changed} problems={partIsCurrent(state) ? [] : buildProblems} onPoint={point} /> : <p className="muted">The sliders appear with the first part.</p>}
        </div>
        <div className="panel-results" id="panel-results" role="tabpanel" aria-labelledby="tab-results">
          <Results onMode={showMode} changed={changedWishes} />
        </div>
      </div>
      {notice && (
        <p className="toast" role="status">
          {notice}
        </p>
      )}
      {dialog === 'settings' && <SettingsDialog onClose={closeDialog} />}
      {dialog === 'feedback' && <FeedbackDialog onClose={closeDialog} />}
      {(dialog === 'name' || dialog === 'copy') && <NameDialog what={dialog} onClose={closeDialog} />}
      {dialog === null && <SaveDialogs />}
    </div>
  )
}

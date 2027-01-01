import { useEffect, useRef, useState } from 'react'
import type { Question, Usage } from '../api/schema.ts'
import { useSession, useSessionState } from '../state/context.ts'
import { currentWork } from '../state/library.ts'
import type { ChatItem } from '../state/session.ts'
import { plain, weightText } from '../units.ts'
import { Explained } from './explain.tsx'
import { Icon } from './icons.tsx'

const IDEAS = ['Make it lighter', 'Make it 80 mm wide', 'Round the inner corner']

function usageText({ provider, model, input_tokens, output_tokens, estimated_usd }: Usage): string {
  if (provider === 'recorded') return ''
  if (provider === 'ollama') return `${model}, on this computer`
  const cost = estimated_usd === null ? 'cost not known' : `about ${estimated_usd.toFixed(estimated_usd < 0.01 ? 4 : 3)} US dollars`
  return `${model}, ${input_tokens + output_tokens} tokens, ${cost}`
}

function Questions({ item, busy }: { item: Extract<ChatItem, { kind: 'questions' }>; busy: boolean }) {
  const session = useSession()
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const choose = (question: Question, choice: string) => {
    const next = { ...answers, [question.id]: choice }
    setAnswers(next)
    if (item.questions.every(({ id }) => next[id])) void session.answer(item.id, next)
  }
  return (
    <>
      {item.questions.map((question) => (
        <fieldset key={question.id} className="question" disabled={item.done || busy}>
          <legend>
            <Explained text={question.text} />
          </legend>
          {question.choices.map((choice) => (
            <button key={choice.id} type="button" aria-pressed={answers[question.id] === choice.id} onClick={() => choose(question, choice.id)}>
              {choice.label}
            </button>
          ))}
        </fieldset>
      ))}
    </>
  )
}

function Message({ item, busy, onText }: { item: ChatItem; busy: boolean; onText: (text: string) => void }) {
  const session = useSession()
  const tag = 'recorded' in item && item.recorded ? <span className="recorded">Recorded</span> : null
  if (item.kind === 'user')
    return (
      <li className="message user">
        {tag}
        <p dir="auto">{item.text}</p>
      </li>
    )
  if (item.kind === 'lighter') {
    const { found, before_g, after_g, tried, passed, explanation, changes } = item.result
    return (
      <li className="message">
        {found && after_g !== null ? (
          <p>
            <strong>
              {weightText(before_g)} before, {weightText(after_g)} now.
            </strong>{' '}
            <Explained text={explanation} />
          </p>
        ) : (
          <p>
            <Explained text={explanation} /> It stays at {weightText(before_g)}.
          </p>
        )}
        {changes.length > 0 && (
          <ul>
            {changes.map((change) => (
              <li key={change}>{change}</li>
            ))}
          </ul>
        )}
        <p className="muted">
          {tried} versions tried, {passed} passed the checks.
        </p>
      </li>
    )
  }
  const usage = item.usage ? usageText(item.usage) : ''
  return (
    <li className={`message${item.kind === 'answer' && item.problem ? ' problem' : ''}`}>
      {tag}
      <p dir="auto">
        {item.kind === 'answer' && item.problem && <Icon name="warning" size={15} />} <Explained text={item.text} />
      </p>
      {item.kind === 'questions' && <Questions item={item} busy={busy} />}
      {item.kind === 'cost' && !item.done && (
        <p className="buttons">
          <button type="button" className="main" onClick={() => void session.confirmCost(item.id, true)}>
            Send anyway
          </button>
          <button type="button" onClick={() => void session.confirmCost(item.id, false)}>
            Don’t send
          </button>
        </p>
      )}
      {item.kind === 'answer' && item.alternative && (
        <button type="button" onClick={() => onText(item.alternative!)}>
          Try instead: {item.alternative}
        </button>
      )}
      {usage && <p className="muted small">{usage}</p>}
    </li>
  )
}

export function Chat({ onSettings }: { onSettings: () => void }) {
  const session = useSession()
  const state = useSessionState()
  const { chat, chatBusySince, settings, example, recordedAt, steps, server, lighterJob, live } = state
  const saved = Boolean(currentWork(state)?.saved)
  const [text, setText] = useState('')
  const [choice, setChoice] = useState<'new' | 'change' | null>(null)
  const [seconds, setSeconds] = useState(0)
  const list = useRef<HTMLDivElement>(null)
  const field = useRef<HTMLTextAreaElement>(null)
  const noAi = !settings || settings.provider === 'none'
  const busy = chatBusySince !== null
  // An example that nobody touched is only there to look at, so the first message means a new part.
  const fresh = (choice ?? (example && !saved && steps.length === 1 ? 'new' : 'change')) === 'new'
  const recorded = example?.recorded_chat[recordedAt]

  useEffect(() => {
    // In a narrow window the whole panel scrolls, otherwise only the list.
    for (const element of [list.current, list.current?.parentElement]) if (chat.length || busy) element?.scrollTo({ top: element.scrollHeight })
  }, [chat.length, busy, lighterJob?.message])

  useEffect(() => {
    if (chatBusySince === null) return
    const tick = () => setSeconds(Math.round((Date.now() - chatBusySince) / 1000))
    tick()
    const timer = setInterval(tick, 1000)
    return () => clearInterval(timer)
  }, [chatBusySince])

  const send = () => {
    if (!text.trim() || busy) return
    if (noAi) {
      onSettings()
      return
    }
    // A message without an answer goes back into the field, unless something new is written there.
    void session.chat(text, fresh).then((answered) => !answered && setText((now) => now || text))
    setText('')
    setChoice(null)
  }

  const write = (words: string) => {
    setText(words)
    field.current?.focus()
  }

  return (
    <section className="chat" aria-label="Chat">
      <div className="chat-list" ref={list} tabIndex={0} aria-label="Messages">
        {chat.length === 0 && (
          <div className="welcome">
            {saved && live ? (
              <>
                <h2>This is your saved part</h2>
                <p dir="auto">
                  <Explained text={live.summary} />
                </p>
                <p>Move a slider to change it, or drag the part to turn it. “Save” keeps your changes.</p>
              </>
            ) : example ? (
              <>
                <h2>This is an example</h2>
                <p>
                  <Explained text={example.info.description} />
                </p>
                <p>Move a slider to change it, or drag the part to turn it. Your own part starts with a sentence like the one above.</p>
              </>
            ) : (
              <>
                <h2>Describe a part</h2>
                <p>Say what it does, what it holds and how it is fixed.</p>
              </>
            )}
          </div>
        )}
        <ul aria-live="polite">
          {chat.map((item) => (
            <Message key={item.id} item={item} busy={busy} onText={write} />
          ))}
          {busy && (
            <li className="message busy">
              <p>
                <span className="dots" aria-hidden="true" /> Working on it, {seconds} s{' '}
                <button type="button" className="link" onClick={() => session.stopChat()}>
                  Stop
                </button>
              </p>
            </li>
          )}
          {lighterJob && (
            <li className="message busy">
              <div className="job">
                <progress value={lighterJob.progress} max={1} aria-label="Search for a lighter version" />
                <span>{lighterJob.message}</span>
                <button type="button" className="link" onClick={() => void session.cancelLighter()}>
                  Stop
                </button>
              </div>
            </li>
          )}
        </ul>
      </div>

      {recorded && (
        <div className="replay">
          <p>
            <span className="recorded">Recorded</span> See how a chat works. No AI is asked.
          </p>
          <button type="button" onClick={() => session.playRecorded()} disabled={busy}>
            <Icon name="play" size={14} /> “{recorded.message}”
          </button>
        </div>
      )}

      <form
        className="compose"
        onSubmit={(event) => {
          event.preventDefault()
          send()
        }}
      >
        {noAi ? (
          <p className="no-ai">
            Describing your own part needs an AI. It can run for free on this computer.{' '}
            <button type="button" className="link" onClick={onSettings}>
              Set up the AI
            </button>
          </p>
        ) : (
          <>
            <div className="what" role="radiogroup" aria-label="What the message is about">
              <label>
                <input type="radio" name="what" checked={!fresh} onChange={() => setChoice('change')} /> Change this part
              </label>
              <label>
                <input type="radio" name="what" checked={fresh} onChange={() => setChoice('new')} /> New part
              </label>
            </div>
            {!fresh && chat.length === 0 && (
              <div className="ideas">
                {IDEAS.map((idea) => (
                  <button key={idea} type="button" onClick={() => write(idea)}>
                    {idea}
                  </button>
                ))}
              </div>
            )}
          </>
        )}
        <div className="field">
          <textarea
            ref={field}
            rows={3}
            dir="auto"
            maxLength={4000}
            value={text}
            aria-label={fresh ? 'Describe a new part' : 'Say what should change'}
            placeholder={fresh ? 'A wall bracket holding 5 kg, with two M4 screw holes' : 'Make the shelf 10 mm deeper'}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault()
                send()
              }
            }}
          />
          <button type="submit" className="main" disabled={busy || !text.trim() || server !== 'ready'}>
            <Icon name="send" size={16} /> Send
          </button>
        </div>
        {text.length > 3500 && <p className="muted small">{plain(4000 - text.length)} characters left</p>}
      </form>
    </section>
  )
}

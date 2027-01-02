import { useEffect, useRef, useState } from 'react'
import type { Question, Usage } from '../api/schema.ts'
import { direction, say, unmarked, t, type Key } from '../i18n/text.ts'
import { useSession, useSessionState } from '../state/context.ts'
import { currentWork } from '../state/library.ts'
import type { ChatItem } from '../state/session.ts'
import { weightText } from '../units.ts'
import { Explained } from './explain.tsx'
import { Icon } from './icons.tsx'

const IDEAS = ['chat.lighter', 'chat.wider', 'chat.round'] as const satisfies Key[]

function usageText({ provider, model, input_tokens, output_tokens, estimated_usd }: Usage): string {
  if (provider === 'recorded') return ''
  if (provider === 'ollama') return t('usage.local', { model: { code: model } })
  const tokens = input_tokens + output_tokens
  return estimated_usd === null ? t('usage.unknown', { model: { code: model }, tokens }) : t('usage.cost', { model: { code: model }, tokens, cost: { size: estimated_usd.toFixed(estimated_usd < 0.01 ? 4 : 3) } })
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
            <Explained text={say(question.text)} />
          </legend>
          {question.choices.map((choice) => (
            <button key={choice.id} type="button" aria-pressed={answers[question.id] === choice.id} onClick={() => choose(question, choice.id)}>
              <bdi dir={direction(say(choice.label))}>{say(choice.label)}</bdi>
            </button>
          ))}
        </fieldset>
      ))}
    </>
  )
}

function Message({ item, busy, onText }: { item: ChatItem; busy: boolean; onText: (text: string) => void }) {
  const session = useSession()
  const tag = 'recorded' in item && item.recorded ? <span className="recorded">{t('recorded')}</span> : null
  if (item.kind === 'user') {
    const written = item.labels ? item.labels.map((label) => say(label)).join(', ') : item.recorded ? say(item.text) : item.text
    return (
      <li className="message user">
        {tag}
        <p dir={direction(written)}>{written}</p>
      </li>
    )
  }
  if (item.kind === 'lighter') {
    const { found, before_g, after_g, tried, passed, explanation, changes } = item.result
    return (
      <li className="message">
        {found && after_g !== null ? (
          <p>
            <strong>
              {t('lighter.weights', { before: { size: weightText(before_g) }, after: { size: weightText(after_g) } })}
            </strong>{' '}
            <Explained text={say(explanation)} />
          </p>
        ) : (
          <p>
            <Explained text={say(explanation)} /> {t('lighter.stays', { weight: { size: weightText(before_g) } })}
          </p>
        )}
        {changes.length > 0 && (
          <ul>
            {changes.map((change) => (
              <li key={change}>{say(change)}</li>
            ))}
          </ul>
        )}
        <p className="muted">
          {t('lighter.tried', { tried, passed })}
        </p>
      </li>
    )
  }
  const usage = item.usage ? usageText(item.usage) : ''
  return (
    <li className={`message${item.kind === 'answer' && item.problem ? ' problem' : ''}`}>
      {tag}
      <p dir={direction(say(item.text))}>
        {item.kind === 'answer' && item.problem && <Icon name="warning" size={15} />} <Explained text={say(item.text)} />
      </p>
      {item.kind === 'questions' && <Questions item={item} busy={busy} />}
      {item.kind === 'cost' && !item.done && (
        <p className="buttons">
          <button type="button" className="main" onClick={() => void session.confirmCost(item.id, true)}>
            {t('cost.yes')}
          </button>
          <button type="button" onClick={() => void session.confirmCost(item.id, false)}>
            {t('cost.no')}
          </button>
        </p>
      )}
      {item.kind === 'answer' && item.alternative && (
        <button type="button" onClick={() => onText(say(item.alternative!))}>
          {t('chat.instead', { text: { say: item.alternative } })}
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
    setText(unmarked(words))
    field.current?.focus()
  }

  return (
    <section className="chat" aria-label={t('panel.chat')}>
      <div className="chat-list" ref={list} tabIndex={0} aria-label={t('chat.messages')}>
        {chat.length === 0 && (
          <div className="welcome">
            {saved && live ? (
              <>
                <h2>{t('welcome.saved')}</h2>
                <p dir={direction(say(live.summary))}>
                  <Explained text={say(live.summary)} />
                </p>
                <p>{t('welcome.savedText')}</p>
              </>
            ) : example ? (
              <>
                <h2>{t('welcome.example')}</h2>
                <p>
                  <Explained text={say(example.info.description)} />
                </p>
                <p>{t('welcome.exampleText')}</p>
              </>
            ) : (
              <>
                <h2>{t('welcome.new')}</h2>
                <p>{t('welcome.newText')}</p>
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
                <span className="dots" aria-hidden="true" /> {t('chat.working', { seconds })}{' '}
                <button type="button" className="link" onClick={() => session.stopChat()}>
                  {t('stop')}
                </button>
              </p>
            </li>
          )}
          {lighterJob && (
            <li className="message busy">
              <div className="job">
                <progress value={lighterJob.progress} max={1} aria-label={t('lighter.search')} />
                <span>{say(lighterJob.message)}</span>
                <button type="button" className="link" onClick={() => void session.cancelLighter()}>
                  {t('stop')}
                </button>
              </div>
            </li>
          )}
        </ul>
      </div>

      {recorded && (
        <div className="replay">
          <p>
            <span className="recorded">{t('recorded')}</span> {t('replay')}
          </p>
          <button type="button" onClick={() => session.playRecorded()} disabled={busy}>
            <Icon name="play" size={14} /> {t('replay.play', { text: { say: recorded.message } })}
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
            {t('noAi')}{' '}
            <button type="button" className="link" onClick={onSettings}>
              {t('noAi.setUp')}
            </button>
          </p>
        ) : (
          <>
            <div className="what" role="radiogroup" aria-label={t('chat.what')}>
              <label>
                <input type="radio" name="what" checked={!fresh} onChange={() => setChoice('change')} /> {t('chat.change')}
              </label>
              <label>
                <input type="radio" name="what" checked={fresh} onChange={() => setChoice('new')} /> {t('chat.new')}
              </label>
            </div>
            {!fresh && chat.length === 0 && (
              <div className="ideas">
                {IDEAS.map((idea) => (
                  <button key={idea} type="button" onClick={() => write(t(idea))}>
                    {t(idea)}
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
            dir={text ? 'auto' : undefined}
            maxLength={4000}
            value={text}
            aria-label={fresh ? t('chat.describe') : t('chat.say')}
            placeholder={fresh ? t('chat.describeExample') : t('chat.sayExample')}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault()
                send()
              }
            }}
          />
          <button type="submit" className="main" disabled={busy || !text.trim() || server !== 'ready'}>
            <Icon name="send" size={16} /> {t('chat.send')}
          </button>
        </div>
        {text.length > 3500 && <p className="muted small">{t('chat.left', { count: 4000 - text.length })}</p>}
      </form>
    </section>
  )
}

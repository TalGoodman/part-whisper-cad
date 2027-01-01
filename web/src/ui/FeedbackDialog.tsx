import { useState } from 'react'
import { anonymousAddress, githubAddress, MAX_MESSAGE, type Feedback, type FeedbackKind } from '../feedback.ts'
import { useSessionState } from '../state/context.ts'
import { Dialog } from './dialog.tsx'
import { Icon } from './icons.tsx'

const KINDS: { id: FeedbackKind; label: string }[] = [
  { id: 'problem', label: 'A problem' },
  { id: 'idea', label: 'An idea' },
  { id: 'other', label: 'Something else' },
]

export function FeedbackDialog({ onClose }: { onClose: () => void }) {
  const { links, live, version } = useSessionState()
  const [kind, setKind] = useState<FeedbackKind>('problem')
  const [message, setMessage] = useState('')
  const [withPart, setWithPart] = useState(false)
  const [way, setWay] = useState<'github' | 'anonymous'>('github')
  const anonymous = way === 'anonymous' && links?.anonymous_url ? links.anonymous_url : null
  const feedback: Feedback = { kind, message: message.trim(), version: links?.version ?? version, recipe: withPart && !anonymous ? live : null }
  const github = links ? githubAddress(links.github_url, feedback) : null
  const address = anonymous ? anonymousAddress(anonymous, feedback) : github?.address
  const part = feedback.recipe ? JSON.stringify(feedback.recipe) : null
  const copyPart = Boolean(part && github?.recipeLeftOut)
  const [copied, setCopied] = useState(false)

  return (
    <Dialog title="Send feedback" onClose={onClose}>
      <p>
        Nothing is sent while you write here. The button opens a page in your browser with your text filled in, and you send it there.
        {!anonymous && ' GitHub receives the text when the page opens, but publishes it only when you send it.'}
      </p>
      <fieldset className="choices">
        <legend>What is it about?</legend>
        {KINDS.map(({ id, label }) => (
          <label key={id}>
            <input type="radio" name="kind" checked={kind === id} onChange={() => setKind(id)} /> {label}
          </label>
        ))}
      </fieldset>
      <label className="stacked">
        Your message
        <textarea rows={3} maxLength={MAX_MESSAGE} value={message} onChange={(event) => setMessage(event.target.value)} />
        <span className="muted small">
          {message.length} of {MAX_MESSAGE} characters. Please leave out names, addresses and other personal details.
        </span>
      </label>
      {links?.anonymous_url && (
        <fieldset className="choices">
          <legend>How do you want to send it?</legend>
          <label>
            <input type="radio" name="way" checked={way === 'github'} onChange={() => setWay('github')} /> On GitHub, with your account
          </label>
          <label>
            <input type="radio" name="way" checked={way === 'anonymous'} onChange={() => setWay('anonymous')} /> Anonymously
          </label>
        </fieldset>
      )}
      {!anonymous && (
        <>
          <label className="check">
            <input type="checkbox" checked={withPart} onChange={(event) => setWithPart(event.target.checked)} /> Add the part I have open, with all its sizes and your description of it
          </label>
          <p className="banner">
            <Icon name="warning" size={16} />
            <span>
              <strong>GitHub is public.</strong> Everyone can read what you send there, together with your account name.
            </span>
          </p>
        </>
      )}
      <h3>This is filled in, and nothing else</h3>
      <dl className="preview" data-testid="preview">
        <div>
          <dt>Type</dt>
          <dd>{KINDS.find((other) => other.id === kind)!.label}</dd>
        </div>
        <div>
          <dt>Message</dt>
          <dd>{feedback.message || <span className="muted">Nothing written yet</span>}</dd>
        </div>
        <div>
          <dt>App version</dt>
          <dd>{feedback.version}</dd>
        </div>
        {part && (
          <div>
            <dt>Part</dt>
            <dd>
              <code>{part}</code>
            </dd>
          </div>
        )}
      </dl>
      {copyPart && (
        <p className="banner">
          <Icon name="question" size={16} />
          <span>
            This part is too long to be filled in. Copy it and paste it into the form.{' '}
            <button
              type="button"
              onClick={() =>
                void navigator.clipboard.writeText(part!).then(
                  () => setCopied(true),
                  () => setCopied(false),
                )
              }
            >
              {copied ? 'Copied' : 'Copy the part'}
            </button>
          </span>
        </p>
      )}
      <p className="buttons end">
        <button type="button" onClick={onClose}>
          Cancel
        </button>
        {address && feedback.message ? (
          <a className="button main" href={address} target="_blank" rel="noreferrer noopener" onClick={onClose}>
            {anonymous ? 'Open the anonymous form' : 'Open the form on GitHub'}
          </a>
        ) : (
          <button type="button" className="main" disabled>
            {links ? 'Write a message first' : 'Not available right now'}
          </button>
        )}
      </p>
    </Dialog>
  )
}

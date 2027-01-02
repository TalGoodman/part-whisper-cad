import { useEffect, useState } from 'react'
import { anonymousAddress, githubAddress, MAX_MESSAGE, type Feedback, type FeedbackKind } from '../feedback.ts'
import { direction, t, type PlainKey } from '../i18n/text.ts'
import { useSessionState } from '../state/context.ts'
import { Dialog } from './dialog.tsx'
import { Icon } from './icons.tsx'

const KINDS: { id: FeedbackKind; label: PlainKey }[] = [
  { id: 'problem', label: 'feedback.problem' },
  { id: 'idea', label: 'feedback.idea' },
  { id: 'other', label: 'feedback.other' },
]

/** Kept until the page is closed, so that no click or key can lose what was written. */
let draft: { kind: FeedbackKind; message: string } = { kind: 'problem', message: '' }

function CopyButton({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false)
  useEffect(() => setCopied(false), [text])
  return (
    <button
      type="button"
      onClick={() =>
        void navigator.clipboard.writeText(text).then(
          () => setCopied(true),
          () => setCopied(false),
        )
      }
    >
      {copied ? t('feedback.copied') : label}
    </button>
  )
}

export function FeedbackDialog({ onClose }: { onClose: () => void }) {
  const { links, live, version } = useSessionState()
  const [kind, setKind] = useState<FeedbackKind>(draft.kind)
  const [message, setMessage] = useState(draft.message)
  const [withPart, setWithPart] = useState(false)
  const [way, setWay] = useState<'github' | 'anonymous'>('github')
  const anonymous = way === 'anonymous' && links?.anonymous_url ? links.anonymous_url : null
  const feedback: Feedback = { kind, message: message.trim(), version: links?.version ?? version, recipe: withPart && !anonymous ? live : null }
  const github = links ? githubAddress(links.github_url, feedback) : null
  const address = anonymous ? anonymousAddress(anonymous, feedback) : github?.address
  const part = feedback.recipe ? JSON.stringify(feedback.recipe) : null
  const copyPart = !anonymous && Boolean(part && github?.recipeLeftOut)
  const copyMessage = !anonymous && Boolean(github?.messageLeftOut)
  useEffect(() => {
    draft = { kind, message }
  }, [kind, message])

  return (
    <Dialog title={t('feedback')} onClose={onClose}>
      <p>
        {t('feedback.intro')}
        {!anonymous && ` ${t('feedback.github')}`}
      </p>
      <fieldset className="choices">
        <legend>{t('feedback.about')}</legend>
        {KINDS.map(({ id, label }) => (
          <label key={id}>
            <input type="radio" name="kind" checked={kind === id} onChange={() => setKind(id)} /> {t(label)}
          </label>
        ))}
      </fieldset>
      <label className="stacked">
        {t('feedback.message')}
        <textarea rows={3} dir={message ? 'auto' : undefined} maxLength={MAX_MESSAGE} value={message} onChange={(event) => setMessage(event.target.value)} />
        <span className="muted small">
          {t('feedback.count', { count: message.length, all: MAX_MESSAGE })}
        </span>
      </label>
      {links?.anonymous_url && (
        <fieldset className="choices">
          <legend>{t('feedback.how')}</legend>
          <label>
            <input type="radio" name="way" checked={way === 'github'} onChange={() => setWay('github')} /> {t('feedback.onGithub')}
          </label>
          <label>
            <input type="radio" name="way" checked={way === 'anonymous'} onChange={() => setWay('anonymous')} /> {t('feedback.anonymous')}
          </label>
        </fieldset>
      )}
      {!anonymous && (
        <>
          <label className="check">
            <input type="checkbox" checked={withPart} onChange={(event) => setWithPart(event.target.checked)} /> {t('feedback.addPart')}
          </label>
          <p className="banner">
            <Icon name="warning" size={16} />
            <span>
              <strong>{t('feedback.public')}</strong> {t('feedback.publicText')}
            </span>
          </p>
        </>
      )}
      <h3>{t('feedback.filled')}</h3>
      <dl className="preview" data-testid="preview">
        <div>
          <dt>{t('feedback.type')}</dt>
          <dd>{t(KINDS.find((other) => other.id === kind)!.label)}</dd>
        </div>
        <div>
          <dt>{t('feedback.messageShort')}</dt>
          <dd dir={direction(feedback.message)}>{feedback.message || <span className="muted">{t('feedback.empty')}</span>}</dd>
        </div>
        <div>
          <dt>{t('feedback.version')}</dt>
          <dd>{feedback.version}</dd>
        </div>
        {part && (
          <div>
            <dt>{t('feedback.part')}</dt>
            <dd>
              <code dir="ltr">{part}</code>
            </dd>
          </div>
        )}
      </dl>
      {copyMessage && (
        <p className="banner">
          <Icon name="question" size={16} />
          <span>
            {t('feedback.longText')} <CopyButton text={feedback.message} label={t('feedback.copyText')} />
          </span>
        </p>
      )}
      {copyPart && (
        <p className="banner">
          <Icon name="question" size={16} />
          <span>
            {t('feedback.longPart')} <CopyButton text={part!} label={t('feedback.copyPart')} />
          </span>
        </p>
      )}
      <p className="buttons end">
        <button type="button" onClick={onClose}>
          {t('cancel')}
        </button>
        {address && feedback.message ? (
          <a className="button main" href={address} target="_blank" rel="noreferrer noopener" onClick={onClose}>
            {anonymous ? t('feedback.openAnonymous') : t('feedback.openGithub')}
          </a>
        ) : (
          <button type="button" className="main" disabled>
            {links ? t('feedback.writeFirst') : t('feedback.unavailable')}
          </button>
        )}
      </p>
    </Dialog>
  )
}

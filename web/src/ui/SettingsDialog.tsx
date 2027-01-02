import { useEffect, useState } from 'react'
import { api, type KeyProvider } from '../api/client.ts'
import type { AppSettings, ProviderStatus, SettingsView } from '../api/schema.ts'
import { en } from '../i18n/en.ts'
import { LANGUAGES, useLanguage, type Language } from '../i18n/language.ts'
import { say, t, type PlainKey } from '../i18n/text.ts'
import { useSession, useSessionState } from '../state/context.ts'
import { Dialog } from './dialog.tsx'
import { Explained } from './explain.tsx'
import { Icon } from './icons.tsx'
import { NumberInput } from './number.tsx'
import { Badge } from './status.tsx'

const PROVIDERS: { id: AppSettings['provider']; name: PlainKey; text: PlainKey }[] = [
  { id: 'none', name: 'ai.none', text: 'ai.noneText' },
  { id: 'ollama', name: 'ai.ollama', text: 'ai.ollamaText' },
  { id: 'anthropic', name: 'ai.claude', text: 'ai.claudeText' },
  { id: 'openai_compatible', name: 'ai.other', text: 'ai.otherText' },
]

const message = (error: unknown) => (error instanceof Error ? error.message : en['error.again'])

interface NumberFieldProps {
  label: string
  value: number
  min: number
  max: number
  unit?: string
  onValue: (value: number) => void
}

function NumberField({ label, value, min, max, unit, onValue }: NumberFieldProps) {
  return (
    <label className="number">
      <span>
        {label}
      </span>
      <span dir={unit === 'mm' || unit === '°' ? 'ltr' : undefined}>
        <NumberInput value={value} min={min} max={max} onValue={(next) => onValue(next ?? NaN)} /> {unit}
      </span>
    </label>
  )
}

/** May stay empty. Then the price is unknown. */
function PriceField({ label, value, onValue }: { label: string; value: number | null; onValue: (value: number | null) => void }) {
  return (
    <label className="number">
      <span>{label}</span>
      <span>
        <NumberInput value={value} min={0} max={10000} optional onValue={onValue} /> {t('ai.perMillion')}
      </span>
    </label>
  )
}

export function SettingsDialog({ onClose }: { onClose: () => void }) {
  const { settings } = useSessionState()
  if (!settings)
    return (
      <Dialog title={t('settings')} onClose={onClose}>
        <p>{t('settings.lost')}</p>
      </Dialog>
    )
  return <Form start={settings} onClose={onClose} />
}

/** The part of an address that decides who receives a key. */
function site(address: string): string {
  try {
    return new URL(address).origin
  } catch {
    return ''
  }
}

/** Each language in its own words. It changes at once, because the rest is hard to read in a wrong one. */
function LanguageChoice({ onProblem }: { onProblem: (problem: string) => void }) {
  const session = useSession()
  const now = useLanguage()
  const choose = (language: Language) => void session.chooseLanguage(language).catch((problem: unknown) => onProblem(message(problem)))
  return (
    <fieldset className="choices languages">
      <legend>{t('language')}</legend>
      {LANGUAGES.map(({ id, name }) => (
        <label key={id}>
          <input type="radio" name="language" checked={now === id} onChange={() => choose(id)} /> <span lang={id}>{name}</span>
        </label>
      ))}
      <p className="muted small">{t('language.note')}</p>
    </fieldset>
  )
}

/** What the user has not touched follows the newest settings. */
function follow<T>(draft: T, known: T, next: T): T {
  if (JSON.stringify(draft) === JSON.stringify(known)) return next
  if (draft === null || typeof draft !== 'object' || Array.isArray(draft)) return draft
  const [before, after] = [known, next] as Record<string, unknown>[]
  return Object.fromEntries(Object.entries(draft).map(([name, value]) => [name, follow<unknown>(value, before![name], after![name])])) as T
}

const ownSettings = ({ provider, model, base_url, ask_above_usd, price_input_usd, price_output_usd, checks, language }: SettingsView): AppSettings => ({
  provider, model, base_url, ask_above_usd, price_input_usd, price_output_usd, checks, language,
})

function Form({ start, onClose }: { start: SettingsView; onClose: () => void }) {
  const session = useSession()
  const [draft, setDraft] = useState(() => ownSettings(start))
  const [known, setKnown] = useState(start)
  const other = start.other_key_address
  const [hasKey, setHasKey] = useState(() => (other ? { ...start.has_key, openai_compatible: true } : start.has_key))
  const [keyFor, setKeyFor] = useState(other ?? start.base_url)
  const [key, setKey] = useState('')
  const [status, setStatus] = useState<ProviderStatus | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // The newest settings are read when this dialog opens, because another window may have changed them.
  if (start !== known) {
    const next = follow(draft, ownSettings(known), ownSettings(start))
    setKnown(start)
    setDraft(next)
    // A key that is being typed belongs to the service that was on the page. It must not go to another one.
    if (next.provider !== draft.provider || next.base_url !== draft.base_url) setKey('')
    setHasKey(other ? { ...start.has_key, openai_compatible: true } : start.has_key)
    setKeyFor(other ?? start.base_url)
  }
  const { provider } = draft
  const paid = provider === 'anthropic' || provider === 'openai_compatible'
  // A key belongs to one address. For another one it is not used, so it does not count as stored.
  const moved = provider === 'openai_compatible' && site(draft.base_url) !== site(keyFor)
  const keyIsStored = hasKey[provider] && !moved
  const { checks } = draft
  const { printer } = checks

  const setPrinter = (change: Partial<typeof printer>) => setDraft({ ...draft, checks: { ...checks, printer: { ...printer, ...change } } })

  // The status belongs to the stored settings, so it is only asked for when nothing was changed.
  useEffect(() => {
    if (start.provider === 'none') return
    let old = false
    api.provider().then(
      (found) => !old && setStatus(found),
      () => undefined,
    )
    return () => {
      old = true
    }
  }, [start])

  const store = async () => {
    if (paid && key.trim()) {
      await api.saveKey(provider as KeyProvider, key.trim(), provider === 'openai_compatible' ? draft.base_url : '')
      setKey('')
      setHasKey({ ...hasKey, [provider]: true })
      if (provider === 'openai_compatible') setKeyFor(draft.base_url)
    }
    // The language is saved as soon as it is chosen, so this form may hold an older one.
    await session.saveSettings({ ...draft, language: session.getState().settings?.language ?? null })
    await session.refreshSettings()
  }

  const run = async (work: () => Promise<void>) => {
    setBusy(true)
    setError(null)
    try {
      await work()
    } catch (problem) {
      setError(message(problem))
    }
    setBusy(false)
  }

  const test = () =>
    run(async () => {
      setStatus(null)
      await store()
      const found = await api.provider()
      setStatus(found)
    })

  return (
    <Dialog title={t('settings')} onClose={onClose}>
      <form
        onSubmit={(event) => {
          event.preventDefault()
          void run(async () => {
            await store()
            onClose()
          })
        }}
      >
        <LanguageChoice onProblem={setError} />

        <fieldset className="choices tall">
          <legend>{t('ai')}</legend>
          {PROVIDERS.map(({ id, name, text }) => (
            <label key={id}>
              <input
                type="radio"
                name="provider"
                checked={provider === id}
                onChange={() => {
                  setDraft({ ...draft, provider: id, model: id === start.provider ? start.model : '' })
                  setStatus(null)
                  setKey('')
                }}
              />
              <span>
                <strong>{t(name)}</strong>
                <br />
                {t(text)}
              </span>
            </label>
          ))}
        </fieldset>

        {provider !== 'none' && (
          <div className="settings-group">
            {provider === 'openai_compatible' && (
              <label className="stacked">
                {t('ai.address')}
                <input type="url" dir="ltr" required value={draft.base_url} placeholder="https://example.com/v1" onChange={(event) => setDraft({ ...draft, base_url: event.target.value })} />
              </label>
            )}
            {paid && (
              <div className="stacked">
                <label htmlFor="key">{t('ai.key')}</label>
                <span className="inline">
                  <input
                    id="key"
                    type="password"
                    dir={key ? 'ltr' : undefined}
                    autoComplete="off"
                    spellCheck={false}
                    minLength={8}
                    value={key}
                    placeholder={keyIsStored ? t('ai.keyStored') : ''}
                    onChange={(event) => setKey(event.target.value)}
                  />
                  {hasKey[provider] && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        void run(async () => {
                          await api.deleteKey(provider as KeyProvider)
                          setHasKey({ ...hasKey, [provider]: false })
                          setStatus(null)
                          await session.refreshSettings()
                        })
                      }
                    >
                      {t('ai.keyDelete')}
                    </button>
                  )}
                </span>
                {moved && hasKey[provider] && <span className="small">{t('ai.keyMoved', { address: { code: site(keyFor) } })}</span>}
                <span className="muted small">{t('ai.keyNote')}</span>
              </div>
            )}
            <label className="stacked">
              {t('ai.model')}
              <input list="models" dir={draft.model ? 'ltr' : undefined} value={draft.model} maxLength={200} placeholder={t('ai.modelEmpty')} onChange={(event) => setDraft({ ...draft, model: event.target.value })} />
              <datalist id="models">
                {status?.models.map((name) => (
                  <option key={name} value={name} />
                ))}
              </datalist>
            </label>
            {paid && (
              <NumberField label={t('ai.askAbove')} unit={t('ai.dollars')} value={draft.ask_above_usd} min={0} max={100} onValue={(ask_above_usd) => setDraft({ ...draft, ask_above_usd })} />
            )}
            {provider === 'openai_compatible' && (
              <details>
                <summary>{t('ai.noPrice')}</summary>
                <p className="muted small">{t('ai.noPriceText')}</p>
                <PriceField label={t('ai.priceIn')} value={draft.price_input_usd} onValue={(price_input_usd) => setDraft({ ...draft, price_input_usd })} />
                <PriceField label={t('ai.priceOut')} value={draft.price_output_usd} onValue={(price_output_usd) => setDraft({ ...draft, price_output_usd })} />
              </details>
            )}
            <p className="buttons">
              <button type="button" disabled={busy} onClick={(event) => event.currentTarget.form?.reportValidity() && void test()}>
                {t('ai.test')}
              </button>
              {status && (
                <span role="status">
                  <Badge tone={status.reachable ? 'good' : 'bad'} /> {status.reachable ? t('ai.works') : t('ai.worksNot')} {say(status.message)}
                </span>
              )}
            </p>
          </div>
        )}

        <fieldset className="settings-group pairs">
          <legend>{t('printer')}</legend>
          <NumberField label={t('printer.x')} unit="mm" value={printer.bed_mm[0]} min={20} max={2000} onValue={(v) => setPrinter({ bed_mm: [v, printer.bed_mm[1], printer.bed_mm[2]] })} />
          <NumberField label={t('printer.y')} unit="mm" value={printer.bed_mm[1]} min={20} max={2000} onValue={(v) => setPrinter({ bed_mm: [printer.bed_mm[0], v, printer.bed_mm[2]] })} />
          <NumberField label={t('printer.z')} unit="mm" value={printer.bed_mm[2]} min={20} max={2000} onValue={(v) => setPrinter({ bed_mm: [printer.bed_mm[0], printer.bed_mm[1], v] })} />
          <NumberField label={t('printer.nozzle')} unit="mm" value={printer.nozzle_mm} min={0.1} max={2} onValue={(nozzle_mm) => setPrinter({ nozzle_mm })} />
          <NumberField label={t('printer.wall')} unit="mm" value={printer.min_wall_mm} min={0.1} max={20} onValue={(min_wall_mm) => setPrinter({ min_wall_mm })} />
          <NumberField label={t('printer.overhang')} unit="°" value={printer.overhang_deg} min={20} max={80} onValue={(overhang_deg) => setPrinter({ overhang_deg })} />
          <NumberField label={t('printer.hole')} unit="mm" value={printer.unsupported_hole_mm} min={0} max={50} onValue={(unsupported_hole_mm) => setPrinter({ unsupported_hole_mm })} />
          <NumberField label={t('printer.bridge')} unit="mm" value={printer.bridge_mm} min={0} max={100} onValue={(bridge_mm) => setPrinter({ bridge_mm })} />
        </fieldset>

        <fieldset className="settings-group pairs">
          <legend>{t('factor')}</legend>
          <p className="muted">
            <Explained text={t('factor.text')} />
          </p>
          <NumberField label={t('factor.plastic')} value={checks.safety_factor_plastic} min={1} max={20} onValue={(v) => setDraft({ ...draft, checks: { ...checks, safety_factor_plastic: v } })} />
          <NumberField label={t('factor.metal')} value={checks.safety_factor_metal} min={1} max={20} onValue={(v) => setDraft({ ...draft, checks: { ...checks, safety_factor_metal: v } })} />
        </fieldset>

        {error && (
          <p className="banner bad" role="alert">
            <Icon name="warning" size={16} /> <span>{say(error)}</span>
          </p>
        )}
        <p className="buttons end">
          <button type="button" onClick={onClose}>
            {t('cancel')}
          </button>
          <button type="submit" className="main" disabled={busy}>
            {t('save')}
          </button>
        </p>
      </form>
    </Dialog>
  )
}

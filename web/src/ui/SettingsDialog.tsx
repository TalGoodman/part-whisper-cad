import { useEffect, useState } from 'react'
import { api, type KeyProvider } from '../api/client.ts'
import type { AppSettings, ProviderStatus, SettingsView } from '../api/schema.ts'
import { useSession, useSessionState } from '../state/context.ts'
import { Dialog } from './dialog.tsx'
import { Explained } from './explain.tsx'
import { Icon } from './icons.tsx'
import { Badge } from './status.tsx'

const PROVIDERS: { id: AppSettings['provider']; name: string; text: string }[] = [
  { id: 'none', name: 'No AI', text: 'Examples, sliders, checks and exports work without it.' },
  { id: 'ollama', name: 'On this computer, with Ollama', text: 'Free, and your descriptions stay here. Good with usual parts such as brackets, boxes and hooks, but often wrong with unusual ones. Needs the free program Ollama and a good graphics card.' },
  { id: 'anthropic', name: 'Claude, with your own key', text: 'Much better with unusual parts. Anthropic charges you for every message, and your descriptions are sent to Anthropic.' },
  { id: 'openai_compatible', name: 'Another service, with your own key', text: 'Any service with an OpenAI-compatible address. Your descriptions are sent to that service.' },
]

const message = (error: unknown) => (error instanceof Error ? error.message : 'This did not work. Please try again.')

interface NumberFieldProps {
  label: string
  value: number
  min: number
  max: number
  step: number
  unit?: string
  onValue: (value: number) => void
}

function NumberField({ label, value, min, max, step, unit, onValue }: NumberFieldProps) {
  return (
    <label className="number">
      <span>
        {label}
      </span>
      <span>
        <input type="number" required min={min} max={max} step={step} value={Number.isNaN(value) ? '' : value} onChange={(event) => onValue(event.target.valueAsNumber)} /> {unit}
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
        <input type="number" min={0} max={10000} step="any" value={value ?? ''} onChange={(event) => onValue(Number.isNaN(event.target.valueAsNumber) ? null : event.target.valueAsNumber)} /> US dollars per million tokens
      </span>
    </label>
  )
}

export function SettingsDialog({ onClose }: { onClose: () => void }) {
  const { settings } = useSessionState()
  if (!settings)
    return (
      <Dialog title="Settings" onClose={onClose}>
        <p>The settings can’t be read right now. Check that PartWhisper is still running.</p>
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

function Form({ start, onClose }: { start: SettingsView; onClose: () => void }) {
  const session = useSession()
  const [draft, setDraft] = useState<AppSettings>(() => ({
    provider: start.provider,
    model: start.model,
    base_url: start.base_url,
    ask_above_usd: start.ask_above_usd,
    price_input_usd: start.price_input_usd,
    price_output_usd: start.price_output_usd,
    checks: start.checks,
  }))
  const other = start.other_key_address
  const [hasKey, setHasKey] = useState(() => (other ? { ...start.has_key, openai_compatible: true } : start.has_key))
  const [keyFor, setKeyFor] = useState(other ?? start.base_url)
  const [key, setKey] = useState('')
  const [status, setStatus] = useState<ProviderStatus | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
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
    await session.saveSettings(draft)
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
    <Dialog title="Settings" onClose={onClose}>
      <form
        onSubmit={(event) => {
          event.preventDefault()
          void run(async () => {
            await store()
            onClose()
          })
        }}
      >
        <fieldset className="choices tall">
          <legend>AI for the chat</legend>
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
                <strong>{name}</strong>
                <br />
                {text}
              </span>
            </label>
          ))}
        </fieldset>

        {provider !== 'none' && (
          <div className="settings-group">
            {provider === 'openai_compatible' && (
              <label className="stacked">
                Address
                <input type="url" required value={draft.base_url} placeholder="https://example.com/v1" onChange={(event) => setDraft({ ...draft, base_url: event.target.value })} />
              </label>
            )}
            {paid && (
              <div className="stacked">
                <label htmlFor="key">Key</label>
                <span className="inline">
                  <input
                    id="key"
                    type="password"
                    autoComplete="off"
                    spellCheck={false}
                    minLength={8}
                    value={key}
                    placeholder={keyIsStored ? 'A key is stored. Type a new one to replace it.' : ''}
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
                      Delete key
                    </button>
                  )}
                </span>
                {moved && hasKey[provider] && <span className="small">The stored key belongs to {site(keyFor)} and is not sent to this address. Enter the key for this one.</span>}
                <span className="muted small">It is kept in the password store of this computer, never in the browser, and is not shown again.</span>
              </div>
            )}
            <label className="stacked">
              Model
              <input list="models" value={draft.model} maxLength={200} placeholder="Leave empty for the recommended one" onChange={(event) => setDraft({ ...draft, model: event.target.value })} />
              <datalist id="models">
                {status?.models.map((name) => (
                  <option key={name} value={name} />
                ))}
              </datalist>
            </label>
            {paid && (
              <NumberField label="Ask me before a message that costs more than" unit="US dollars" value={draft.ask_above_usd} min={0} max={100} step={0.01} onValue={(ask_above_usd) => setDraft({ ...draft, ask_above_usd })} />
            )}
            {provider === 'openai_compatible' && (
              <details>
                <summary>PartWhisper does not know the price of my model</summary>
                <p className="muted small">Enter both prices, so that the app can estimate the cost. Without them it asks before every message.</p>
                <PriceField label="Price for input" value={draft.price_input_usd} onValue={(price_input_usd) => setDraft({ ...draft, price_input_usd })} />
                <PriceField label="Price for output" value={draft.price_output_usd} onValue={(price_output_usd) => setDraft({ ...draft, price_output_usd })} />
              </details>
            )}
            <p className="buttons">
              <button type="button" disabled={busy} onClick={() => void test()}>
                Save and test
              </button>
              {status && (
                <span role="status">
                  <Badge tone={status.reachable ? 'good' : 'bad'} /> {status.reachable ? 'Works.' : 'Does not work yet.'} {status.message}
                </span>
              )}
            </p>
          </div>
        )}

        <fieldset className="settings-group pairs">
          <legend>3D printer</legend>
          <NumberField label="Print area, left to right" unit="mm" value={printer.bed_mm[0]} min={20} max={2000} step={1} onValue={(v) => setPrinter({ bed_mm: [v, printer.bed_mm[1], printer.bed_mm[2]] })} />
          <NumberField label="Print area, front to back" unit="mm" value={printer.bed_mm[1]} min={20} max={2000} step={1} onValue={(v) => setPrinter({ bed_mm: [printer.bed_mm[0], v, printer.bed_mm[2]] })} />
          <NumberField label="Print area, height" unit="mm" value={printer.bed_mm[2]} min={20} max={2000} step={1} onValue={(v) => setPrinter({ bed_mm: [printer.bed_mm[0], printer.bed_mm[1], v] })} />
          <NumberField label="Nozzle" unit="mm" value={printer.nozzle_mm} min={0.1} max={2} step={0.05} onValue={(nozzle_mm) => setPrinter({ nozzle_mm })} />
          <NumberField label="Thinnest wall" unit="mm" value={printer.min_wall_mm} min={0.1} max={20} step={0.1} onValue={(min_wall_mm) => setPrinter({ min_wall_mm })} />
          <NumberField label="Overhang limit" unit="°" value={printer.overhang_deg} min={20} max={80} step={1} onValue={(overhang_deg) => setPrinter({ overhang_deg })} />
          <NumberField label="Largest hole without supports" unit="mm" value={printer.unsupported_hole_mm} min={0} max={50} step={0.5} onValue={(unsupported_hole_mm) => setPrinter({ unsupported_hole_mm })} />
          <NumberField label="Longest bridge" unit="mm" value={printer.bridge_mm} min={0} max={100} step={1} onValue={(bridge_mm) => setPrinter({ bridge_mm })} />
        </fieldset>

        <fieldset className="settings-group pairs">
          <legend>Safety factor</legend>
          <p className="muted">
            <Explained text="The safety factor says how many times more the part should be able to carry, by calculation. A lower number lets weaker parts pass." />
          </p>
          <NumberField label="Printed plastic (usual: 3)" value={checks.safety_factor_plastic} min={1} max={20} step={0.1} onValue={(v) => setDraft({ ...draft, checks: { ...checks, safety_factor_plastic: v } })} />
          <NumberField label="Metal (usual: 2)" value={checks.safety_factor_metal} min={1} max={20} step={0.1} onValue={(v) => setDraft({ ...draft, checks: { ...checks, safety_factor_metal: v } })} />
        </fieldset>

        {error && (
          <p className="banner bad" role="alert">
            <Icon name="warning" size={16} /> <span>{error}</span>
          </p>
        )}
        <p className="buttons end">
          <button type="button" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="main" disabled={busy}>
            Save
          </button>
        </p>
      </form>
    </Dialog>
  )
}

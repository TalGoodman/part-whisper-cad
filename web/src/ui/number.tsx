import { useLayoutEffect, useRef, useState } from 'react'
import { t } from '../i18n/text.ts'
import { fieldText, plain, readPlain } from '../units.ts'

interface Props {
  value: number | null
  min: number
  max: number
  /** May stay empty */
  optional?: boolean
  /** Null for an empty field, NaN for something that can't be used. The form can't be sent then. */
  onValue: (value: number | null) => void
}

/** A number with a comma or a point. The field of the browser follows the language of the browser instead. */
export function NumberInput({ value, min, max, optional = false, onValue }: Props) {
  const [typed, setTyped] = useState<string | null>(null)
  const field = useRef<HTMLInputElement>(null)
  const text = typed ?? (value === null || Number.isNaN(value) ? '' : fieldText(String(value)))

  const read = (written: string): { value: number | null; problem: string } => {
    if (!written.trim()) return { value: null, problem: optional ? '' : t('slider.noNumber') }
    const number = readPlain(written)
    if (number === null) return { value: NaN, problem: t('slider.noNumber') }
    if (typeof number !== 'number') return { value: NaN, problem: t('slider.unclear', { ...number }) }
    return number < min || number > max ? { value: NaN, problem: t('slider.range', { min: { size: plain(min) }, max: { size: plain(max) } }) } : { value: number, problem: '' }
  }
  const { problem } = read(text)
  // The browser shows this beside the field and does not send the form.
  useLayoutEffect(() => field.current?.setCustomValidity(problem), [problem])

  return (
    <input
      ref={field}
      type="text"
      inputMode="decimal"
      dir="ltr"
      size={7}
      autoComplete="off"
      aria-invalid={problem ? true : undefined}
      value={text}
      onChange={(event) => {
        setTyped(event.target.value)
        onValue(read(event.target.value).value)
      }}
      onBlur={() => !problem && setTyped(null)}
    />
  )
}

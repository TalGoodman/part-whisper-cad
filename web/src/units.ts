import type { Parameter } from './api/schema.ts'

export type DisplayUnit = 'mm' | 'in'
const MM_PER_INCH = 25.4

/** At most `digits` decimals, without zeros at the end. */
export const plain = (value: number, digits = 2): string => {
  const text = Number(value.toFixed(digits)).toString()
  return text === '-0' ? '0' : text
}

/** A safety factor, rounded down, so that 2.97 never reads as 3.0. */
export const factorText = (value: number): string => (Math.floor(value * 10 + 1e-6) / 10).toFixed(1)

/** A measured number with its unit. A very small one is not zero: "under 0.01 mm". */
export const amountText = (value: number, digits: number, unit: string): string => {
  const smallest = 10 ** -digits
  return value > 0 && value < smallest ? `under ${smallest} ${unit}` : `${plain(value, digits)} ${unit}`
}

export const lengthText = (mm: number, unit: DisplayUnit): string =>
  unit === 'in' ? amountText(mm / MM_PER_INCH, 3, 'in') : amountText(mm, 2, 'mm')

/** The number a user sees and types, without its unit. */
export const shownNumber = (value: number, parameter: Pick<Parameter, 'unit'>, unit: DisplayUnit): string =>
  parameter.unit === 'mm' && unit === 'in' ? plain(value / MM_PER_INCH, 3) : plain(value)

export const unitName = (parameter: Pick<Parameter, 'unit'>, unit: DisplayUnit): string =>
  parameter.unit === 'mm' ? unit : parameter.unit === 'deg' ? '°' : ''

export const valueText = (value: number, parameter: Pick<Parameter, 'unit'>, unit: DisplayUnit): string => {
  const name = unitName(parameter, unit)
  return `${shownNumber(value, parameter, unit)}${name === '°' ? '°' : name ? ` ${name}` : ''}`
}

/** Reads what a user typed: "2,5", "60 mm", "1 in" or '1"'. Returns null when it is not a number. */
export function readNumber(text: string, parameter: Pick<Parameter, 'unit'>, unit: DisplayUnit): number | null {
  const match = /^\s*([+-]?(?:\d+[.,]?\d*|[.,]\d+))\s*(mm|in|inch|inches|"|°|deg)?\s*$/i.exec(text)
  if (!match) return null
  const value = Number(match[1]!.replace(',', '.'))
  if (!Number.isFinite(value)) return null
  if (parameter.unit !== 'mm') return value
  const typed = match[2]?.toLowerCase()
  const inches = typed ? typed.startsWith('in') || typed === '"' : unit === 'in'
  return inches ? value * MM_PER_INCH : value
}

/** The nearest allowed value: inside the range, on a step, or at one of the two ends. */
export function allowedValue(value: number, parameter: Parameter): number {
  const { min, max, step } = parameter
  if (value <= min) return min
  if (value >= max) return max
  const onStep = min + Math.round((value - min) / step) * step
  return Number(Math.min(max, onStep).toFixed(6))
}

/** What a user typed stays as it is, even between two steps of the slider, as long as it is possible. */
export function typedValue(value: number, { min, max, unit }: Parameter): number {
  const inside = Math.min(max, Math.max(min, value))
  return unit === 'count' ? Math.round(inside) : Number(inside.toFixed(4))
}

export const weightText = (grams: number): string =>
  grams >= 1000 ? `${plain(grams / 1000, 2)} kg` : `${plain(grams, grams < 10 ? 1 : 0)} g`

/** "60 x 50 x 60 mm" */
export const sizeText = (size: readonly number[], unit: DisplayUnit): string =>
  `${size.map((value) => lengthText(value, unit).replace(/ (mm|in)$/, '')).join(' x ')} ${unit}`

/** "1 Jan 2027, 14:05", in the time of this computer */
export const dateText = (iso: string): string =>
  new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })

import type { ChecksResult, RequirementRow } from '../api/schema.ts'
import type { PlainKey } from '../i18n/text.ts'
import { Icon } from './icons.tsx'

export type Tone = 'good' | 'warn' | 'bad' | 'unknown' | 'wait' | 'none'

const ICONS: Record<Tone, string> = {
  good: 'check',
  warn: 'warning',
  bad: 'cross',
  unknown: 'question',
  wait: 'wait',
  none: 'none',
}

/** A result is always an icon and a word. The color only supports it. */
export function Badge({ tone }: { tone: Tone }) {
  return (
    <span className={`badge ${tone}`}>
      <Icon name={ICONS[tone]} size={15} />
    </span>
  )
}

export const ROW_STATUS: Record<RequirementRow['status'], { tone: Tone; word: PlainKey }> = {
  met: { tone: 'good', word: 'row.met' },
  warning: { tone: 'warn', word: 'row.warning' },
  not_met: { tone: 'bad', word: 'row.notMet' },
  could_not_check: { tone: 'unknown', word: 'couldNotCheck' },
  checking: { tone: 'wait', word: 'checking' },
}

export const STRENGTH_TONE: Record<ChecksResult['stress']['verdict'], Tone> = {
  looks_ok: 'good',
  borderline: 'warn',
  likely_too_weak: 'bad',
  could_not_check: 'unknown',
  not_rated: 'none',
}

export const PRINT_TONE: Record<ChecksResult['printing']['status'], Tone> = {
  ok: 'good',
  warning: 'warn',
  not_possible: 'bad',
  could_not_check: 'unknown',
  not_printed: 'none',
}

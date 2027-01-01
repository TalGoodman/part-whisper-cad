/**
 * Colors of the 3D view. The stage is a cutting mat, in light and in dark mode. "paper" is the white
 * version for reports.
 */
export const LOOKS = {
  mat: {
    background: '#17493d',
    mat: '#1f5b4c',
    grid: '#37796a',
    gridStrong: '#5b9a8a',
    part: '#f0ede4',
    edge: '#20352f',
    line: '#e9f3ee',
    label: 'rgba(15, 52, 43, 0.86)',
    labelText: '#f4faf7',
    ghost: '#a9d4ff',
  },
  paper: {
    background: '#ffffff',
    mat: '#ffffff',
    grid: '#e4ebe8',
    gridStrong: '#c9d6d1',
    part: '#e9e6dd',
    edge: '#20352f',
    line: '#27433b',
    label: 'rgba(255, 255, 255, 0.92)',
    labelText: '#17302a',
    ghost: '#3f7fbf',
  },
} as const

export type LookName = keyof typeof LOOKS

/** Tape-measure yellow marks what the user points at, in the panel and in the 3D view. */
export const TAPE = '#ffc93c'
export const TAPE_TEXT = '#1c1a12'
export const OVERHANG = '#d5483f'
export const CUT = '#c98f3a'

/**
 * Low to high stress. Every step is darker than the one before, so the order is also visible without
 * seeing colors.
 */
export const STRESS_STEPS = ['#eef3e2', '#dbe6a8', '#f3d35c', '#f2a93f', '#e5743a', '#c8433f', '#952a4c', '#571943'] as const
export const LEFT_OUT = '#9aa7a3'

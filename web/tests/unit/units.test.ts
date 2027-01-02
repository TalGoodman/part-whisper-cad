import { describe, expect, it } from 'vitest'
import type { Parameter } from '../../src/api/schema.ts'
import { allowedValue, amountText, factorText, lengthText, plain, readNumber, shownNumber, typedValue, valueText, weightText } from '../../src/units.ts'

const mm = { unit: 'mm' as const }

describe('reading typed numbers', () => {
  it.each([
    ['60', 60],
    [' 2,5 ', 2.5],
    ['.5', 0.5],
    ['60 mm', 60],
    ['1 in', 25.4],
    ['2"', 50.8],
    ['-3', -3],
  ])('reads %s', (text, value) => expect(readNumber(text, mm, 'mm')).toBeCloseTo(value))

  it('takes plain numbers as inches when inches are shown', () => {
    expect(readNumber('2', mm, 'in')).toBeCloseTo(50.8)
    expect(readNumber('2 mm', mm, 'in')).toBe(2)
  })

  it('never changes counts and angles to inches', () => {
    expect(readNumber('4', { unit: 'count' }, 'in')).toBe(4)
    expect(readNumber('30°', { unit: 'deg' }, 'in')).toBe(30)
  })

  it.each(['', 'wide', '1e3', '5 + 5', '1.2.3', '10 m', 'NaN'])('refuses %s', (text) => expect(readNumber(text, mm, 'mm')).toBeNull())
})

describe('allowed values', () => {
  const parameter = { min: 3, max: 10.2, step: 0.5 } as Parameter
  it.each([
    [1, 3],
    [99, 10.2],
    [4.2, 4],
    [4.3, 4.5],
    [10.19, 10],
    [10.2, 10.2],
  ])('moves %d to %d', (from, to) => expect(allowedValue(from, parameter)).toBe(to))

  it('keeps a typed value between two steps', () => {
    const width = { min: 20, max: 120, step: 1, unit: 'mm' } as Parameter
    expect([70.4, 2.5 * 25.4, 10, 500].map((value) => typedValue(value, width))).toEqual([70.4, 63.5, 20, 120])
    expect(typedValue(3.4, { ...width, min: 1, unit: 'count' })).toBe(3)
  })

  it('does not call a small amount zero', () => {
    expect([lengthText(0.002, 'mm'), lengthText(0.02, 'in'), lengthText(0, 'mm'), amountText(0.03, 1, 'MPa')]).toEqual(['under 0.01 mm', 'under 0.001 in', '0 mm', 'under 0.1 MPa'])
  })

  it('gives no rounding noise', () => expect(allowedValue(0.3, { min: 0, max: 1, step: 0.1 } as Parameter)).toBe(0.3))
})

it('writes numbers the way people do', () => {
  expect(plain(2.5)).toBe('2.5')
  expect(plain(60)).toBe('60')
  expect(plain(-0.001)).toBe('0')
  expect(lengthText(25.4, 'in')).toBe('1 in')
  expect(shownNumber(50.8, mm, 'in')).toBe('2')
  expect(valueText(30, { unit: 'deg' }, 'mm')).toBe('30°')
  expect(valueText(4, { unit: 'count' }, 'mm')).toBe('4')
  expect(weightText(4.26)).toBe('4.3 g')
  expect(weightText(43.2)).toBe('43 g')
  expect(weightText(1234)).toBe('1.23 kg')
})

it('rounds a safety factor down', () => {
  expect([2.97, 3, 2.9999999, 0.04, 28.26].map(factorText)).toEqual(['2.9', '3.0', '3.0', '0.0', '28.2'])
})

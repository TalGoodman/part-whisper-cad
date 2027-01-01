import { describe, expect, it } from 'vitest'
import type { Parameter } from '../../src/api/schema.ts'
import { allowedValue, lengthText, plain, readNumber, shownNumber, valueText, weightText } from '../../src/units.ts'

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

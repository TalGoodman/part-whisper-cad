import { expect, it } from 'vitest'
import { explainable, GLOSSARY } from '../../src/glossary.ts'

const words = (text: string) => explainable(text).flatMap((piece) => (typeof piece === 'string' ? [] : [piece.word]))
const whole = (text: string) => explainable(text).map((piece) => (typeof piece === 'string' ? piece : piece.word)).join('')

it('explains the first mention of each word and keeps the text', () => {
  const text = 'The rib needs no supports. Ribs have a print direction, like every rib.'
  expect(words(text)).toEqual(['rib', 'supports', 'print direction'])
  expect(whole(text)).toBe(text)
})

it('takes short names only in capitals', () => {
  expect(words('Save a STEP file')).toEqual(['STEP'])
  expect(words('The next step')).toEqual([])
})

it('does not find words inside other words', () => expect(words('ribbon, overload, pre-load')).toEqual([]))

it('never promises strength', () => {
  for (const meaning of Object.values(GLOSSARY)) expect(meaning).not.toMatch(/\b(safe|certified|guaranteed)\b/i)
})

import { expect, it } from 'vitest'
import { anonymousAddress, githubAddress, MAX_ADDRESS } from '../../src/feedback.ts'
import { bracket } from './examples.ts'

const BASE = 'https://github.com/TalGoodman/part-whisper-cad/issues/new'

it('fills in the form with exactly the shown fields', () => {
  const { address } = githubAddress(BASE, { kind: 'problem', message: 'A & B\n"#1"', version: '0.1.0', recipe: null })
  const url = new URL(address)
  expect(url.origin + url.pathname).toBe(BASE)
  expect(Object.fromEntries(url.searchParams)).toEqual({ template: 'problem.yml', message: 'A & B\n"#1"', version: '0.1.0' })
  expect(url.hash).toBe('')
})

it('adds the part only when it is given, and leaves out one that is too long', () => {
  const recipe = { ...bracket(), parameters: bracket().parameters.slice(0, 1), features: [] }
  const short = githubAddress(BASE, { kind: 'idea', message: 'Hi', version: '1', recipe })
  expect(short.recipeLeftOut).toBe(false)
  expect(JSON.parse(new URL(short.address).searchParams.get('recipe')!)).toEqual(recipe)
  const long = githubAddress(BASE, { kind: 'idea', message: 'Hi', version: '1', recipe: { ...recipe, summary: 'x'.repeat(MAX_ADDRESS) } })
  expect(long.recipeLeftOut).toBe(true)
  expect(new URL(long.address).searchParams.has('recipe')).toBe(false)
})

it('leaves out a text that gets too long in an address, and says so', () => {
  for (const [letter, leftOut] of [['a', false], ['ש', true], ['字', true]] as const) {
    const { address, messageLeftOut, recipeLeftOut } = githubAddress(BASE, { kind: 'problem', message: letter.repeat(2000), version: '1', recipe: null })
    expect([messageLeftOut, recipeLeftOut]).toEqual([leftOut, false])
    expect(address.length).toBeLessThanOrEqual(MAX_ADDRESS)
    expect(new URL(address).searchParams.get('message')).toBe(leftOut ? '' : letter.repeat(2000))
  }
})

it('gives the anonymous page its text after the #, which browsers do not send', () => {
  const url = new URL(anonymousAddress('https://example.com/form', { kind: 'other', message: 'Secret words', version: '1', recipe: bracket() }))
  expect(url.search).toBe('')
  expect(Object.fromEntries(new URLSearchParams(url.hash.slice(1)))).toEqual({ type: 'other', message: 'Secret words', version: '1' })
})

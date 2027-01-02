import { expect, it } from 'vitest'
import { changedParameters, groups, keepNewerValues, partKey, withParameter } from '../../src/state/recipe.ts'
import { bracket, valueOf } from './examples.ts'

it('has one key for the same part, whatever its texts say', () => {
  const recipe = bracket()
  expect(partKey({ ...recipe, name: 'Other', summary: 'Other', assumptions: ['Other'] })).toBe(partKey(recipe))
  expect(partKey(withParameter(recipe, 'width', { value: 61 }))).not.toBe(partKey(recipe))
})

it('keeps what the user moved while the AI was writing', () => {
  const asked = bracket()
  const now = withParameter(asked, 'height', { value: 90, source: 'user' })
  const answer = withParameter(withParameter(asked, 'width', { value: 80 }), 'height', { value: 70 })
  const result = keepNewerValues(asked, now, answer)
  expect(valueOf(result, 'width')).toBe(80)
  expect(valueOf(result, 'height')).toBe(90)
  expect(result.parameters.find(({ id }) => id === 'height')?.source).toBe('user')
})

it('takes the answer when it no longer allows the moved value', () => {
  const asked = bracket()
  const now = withParameter(asked, 'height', { value: 90 })
  const answer = withParameter(asked, 'height', { value: 70, max: 80 })
  expect(valueOf(keepNewerValues(asked, now, answer), 'height')).toBe(70)
  const without = { ...asked, parameters: asked.parameters.filter(({ id }) => id !== 'height') }
  expect(keepNewerValues(asked, now, without)).toEqual(without)
})

it('lists changed and new parameters', () => {
  const before = bracket()
  const after = withParameter(before, 'width', { value: 99 })
  expect(changedParameters(before, after)).toEqual(['width'])
  expect(changedParameters({ ...before, parameters: before.parameters.slice(1) }, before)).toEqual([before.parameters[0]!.id])
})

it('groups sliders without losing one', () => {
  const recipe = bracket()
  expect(groups(recipe).flatMap(([, list]) => list).length).toBe(recipe.parameters.length)
})

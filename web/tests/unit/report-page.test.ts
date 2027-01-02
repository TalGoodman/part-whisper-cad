import { expect, it } from 'vitest'
import { build } from '../../mock/answers.ts'
import { reportPage } from '../../tools/report-page.ts'
import { bracket } from './examples.ts'

it('writes a page that text from a recipe can’t change', () => {
  const text = reportPage([{ id: 'a', name: 'A | <b>', description: '`x` [y](z)\n# no', recipe: bracket(), build: build(bracket()), checks: null }], () => true, false)
  expect(text).toContain('## A \\| \\<b\\>')
  expect(text).toContain('> \\`x\\` \\[y\\](z) # no')
  expect(text).toContain('a-front.webp')
  expect(text).toContain('Not checked')
})

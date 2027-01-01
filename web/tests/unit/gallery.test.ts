import { expect, it } from 'vitest'
import { readData } from '../../gallery/data.ts'

const part = { id: 'flange', name: 'Flange', description: 'A flange.', stl: 'parts/flange.stl' }

it('keeps good entries and links', () => {
  expect(readData({ parts: [part], repository: 'https://github.com/a/b' })).toEqual({ parts: [part], repository: 'https://github.com/a/b' })
})

it.each(['https://example.com/a.stl', '//example.com/a.stl', '/a.stl', '../a.stl', 'javascript:alert(1)', 'a.html'])('refuses the file %s', (stl) =>
  expect(readData({ parts: [{ ...part, stl }, part] }).parts).toEqual([part]),
)

it('takes only https links', () => expect(readData({ parts: [], feedback: 'javascript:alert(1)' })).toEqual({ parts: [] }))

it.each([null, [], {}, { parts: 5 }, { parts: [null, 3, {}] }])('survives broken data', (data) => expect(readData(data).parts).toEqual([]))

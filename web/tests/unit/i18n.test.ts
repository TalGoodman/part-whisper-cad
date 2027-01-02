import { afterEach, describe, expect, expectTypeOf, it, vi } from 'vitest'
import { learn, textsIn, translated } from '../../src/i18n/answers.ts'
import { arrowStep, browserLanguage, isRightToLeft, LANGUAGES, language, setLanguage, type Language } from '../../src/i18n/language.ts'
import { CATALOGS, direction, FORMS, local, pickForm, said, say, sayName, t, tell, unmarked, type Key } from '../../src/i18n/text.ts'
import { rememberTyped } from '../../src/i18n/typed.ts'
import { explainable, GLOSSARIES } from '../../src/glossary.ts'
import { dateText, fieldText, readNumber, readPlain } from '../../src/units.ts'

afterEach(() => setLanguage('en'))

const keys = Object.keys(CATALOGS.en) as Key[]
const others = ['de', 'he'] as const
const names = (text: string) => [...new Set([...text.matchAll(/\{(\w+)/g)].map((match) => match[1]))].sort()

describe('the catalogs', () => {
  it.each(others)('have every text in %s', (to) => {
    expect(Object.keys(CATALOGS[to]).sort()).toEqual([...keys].sort())
    expect(keys.filter((key) => !CATALOGS[to][key].trim())).toEqual([])
  })

  it.each(others)('use the same holes in %s as in English', (to) => {
    for (const key of keys) expect(names(CATALOGS[to][key]), key).toEqual(names(CATALOGS.en[key]))
  })

  it.each(['en', ...others] as const)('have every plural form in %s', (to) => {
    for (const key of keys)
      for (const [, name, forms] of CATALOGS[to][key].matchAll(/\{(\w+)#([^{}]*)\}/g)) expect(forms!.split('|'), `${key}, ${name}`).toHaveLength(FORMS[to])
  })

  it('have no broken holes', () => {
    for (const { id } of LANGUAGES) for (const key of keys) expect(CATALOGS[id][key].replaceAll(/\{\w+(?:#[^{}]*)?\}/g, ''), `${id} ${key}`).not.toMatch(/[{}]/)
  })

  it('are really translated', () => {
    // Names, units and words that are the same in both languages
    const same = keys.filter((key) => CATALOGS.de[key] === CATALOGS.en[key] && /[a-z]{4}/.test(CATALOGS.en[key]))
    expect(same.length).toBeLessThan(20)
    expect(keys.filter((key) => /[a-z]{4}/.test(CATALOGS.en[key]) && !/[\u05d0-\u05ea]/.test(CATALOGS.he[key])).length).toBeLessThan(20)
  })

  it('never promise that a part is safe', () => {
    for (const key of keys) {
      expect(CATALOGS.de[key], key).not.toMatch(/\b(?:sicher(?:es|er|e|en)?|garantiert|unbedenklich)\b/i)
      expect(CATALOGS.he[key], key).not.toMatch(/(?:^|[^\p{L}])(?:בטוח|בטוחה|מובטח|מובטחת)(?![\p{L}])/u)
    }
  })

  it('address the reader the same way everywhere', () => {
    for (const key of keys) expect(CATALOGS.de[key], key).not.toMatch(/\b(?:du|dein|deine|dir|dich)\b/i)
  })

  it('make the compiler ask for every value', () => {
    expectTypeOf(t<'note.moved'>).parameter(1).toHaveProperty('name')
  })
})

it('a part that is called like a button keeps its name', async () => {
  await learn({ name: 'Save' }, async (_, texts) => texts, 'de')
  await learn({ name: 'Wall bracket' }, async () => ['Wandhalter'], 'de')
  setLanguage('de')
  expect([say('Save'), sayName('Save'), sayName('Wall bracket')]).toEqual(['Speichern', 'Save', 'Wandhalter'])
  expect(tell(said('save.done', { name: { name: 'Save' } }))).toContain('Save')
})

describe('plural forms', () => {
  it.each([
    ['en', 1, '1 character left'],
    ['en', 2, '2 characters left'],
    ['de', 1, 'Noch 1 Zeichen'],
    ['he', 1, 'נותר תו אחד'],
    ['he', 2, 'נותרו שני תווים'],
  ] as const)('of the letters that are left in %s: %i', (to, count, text) => {
    setLanguage(to)
    expect(unmarked(t('chat.left', { count }))).toBe(text)
  })

  it.each([
    ['en', 1, '1 version tried, 1 passed the checks.'],
    ['en', 5, '5 versions tried, 1 passed the checks.'],
    ['he', 1, 'נוסתה גרסה אחת, אחת עברה את הבדיקות.'],
    ['he', 2, 'נוסו שתי גרסאות, אחת עברה את הבדיקות.'],
    ['he', 5, 'נוסו 5 גרסאות, אחת עברה את הבדיקות.'],
  ] as const)('in %s for %d', (to, tried, text) => {
    setLanguage(to)
    expect(t('lighter.tried', { tried, passed: 1 })).toBe(text)
  })

  it('use the many form for nothing', () => {
    expect(pickForm(['one', 'many'], 0)).toBe('many')
    expect(pickForm(['one', 'two', 'many'], 0)).toBe('many')
  })
})

describe('sizes inside sentences', () => {
  it('follow the language', () => {
    expect(local('4.5 mm', 'en')).toBe('4.5 mm')
    const german = (size: string) => unmarked(local(size, 'de'))
    expect(german('4.5 mm')).toBe('4,5 mm')
    expect(german('60 x 50.5 x 60 mm')).toBe('60 x 50,5 x 60 mm')
    expect(german('under 0.01 mm')).toBe('unter 0,01 mm')
    expect(german('0.5 in')).toBe('0,5 Zoll')
    expect(german('25%')).toBe('25 %')
  })

  it.each(['-5 mm', '60 x 50 x 60 mm', '$0.06', '15%', '-4.4'])('keep %s from left to right in Hebrew', (size) => {
    expect(local(size, 'he')).toBe(`\u2066${size.replaceAll(' ', '\u00a0')}\u2069`)
  })

  it('stay on one line', () => {
    for (const to of others) expect(local('60 x 50 x 60 mm', to)).not.toContain(' ')
    expect(unmarked(local('4.5 mm', 'he'))).toBe('4.5 mm')
  })

  it('leave a plain number alone in Hebrew', () => expect(local('44', 'he')).toBe('44'))

  it('keep the words around it from moving into it', () => {
    setLanguage('he')
    const text = t('note.moved', { name: 'Width', before: { size: '60 mm' }, after: { size: '63 mm' } })
    expect(text).toContain('\u206660\u00a0mm\u2069')
    expect(text).toContain('\u2068Width\u2069')
  })

  it('remove marks that could turn the rest of a sentence around', () => {
    setLanguage('he')
    const text = t('note.moved', { name: 'a\u202eb\u2069c', before: 1, after: 2 })
    expect(text).toContain('\u2068abc\u2069')
  })
})

describe('the direction of a text that we did not write', () => {
  it.each([
    ['en', 'How is it fixed?', undefined],
    ['en', 'מדף לספרים', 'rtl'],
    ['de', 'How is it fixed?', undefined],
    ['he', 'How is it fixed?', 'ltr'],
    ['he', 'PLA נכנע לאט', undefined],
    ['he', '5', undefined],
  ] as const)('on a page in %s: %s', (to, text, side) => {
    setLanguage(to)
    expect(direction(text)).toBe(side)
  })
})

describe('kept texts', () => {
  it('are written in the language of the moment', () => {
    const note = JSON.parse(JSON.stringify(said('note.moved', { name: { say: 'Width' }, before: { size: '4.5 mm' }, after: { size: '5 mm' } })))
    expect(tell(note)).toBe('Width: 4.5 mm to 5 mm')
    expect(tell(note, 'de')).toContain('4,5\u00a0mm')
  })

  it('translate an English text of the page without the server', () => {
    const key = keys.find((name) => !CATALOGS.en[name].includes('{') && CATALOGS.en[name].length > 30)!
    expect(say(CATALOGS.en[key], 'he')).toBe(CATALOGS.he[key])
  })
})

describe('texts of the server', () => {
  const ask = () => vi.fn(async (to: Language, texts: string[]) => texts.map((text) => `${to}: ${text}`))

  it('are found in an answer, without lists of numbers and ids', () => {
    const answer = { id: 'wall', verdict: 'looks_ok', headline: 'Looks OK', rows: [{ id: 'x', asked: 'Holds 5 kg', got: '12' }], mesh: { name: 'no' }, warnings: ['One', 'Two'] }
    expect([...textsIn(answer)]).toEqual(['Looks OK', 'Holds 5 kg', 'One', 'Two'])
  })

  it('leave out what the user wrote', () => {
    const page = {
      chat: [
        { kind: 'user', text: 'My words' },
        { kind: 'user', text: 'Recorded words', recorded: true },
        { kind: 'user', text: 'Small, Large', labels: ['Small', 'Large'] },
        { kind: 'answer', text: 'An answer' },
      ],
      steps: [{ note: said('note.chat', { text: 'My words' }) }, { note: said('note.moved', { name: { say: 'Width' }, before: { size: '1 mm' }, after: { size: '2 mm' } }) }],
    }
    expect([...textsIn(page)]).toEqual(['Recorded words', 'Small', 'Large', 'An answer', 'Width'])
  })

  it('leave out a name that the user typed, but not the same name of an example', async () => {
    rememberTyped('Clamp')
    expect([...textsIn({ recipe: { name: 'Clamp' }, names: ['Clamp', 'Tray'] })]).toEqual(['Tray'])
    await learn({ name: 'Clamp', category: 'Workshop' }, async (_, texts) => texts.map((text) => `de: ${text}`), 'de')
    setLanguage('de')
    expect([sayName('Clamp'), say('Clamp')]).toEqual(['Clamp', 'de: Clamp'])
  })

  it('are asked for once', async () => {
    const asked = ask()
    await learn({ headline: 'Only once' }, asked, 'de')
    await learn({ headline: 'Only once', reason: 'And this' }, asked, 'de')
    expect(asked.mock.calls).toEqual([['de', ['Only once']], ['de', ['And this']]])
    expect(translated('Only once', 'de')).toBe('de: Only once')
  })

  it('are not asked for in English', async () => {
    const asked = ask()
    await learn({ headline: 'Nothing' }, asked, 'en')
    expect(asked).not.toHaveBeenCalled()
  })

  it('stay English when they can’t be fetched, and are asked for again', async () => {
    await learn({ headline: 'Lost' }, () => Promise.reject(new Error('gone')), 'he')
    expect(say('Lost', 'he')).toBe('Lost')
    await learn({ headline: 'Lost' }, ask(), 'he')
    expect(say('Lost', 'he')).toBe('he: Lost')
  })
})

describe('typed numbers', () => {
  it.each(['en', 'de', 'he'] as const)('read 4.5 and 4,5 as the same in %s', (to) => {
    setLanguage(to)
    expect([readPlain('4.5'), readPlain('4,5'), readPlain('-4,5'), readPlain('0,125'), readPlain('0.125')]).toEqual([4.5, 4.5, -4.5, 0.125, 0.125])
    expect([readPlain('1.234,5'), readPlain('1,234.5'), readPlain('1,234,567')]).toEqual([1234.5, 1234.5, 1234567])
    expect([readPlain('1.2.3'), readPlain('12,34.5'), readPlain('four'), readPlain('')]).toEqual([null, null, null, null])
  })

  it('ask when a number can mean two things', () => {
    expect(readPlain('1,250')).toEqual({ small: '1.25', large: '1250' })
    expect(readPlain('1.250')).toBe(1.25)
    setLanguage('de')
    expect(readPlain('1.250')).toEqual({ small: '1,25', large: '1250' })
    expect(readPlain('1,250')).toBe(1.25)
  })

  it('know the words for inches', () => {
    for (const text of ['2 Zoll', '2 אינץ׳', "2 אינץ'", '2 in']) expect(readNumber(text, { unit: 'mm' }, 'mm')).toBe(50.8)
  })

  it('are shown the way they are typed', () => {
    expect(fieldText('4.5')).toBe('4.5')
    setLanguage('de')
    expect(fieldText('4.5')).toBe('4,5')
    expect(readPlain(fieldText('4.125'))).toBe(4.125)
  })
})

it('writes dates in the language of the page', () => {
  const dates = LANGUAGES.map(({ id }) => {
    setLanguage(id)
    return dateText('2027-01-05T12:00:00Z')
  })
  expect(new Set(dates).size).toBe(3)
})

describe('the language', () => {
  it.each([
    [['de-AT', 'en'], 'de'],
    [['fr-FR', 'he-IL', 'de'], 'he'],
    [['iw'], 'he'],
    [['fr', 'es'], 'en'],
    [[], 'en'],
  ])('of a browser with %j is %s', (wanted, found) => expect(browserLanguage(wanted)).toBe(found))

  it('turns the arrow keys around in Hebrew', () => {
    expect([arrowStep('ArrowRight'), arrowStep('ArrowLeft'), arrowStep('Enter')]).toEqual([1, -1, 0])
    setLanguage('he')
    expect([language(), isRightToLeft(), arrowStep('ArrowRight'), arrowStep('ArrowLeft'), arrowStep('Enter')]).toEqual(['he', true, -1, 1, 0])
  })
})

describe('the explained words', () => {
  it('are the same ones in every language', () => {
    for (const to of others) expect(Object.keys(GLOSSARIES[to]).sort()).toEqual(Object.keys(GLOSSARIES.en).sort())
  })

  const words = (text: string, to: Language) => explainable(text, to).flatMap((piece) => (typeof piece === 'string' ? [] : [piece.word]))
  it('are found in German and Hebrew sentences', () => {
    expect(words('Kein Stützmaterial nötig. Die Druckrichtung zählt.', 'de').length).toBeGreaterThan(0)
    expect(words('אין צורך בתמיכות, והמילוי מלא.', 'he').length).toBeGreaterThan(0)
  })

  it('lose no letter of the text', () => {
    for (const to of ['en', ...others] as const)
      for (const key of keys) {
        const text = CATALOGS[to][key]
        expect(explainable(text, to).map((piece) => (typeof piece === 'string' ? piece : piece.word)).join('')).toBe(text)
      }
  })
})


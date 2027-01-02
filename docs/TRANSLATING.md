# Texts in other languages

PartWhisper speaks English, German and Hebrew. Recipes, results, saved parts and everything that code
compares stay English. A text is translated only when it is put on the page or into the report.

| Where a text is written | Its translations | What finds a missing one |
| --- | --- | --- |
| `web/src/` | `web/src/i18n/en.ts`, `de.ts`, `he.ts` | the type check |
| `src/part_whisper/` | `src/part_whisper/i18n/texts/*.txt` | `tests/i18n/` |
| technical words with an explanation | `web/src/glossary.ts` | the type check |

## How a text of the server gets to the page

1. The server answers in English, and the browser keeps the English answer.
2. `web/src/i18n/answers.ts` collects the texts of the answer that it does not know yet, and asks
   `POST /api/texts` for them once.
3. The page shows them with `say(text)`. What the catalog does not know stays as it is, because a user
   or an AI wrote it.

The report is made by the server, so `POST /api/report` gets the language too. CAD and print files
stay English.

## Add or change a text of the page

Add the key to `en.ts`, `de.ts` and `he.ts`, and use it with `t('the.key', { name: value })`.

- Write whole sentences. Never join two texts.
- `{name}` is a value. Write a size as `{ size: '4.5 mm' }`, a file or model name as
  `{ code: name }`, and a text of the server as `{ say: text }`.
- `{count#1 hole|# holes}` picks by number. Hebrew has three forms: one, two, more.
- A text that is kept, for example for the undo button, is stored with `said(...)` and shown with
  `tell(...)`. So it changes with the language.

## Add or change a text of the server

Change the sentence in the source, then its entry in `src/part_whisper/i18n/texts/`:

```
en: The thinnest wall is {wall}. At least {least} is wanted.
de: Die dünnste Wand misst {wall}. Gewünscht sind mindestens {least}.
he: הדופן הדקה ביותר היא {wall}. נדרשים לפחות {least}.
```

The top of `src/part_whisper/i18n/catalog.py` explains every kind of placeholder. To try a text:

```
uv run python -m part_whisper.i18n "The thinnest wall is 0.8 mm. At least 1.2 mm is wanted."
```

It prints the text in every language, and the pieces that are missing. A text that no user sees goes
into `tests/i18n/not_shown.txt`.

Put an entry below the right heading. `[about]` and `[assumption]` are for texts inside a recipe, and
`[sentence]` and `[headline]` for what PartWhisper says about a part. Anybody can write a part file, so a
text of a recipe that looks like a result is taken out (`src/part_whisper/server/opened.py`).

The search for one text, and for all texts of one request, has a budget. When it is used up, the rest
stays English.

## Add a language

1. `Language` and `PLURAL_FORMS` in `src/part_whisper/i18n/catalog.py`, and `_UNDER` and `_WORDS` in
   `engine.py`. Then `uv run python scripts/write_openapi.py` and `npm run types` in `web/`.
2. A line for the language in every entry of `texts/*.txt`. The catalog refuses to load until all are
   there.
3. `Language` and `LANGUAGES` in `web/src/i18n/language.ts`, a catalog next to `de.ts`, `FORMS`,
   `WORDS` and `CATALOGS` in `text.ts`, `LOCALES` in `units.ts`, and a glossary. The type check lists
   what is missing.
4. For a language from right to left: the two places that ask for `'he'` in `language.ts`, and `apart`
   in `text.ts`. The layout itself follows `dir` and needs nothing.
5. The list of languages in `web/tests/e2e/languages.spec.ts`, and new pictures. Look at each one.

## Words

- German uses the formal "Sie". Hebrew avoids male and female forms where it reads naturally.
- Words about strength must never become stronger than the English ones. "Looks OK" is "Sieht gut aus"
  and "נראה בסדר", never "sicher" or "בטוח".
- Makers' words: Stützmaterial, Füllung, Wandstärke, Druckbett; תמיכות, מילוי, עובי דופן, משטח הדפסה.
- In Hebrew, sizes and names such as `M4` stand between direction marks (U+2066 and U+2069), and a
  name from a user between U+2068 and U+2069. The placeholders do this on their own. Write the marks
  yourself only around a size that is fixed in the sentence.

import { Fragment, type ReactNode } from 'react'
import { pieces, type Key } from '../i18n/text.ts'

/** A text with parts of the page in its holes, for example a bold word in the middle. */
export function Rich<K extends Key>({ text, values }: { text: K; values: Parameters<typeof pieces<K>>[1] }) {
  return pieces(text, values).map((piece, i) => <Fragment key={i}>{piece as ReactNode}</Fragment>)
}

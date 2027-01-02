/**
 * A number that is being typed reaches the part when its field loses the focus. A keyboard shortcut
 * leaves the focus where it is, so it calls this first. Otherwise it would work with the old number.
 */
export function handOver(): void {
  const field = document.activeElement
  if (!(field instanceof HTMLInputElement) || field.type !== 'text' || !field.closest('.slider')) return
  const { selectionStart, selectionEnd } = field
  field.blur()
  field.focus()
  field.setSelectionRange(selectionStart, selectionEnd)
}

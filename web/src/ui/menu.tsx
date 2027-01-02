import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'

/** What the arrow keys reach. Buttons with the class "no-arrows" are reached with Tab only. */
const ITEMS = ['button', 'a', 'input'].map((kind) => `.menu-panel ${kind}:not(.no-arrows)`).join()

/** A button with a small panel below it. It closes by Escape, after a choice, and by a click or the Tab key elsewhere. */
export function Menu({ button, label, className = 'quiet', align = 'start', size = 'usual', children }: {
  button: ReactNode
  label: string
  className?: string
  align?: 'start' | 'end'
  size?: 'usual' | 'wide'
  children: (close: () => void) => ReactNode
}) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const opener = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!open) return
    root.current?.querySelector<HTMLElement>(ITEMS)?.focus()
    const outside = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', outside)
    return () => document.removeEventListener('pointerdown', outside)
  }, [open])

  const close = () => {
    setOpen(false)
    opener.current?.focus()
  }

  const keys = (event: KeyboardEvent) => {
    if (!open) return
    if (event.key === 'Escape') {
      event.stopPropagation()
      close()
    }
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
    event.preventDefault()
    const items = [...(root.current?.querySelectorAll<HTMLElement>(ITEMS) ?? [])]
    const at = items.indexOf(document.activeElement as HTMLElement)
    items[(at + (event.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length]?.focus()
  }

  return (
    <div
      className="menu"
      ref={root}
      onKeyDown={keys}
      // Without a next element only the window lost the focus, or a button in the panel is gone.
      onBlur={(event) => event.relatedTarget instanceof Node && !root.current?.contains(event.relatedTarget) && setOpen(false)}
    >
      <button ref={opener} type="button" className={className} aria-expanded={open} aria-label={label} onClick={() => setOpen(!open)}>
        {button}
      </button>
      {open && <div className={`menu-panel ${align} ${size}`}>{children(close)}</div>}
    </div>
  )
}

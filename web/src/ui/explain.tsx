import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { explainable } from '../glossary.ts'
import { direction } from '../i18n/text.ts'

/** A word or a sign with an explanation. It opens by pointing, by keyboard focus and by tapping. */
export function Hint({ children, text, className = 'term', onPress }: { children: ReactNode; text: string; className?: string; onPress?: () => void }) {
  const [open, setOpen] = useState(false)
  const id = useId()
  const anchor = useRef<HTMLButtonElement>(null)
  const bubble = useRef<HTMLDivElement>(null)

  useLayoutEffect(() => {
    if (!open || !anchor.current || !bubble.current) return
    const at = anchor.current.getBoundingClientRect()
    const box = bubble.current.getBoundingClientRect()
    const left = Math.min(window.innerWidth - box.width - 8, Math.max(8, at.left + at.width / 2 - box.width / 2))
    const above = at.top - box.height - 8
    bubble.current.style.left = `${left}px`
    bubble.current.style.top = `${above > 8 ? above : at.bottom + 8}px`
  }, [open])

  useEffect(() => {
    if (!open) return
    const close = (event: Event) => {
      if (event instanceof KeyboardEvent && event.key !== 'Escape') return
      setOpen(false)
    }
    window.addEventListener('keydown', close)
    window.addEventListener('scroll', close, true)
    return () => {
      window.removeEventListener('keydown', close)
      window.removeEventListener('scroll', close, true)
    }
  }, [open])

  return (
    <>
      <button
        ref={anchor}
        type="button"
        className={className}
        aria-describedby={open ? id : undefined}
        onPointerEnter={(event) => event.pointerType === 'mouse' && setOpen(true)}
        onPointerLeave={(event) => event.pointerType === 'mouse' && setOpen(false)}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onClick={() => {
          setOpen(true)
          onPress?.()
        }}
      >
        {children}
      </button>
      {open &&
        createPortal(
          <div ref={bubble} id={id} role="tooltip" className="bubble">
            {text}
          </div>,
          anchor.current?.closest('dialog') ?? document.body,
        )}
    </>
  )
}

/** A text in which technical words can be pointed at. */
export function Explained({ text }: { text: string }) {
  const pieces = useMemo(() => explainable(text), [text])
  const shown = pieces.map((piece, i) =>
    typeof piece === 'string' ? (
      piece
    ) : (
      <Hint key={i} text={piece.meaning}>
        {piece.word}
      </Hint>
    ),
  )
  const own = direction(text)
  return own ? <bdi dir={own}>{shown}</bdi> : shown
}

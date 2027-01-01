import { LOOKS, TAPE, TAPE_TEXT, type LookName } from './colors.ts'
import type { DrawnDimension, Point } from './dimensions.ts'

export const FONT = '"Atkinson Hyperlegible Next Variable", system-ui, sans-serif'

export interface Note {
  at: Point
  text: string
  /** A pin points at a place on the part, a caption only names something. */
  pin: boolean
}

function arrow(context: CanvasRenderingContext2D, tip: Point, from: Point): void {
  const length = Math.hypot(tip.x - from.x, tip.y - from.y) || 1
  const x = (tip.x - from.x) / length
  const y = (tip.y - from.y) / length
  context.beginPath()
  context.moveTo(tip.x, tip.y)
  context.lineTo(tip.x - x * 9 - y * 3.2, tip.y - y * 9 + x * 3.2)
  context.lineTo(tip.x - x * 9 + y * 3.2, tip.y - y * 9 - x * 3.2)
  context.closePath()
  context.fill()
}

function line(context: CanvasRenderingContext2D, a: Point, b: Point): void {
  context.beginPath()
  context.moveTo(a.x, a.y)
  context.lineTo(b.x, b.y)
  context.stroke()
}

function tag(context: CanvasRenderingContext2D, label: DrawnDimension['label'], corner: number): void {
  context.beginPath()
  context.roundRect(label.x - label.width / 2, label.y - label.height / 2, label.width, label.height, corner)
  context.fill()
}

export function setDimensionFont(context: CanvasRenderingContext2D, active: boolean): void {
  context.font = `${active ? 700 : 550} ${active ? 15 : 13}px ${FONT}`
}

export function drawDimensions(context: CanvasRenderingContext2D, drawn: DrawnDimension[], look: LookName): void {
  const colors = LOOKS[look]
  context.textAlign = 'center'
  context.textBaseline = 'middle'
  // Active ones last, so they lie on top.
  for (const item of [...drawn].sort((a, b) => Number(a.active) - Number(b.active))) {
    const { start, end, label } = item
    const color = item.active ? TAPE : colors.line
    context.strokeStyle = color
    context.fillStyle = color
    context.lineWidth = item.active ? 1 : 0.75
    context.globalAlpha = item.active ? 0.9 : 0.55
    for (const [a, b] of item.helpers) line(context, a, b)
    context.globalAlpha = 1
    context.lineWidth = item.active ? 2.5 : 1.25
    if (item.active && look === 'paper') context.strokeStyle = context.fillStyle = TAPE_TEXT
    line(context, start, end)
    if (item.outside) {
      // Too short for arrows inside, so they point at the line from outside.
      const length = Math.hypot(end.x - start.x, end.y - start.y)
      const d = length > 0.5 ? { x: (end.x - start.x) / length, y: (end.y - start.y) / length } : { x: 1, y: 0 }
      const before = { x: start.x - d.x * 18, y: start.y - d.y * 18 }
      const after = { x: end.x + d.x * 18, y: end.y + d.y * 18 }
      line(context, after, end)
      arrow(context, end, after)
      if (item.arrows === 'both') {
        line(context, before, start)
        arrow(context, start, before)
      }
    } else {
      arrow(context, end, start)
      if (item.arrows === 'both') arrow(context, start, end)
      if (Math.hypot(label.x - (start.x + end.x) / 2, label.y - (start.y + end.y) / 2) > 2) line(context, end, label)
    }
    context.fillStyle = item.active ? TAPE : colors.label
    tag(context, label, 4)
    context.fillStyle = item.active ? TAPE_TEXT : colors.labelText
    setDimensionFont(context, item.active)
    context.fillText(item.text, label.x, label.y + 1)
  }
}

export function drawNotes(context: CanvasRenderingContext2D, notes: Note[], look: LookName, width: number): void {
  const colors = LOOKS[look]
  context.textAlign = 'center'
  context.textBaseline = 'middle'
  for (const note of notes) {
    context.font = `600 13px ${FONT}`
    const wide = context.measureText(note.text).width + 16
    const x = Math.min(width - wide / 2 - 6, Math.max(wide / 2 + 6, note.at.x))
    const y = note.pin ? note.at.y - 44 : note.at.y
    if (note.pin) {
      context.strokeStyle = colors.labelText
      context.fillStyle = colors.labelText
      context.lineWidth = 2
      line(context, { x, y: y + 11 }, note.at)
      context.beginPath()
      context.arc(note.at.x, note.at.y, 5, 0, Math.PI * 2)
      context.fill()
      context.lineWidth = 2
      context.strokeStyle = colors.edge
      context.stroke()
    }
    context.fillStyle = colors.label
    tag(context, { x, y, width: wide, height: 24 }, 4)
    context.fillStyle = colors.labelText
    context.fillText(note.text, x, y + 1)
  }
}

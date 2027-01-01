import type { DimensionLine, MeasuredHole } from '../api/schema.ts'
import { cornersOf, dot, radius, type Box, type Vec3 } from './mesh.ts'

export interface Point {
  x: number
  y: number
}

/** What the picture shows for one dimension, in pixels. */
export interface DrawnDimension {
  index: number
  parameter: string | null
  active: boolean
  text: string
  start: Point
  end: Point
  /** Thin lines from the part to the dimension line */
  helpers: [Point, Point][]
  label: { x: number; y: number; width: number; height: number }
  /** The line is too short for arrows inside */
  outside: boolean
  arrows: 'both' | 'end'
}

export interface DimensionWish {
  line: DimensionLine
  text: string
  activeText: string
}

export type Project = (point: Vec3) => Point & { visible: boolean }

const add = (a: Vec3, b: readonly number[], k: number): Vec3 => [a[0] + b[0]! * k, a[1] + b[1]! * k, a[2] + b[2]! * k]
const between = (a: Point, b: Point): number => Math.hypot(a.x - b.x, a.y - b.y)
const size = (v: readonly number[]): number => Math.hypot(v[0]!, v[1]!, v[2]!)

/**
 * Moves every line away from the part in its own direction. Lines that go the same way are stacked,
 * the shortest nearest to the part, as in a technical drawing.
 */
export function placeLines(lines: DimensionLine[], box: Box): { start: Vec3; end: Vec3 }[] {
  const gap = radius(box) * 0.16
  const levels = new Map<string, number>()
  const order = lines.map((_, i) => i).sort((a, b) => lines[a]!.measured - lines[b]!.measured)
  const placed: { start: Vec3; end: Vec3 }[] = []
  for (const index of order) {
    const { start, end, offset_direction: away, kind } = lines[index]!
    const length = size(away)
    if (kind === 'diameter' || kind === 'radius' || length < 1e-6) {
      placed[index] = { start, end }
      continue
    }
    const unit = away.map((v) => v / length)
    const along = end.map((v, i) => v - start[i]!)
    const key = [...unit, ...along.map((v) => Math.abs(v / (size(along) || 1)))].map((v) => v.toFixed(1)).join()
    const level = levels.get(key) ?? 0
    levels.set(key, level + 1)
    const outer = Math.max(...cornersOf(box).map((corner) => dot(corner, unit)))
    const distance = Math.max(0, outer - dot(start, unit)) + gap * (1 + level)
    placed[index] = { start: add(start, unit, distance), end: add(end, unit, distance) }
  }
  return placed
}

const overlaps = (a: DrawnDimension['label'], b: DrawnDimension['label']): boolean =>
  Math.abs(a.x - b.x) * 2 < a.width + b.width + 6 && Math.abs(a.y - b.y) * 2 < a.height + b.height + 4

const crosses = (label: DrawnDimension['label'], a: Point, b: Point): boolean => {
  for (let i = 0; i <= 12; i++) {
    const x = a.x + ((b.x - a.x) * i) / 12
    const y = a.y + ((b.y - a.y) * i) / 12
    if (Math.abs(x - label.x) * 2 < label.width && Math.abs(y - label.y) * 2 < label.height) return true
  }
  return false
}

/**
 * Chooses which dimensions are drawn. The ones the user points at are always shown. Others are left
 * out when they would cover another label or when they are seen from their end.
 */
export function layoutDimensions(
  wishes: DimensionWish[],
  box: Box,
  project: Project,
  textWidth: (text: string) => number,
  active: ReadonlySet<string>,
  /** The part of the picture that is not covered by controls */
  view: { width: number; top: number; bottom: number },
): DrawnDimension[] {
  const placed = placeLines(
    wishes.map((wish) => wish.line),
    box,
  )
  const isActive = (i: number) => active.has(wishes[i]!.line.parameter ?? '')
  const order = wishes
    .map((_, i) => i)
    .sort((a, b) => Number(isActive(b)) - Number(isActive(a)) || wishes[b]!.line.measured - wishes[a]!.line.measured)
  const drawn: DrawnDimension[] = []
  for (const index of order) {
    const { line, text, activeText } = wishes[index]!
    const chosen = isActive(index)
    const start = project(placed[index]!.start)
    const end = project(placed[index]!.end)
    if (!start.visible || !end.visible) continue
    const length = between(start, end)
    if (length < 9 && !chosen) continue
    const round = line.kind === 'diameter' || line.kind === 'radius'
    const shown = chosen ? activeText : text
    const width = textWidth(shown) + (chosen ? 18 : 12)
    const height = chosen ? 26 : 21
    const direction = length > 0.5 ? { x: (end.x - start.x) / length, y: (end.y - start.y) / length } : { x: 1, y: 0 }
    const outside = length < 30
    const fits = !round && length > Math.abs(direction.x) * width + Math.abs(direction.y) * height + 18
    const middle = { x: (start.x + end.x) / 2, y: (start.y + end.y) / 2 }
    let label = { x: middle.x, y: middle.y, width, height }
    if (!fits) {
      // Beside the end of the line, on the side that has more room.
      const reach = Math.abs(direction.x) * (width / 2) + Math.abs(direction.y) * (height / 2) + 20
      const after = { x: end.x + direction.x * reach, y: end.y + direction.y * reach }
      const before = { x: start.x - direction.x * reach, y: start.y - direction.y * reach }
      const inside = (p: Point) => p.x > width / 2 && p.y > view.top + height / 2 && p.x < view.width - width / 2 && p.y < view.bottom - height / 2
      const free = (p: Point) => inside(p) && !drawn.some((other) => overlaps({ ...p, width, height }, other.label))
      label = { ...(free(after) || !free(before) ? after : before), width, height }
    }
    if (chosen) {
      label.x = Math.min(view.width - width / 2 - 4, Math.max(width / 2 + 4, label.x))
      label.y = Math.min(view.bottom - height / 2 - 4, Math.max(view.top + height / 2 + 4, label.y))
    } else {
      if (label.x < width / 2 || label.y < view.top + height / 2 || label.x > view.width - width / 2 || label.y > view.bottom - height / 2) continue
      if (drawn.some((other) => overlaps(label, other.label) || crosses(label, other.start, other.end) || crosses(other.label, start, end))) continue
    }
    const from = [line.start, line.end].map(project)
    const helpers: [Point, Point][] = round
      ? []
      : [
          [from[0]!, start],
          [from[1]!, end],
        ]
    drawn.push({
      index,
      parameter: line.parameter,
      active: chosen,
      text: shown,
      start,
      end,
      helpers: helpers.filter(([a, b]) => between(a, b) > 3),
      label,
      outside,
      arrows: line.kind === 'radius' ? 'end' : 'both',
    })
  }
  return drawn
}

const along = (a: readonly number[], b: readonly number[]): number => Math.abs(dot(a, b)) / (size(a) * size(b) || 1)

/** Direction of the axis of a round dimension, if the measured holes tell it. */
function roundAxis(line: DimensionLine, holes: MeasuredHole[]): Vec3 | null {
  const middle = line.start.map((v, i) => (v + line.end[i]!) / 2)
  const hole = holes.find(
    ({ position, axis, diameter, head_diameter }) => {
      if (Math.abs(diameter - line.measured) > 0.02 && Math.abs((head_diameter ?? 0) - line.measured) > 0.02) return false
      const d = middle.map((v, i) => v - position[i]!)
      const t = dot(d, axis) / (dot(axis, axis) || 1)
      return size(d.map((v, i) => v - axis[i]! * t)) < 0.1
    },
  )
  return hole ? hole.axis : null
}

/**
 * The dimension as it is drawn in a flat view from `way`, or null when it can't be read there. A line
 * that would move toward the viewer is moved to the side of the part instead.
 */
export function inFlatView(line: DimensionLine, way: Vec3, holes: MeasuredHole[], middle: Vec3): DimensionLine | null {
  const length = line.end.map((v, i) => v - line.start[i]!)
  if (size(length) < 1e-6 || along(length, way) > 0.05) return null
  if (line.kind === 'diameter') {
    const axis = roundAxis(line, holes)
    return !axis || along(axis, way) > 0.95 ? line : null
  }
  const away = line.offset_direction
  if (line.kind === 'radius' || size(away) < 1e-6 || along(away, way) < 0.05) return line
  const side: Vec3 = [
    length[1]! * way[2] - length[2]! * way[1],
    length[2]! * way[0] - length[0]! * way[2],
    length[0]! * way[1] - length[1]! * way[0],
  ]
  // To the nearer outside of the part, and below it when both sides are equally near.
  const offset = dot(line.start.map((v, i) => v - middle[i]!), side)
  const lower = side[2] < 0 || (side[2] === 0 && side[1] < 0)
  const sign = Math.abs(offset) > 1e-6 * size(side) ? Math.sign(offset) : lower ? 1 : -1
  return { ...line, offset_direction: side.map((v) => (v * sign) / size(side)) as Vec3 }
}

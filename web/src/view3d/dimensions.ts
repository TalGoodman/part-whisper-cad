import type { DimensionLine, MeasuredHole } from '../api/schema.ts'
import { center, cornersOf, dot, radius, type Box, type PartShape, type Vec3 } from './mesh.ts'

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
  /** The same size at the other opening of a through hole, for when this side can't be seen */
  other?: DimensionLine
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
  const lines = placed.map(({ start, end }) => [project(start), project(end)] as const)
  for (const index of order) {
    const { line, text, activeText } = wishes[index]!
    const chosen = isActive(index)
    const [start, end] = lines[index]!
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
      const free = (p: Point) =>
        inside(p) &&
        !drawn.some((other) => overlaps({ ...p, width, height }, other.label)) &&
        !lines.some(([a, b], other) => other !== index && crosses({ ...p, width, height }, a, b))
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

/** The measured hole that a round dimension belongs to. */
function roundHole(line: DimensionLine, holes: MeasuredHole[]): MeasuredHole | null {
  const middle = line.start.map((v, i) => (v + line.end[i]!) / 2)
  return (
    holes.find((hole) => {
      const { diameter, head_diameter } = hole
      if (Math.abs(diameter - line.measured) > 0.02 && Math.abs((head_diameter ?? 0) - line.measured) > 0.02) return false
      return depthIn(hole, middle) !== null
    }) ?? null
  )
}

/** How far along a hole a point on its axis lies, or null when the point is not on the axis. */
function depthIn({ position, axis }: MeasuredHole, point: readonly number[]): number | null {
  const d = point.map((v, i) => v - position[i]!)
  const t = dot(d, axis) / (size(axis) || 1)
  return size(d.map((v, i) => v - (axis[i]! * t) / (size(axis) || 1))) < 0.1 ? t : null
}

/**
 * Lines that end at a hole are drawn in the plane of its opening, and for a through hole at either
 * of its two openings.
 */
export function atHole(line: DimensionLine, holes: MeasuredHole[], shape: PartShape): { line: DimensionLine; other?: DimensionLine } {
  if (line.kind !== 'diameter' && line.kind !== 'linear') return { line }
  const hole = line.kind === 'diameter' ? roundHole(line, holes) : holes.find((found) => [line.start, line.end].some((point) => depthIn(found, point) !== null))
  if (!hole) return { line }
  const length = line.end.map((v, i) => v - line.start[i]!)
  // A line along the hole is its depth, and has only one place.
  if (along(length, hole.axis) > 0.05) return { line }
  const flat = line.kind === 'linear' && along(line.offset_direction, hole.axis) > 0.05 ? { ...line, offset_direction: sideways(line, hole.axis, center(shape.box)) } : line
  if (!hole.through) return { line: flat }
  const middle = line.start.map((v, i) => (v + line.end[i]!) / 2)
  const t = [middle, line.start, line.end].map((point) => depthIn(hole, point)).find((depth) => depth !== null) ?? 0
  const step = (t < hole.depth / 2 ? hole.depth - t : -t) / (size(hole.axis) || 1)
  return { line: flat, other: { ...flat, start: add(flat.start, hole.axis, step), end: add(flat.end, hole.axis, step) } }
}

/** Away from the part, across the line and across `way`. Below the part when both sides are equally near. */
function sideways(line: DimensionLine, way: Vec3, middle: Vec3): Vec3 {
  const length = line.end.map((v, i) => v - line.start[i]!)
  const side: Vec3 = [
    length[1]! * way[2] - length[2]! * way[1],
    length[2]! * way[0] - length[0]! * way[2],
    length[0]! * way[1] - length[1]! * way[0],
  ]
  const offset = dot(line.start.map((v, i) => v - middle[i]!), side)
  const lower = side[2] < 0 || (side[2] === 0 && side[1] < 0)
  const sign = Math.abs(offset) > 1e-6 * size(side) ? Math.sign(offset) : lower ? 1 : -1
  return side.map((v) => (v * sign) / (size(side) || 1)) as Vec3
}

/** How a round face looks from `way`: as a circle, and whether it is the inside of a hole. */
function roundFace(line: DimensionLine, way: Vec3, shape: PartShape): { circle: boolean; inside: boolean } | null {
  const middle = line.start.map((v, i) => (v + line.end[i]!) / 2)
  const names = new Set(line.faces)
  let [count, across, nearest, inside] = [0, 0, Infinity, false]
  for (let t = 0; t < shape.faces.length; t++) {
    if (!names.has(shape.faceNames[shape.faces[t]!]!)) continue
    const normal = [...shape.normals.subarray(t * 9, t * 9 + 3)]
    const corner = [...shape.positions.subarray(t * 9, t * 9 + 3)]
    count++
    if (Math.abs(dot(normal, way)) < 0.05) across++
    // The same name can belong to a whole row of faces, so the one at the line decides.
    const far = Math.min(size(corner.map((v, i) => v - line.start[i]!)), size(corner.map((v, i) => v - line.end[i]!)))
    if (far >= nearest) continue
    nearest = far
    inside = dot(normal, corner.map((v, i) => v - middle[i]!)) < 0
  }
  return count ? { circle: across > count * 0.9, inside } : null
}

/**
 * The dimension as it is drawn in a flat view from `way`, or null when it can't be read there. A line
 * that would move toward the viewer is moved to the side of the part instead.
 */
export function inFlatView(line: DimensionLine, way: Vec3, holes: MeasuredHole[], shape: PartShape): DimensionLine | null {
  const length = line.end.map((v, i) => v - line.start[i]!)
  if (size(length) < 1e-6 || along(length, way) > 0.05) return null
  let away = line.offset_direction
  if (line.kind === 'diameter') {
    const hole = roundHole(line, holes)
    if (hole) return along(hole.axis, way) > 0.95 ? line : null
    const face = roundFace(line, way, shape)
    if (!face || face.circle) return line
    if (face.inside) return null
    // The outside of something round, seen from its side: drawn like a width.
    line = { ...line, kind: 'linear' }
    away = way
  }
  if (line.kind === 'radius' || size(away) < 1e-6 || along(away, way) < 0.05) return line
  return { ...line, offset_direction: sideways(line, way, center(shape.box)) }
}

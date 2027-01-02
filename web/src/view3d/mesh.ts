import type { StressField, SurfaceMesh } from '../api/schema.ts'
import { bytes, floats, shortNumbers, wholeNumbers } from '../api/arrays.ts'

export type Vec3 = [number, number, number]

export interface Box {
  min: Vec3
  max: Vec3
}

/** A part ready for the 3D view: every triangle has its own three corners. */
export interface PartShape {
  positions: Float32Array
  normals: Float32Array
  /** Index into `faceNames` per triangle */
  faces: Uint16Array
  faceNames: string[]
  edges: Float32Array
  box: Box
  triangles: number
}

export interface StressShape {
  positions: Float32Array
  displacement: Float32Array
  /** Two values per corner: share of the color scale, and 1 where the value was left out */
  colors: Float32Array
  box: Box
  colorMax: number
  exaggeration: number
  /** True when some of the surface is gray, because its value does not count */
  leavesOut: boolean
}

/** Corners below this angle between two triangles are shown as smooth. */
const SMOOTH = Math.cos((40 * Math.PI) / 180)

/**
 * Normals per corner. Triangles of the same face share them unless they meet at a sharp angle, so
 * cylinders look round and edges stay crisp.
 */
export function smoothNormals(positions: Float32Array, faces?: Uint16Array): Float32Array {
  const triangles = positions.length / 9
  const flat = new Float32Array(triangles * 3)
  const corners = new Map<string, number[]>()
  for (let t = 0; t < triangles; t++) {
    const p = t * 9
    const ax = positions[p + 3]! - positions[p]!
    const ay = positions[p + 4]! - positions[p + 1]!
    const az = positions[p + 5]! - positions[p + 2]!
    const bx = positions[p + 6]! - positions[p]!
    const by = positions[p + 7]! - positions[p + 1]!
    const bz = positions[p + 8]! - positions[p + 2]!
    flat[t * 3] = ay * bz - az * by
    flat[t * 3 + 1] = az * bx - ax * bz
    flat[t * 3 + 2] = ax * by - ay * bx
    for (let c = 0; c < 3; c++) {
      const q = p + c * 3
      const key = `${Math.round(positions[q]! * 1e3)},${Math.round(positions[q + 1]! * 1e3)},${Math.round(positions[q + 2]! * 1e3)},${faces?.[t] ?? 0}`
      const list = corners.get(key)
      if (list) list.push(t * 3 + c)
      else corners.set(key, [t * 3 + c])
    }
  }
  const length = (t: number) => Math.hypot(flat[t * 3]!, flat[t * 3 + 1]!, flat[t * 3 + 2]!) || 1
  const normals = new Float32Array(positions.length)
  for (const list of corners.values()) {
    for (const corner of list) {
      const own = Math.floor(corner / 3)
      let x = 0
      let y = 0
      let z = 0
      for (const other of list) {
        const t = Math.floor(other / 3)
        const dot = flat[own * 3]! * flat[t * 3]! + flat[own * 3 + 1]! * flat[t * 3 + 1]! + flat[own * 3 + 2]! * flat[t * 3 + 2]!
        if (t !== own && dot < SMOOTH * length(own) * length(t)) continue
        x += flat[t * 3]!
        y += flat[t * 3 + 1]!
        z += flat[t * 3 + 2]!
      }
      const size = Math.hypot(x, y, z) || 1
      normals[corner * 3] = x / size
      normals[corner * 3 + 1] = y / size
      normals[corner * 3 + 2] = z / size
    }
  }
  return normals
}

export function boxOf(positions: Float32Array): Box {
  const min: Vec3 = [Infinity, Infinity, Infinity]
  const max: Vec3 = [-Infinity, -Infinity, -Infinity]
  for (let i = 0; i < positions.length; i++) {
    const axis = i % 3
    if (positions[i]! < min[axis]!) min[axis] = positions[i]!
    if (positions[i]! > max[axis]!) max[axis] = positions[i]!
  }
  return positions.length ? { min, max } : { min: [0, 0, 0], max: [0, 0, 0] }
}

function spread(values: Float32Array, indices: Uint32Array, size: number): Float32Array {
  const result = new Float32Array(indices.length * size)
  for (let i = 0; i < indices.length; i++)
    for (let k = 0; k < size; k++) result[i * size + k] = values[indices[i]! * size + k]!
  return result
}

const shapes = new WeakMap<SurfaceMesh, PartShape>()

export function partShape(mesh: SurfaceMesh): PartShape {
  const known = shapes.get(mesh)
  if (known) return known
  const positions = spread(floats(mesh.positions), wholeNumbers(mesh.indices), 3)
  const faces = shortNumbers(mesh.triangle_faces)
  const shape: PartShape = {
    positions,
    normals: smoothNormals(positions, faces),
    faces,
    faceNames: mesh.face_names,
    edges: floats(mesh.edges),
    box: boxOf(positions),
    triangles: mesh.triangle_count,
  }
  shapes.set(mesh, shape)
  return shape
}

const fields = new WeakMap<StressField, StressShape>()

export function stressShape(field: StressField): StressShape {
  const known = fields.get(field)
  if (known) return known
  const indices = wholeNumbers(field.indices)
  const stress = floats(field.stress)
  const excluded = bytes(field.excluded)
  const colors = new Float32Array(indices.length * 2)
  const top = field.color_max > 0 ? field.color_max : 1
  for (let i = 0; i < indices.length; i++) {
    // Kept away from both ends of the color strip, where the texture would wrap around.
    colors[i * 2] = Math.min(0.998, Math.max(0.002, stress[indices[i]!]! / top))
    colors[i * 2 + 1] = excluded[indices[i]!] ? 1 : 0
  }
  const positions = spread(floats(field.positions), indices, 3)
  const shape: StressShape = {
    positions,
    displacement: spread(floats(field.displacement), indices, 3),
    colors,
    box: boxOf(positions),
    colorMax: field.color_max,
    leavesOut: excluded.includes(1),
    exaggeration: field.suggested_exaggeration,
  }
  fields.set(field, shape)
  return shape
}

export function bent(shape: StressShape, factor: number): Float32Array {
  const result = new Float32Array(shape.positions.length)
  for (let i = 0; i < result.length; i++) result[i] = shape.positions[i]! + shape.displacement[i]! * factor
  return result
}

export const center = (box: Box): Vec3 => [0, 1, 2].map((i) => (box.min[i]! + box.max[i]!) / 2) as Vec3

export const radius = (box: Box): number =>
  Math.max(0.5, Math.hypot(...[0, 1, 2].map((i) => box.max[i]! - box.min[i]!)) / 2)

export const cornersOf = (box: Box): Vec3[] =>
  [0, 1, 2, 3, 4, 5, 6, 7].map((n) => [n & 1 ? box.max[0] : box.min[0], n & 2 ? box.max[1] : box.min[1], n & 4 ? box.max[2] : box.min[2]])

export const dot = (a: readonly number[], b: readonly number[]): number => a[0]! * b[0]! + a[1]! * b[1]! + a[2]! * b[2]!

export const joinBoxes = (a: Box, b: Box): Box => ({
  min: a.min.map((v, i) => Math.min(v, b.min[i]!)) as Vec3,
  max: a.max.map((v, i) => Math.max(v, b.max[i]!)) as Vec3,
})

/** True when the part lies between the eye and a point on its surface. */
export function isHidden(part: PartShape, point: readonly number[], eye: readonly number[]): boolean {
  const way = [0, 1, 2].map((i) => point[i]! - eye[i]!)
  const [dx, dy, dz] = way as Vec3
  const p = part.positions
  // The point itself lies on the surface, so hits right in front of it don't count.
  const last = 1 - (radius(part.box) * 0.02) / (Math.hypot(...way) || 1)
  for (let i = 0; i < p.length; i += 9) {
    const ax = p[i]!
    const ay = p[i + 1]!
    const az = p[i + 2]!
    const ux = p[i + 3]! - ax
    const uy = p[i + 4]! - ay
    const uz = p[i + 5]! - az
    const vx = p[i + 6]! - ax
    const vy = p[i + 7]! - ay
    const vz = p[i + 8]! - az
    const hx = dy * vz - dz * vy
    const hy = dz * vx - dx * vz
    const hz = dx * vy - dy * vx
    const size = ux * hx + uy * hy + uz * hz
    if (Math.abs(size) < 1e-12) continue
    const sx = eye[0]! - ax
    const sy = eye[1]! - ay
    const sz = eye[2]! - az
    const u = (sx * hx + sy * hy + sz * hz) / size
    if (u < 0 || u > 1) continue
    const qx = sy * uz - sz * uy
    const qy = sz * ux - sx * uz
    const qz = sx * uy - sy * ux
    const v = (dx * qx + dy * qy + dz * qz) / size
    if (v < 0 || u + v > 1) continue
    const t = (vx * qx + vy * qy + vz * qz) / size
    if (t > 1e-6 && t < last) return true
  }
  return false
}

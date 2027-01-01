// A small surface builder for made-up answers. It stands in for the CAD part of the real server.
import { ShapeUtils, Vector2 } from 'three'
import type { SurfaceMesh } from '../src/api/schema.ts'
import { toBase64 } from '../src/api/arrays.ts'

export type P2 = [number, number]
export type P3 = [number, number, number]
type Map3 = (u: number, v: number) => P3

const signedArea = (loop: P2[]): number =>
  loop.reduce((sum, [x, y], i) => {
    const [nx, ny] = loop[(i + 1) % loop.length]!
    return sum + x * ny - nx * y
  }, 0) / 2

export const circle = (x: number, y: number, diameter: number, parts = 48): P2[] =>
  Array.from({ length: parts }, (_, i) => {
    const a = (i / parts) * Math.PI * 2
    return [x + (Math.cos(a) * diameter) / 2, y + (Math.sin(a) * diameter) / 2]
  })

export const rectangle = (x0: number, y0: number, x1: number, y1: number): P2[] => [
  [x0, y0],
  [x1, y0],
  [x1, y1],
  [x0, y1],
]

/** A rectangle with round corners. Every side starts at index k * (parts + 1) + parts. */
export function rounded(width: number, height: number, radius: number, parts = 8, x = 0, y = 0): P2[] {
  const points: P2[] = []
  const centers: P2[] = [
    [width / 2 - radius, height / 2 - radius],
    [radius - width / 2, height / 2 - radius],
    [radius - width / 2, radius - height / 2],
    [width / 2 - radius, radius - height / 2],
  ]
  centers.forEach(([cx, cy], k) => {
    for (let i = 0; i <= parts; i++) {
      const a = ((k + i / parts) * Math.PI) / 2
      points.push([x + cx + Math.cos(a) * radius, y + cy + Math.sin(a) * radius])
    }
  })
  return points
}

/** A long hole with round ends, turned by `angle` degrees. */
export function slot(x: number, y: number, length: number, width: number, angle = 0, parts = 12): P2[] {
  const r = width / 2
  const half = Math.max(0, length / 2 - r)
  const turn = (angle * Math.PI) / 180
  const points: P2[] = []
  for (const side of [1, -1])
    for (let i = 0; i <= parts; i++) {
      const a = -Math.PI / 2 + (i / parts) * Math.PI
      points.push([side * (half + Math.cos(a) * r), side * Math.sin(a) * r])
    }
  return points.map(([px, py]) => [x + px * Math.cos(turn) - py * Math.sin(turn), y + px * Math.sin(turn) + py * Math.cos(turn)])
}

export class Surface {
  readonly positions: number[] = []
  readonly faces: number[] = []
  readonly edges: number[] = []
  readonly names: string[] = []

  #face(name: string): number {
    const known = this.names.indexOf(name)
    return known >= 0 ? known : this.names.push(name) - 1
  }

  #triangle(face: number, a: P3, b: P3, c: P3): void {
    this.positions.push(...a, ...b, ...c)
    this.faces.push(face)
  }

  /** A flat face with holes. `flip` turns its outside around. */
  flat(name: string, outline: P2[], holes: P2[][], map: Map3, flip = false): void {
    const face = this.#face(name)
    const outer = signedArea(outline) < 0 ? [...outline].reverse() : outline
    const inner = holes.map((hole) => (signedArea(hole) > 0 ? [...hole].reverse() : hole))
    const all = [outer, ...inner].flat()
    const vectors = (loop: P2[]) => loop.map(([x, y]) => new Vector2(x, y))
    for (const triangle of ShapeUtils.triangulateShape(vectors(outer), inner.map(vectors))) {
      const [a, b, c] = triangle.map((i) => map(...all[i]!)) as [P3, P3, P3]
      if (flip) this.#triangle(face, a, c, b)
      else this.#triangle(face, a, b, c)
    }
  }

  /** The band between two closed loops with the same number of points. */
  band(name: string | ((i: number) => string), low: P3[], high: P3[], flip = false): void {
    low.forEach((a, i) => {
      const j = (i + 1) % low.length
      const face = this.#face(typeof name === 'string' ? name : name(i))
      const [b, c, d] = [low[j]!, high[j]!, high[i]!]
      if (flip) {
        this.#triangle(face, a, c, b)
        this.#triangle(face, a, d, c)
      } else {
        this.#triangle(face, a, b, c)
        this.#triangle(face, a, c, d)
      }
    })
  }

  line(...points: P3[]): void {
    for (let i = 1; i < points.length; i++) this.edges.push(...points[i - 1]!, ...points[i]!)
  }

  loop(points: P3[]): void {
    this.line(...points, points[0]!)
  }

  measure(): { volume: number; area: number; center: P3; size: P3; min: P3; max: P3 } {
    let volume = 0
    let area = 0
    const middle: P3 = [0, 0, 0]
    const min: P3 = [Infinity, Infinity, Infinity]
    const max: P3 = [-Infinity, -Infinity, -Infinity]
    const p = this.positions
    for (let i = 0; i < p.length; i += 9) {
      const [ax, ay, az, bx, by, bz, cx, cy, cz] = p.slice(i, i + 9) as [number, number, number, number, number, number, number, number, number]
      const part = (ax * (by * cz - bz * cy) + ay * (bz * cx - bx * cz) + az * (bx * cy - by * cx)) / 6
      volume += part
      const n = [(by - ay) * (cz - az) - (bz - az) * (cy - ay), (bz - az) * (cx - ax) - (bx - ax) * (cz - az), (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)]
      area += Math.hypot(...n) / 2
      ;[ax + bx + cx, ay + by + cy, az + bz + cz].forEach((v, k) => (middle[k]! += (v / 4) * part))
    }
    p.forEach((v, i) => {
      min[i % 3] = Math.min(min[i % 3]!, v)
      max[i % 3] = Math.max(max[i % 3]!, v)
    })
    return { volume, area, center: middle.map((v) => v / volume) as P3, size: max.map((v, i) => v - min[i]!) as P3, min, max }
  }

  mesh(): SurfaceMesh {
    const count = this.positions.length / 3
    return {
      positions: toBase64(new Float32Array(this.positions)),
      indices: toBase64(Uint32Array.from({ length: count }, (_, i) => i)),
      triangle_faces: toBase64(new Uint16Array(this.faces)),
      edges: toBase64(new Float32Array(this.edges)),
      vertex_count: count,
      triangle_count: count / 3,
      edge_segment_count: this.edges.length / 6,
      face_names: this.names,
    }
  }
}

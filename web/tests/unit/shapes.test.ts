import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { build, checks } from '../../mock/answers.ts'
import { toBase64, floats } from '../../src/api/arrays.ts'
import type { DimensionLine, MeasuredHole, Recipe, SettingsView } from '../../src/api/schema.ts'
import { atHole, inFlatView, layoutDimensions, placeLines, type DimensionWish, type Project } from '../../src/view3d/dimensions.ts'
import { bent, boxOf, center, isHidden, partShape, smoothNormals, stressShape } from '../../src/view3d/mesh.ts'
import { dimensionsPerView } from '../../src/view3d/pictures.ts'
import { dimensionWishes } from '../../src/view3d/scene.ts'
import { readStl } from '../../src/view3d/stl.ts'
import { bracket, example, examples } from './examples.ts'

const reference = (name: string) => new URL(`../../../tests/reference/${name}`, import.meta.url)

/** Volume of a closed surface, by the sum of the signed tetrahedra. */
const volume = (p: Float32Array): number => {
  let sum = 0
  for (let i = 0; i < p.length; i += 9) {
    const [ax, ay, az, bx, by, bz, cx, cy, cz] = p.subarray(i, i + 9) as unknown as [number, number, number, number, number, number, number, number, number]
    sum += ax * (by * cz - bz * cy) + ay * (bz * cx - bx * cz) + az * (bx * cy - by * cx)
  }
  return sum / 6
}

/**
 * Size of the gap in a surface: the directed areas of a closed one cancel out. Unlike a count of
 * edges, this also works where the corner of one triangle lies on the edge of another.
 */
const gap = (p: Float32Array): number => {
  const sum = [0, 0, 0]
  for (let i = 0; i < p.length; i += 9) {
    const u = [0, 1, 2].map((k) => p[i + 3 + k]! - p[i + k]!)
    const v = [0, 1, 2].map((k) => p[i + 6 + k]! - p[i + k]!)
    for (let k = 0; k < 3; k++) sum[k]! += (u[(k + 1) % 3]! * v[(k + 2) % 3]! - u[(k + 2) % 3]! * v[(k + 1) % 3]!) / 2
  }
  return Math.hypot(...sum)
}

describe('made-up parts', () => {
  it.each(examples.map(({ info, recipe }) => [info.id, recipe] as const))('%s is a closed surface', (_, recipe) => {
    const result = build(recipe)
    expect(result.ok).toBe(true)
    const shape = partShape(result.mesh!)
    expect(gap(shape.positions)).toBeLessThan(0.05)
    expect(volume(shape.positions)).toBeGreaterThan(0)
    expect(shape.faces.length).toBe(result.mesh!.triangle_count)
    expect(Math.max(...shape.faces)).toBeLessThan(shape.faceNames.length)
  })

  it('has about the volume of the reference bracket', () => {
    const expected = JSON.parse(readFileSync(reference('wall_bracket.expected.json'), 'utf-8')) as Record<string, unknown>
    const real = Number(Object.entries(expected).find(([name]) => name.startsWith('volume'))?.[1])
    expect(volume(partShape(build(bracket()).mesh!).positions) / real).toBeCloseTo(1, 2)
  })
})

describe('surfaces', () => {
  it('reads and writes little endian numbers', () => {
    const values = new Float32Array([1.5, -2.25, 1e6])
    expect(Buffer.from(toBase64(values), 'base64').readFloatLE(4)).toBe(-2.25)
    expect([...floats(toBase64(values))]).toEqual([...values])
  })

  it('keeps sharp edges sharp and makes flat angles smooth', () => {
    const fold = (degrees: number) => {
      const [y, z] = [Math.cos((degrees * Math.PI) / 180), Math.sin((degrees * Math.PI) / 180)]
      return smoothNormals(new Float32Array([0, 0, 0, 1, 0, 0, 0, -1, 0, 1, 0, 0, 0, 0, 0, 0, y, z]))
    }
    const sharp = fold(90)
    expect(Math.abs(sharp[2]!)).toBeCloseTo(1)
    const smooth = fold(20)
    expect(Math.abs(smooth[2]!)).toBeGreaterThan(0.95)
    expect(Math.abs(smooth[2]!)).toBeLessThan(0.999)
  })

  it('sees when the part is in the way', () => {
    const shape = partShape(build(bracket()).mesh!)
    const middle = center(shape.box)
    const top: number[] = [middle[0], shape.box.min[1], shape.box.min[2]]
    expect(isHidden(shape, top, [middle[0], -900, 10])).toBe(false)
    expect(isHidden(shape, top, [middle[0], 900, 10])).toBe(true)
  })

  it('reads the reference STL files', () => {
    for (const [name, size] of [['flange', [80, 80, 25]], ['electronics_box', [80, 60, 30]]] as const) {
      const shape = readStl(new Uint8Array(readFileSync(reference(`${name}.stl`))).buffer)
      shape.box.max.forEach((v, i) => expect(v - shape.box.min[i]!).toBeCloseTo(size[i]!, 0))
      expect(shape.edges.length).toBeGreaterThan(100)
    }
  })

  it('refuses a file without a shape', () => expect(() => readStl(new TextEncoder().encode('solid\nendsolid\n').buffer)).toThrow())
})

describe('stress field', () => {
  const settings = { checks: { safety_factor_plastic: 3, safety_factor_metal: 2, printer: { nozzle_mm: 0.4, min_wall_mm: 1.2, bed_mm: [220, 220, 250], overhang_deg: 45, unsupported_hole_mm: 8, bridge_mm: 10 } } } as unknown as SettingsView
  const field = checks(bracket(), settings).stress.field!

  it('keeps colors on the scale and bends by the factor', () => {
    const shape = stressShape(field)
    for (let i = 0; i < shape.colors.length; i += 2) {
      expect(shape.colors[i]).toBeGreaterThan(0)
      expect(shape.colors[i]).toBeLessThan(1)
    }
    expect([...bent(shape, 0)]).toEqual([...shape.positions])
    const moved = bent(shape, 10)
    const largest = (values: Float32Array) => values.reduce((most, v) => Math.max(most, Math.abs(v)), 0)
    const far = largest(moved.map((v, i) => v - shape.positions[i]!))
    const small = largest(shape.displacement)
    expect(far).toBeCloseTo(small * 10, 2)
  })
})

describe('dimensions', () => {
  const line = (change: Partial<DimensionLine>): DimensionLine => ({
    parameter: 'width', label: 'Width', kind: 'linear', start: [0, 0, 0], end: [10, 0, 0], offset_direction: [0, -1, 0], measured: 10, faces: [], ...change,
  })
  const box = { min: [0, 0, 0] as [number, number, number], max: [10, 10, 10] as [number, number, number] }
  const cube = { box, faces: new Uint16Array(), faceNames: [] as string[], positions: new Float32Array(), normals: new Float32Array(), edges: new Float32Array(), triangles: 0 }
  const flat: Project = ([x, , z]) => ({ x: 100 + x * 20, y: 400 - z * 20, visible: true })
  const wish = (change: Partial<DimensionLine>, text = '10 mm'): DimensionWish => ({ line: line(change), text, activeText: `Width ${text}` })
  const width = (text: string) => text.length * 7
  const view = { width: 600, top: 40, bottom: 500 }

  it('stacks lines that go the same way, the short one inside', () => {
    const [long, short] = placeLines([line({}), line({ end: [4, 0, 0], measured: 4 })], box)
    expect(short!.start[1]).toBeLessThan(0)
    expect(long!.start[1]).toBeLessThan(short!.start[1])
  })

  it('moves lines that start inside the part to its outside', () => {
    const [placed] = placeLines([line({ start: [0, 8, 0], end: [10, 8, 0] })], box)
    expect(placed!.start[1]).toBeLessThan(0)
  })

  it('always draws the one that is pointed at, inside the free area', () => {
    const wishes = [wish({}), wish({ parameter: 'small', end: [0.1, 0, 0], measured: 0.1 })]
    const quiet = layoutDimensions(wishes, box, flat, width, new Set(), view)
    expect(quiet.map(({ parameter }) => parameter)).toEqual(['width'])
    const pointed = layoutDimensions(wishes, box, flat, width, new Set(['small']), { ...view, bottom: 300 })
    const label = pointed.find(({ active }) => active)!.label
    expect(label.y + label.height / 2).toBeLessThanOrEqual(300)
  })

  it('leaves out labels that would cover each other', () => {
    const drawn = layoutDimensions([wish({}), wish({ parameter: 'same', start: [0, 0, 0.1], end: [10, 0, 0.1] })], box, flat, width, new Set(), view)
    expect(drawn).toHaveLength(1)
  })

  it('shows a length only where it can be read', () => {
    expect(inFlatView(line({}), [1, 0, 0], [], cube)).toBeNull()
    expect(inFlatView(line({}), [0, 0, 1], [], cube)?.offset_direction).toEqual([0, -1, 0])
    const moved = inFlatView(line({}), [0, -1, 0], [], cube)
    expect(moved?.offset_direction[1]).toBeCloseTo(0)
    expect(moved?.offset_direction[2]).toBeCloseTo(-1)
  })

  it.each(['wall_bracket', 'flange', 'electronics_box'])('puts each dimension of %s in one flat view at most', (id) => {
    const result = build(example(id).recipe)
    const views = dimensionsPerView(result)
    const all = Object.values(views).flatMap((list) => list.map(({ line: { parameter } }) => parameter))
    expect(new Set(all).size).toBe(all.length)
    expect(all.length).toBeGreaterThan(result.dimensions.length / 2)
  })
})

it('finds the box of nothing', () => expect(boxOf(new Float32Array())).toEqual({ min: [0, 0, 0], max: [0, 0, 0] }))

it('writes an R for a rounding only, never for a chamfer', () => {
  const result = build(bracket())
  const line: DimensionLine = { parameter: 'edge', label: 'Edge', kind: 'radius', start: [0, 0, 0], end: [1, 0, 0], offset_direction: [1, 0, 0], measured: 1, faces: ['edge.surface'] }
  const text = (type: string | null) => {
    const recipe = type && ({ ...bracket(), features: [{ id: 'edge', type }] } as unknown as Recipe)
    return dimensionWishes({ ...result, dimensions: [line] }, 'mm', recipe || null)[0]!.text
  }
  expect([text('fillet'), text('chamfer'), text(null)]).toEqual(['R 1 mm', '1 mm', '1 mm'])
})

it('moves the lines of a through hole to its other opening, and into the plane of the opening', () => {
  const shape = partShape(build(bracket()).mesh!)
  const holes: MeasuredHole[] = [{ feature: 'hole', position: [18, 25, 50], axis: [0, -1, 0], diameter: 4.5, depth: 5, through: true, head_diameter: null }]
  const edge: DimensionLine = { parameter: 'edge', label: 'Edge', kind: 'linear', start: [18, 25, 50], end: [30, 25, 50], offset_direction: [0, 1, 0], measured: 12, faces: [] }
  const { line, other } = atHole(edge, holes, shape)
  expect(line.start).toEqual([18, 25, 50])
  expect(line.offset_direction.map((v) => Math.round(v) + 0)).toEqual([0, 0, 1])
  expect(other?.start).toEqual([18, 20, 50])
  expect(other?.end).toEqual([30, 20, 50])
  expect(atHole(edge, [{ ...holes[0]!, through: false }], shape).other).toBeUndefined()
  const width = { ...edge, start: [-30, -25, 0] as [number, number, number], end: [30, -25, 0] as [number, number, number] }
  expect(atHole(width, holes, shape)).toEqual({ line: width })
})

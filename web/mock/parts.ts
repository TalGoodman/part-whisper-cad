// The example parts as surfaces, with the sizes of the recipe. Only for development and tests.
import type { DimensionLine, MeasuredHole, Recipe } from '../src/api/schema.ts'
import { circle, rectangle, rounded, slot, Surface, type P2, type P3 } from './surface.ts'

export interface MockPart {
  surface: Surface
  dimensions: DimensionLine[]
  holes: MeasuredHole[]
  measured: Record<string, number>
}

type Values = Record<string, number>

export class CantBuild extends Error {
  readonly parameter: string | null
  constructor(message: string, parameter: string | null = null) {
    super(message)
    this.parameter = parameter
  }
}

const line = (
  parameter: string | null,
  label: string,
  kind: DimensionLine['kind'],
  start: P3,
  end: P3,
  away: P3,
  faces: string[],
): DimensionLine => ({
  parameter,
  label,
  kind,
  start,
  end,
  offset_direction: away,
  measured: Math.round(Math.hypot(...end.map((v, i) => v - start[i]!)) * 1000) / 1000,
  faces,
})

function bracket(v: Values): MockPart {
  const [W, H, D, T, R, HD, HE, HT] = ['width', 'height', 'depth', 'thickness', 'rib_thickness', 'hole_diameter', 'hole_edge', 'hole_top'].map((id) => v[id]!) as [number, number, number, number, number, number, number, number]
  const s = new Surface()
  const x0 = -W / 2
  const x1 = W / 2
  const y0 = -D / 2
  const y1 = D / 2
  const yi = y1 - T
  const along = D - T - 5
  const up = H - T - 20
  const xr = x0 + R
  const hx = [HE - W / 2, W / 2 - HE]
  const hz = H - HT
  const side: P2[] = [[y0, 0], [y1, 0], [y1, H], [yi, H], [yi, T + up], [yi, T], [yi - along, T], [y0, T]]
  s.flat('body.left', side, [], (y, z) => [x0, y, z], true)
  s.flat('body.right', side, [], (y, z) => [x1, y, z])
  const drills = hx.map((x) => circle(x, hz, HD, 32))
  s.flat('body.back', rectangle(x0, 0, x1, H), drills, (x, z) => [x, y1, z], true)
  s.flat('body.inner_wall', [[xr, T], [x1, T], [x1, H], [x0, H], [x0, T + up], [xr, T + up]], drills, (x, z) => [x, yi, z])
  s.flat('body.bottom', rectangle(x0, y0, x1, y1), [], (x, y) => [x, y, 0], true)
  s.flat('body.top', rectangle(x0, yi, x1, y1), [], (x, y) => [x, y, H])
  s.flat('body.front', rectangle(x0, 0, x1, T), [], (x, z) => [x, y0, z])
  s.flat('body.inner_floor', [[x0, y0], [x1, y0], [x1, yi], [xr, yi], [xr, yi - along], [x0, yi - along]], [], (x, y) => [x, y, T])
  const rib: P2[] = [[yi, T], [yi, T + up], [yi - along, T]]
  s.flat('rib.side_low', rib, [], (y, z) => [x0, y, z], true)
  s.flat('rib.side_high', rib, [], (y, z) => [xr, y, z])
  const slope: [P3, P3, P3, P3] = [[x0, yi - along, T], [xr, yi - along, T], [xr, yi, T + up], [x0, yi, T + up]]
  s.flat('rib.slope', rectangle(0, 0, 1, 1), [], (a, b) => slope[b ? (a ? 2 : 3) : a ? 1 : 0]!)
  for (const drill of drills) {
    s.band('screw_holes.wall', drill.map(([x, z]) => [x, yi, z]), drill.map(([x, z]) => [x, y1, z]), false)
    s.loop(drill.map(([x, z]) => [x, yi, z]))
    s.loop(drill.map(([x, z]) => [x, y1, z]))
  }
  const outline: P2[] = [[y0, 0], [y1, 0], [y1, H], [yi, H], [yi, T], [y0, T]]
  for (const x of [x0, x1]) s.loop((x === x0 ? [[y0, 0], [y1, 0], [y1, H], [yi, H], [yi, T + up], [yi - along, T], [y0, T]] as P2[] : outline).map(([y, z]) => [x, y, z]))
  for (const [y, z] of outline) if (y !== yi || z !== T) s.line([x0, y, z], [x1, y, z])
  s.line([xr, yi, T], [x1, yi, T])
  s.loop([[xr, yi - along, T], [xr, yi, T], [xr, yi, T + up]])
  s.line(slope[0], slope[1])
  s.line(slope[2], slope[3])
  const ground = ['body.left', 'body.right']
  return {
    surface: s,
    dimensions: [
      line('width', 'Width', 'linear', [x0, y0, 0], [x1, y0, 0], [0, -1, 0], ground),
      line('height', 'Height', 'linear', [x1, y1, 0], [x1, y1, H], [1, 0, 0], ['body.top']),
      line('depth', 'Shelf depth', 'linear', [x1, y0, 0], [x1, y1, 0], [1, 0, 0], ['body.front']),
      line('thickness', 'Thickness', 'linear', [x1, y0, 0], [x1, y0, T], [1, 0, 0], ['body.inner_floor', 'body.inner_wall']),
      line('rib_thickness', 'Rib thickness', 'linear', [x0, yi - along, T], [xr, yi - along, T], [0, -1, 0], ['rib.side_high', 'rib.slope']),
      line('hole_diameter', 'Screw hole', 'diameter', [hx[1]! - HD / 2, yi, hz], [hx[1]! + HD / 2, yi, hz], [0, -1, 0], ['screw_holes.wall']),
      line('hole_edge', 'Hole to side edge', 'linear', [hx[1]!, yi, hz], [x1, yi, hz], [0, 0, 1], ['screw_holes.wall']),
      line('hole_top', 'Hole to top edge', 'linear', [hx[0]!, yi, hz], [hx[0]!, yi, H], [-1, 0, 0], ['screw_holes.wall']),
    ],
    holes: hx.map((x) => ({ feature: 'screw_holes', position: [x, y1, hz], axis: [0, -1, 0], diameter: HD, depth: T, through: true, head_diameter: null })),
    measured: v,
  }
}

function flange(v: Values): MockPart {
  const s = new Surface()
  const [P, T, H, Z, B, C, E, X] = ['plate_diameter', 'plate_thickness', 'hub_diameter', 'total_height', 'bore_diameter', 'bolt_circle', 'bolt_hole', 'chamfer_size'].map((id) => v[id]!) as [number, number, number, number, number, number, number, number]
  const bolts = [0, 1, 2, 3].map((k): P2 => [(Math.cos((k * Math.PI) / 2) * C) / 2, (Math.sin((k * Math.PI) / 2) * C) / 2])
  const ring = (diameter: number, z: number): P3[] => circle(0, 0, diameter, 96).map(([x, y]) => [x, y, z])
  const drills = bolts.map(([x, y]) => circle(x, y, E, 32))
  const flat = (z: number) => (x: number, y: number): P3 => [x, y, z]
  s.flat('plate.bottom', circle(0, 0, P, 96), [circle(0, 0, B, 96), ...drills], flat(0), true)
  s.flat('plate.top', circle(0, 0, P, 96), [circle(0, 0, H, 96), ...drills], flat(T))
  s.band('plate.side', ring(P, 0), ring(P, T))
  s.band('hub.side', ring(H, T), ring(H, Z - X))
  s.band('hub_edge.surface', ring(H, Z - X), ring(H - 2 * X, Z))
  s.flat('hub.top', circle(0, 0, H - 2 * X, 96), [circle(0, 0, B, 96)], flat(Z))
  s.band('bore.wall', ring(B, 0), ring(B, Z), true)
  for (const loop of [ring(P, 0), ring(P, T), ring(H, T), ring(H, Z - X), ring(H - 2 * X, Z), ring(B, 0), ring(B, Z)]) s.loop(loop)
  for (const drill of drills) {
    const [low, high] = [0, T].map((z) => drill.map(([x, y]): P3 => [x, y, z])) as [P3[], P3[]]
    s.band('bolt_holes.wall', low, high, true)
    s.loop(low)
    s.loop(high)
  }
  return {
    surface: s,
    dimensions: [
      line('plate_diameter', 'Plate diameter', 'linear', [-P / 2, 0, 0], [P / 2, 0, 0], [0, -1, 0], ['plate.side']),
      line('plate_thickness', 'Plate thickness', 'linear', [-P / 2, 0, 0], [-P / 2, 0, T], [-1, 0, 0], ['plate.top']),
      line('hub_diameter', 'Hub diameter', 'linear', [-H / 2, 0, Z], [H / 2, 0, Z], [0, 0, 1], ['hub.side']),
      line('total_height', 'Total height', 'linear', [P / 2, 0, 0], [P / 2, 0, Z], [1, 0, 0], ['hub.top']),
      line('bore_diameter', 'Bore', 'diameter', [-B / 2, 0, Z], [B / 2, 0, Z], [0, 0, 1], ['bore.wall']),
      line('bolt_circle', 'Bolt circle', 'linear', [-C / 2, 0, T], [C / 2, 0, T], [0, 1, 0], ['bolt_holes.wall']),
      line('bolt_hole', 'Bolt hole', 'diameter', [0, -C / 2 - E / 2, T], [0, -C / 2 + E / 2, T], [0, 0, 1], ['bolt_holes.wall']),
      line('chamfer_size', 'Edge chamfer', 'radius', [H / 2, 0, Z - X], [H / 2 - X, 0, Z], [1, 0, 1], ['hub_edge.surface']),
    ],
    holes: [
      { feature: 'bore', position: [0, 0, Z], axis: [0, 0, -1], diameter: B, depth: Z, through: true, head_diameter: null },
      ...bolts.map(([x, y]): MeasuredHole => ({ feature: 'bolt_holes', position: [x, y, T], axis: [0, 0, -1], diameter: E, depth: T, through: true, head_diameter: null })),
    ],
    measured: v,
  }
}

function box(v: Values): MockPart {
  const s = new Surface()
  const [L, W, H, T, R, PD, PH, PI, CW] = ['length', 'width', 'height', 'wall', 'corner_radius', 'post_diameter', 'post_height', 'post_inset', 'cable_width'].map((id) => v[id]!) as [number, number, number, number, number, number, number, number, number]
  const parts = 8
  const ri = Math.max(0.2, R - T)
  const outer = rounded(L, W, R, parts)
  const inner = rounded(L - 2 * T, W - 2 * T, ri, parts)
  const at = (z: number) => ([x, y]: P2): P3 => [x, y, z]
  const sides = ['back', 'left', 'front', 'right']
  // Point i starts a corner piece, except the last one of every corner, which starts a flat side.
  const isSide = (i: number) => i % (parts + 1) === parts
  const name = (i: number) => (isSide(i) ? `body.${sides[Math.floor(i / (parts + 1))]!}` : 'corners.surface')
  const opening = slot(0, H / 2, Math.min(CW, W - 2 * R - 2), 5)
  const bandWithout = (loop: P2[], low: number, high: number, names: (i: number) => string, skip: string, flip: boolean) => {
    loop.forEach((a, i) => {
      if (names(i) === skip) return
      const b = loop[(i + 1) % loop.length]!
      const quad: [P3, P3, P3, P3] = [at(low)(a), at(low)(b), at(high)(b), at(high)(a)]
      s.flat(names(i), rectangle(0, 0, 1, 1), [], (u, w) => quad[w ? (u ? 2 : 3) : u ? 1 : 0]!, flip)
    })
  }
  bandWithout(outer, 0, H, name, 'body.right', false)
  const innerName = (i: number) => (isSide(i) ? `shell.inner_${sides[Math.floor(i / (parts + 1))]!}` : 'corners.surface')
  bandWithout(inner, T, H, innerName, 'shell.inner_right', true)
  s.flat('body.right', rectangle(R - W / 2, 0, W / 2 - R, H), [opening], (y, z) => [L / 2, y, z])
  s.flat('shell.inner_right', rectangle(T + ri - W / 2, T, W / 2 - T - ri, H), [opening], (y, z) => [L / 2 - T, y, z], true)
  s.band('cable_opening.wall', opening.map(([y, z]) => [L / 2 - T, y, z]), opening.map(([y, z]) => [L / 2, y, z]), true)
  const spots = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, b]): P2 => [a! * (L / 2 - PI), b! * (W / 2 - PI)])
  const posts = spots.map(([x, y]) => circle(x, y, PD, 32))
  const drills = spots.map(([x, y]) => circle(x, y, 2.5, 32))
  s.flat('body.bottom', outer, [], (x, y) => [x, y, 0], true)
  s.flat('body.top', outer, [inner], (x, y) => [x, y, H])
  s.flat('shell.inner_bottom', inner, posts, (x, y) => [x, y, T])
  posts.forEach((post, i) => {
    const drill = drills[i]!
    s.band('posts.side', post.map(at(T)), post.map(at(T + PH)))
    s.flat('posts.top', post, [drill], (x, y) => [x, y, T + PH])
    s.band('posts.hole', drill.map(at(T + 1)), drill.map(at(T + PH)), true)
    s.flat('posts.hole', drill, [], (x, y) => [x, y, T + 1])
    for (const loop of [post.map(at(T)), post.map(at(T + PH)), drill.map(at(T + PH))]) s.loop(loop)
  })
  for (const loop of [outer.map(at(0)), outer.map(at(H)), inner.map(at(H)), inner.map(at(T)), opening.map(([y, z]): P3 => [L / 2, y, z]), opening.map(([y, z]): P3 => [L / 2 - T, y, z])]) s.loop(loop)
  const post = spots[0]!
  return {
    surface: s,
    dimensions: [
      line('length', 'Length', 'linear', [-L / 2, -W / 2, 0], [L / 2, -W / 2, 0], [0, -1, 0], ['body.left', 'body.right']),
      line('width', 'Width', 'linear', [L / 2, -W / 2, 0], [L / 2, W / 2, 0], [1, 0, 0], ['body.front', 'body.back']),
      line('height', 'Height', 'linear', [L / 2, W / 2, 0], [L / 2, W / 2, H], [1, 0, 0], ['body.top']),
      line('wall', 'Wall thickness', 'linear', [0, -W / 2, H], [0, T - W / 2, H], [0, 0, 1], ['shell.inner_bottom', 'shell.inner_left', 'shell.inner_right', 'shell.inner_front', 'shell.inner_back']),
      line('corner_radius', 'Corner rounding', 'radius', [R - L / 2, R - W / 2, H], [R - L / 2 - R * Math.SQRT1_2, R - W / 2 - R * Math.SQRT1_2, H], [0, 0, 1], ['corners.surface']),
      line('post_diameter', 'Post diameter', 'diameter', [post[0] - PD / 2, post[1], T + PH], [post[0] + PD / 2, post[1], T + PH], [0, 0, 1], ['posts.side']),
      line('post_height', 'Post height', 'linear', [post[0] + PD / 2, post[1], T], [post[0] + PD / 2, post[1], T + PH], [0, 0, 0], ['posts.top']),
      line('post_inset', 'Post to outer edge', 'linear', [-L / 2, post[1], T + PH], [post[0], post[1], T + PH], [0, 0, 1], ['posts.side']),
    ],
    holes: spots.map(([x, y]) => ({ feature: 'posts', position: [x, y, T + PH], axis: [0, 0, -1], diameter: 2.5, depth: PH - 1, through: false, head_diameter: null })),
    measured: v,
  }
}

/** Only in the made-up server: it has a count and an angle, which the first three parts lack. */
function plate(v: Values): MockPart {
  const s = new Surface()
  const [L, W, T, N, A] = ['length', 'width', 'thickness', 'slots', 'angle'].map((id) => v[id]!) as [number, number, number, number, number]
  const outline = rounded(L, W, 4)
  const pitch = L / N
  const slots = Array.from({ length: N }, (_, i) => slot((i + 0.5) * pitch - L / 2, 0, W * 0.6, 4, 90 - A))
  s.flat('plate.bottom', outline, slots, (x, y) => [x, y, 0], true)
  s.flat('plate.top', outline, slots, (x, y) => [x, y, T])
  s.band('plate.side', outline.map(([x, y]) => [x, y, 0]), outline.map(([x, y]) => [x, y, T]))
  for (const loop of [outline, ...slots]) for (const z of [0, T]) s.loop(loop.map(([x, y]) => [x, y, z]))
  for (const loop of slots) s.band('slots.wall', loop.map(([x, y]) => [x, y, 0]), loop.map(([x, y]) => [x, y, T]), true)
  return {
    surface: s,
    dimensions: [
      line('length', 'Length', 'linear', [-L / 2, -W / 2, 0], [L / 2, -W / 2, 0], [0, -1, 0], ['plate.side']),
      line('width', 'Width', 'linear', [L / 2, -W / 2, 0], [L / 2, W / 2, 0], [1, 0, 0], ['plate.side']),
      line('thickness', 'Thickness', 'linear', [L / 2, -W / 2, 0], [L / 2, -W / 2, T], [1, 0, 0], ['plate.top']),
      { ...line('slots', 'Slots', 'count', [pitch / 2 - L / 2, 0, T], [L / 2 - pitch / 2, 0, T], [0, 1, 0], ['slots.wall']), measured: N },
    ],
    holes: [],
    measured: v,
  }
}

export function buildMock(recipe: Recipe): MockPart {
  const values = Object.fromEntries(recipe.parameters.map((parameter) => [parameter.id, parameter.value]))
  const has = (...ids: string[]) => ids.every((id) => id in values)
  if (has('rib_thickness', 'hole_top')) return bracket(values)
  if (has('plate_diameter', 'bolt_circle')) {
    if (values.bolt_circle! - values.bolt_hole! <= values.hub_diameter! + 1)
      throw new CantBuild('The bolt holes run into the hub. Make the bolt circle larger or the hub smaller.', 'bolt_circle')
    return flange(values)
  }
  if (has('post_inset', 'cable_width')) return box(values)
  if (has('slots', 'angle')) return plate(values)
  throw new CantBuild('The made-up server only knows its own example parts.')
}

// Made-up answers that fit the message types of the real server. The numbers are rough guesses and
// say nothing about real parts. The sentences are real ones, so that they are translated too.
import { createHash } from 'node:crypto'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { toBase64 } from '../src/api/arrays.ts'
import type {
  BuildResult,
  ChatRequest,
  ChatResult,
  ChecksResult,
  Example,
  LighterResult,
  PrintDirection,
  Recipe,
  RequirementRow,
  SettingsView,
  StressField,
  Usage,
} from '../src/api/schema.ts'
import { factorText } from '../src/units.ts'
import { buildMock, CantBuild, type MockPart } from './parts.ts'

const NO_LOAD = 'No load is given for this part. Say in the chat what it has to hold, and the strength check starts.'
const PRINTED_FLAT = 'Printed standing as drawn, the part needs no supports, and it lies well on the print bed.'
const LIGHTER = 'The part now weighs 37 g instead of 43 g, which is 15% less. Its strength still looks OK: it has 3.3 times the strength it needs, and 3 times is wanted. Under the load it bends 0.96 mm instead of 0.63 mm.'

const DENSITY = { PLA: 1.24, PETG: 1.27, ABS: 1.04, AL6061: 2.7, S235: 7.85 }
const STRENGTH = { PLA: 50, PETG: 45, ABS: 38, AL6061: 276, S235: 235 }

export const hash = (recipe: Recipe): string =>
  createHash('sha256').update(JSON.stringify({ ...recipe, name: '', summary: '', assumptions: [] })).digest('hex').slice(0, 16)

const value = (recipe: Recipe, id: string): number => recipe.parameters.find((parameter) => parameter.id === id)?.value ?? 0
const round = (number: number, digits = 2): number => Number(number.toFixed(digits))

/** The server fills in every default. The files leave them out. */
function complete(recipe: Recipe): Recipe {
  const { requirements: needs } = recipe
  return {
    ...recipe,
    parameters: recipe.parameters.map((parameter) => ({ ...parameter, unit: parameter.unit ?? 'mm', measure: parameter.measure ?? null })),
    requirements: {
      ...needs,
      load: needs.load ? { ...needs.load, said: needs.load.said ?? null, mass_kg: needs.load.mass_kg ?? null, force_n: needs.load.force_n ?? null, direction: needs.load.direction ?? [0, 0, -1] } : null,
      screws: needs.screws ?? [],
      dimensions: needs.dimensions ?? [],
      max_size: needs.max_size ?? null,
      no_supports: needs.no_supports ?? false,
      special_use: needs.special_use ?? null,
    },
  }
}

const KNOWN = ['wall_bracket.json', 'electronics_box.json', 'flange.json']

export function loadExamples(): Example[] {
  const folder = join(import.meta.dirname, '../../src/part_whisper/examples')
  const files = readdirSync(folder).filter((name) => KNOWN.includes(name))
  files.sort((a, b) => KNOWN.indexOf(a) - KNOWN.indexOf(b))
  const paths = [...files.map((name) => join(folder, name)), join(import.meta.dirname, 'plate.json')]
  return paths.map((path) => {
    const example = JSON.parse(readFileSync(path, 'utf-8')) as Example
    const recipe = complete(example.recipe)
    return { info: example.info, recipe, recorded_chat: example.info.id === 'wall_bracket' ? recorded(recipe) : [] }
  })
}

const change = (recipe: Recipe, values: Record<string, number>): Recipe => ({
  ...recipe,
  parameters: recipe.parameters.map((parameter) => (parameter.id in values ? { ...parameter, value: values[parameter.id]! } : parameter)),
})

function recorded(recipe: Recipe): Example['recorded_chat'] {
  const wider = change(recipe, { width: 80 })
  return [
    { message: 'A wall bracket holding 5 kg, with two M4 screw holes, 3D-printable without supports.', reply: 'Here is an L-shaped bracket for 5 kg with a stiffening rib on its left side and two M4 holes. I chose the sizes and the material, they are listed under assumptions.', recipe: wider, changed_parameters: ['width'], action: 'none' },
    { message: 'add a fillet', reply: 'I rounded the inner corner between the wall and the shelf with a radius of 4 mm, because the stress is highest there.', recipe: change(wider, { rib_thickness: 7 }), changed_parameters: ['rib_thickness'], action: 'none' },
  ]
}

// ------------------------------------------------------------------ building

export function build(recipe: Recipe): BuildResult {
  const start = performance.now()
  const empty: BuildResult = { recipe_hash: hash(recipe), ok: false, problems: [], measurements: null, mesh: null, dimensions: [], rows: [], weight_g: null, build_seconds: 0 }
  let part: MockPart
  try {
    part = buildMock(recipe)
  } catch (error) {
    if (!(error instanceof CantBuild)) throw error
    return { ...empty, problems: [{ level: 'error', code: 'cant_build', message: error.message, feature: null, parameter: error.parameter }] }
  }
  const { volume, area, center, size } = part.surface.measure()
  const rows: RequirementRow[] = []
  for (const screw of recipe.requirements.screws) {
    const holes = part.holes.filter((hole) => screw.holes.includes(hole.feature))
    const diameter = holes[0]?.diameter ?? 0
    const fits = holes.length === screw.count && diameter >= Number(screw.size.slice(1))
    rows.push({ id: `screws_${screw.size}`, asked: `Holes for ${screw.count} ${screw.size} screws`, got: `${holes.length} holes of ${round(diameter)} mm`, status: fits ? 'met' : 'not_met', detail: fits ? `${screw.size} screws fit.` : null, target: screw.count, measured: holes.length })
  }
  for (const parameter of recipe.parameters.filter((other) => other.source === 'user' && other.measure))
    rows.push({ id: `parameter_${parameter.id}`, asked: `${parameter.label}: ${round(parameter.value)} ${parameter.unit === 'count' ? '' : 'mm'}`.trim(), got: `${round(part.measured[parameter.id]!)} ${parameter.unit === 'count' ? '' : 'mm'}`.trim(), status: 'met', detail: null, target: parameter.value, measured: part.measured[parameter.id]! })
  return {
    ...empty,
    ok: true,
    measurements: { size, volume_mm3: volume, area_mm2: area, center_of_mass: center, solid_count: 1, valid: true, watertight: true, holes: part.holes, parameters: part.measured },
    mesh: part.surface.mesh(),
    dimensions: part.dimensions,
    rows,
    weight_g: round((volume / 1000) * DENSITY[recipe.requirements.material], 1),
    build_seconds: round((performance.now() - start) / 1000, 4),
  }
}

// ------------------------------------------------------------------ checks

/** Splits large triangles, so that colors and bending have enough points. */
function split(positions: number[], longest: number): number[] {
  const result: number[] = []
  const work: number[][] = []
  for (let i = 0; i < positions.length; i += 9) work.push(positions.slice(i, i + 9))
  while (work.length) {
    const t = work.pop()!
    const sides = [0, 1, 2].map((k) => Math.hypot(...[0, 1, 2].map((a) => t[k * 3 + a]! - t[((k + 1) % 3) * 3 + a]!)))
    const k = sides.indexOf(Math.max(...sides))
    if (sides[k]! <= longest) {
      result.push(...t)
      continue
    }
    const [a, b, c] = [k, (k + 1) % 3, (k + 2) % 3].map((n) => t.slice(n * 3, n * 3 + 3)) as [number[], number[], number[]]
    const middle = a.map((v, i) => (v + b[i]!) / 2)
    work.push([...a, ...middle, ...c], [...middle, ...b, ...c])
  }
  return result
}

function stressField(part: MockPart, top: number, bending: number, sideways: boolean): StressField {
  const { min, max, size } = part.surface.measure()
  const positions = split(part.surface.positions, Math.hypot(...size) / 26)
  const count = positions.length / 3
  const stress = new Float32Array(count)
  const moved = new Float32Array(count * 3)
  const excluded = new Uint8Array(count)
  for (let i = 0; i < count; i++) {
    const [x, y, z] = positions.slice(i * 3, i * 3 + 3) as [number, number, number]
    if (sideways) {
      const up = (z - min[2]) / size[2]
      stress[i] = top * (1 - up) ** 1.5 * (0.15 + Math.abs(x) / max[0])
      moved[i * 3] = bending * up ** 2
      continue
    }
    const out = (max[1] - y) / size[1]
    const shelf = z < size[2] * 0.3
    const corner = Math.exp(-(((y - max[1]) / size[1] + 0.12) ** 2) / 0.05)
    stress[i] = top * (shelf ? 0.08 + 0.85 * corner : 0.1 + 0.45 * Math.max(0, 1 - z / size[2])) * (0.75 + (0.25 * (x - min[0])) / size[0])
    moved[i * 3 + 2] = -bending * out ** 2 * (0.7 + (0.3 * (x - min[0])) / size[0])
    moved[i * 3 + 1] = shelf ? 0 : (-bending * 0.25 * z) / size[2]
    excluded[i] = y > max[1] - 0.2 && z < 1 ? 1 : 0
  }
  return {
    positions: toBase64(new Float32Array(positions)),
    indices: toBase64(Uint32Array.from({ length: count }, (_, i) => i)),
    stress: toBase64(stress),
    displacement: toBase64(moved),
    excluded: toBase64(excluded),
    vertex_count: count,
    triangle_count: count / 3,
    color_max: round(top, 2),
    suggested_exaggeration: Math.max(1, Math.round((Math.hypot(...size) * 0.08) / bending)),
  }
}

const NOT_CHECKED = [
  'Wall screws, anchors and the wall itself. The calculation holds the whole marked face, but screws hold it only at a few points.',
  'Impact, for example when something falls on the part or pulls at it suddenly.',
  'Repeated loads. A part can break after many loads that it holds once.',
  'Heat. PLA gets soft from about 55 °C.',
  'The weight of the part itself.',
]

export function checks(recipe: Recipe, settings: SettingsView): ChecksResult {
  const recipe_hash = hash(recipe)
  const part = buildMock(recipe)
  const { material, load } = recipe.requirements
  const printed = material !== 'AL6061' && material !== 'S235'
  const required = printed ? settings.checks.safety_factor_plastic : settings.checks.safety_factor_metal
  const rows: RequirementRow[] = []
  const common = { recipe_hash, uncertain: false, material, warnings: [] as string[], not_checked: NOT_CHECKED }
  let stress: ChecksResult['stress'] = {
    ...common, verdict: 'could_not_check', headline: 'Could not check', reason: NO_LOAD, print_direction: null, load_n: null, safety_factor: null, required_factor: null, judged_stress: null, peak_stress: null, strength: null, max_bending_mm: null, weak_spot: null, mesh_elements: [], mesh_difference: null, field: null, seconds: 0,
  }
  if (load) {
    const force = load.force_n ?? load.mass_kg! * 9.81
    const sideways = 'hub_diameter' in part.measured
    const t = value(recipe, sideways ? 'plate_thickness' : 'thickness')
    const reach = sideways ? value(recipe, 'total_height') : value(recipe, 'depth') * 0.83 - t
    const wide = sideways ? value(recipe, 'hub_diameter') : value(recipe, 'width')
    const stiff = sideways ? 1 : 1 + value(recipe, 'rib_thickness') * 0.42
    const judged = ((force * reach) / ((wide * t ** 2) / 6)) / stiff
    const strength = STRENGTH[material] * (printed ? 0.5 : 1)
    const factor = strength / judged
    const bending = Math.max(0.002, (force * reach ** 3) / (3 * (printed ? 2300 : 69000) * ((wide * t ** 3) / 12)) / stiff)
    const verdict: 'looks_ok' | 'borderline' | 'likely_too_weak' = factor >= required ? 'looks_ok' : factor >= (required * 2) / 3 ? 'borderline' : 'likely_too_weak'
    const headline = { looks_ok: 'Looks OK', borderline: 'Borderline', likely_too_weak: 'Likely too weak' }[verdict]
    const { max } = part.surface.measure()
    stress = {
      ...common, verdict, headline, reason: null, print_direction: [1, 0, 0], load_n: round(force, 1), safety_factor: round(factor, 1), required_factor: required, judged_stress: round(judged), peak_stress: round(judged * 2.2), strength, max_bending_mm: round(bending, 3),
      weak_spot: sideways
        ? { position: [max[0] * 0.5, 0, t], sentence: 'The weakest spot is at a hole, near the top.', suggestion: 'To make it even stronger, make the part thicker there.' }
        : { position: [max[0], max[1] - t, t], sentence: 'The weakest spot is where the floor meets the rib, on the left, at the front, near the bottom.', suggestion: 'To make it even stronger, raise “Thickness”, or round the sharp inner corner there with a fillet of about 7.5 mm radius if there is room for it, because a much smaller one does not help.' },
      warnings: printed && load.constant ? [`${material} slowly gives way under a constant load. This part can bend more and more over weeks and months, also at room temperature, and may break later. This was not calculated. For a load that stays on, PETG or ABS in a thicker shape, or metal, is the better choice.`] : [],
      mesh_elements: [6120, 9874], mesh_difference: 0.04, field: stressField(part, judged * 1.1, bending, sideways), seconds: 6.3,
    }
    rows.push({ id: 'load', asked: load.mass_kg ? `Holds ${load.mass_kg} kg` : `Holds ${round(force)} newtons`, got: `${headline}: ${factorText(factor / required)} times the strength it needs${printed ? ' when it is printed lying on its left side' : ''}, bends ${round(bending, 2)} mm`, status: verdict === 'looks_ok' ? 'met' : verdict === 'borderline' ? 'warning' : 'not_met', detail: null, target: required, measured: round(factor, 1) })


  }
  const isBracket = 'rib_thickness' in part.measured
  const overhang: number[] = []
  if (!isBracket && 'bore_diameter' in part.measured) part.surface.faces.forEach((face, i) => part.surface.names[face] === 'plate.bottom' && i % 2 === 0 && overhang.push(i))
  const { size } = part.surface.measure()
  const direction = (id: PrintDirection['id'], up: [number, number, number], label: string, area: number, height: number): PrintDirection => ({
    id, up, label, overhang_mm2: area, bed_contact_mm2: 1150, height_mm: round(height), fits_printer: height <= settings.checks.printer.bed_mm[2], needs_supports: area > 0, could_fall: false, strength_factor: null,
  })
  const directions = [
    direction('x+', [1, 0, 0], 'lying on its left side', isBracket ? 0 : 310, size[0]),
    direction('x-', [-1, 0, 0], 'lying on its right side', isBracket ? 1310 : 310, size[0]),
    direction('y+', [0, 1, 0], 'lying on its front', 2400, size[1]),
    direction('y-', [0, -1, 0], 'lying on its back', isBracket ? 0 : 900, size[1]),
    direction('z+', [0, 0, 1], 'standing as drawn', isBracket ? 2310 : 0, size[2]),
    direction('z-', [0, 0, -1], 'upside down', 1900, size[2]),
  ]
  const chosen = isBracket ? directions[0]! : directions[4]!
  const fits = chosen.fits_printer && size[0] <= settings.checks.printer.bed_mm[0]
  const printing: ChecksResult['printing'] = printed
    ? {
        recipe_hash,
        status: fits ? 'ok' : 'not_possible',
        headline: fits ? 'Prints without supports' : 'Too large for the printer',
        reason: null,
        chosen: chosen.id,
        explanation: isBracket
          ? 'Printed lying on its left side, the part needs no supports and is stronger than lying on its back, because there the load pulls more at the joints between the layers.'
          : PRINTED_FLAT,
        directions,
        thinnest_wall_mm: round(Math.min(...['thickness', 'rib_thickness', 'wall'].map((id) => value(recipe, id) || 99))),
        overhang_triangles: toBase64(new Uint32Array(overhang)),
        problems: [],
      }
    : { recipe_hash, status: 'not_printed', headline: 'Not printed', reason: 'Parts of aluminum 6061 are machined or welded, not printed. How well this shape can be made that way was not checked.', chosen: null, explanation: null, directions: [], thinnest_wall_mm: null, overhang_triangles: null, problems: [] }
  if (recipe.requirements.no_supports) rows.push({ id: 'no_supports', asked: '3D-printable without supports', got: fits ? `No supports needed, printed ${chosen.label}` : 'Does not fit the printer', status: fits ? 'met' : 'not_met', detail: null, target: null, measured: null })
  return { recipe_hash, stress, printing, rows }
}

export function lighter(recipe: Recipe): LighterResult {
  const before_g = build(recipe).weight_g!
  const thickness = value(recipe, 'thickness')
  const locked = recipe.parameters.some((parameter) => parameter.id === 'thickness' && parameter.source === 'user')
  if (!thickness || thickness <= 4 || locked)
    return { found: false, recipe: null, before_g, after_g: null, tried: 14, passed: 0, explanation: 'No lighter version passes. 14 versions were tried, and each of them was too weak, too thin to make, needed supports, could fall over while printing, or broke one of your requirements.', changes: [] }
  const light = change(recipe, { thickness: 4, rib_thickness: 4 })
  return { found: true, recipe: light, before_g, after_g: build(light).weight_g, tried: 14, passed: 5, explanation: LIGHTER.replace('37 g', `${round(build(light).weight_g!, 0)} g`).replace('43 g', `${round(before_g, 0)} g`).replace('15%', `${round(100 - (100 * build(light).weight_g!) / before_g, 0)}%`), changes: [`Thickness: 4 mm instead of ${thickness} mm`, 'Rib thickness: 4 mm instead of 5 mm'] }
}

// ------------------------------------------------------------------ chat

export function chat(request: ChatRequest, settings: SettingsView, examples: Example[]): ChatResult {
  const usage: Usage = settings.provider === 'anthropic' ? { provider: 'anthropic', model: settings.model || 'paid-model', input_tokens: 2140, output_tokens: 310, estimated_usd: 0.011, seconds: 2.1 } : { provider: 'ollama', model: settings.model || 'local-model', input_tokens: 2140, output_tokens: 310, estimated_usd: null, seconds: 4.2 }
  const answer: ChatResult = { kind: 'not_understood', message: 'I did not understand what should change. Name the size or the feature, for example: make it 80 mm wide, or round the front corners.', recipe: null, changed_parameters: [], changed_requirements: [], action: 'none', questions: [], alternative: null, usage }
  const text = request.message.toLowerCase()
  const bracket = examples[0]!.recipe
  if (text.includes('broken')) return { ...answer, kind: 'error', message: 'The AI did not answer in a form that PartWhisper can read. Try again.' }
  if (text.includes('expensive') && !request.cost_confirmed) return { ...answer, kind: 'confirm_cost', message: 'This request will cost about $0.12 with paid-model, and at most $0.30.', usage: { ...usage, estimated_usd: 0.12, input_tokens: 0, output_tokens: 0 } }
  if (text.includes('gear')) return { ...answer, kind: 'out_of_scope', message: "PartWhisper can't make gear teeth.", alternative: 'I can make a round disc with a bore, a hub and screw holes, such as a wheel or a pulley without teeth.' }
  if (text.includes('lighter')) return { ...answer, kind: 'recipe', message: 'I am looking for a lighter version that still passes the strength and print checks.', action: 'make_lighter' }
  if (text.includes('hook') && !('size' in request.answers))
    return {
      ...answer, kind: 'questions', message: 'Two things first.',
      questions: [
        { id: 'size', text: 'Which load should the part hold?', choices: [{ id: 'light', label: '2 kg' }, { id: 'medium', label: '5 kg' }, { id: 'heavy', label: '10 kg' }] },
        { id: 'fix', text: 'How is it fixed to the wall?', choices: [{ id: 'screws', label: 'With screws' }, { id: 'glue', label: 'With glue' }] },
      ],
    }
  if (text.includes('bracket') || text.includes('hook')) return { ...answer, kind: 'recipe', message: 'Wall bracket, 60 x 50 x 60 mm, made of a floor, a wall and a rib, with 2 holes for M4 screws.', recipe: bracket, changed_parameters: [] }
  const wide = /(\d+)\s*mm wide/.exec(text)
  if (request.recipe && (wide || text.includes('wider') || text.includes('expensive'))) {
    const width = request.recipe.parameters.find((parameter) => parameter.id === 'width' || parameter.id === 'plate_diameter')
    if (width) {
      const to = Math.min(width.max, wide ? Number(wide[1]) : width.value + 20)
      return { ...answer, kind: 'recipe', message: `“${width.label}” changed from ${width.value} mm to ${to} mm.`, recipe: change(request.recipe, { [width.id]: to }), changed_parameters: [width.id] }
    }
  }
  return answer
}

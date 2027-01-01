import type { BuildResult, ChecksResult, DimensionLine, Recipe } from '../api/schema.ts'
import { wholeNumbers } from '../api/arrays.ts'
import { local, say, t } from '../i18n/text.ts'
import { lengthText, type DisplayUnit } from '../units.ts'
import { atHole, type DimensionWish } from './dimensions.ts'
import { partShape } from './mesh.ts'

/**
 * The message has one kind for roundings and chamfers. The recipe knows the difference, and without
 * it the "R" is left out, because it would be wrong for a chamfer.
 */
const isRounding = (line: DimensionLine, recipe: Recipe | null): boolean =>
  line.kind === 'radius' && line.faces.some((face) => recipe?.features.some(({ id, type }) => type === 'fillet' && face.startsWith(`${id}.`)))

const amount = (line: DimensionLine, unit: DisplayUnit, recipe: Recipe | null): string => {
  if (line.kind === 'count') return t('times', { count: Math.round(line.measured) })
  const length = local(lengthText(line.measured, unit))
  return line.kind === 'diameter' ? `⌀ ${length}` : isRounding(line, recipe) ? `R ${length}` : length
}

export const dimensionWishes = (build: BuildResult, unit: DisplayUnit, recipe: Recipe | null): DimensionWish[] => {
  const shape = build.mesh && partShape(build.mesh)
  const holes = build.measurements?.holes ?? []
  return build.dimensions.map((line) => {
    const text = amount(line, unit, recipe)
    return { ...(shape ? atHole(line, holes, shape) : { line }), text, activeText: `${say(line.label)}  ${text}` }
  })
}

export const overhangTriangles = (checks: ChecksResult): Uint32Array | null =>
  checks.printing.overhang_triangles ? wholeNumbers(checks.printing.overhang_triangles) : null

export const chosenDirection = (checks: ChecksResult) =>
  checks.printing.directions.find((direction) => direction.id === checks.printing.chosen) ?? null

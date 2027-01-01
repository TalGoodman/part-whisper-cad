import type { BuildResult, ChecksResult, DimensionLine } from '../api/schema.ts'
import { wholeNumbers } from '../api/arrays.ts'
import { lengthText, plain, type DisplayUnit } from '../units.ts'
import type { DimensionWish } from './dimensions.ts'

const amount = (line: DimensionLine, unit: DisplayUnit): string => {
  if (line.kind === 'count') return `${plain(line.measured)} times`
  const length = lengthText(line.measured, unit)
  return line.kind === 'diameter' ? `⌀ ${length}` : line.kind === 'radius' ? `R ${length}` : length
}

export const dimensionWishes = (build: BuildResult, unit: DisplayUnit): DimensionWish[] =>
  build.dimensions.map((line) => ({ line, text: amount(line, unit), activeText: `${line.label}  ${amount(line, unit)}` }))

export const overhangTriangles = (checks: ChecksResult): Uint32Array | null =>
  checks.printing.overhang_triangles ? wholeNumbers(checks.printing.overhang_triangles) : null

export const chosenDirection = (checks: ChecksResult) =>
  checks.printing.directions.find((direction) => direction.id === checks.printing.chosen) ?? null

import type { BuildResult, ChecksResult, Recipe, ReportPicture } from '../api/schema.ts'
import { t, type Key } from '../i18n/text.ts'
import type { DimensionWish } from './dimensions.ts'
import type { DisplayUnit } from '../units.ts'
import type { LookName } from './colors.ts'
import { inFlatView } from './dimensions.ts'
import { isHidden, partShape, radius, stressShape, type Vec3 } from './mesh.ts'
import { chosenDirection, dimensionWishes, overhangTriangles } from './scene.ts'
import { EMPTY_SCENE, FIRST_VIEW, Viewer, type Scene } from './viewer.ts'

export type PictureName = 'main' | 'front' | 'side' | 'top' | 'angle' | 'stress' | 'bending' | 'print'

export interface PictureOptions {
  width?: number
  height?: number
  look?: LookName
  unit?: DisplayUnit
  /** Tells roundings from chamfers */
  recipe?: Recipe | null
}

const FLAT: { name: PictureName; way: Vec3 }[] = [
  { name: 'front', way: [0, -1, 0] },
  { name: 'side', way: [1, 0, 0] },
  { name: 'top', way: [0, 0, 1] },
]

/** What is written below a picture, in the language of the page */
const TITLES = {
  main: 'picture.main',
  front: 'picture.front',
  side: 'picture.side',
  top: 'picture.top',
  angle: 'picture.angle',
  stress: 'picture.stress',
  bending: 'picture.bending',
  print: 'picture.print',
} as const satisfies Record<PictureName, Key>

/** Every dimension goes into the first flat view in which it can be read and seen, as in a drawing. */
export function dimensionsPerView(build: BuildResult, unit: DisplayUnit = 'mm', recipe: Recipe | null = null): Record<string, DimensionWish[]> {
  const result: Record<string, DimensionWish[]> = { front: [], side: [], top: [] }
  if (!build.mesh) return result
  const shape = partShape(build.mesh)
  const holes = build.measurements?.holes ?? []
  const far = radius(shape.box) * 50
  for (const wish of dimensionWishes(build, unit, recipe)) {
    for (const { name, way } of FLAT) {
      const eye = (point: readonly number[]) => point.map((v, i) => v + way[i]! * far)
      const line = [wish.line, wish.other]
        .map((side) => side && inFlatView(side, way, holes, shape))
        .find((side) => side && !(isHidden(shape, side.start, eye(side.start)) && isHidden(shape, side.end, eye(side.end))))
      if (!line) continue
      result[name]!.push({ ...wish, line })
      break
    }
  }
  return result
}

/** Draws pictures of a finished part without a window. Returns a canvas per name. */
export async function drawPictures(
  build: BuildResult,
  checks: ChecksResult | null,
  names: PictureName[],
  { width = 960, height = 720, look = 'mat', unit = 'mm', recipe = null }: PictureOptions = {},
): Promise<Partial<Record<PictureName, HTMLCanvasElement>>> {
  if (!build.mesh) return {}
  await Promise.all([document.fonts?.load('550 13px "Atkinson Hyperlegible Next Variable"'), document.fonts?.load('700 15px "Atkinson Hyperlegible Next Variable"')])
  const base: Scene = { ...EMPTY_SCENE, part: partShape(build.mesh) }
  const wishes = dimensionWishes(build, unit, recipe)
  const perView = dimensionsPerView(build, unit, recipe)
  const pictures: Partial<Record<PictureName, HTMLCanvasElement>> = {}
  const draw = (viewer: Viewer, name: PictureName, scene: Scene, way: Vec3, room: number) => {
    viewer.resize(width, height, 1)
    viewer.show(scene)
    viewer.lookFrom(way, false, room)
    pictures[name] = viewer.picture()
  }

  const flat = FLAT.filter(({ name }) => names.includes(name))
  if (flat.length) {
    const viewer = new Viewer({ look, flat: true, still: true, mat: false })
    for (const { name, way } of flat) draw(viewer, name, { ...base, dimensions: perView[name]! }, way, 1.62)
    viewer.dispose()
  }

  const field = checks?.stress.field
  const direction = checks && chosenDirection(checks)
  const round: [PictureName, Scene | null][] = [
    ['main', base],
    ['angle', { ...base, dimensions: wishes }],
    ['stress', field ? { ...base, mode: 'stress', stress: stressShape(field), weakSpot: checks.stress.weak_spot?.position ?? null } : null],
    ['bending', field ? { ...base, mode: 'bending', stress: stressShape(field), exaggeration: field.suggested_exaggeration } : null],
    ['print', direction ? { ...base, mode: 'print', printUp: direction.up, overhang: overhangTriangles(checks) } : null],
  ]
  const wanted = round.filter(([name, scene]) => scene && names.includes(name))
  if (wanted.length) {
    const viewer = new Viewer({ look, still: true })
    for (const [name, scene] of wanted) draw(viewer, name, scene!, FIRST_VIEW, name === 'angle' ? 1.35 : 1.12)
    viewer.dispose()
  }
  return pictures
}

export const pngBase64 = (canvas: HTMLCanvasElement): string => canvas.toDataURL('image/png').split(',', 2)[1]!

/** The four views of the one-page report, on white. */
export async function reportPictures(build: BuildResult, recipe: Recipe): Promise<ReportPicture[]> {
  const names: PictureName[] = ['front', 'side', 'top', 'angle']
  const drawn = await drawPictures(build, null, names, { look: 'paper', unit: recipe.display_unit, recipe })
  return names.flatMap((name) => (drawn[name] ? [{ title: t(TITLES[name]), png: pngBase64(drawn[name]) }] : []))
}

/** The small picture in the list of saved parts. Twice as large as it is shown, for sharp screens. */
export async function partPicture(build: BuildResult, recipe: Recipe): Promise<string | null> {
  const { main } = await drawPictures(build, null, ['main'], { width: 176, height: 132, recipe })
  return main ? pngBase64(main) : null
}

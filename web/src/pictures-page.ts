import '@fontsource-variable/atkinson-hyperlegible-next/index.css'
import type { BuildResult, ChecksResult } from './api/schema.ts'
import { drawPictures, pngBase64, type PictureName, type PictureOptions } from './view3d/pictures.ts'

async function draw(build: BuildResult, checks: ChecksResult | null, names: PictureName[], options: PictureOptions): Promise<Record<string, string>> {
  const pictures = await drawPictures(build, checks, names, options)
  return Object.fromEntries(Object.entries(pictures).map(([name, canvas]) => [name, pngBase64(canvas)]))
}

declare global {
  interface Window {
    drawPictures: typeof draw
  }
}

window.drawPictures = draw

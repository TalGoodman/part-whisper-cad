import { rmSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import base, { licenses, SHIPPED } from './vite.config.ts'

const outDir = process.env.GALLERY_OUT_DIR ?? fileURLToPath(new URL('../docs/gallery', import.meta.url))
// The data file and the parts live in the same folder, so only the built files are replaced.
rmSync(`${outDir}/assets`, { recursive: true, force: true })

export default defineConfig({
  root: fileURLToPath(new URL('gallery', import.meta.url)),
  publicDir: fileURLToPath(new URL('public', import.meta.url)),
  // Relative addresses, because GitHub Pages serves the page from a folder.
  base: './',
  plugins: [licenses(SHIPPED)],
  build: { ...base.build, outDir, emptyOutDir: false },
})

import { readFileSync } from 'node:fs'
import { defineConfig, type Plugin } from 'vite'

/** What is part of the built files. Their license texts go with them. */
export const SHIPPED = ['react', 'react-dom', 'scheduler', 'three', '@fontsource-variable/atkinson-hyperlegible-next']

export function licenses(names: string[]): Plugin {
  return {
    name: 'licenses',
    generateBundle() {
      const texts = names.map((name) => {
        const folder = new URL(`node_modules/${name}/`, import.meta.url)
        const { version, license } = JSON.parse(readFileSync(new URL('package.json', folder), 'utf-8')) as { version: string; license: string }
        const text = readFileSync(new URL('LICENSE', folder), 'utf-8').replaceAll('\r\n', '\n').trim()
        return `${name} ${version} (${license})\n\n${text}\n`
      })
      this.emitFile({ type: 'asset', fileName: 'licenses.txt', source: texts.join(`\n${'-'.repeat(80)}\n\n`) })
    },
  }
}

const server = process.env.PART_WHISPER_URL ?? 'http://127.0.0.1:8799'

export default defineConfig({
  plugins: [licenses(SHIPPED)],
  build: {
    outDir: process.env.OUT_DIR ?? '../src/part_whisper/web_dist',
    emptyOutDir: true,
    target: 'es2023',
    // The page policy allows no data: fonts and no inline scripts.
    assetsInlineLimit: 0,
    modulePreload: { polyfill: false },
    chunkSizeWarningLimit: 1000,
    rollupOptions: {
      output: { manualChunks: (id) => (id.includes('node_modules/three') ? 'three' : id.includes('node_modules') ? 'react' : undefined) },
    },
  },
  server: { host: '127.0.0.1', port: 5173, strictPort: true, proxy: { '/api': server } },
})

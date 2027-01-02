// Builds the app and the gallery into a temporary folder and compares them with the committed files.
import { spawnSync } from 'node:child_process'
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const web = fileURLToPath(new URL('..', import.meta.url))
const folder = mkdtempSync(join(tmpdir(), 'part-whisper-build-'))
const vite = join(web, 'node_modules/vite/bin/vite.js')

/** Files below a folder with "/" in their names, in the same order on every system. */
const files = (root: string): string[] =>
  existsSync(root)
    ? readdirSync(root, { recursive: true, withFileTypes: true })
        .filter((entry) => entry.isFile())
        .map((entry) => join(entry.parentPath, entry.name).slice(root.length + 1).replaceAll('\\', '/'))
        .sort()
    : []

/** Git may change line endings of text files on Windows. */
const content = (path: string): string => {
  const data = readFileSync(path)
  return path.endsWith('.woff2') ? data.toString('base64') : data.toString('utf-8').replaceAll('\r\n', '\n')
}

const pairs = [
  { config: 'vite.config.ts', fresh: join(folder, 'app'), stored: join(web, '../src/part_whisper/web_dist'), own: () => true },
  // The gallery folder also holds files that are written by hand.
  { config: 'vite.gallery.config.ts', fresh: join(folder, 'gallery'), stored: join(web, '../docs/gallery'), own: (name: string) => /^(assets\/|index\.html$|licenses\.txt$|mark\.svg$)/.test(name) },
]

const problems: string[] = []
for (const { config, fresh, stored, own } of pairs) {
  const built = spawnSync(process.execPath, [vite, 'build', '--config', config, '--logLevel', 'warn'], {
    cwd: web,
    env: { ...process.env, NODE_ENV: 'production', OUT_DIR: join(folder, 'app'), GALLERY_OUT_DIR: join(folder, 'gallery') },
    encoding: 'utf-8',
  })
  if (built.status !== 0) {
    problems.push(`${config}: the build failed\n${built.stdout}${built.stderr}`)
    continue
  }
  const now = files(fresh)
  const before = files(stored).filter(own)
  for (const name of new Set([...now, ...before])) {
    if (!before.includes(name)) problems.push(`${config}: ${name} is missing in the repo`)
    else if (!now.includes(name)) problems.push(`${config}: ${name} is no longer built`)
    else if (content(join(fresh, name)) !== content(join(stored, name))) problems.push(`${config}: ${name} differs`)
  }
}
rmSync(folder, { recursive: true, force: true })
if (problems.length) {
  console.error(`${problems.join('\n')}\nRun: npm run build, and commit the result.`)
  process.exit(1)
}
console.log('The committed files match the source.')

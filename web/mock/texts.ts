// Translated texts for the made-up server. They come from the catalog of the real server, in one
// Python process that is started for the first text and ends together with this program.
import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process'
import { createInterface } from 'node:readline'
import { fileURLToPath } from 'node:url'
import type { TextsRequest } from '../src/api/schema.ts'

const ROOT = fileURLToPath(new URL('../..', import.meta.url))
type Language = TextsRequest['language']
type Waiting = { done: (texts: string[]) => void; failed: (error: Error) => void }

let helper: ChildProcessWithoutNullStreams | null = null
const waiting: Waiting[] = []

function start(): ChildProcessWithoutNullStreams {
  const started = spawn('uv', ['run', '--no-sync', 'python', '-m', 'part_whisper.i18n'], { cwd: ROOT, windowsHide: true })
  const stop = (reason: string) => {
    if (helper === started) helper = null
    for (const { failed } of waiting.splice(0)) failed(new Error(reason))
  }
  started.on('error', (error) => stop(`The catalog of texts did not start: ${error.message}`))
  started.on('exit', () => stop('The catalog of texts stopped.'))
  started.stderr.on('data', (data) => process.stderr.write(data))
  createInterface({ input: started.stdout }).on('line', (line) => waiting.shift()?.done((JSON.parse(line) as { texts: string[] }).texts))
  // It must not keep a test run alive.
  started.unref()
  for (const pipe of [started.stdin, started.stdout, started.stderr]) (pipe as unknown as { unref?: () => void }).unref?.()
  process.once('exit', () => started.stdin.end())
  return started
}

export function translate(language: Language, texts: string[]): Promise<string[]> {
  if (language === 'en' || !texts.length) return Promise.resolve(texts)
  helper ??= start()
  const { stdin } = helper
  return new Promise((done, failed) => {
    waiting.push({ done, failed })
    stdin.write(`${JSON.stringify({ language, texts })}\n`)
  })
}

import { bindings, defineConfig, triggers } from 'cf/config'
import * as entrypoint from './src/index.ts' with { type: 'cf-worker' }
import service from './service.json' with { type: 'json' }

export default defineConfig({
  worker: {
    name: 'part-whisper-feedback',
    entrypoint,
    compatibilityDate: '2026-12-17',
    workersDev: true,
    // A second address would pass the host name check of no form, and nobody needs it.
    previewUrls: false,
    // Off on purpose: the stored logs of Cloudflare would contain the IP address of every sender.
    observability: { enabled: false, logs: { enabled: false, invocationLogs: false }, traces: { enabled: false } },
    triggers: [triggers.scheduled({ schedule: '17 3 * * *' })],
    env: {
      DATABASE: bindings.d1({ name: 'part-whisper-feedback', ...(service.database_id ? { id: service.database_id } : {}) }),
      HOSTNAME: bindings.text<string>(service.hostname),
      SITEKEY: bindings.text<string>(service.sitekey),
      TURNSTILE_SECRET: bindings.secret(),
      READ_TOKEN: bindings.secret(),
      SENDER_KEY: bindings.secret(),
    },
  },
})

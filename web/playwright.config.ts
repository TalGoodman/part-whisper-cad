import { defineConfig, devices } from '@playwright/test'

// With PART_WHISPER_URL the tests use a running PartWhisper, and leave out those that need made-up
// answers or change settings. Without it each test starts its own made-up server on the built files,
// so run "npm run build" first.
const real = Boolean(process.env.PART_WHISPER_URL)

export default defineConfig({
  testDir: 'tests/e2e',
  outputDir: 'test-results',
  workers: real ? 1 : 3,
  fullyParallel: true,
  timeout: real ? 180_000 : 40_000,
  // 150 pixels are less than one dimension label.
  expect: { timeout: real ? 90_000 : 8_000, toHaveScreenshot: { maxDiffPixels: 150, animations: 'disabled' } },
  reporter: [['list']],
  // Fonts and 3D drawing differ between systems, so each system has its own pictures.
  snapshotPathTemplate: '{testDir}/pictures/{arg}-{platform}{ext}',
  use: {
    ...devices['Desktop Chrome'],
    viewport: { width: 1280, height: 720 },
    reducedMotion: 'reduce',
    trace: 'retain-on-failure',
  },
})

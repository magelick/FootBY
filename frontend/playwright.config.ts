import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { defineConfig } from '@playwright/test';
export default defineConfig({
  outputDir: join(tmpdir(), "footby-be07-playwright"),
  testDir: './tests', testMatch: '**/*.pw.ts', workers: 1,
  use: { baseURL: 'http://127.0.0.1:5187', browserName: 'chromium' },
  webServer: { command: './node_modules/.bin/vite --host 127.0.0.1 --port 5187 --strictPort', url: 'http://127.0.0.1:5187/tests/client.html', reuseExistingServer: false },
});

// REWRITE-SITE: the static page rewrite.obscurawriter.com, built and served with its own response headers; no Obscura server.
import {defineConfig, devices} from '@playwright/test';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
export default defineConfig({
  testDir: '../tests/web/rewrite', testMatch: '*.spec.mjs', workers: 4, fullyParallel: true,
  use: {baseURL: 'http://127.0.0.1:8977', trace: 'retain-on-failure'},
  projects: [{name: 'desktop', use: {...devices['Desktop Chrome']}}, {name: 'mobile', use: {...devices['Pixel 7']}}],
  webServer: {
    command: 'python scripts/build_rewrite.py && node tests/web/rewrite/server.mjs 8977',
    cwd: root, url: 'http://127.0.0.1:8977/', reuseExistingServer: false, timeout: 30000,
  },
});

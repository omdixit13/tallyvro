import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  workers: 1,
  timeout: 45000,
  use: {
    baseURL: process.env.TALLYVRO_UI_URL ?? 'http://127.0.0.1:5173',
    trace: 'retain-on-failure',
    launchOptions: process.env.TALLYVRO_CHROME_PATH ? { executablePath: process.env.TALLYVRO_CHROME_PATH } : {},
  },
  webServer: process.env.TALLYVRO_UI_URL ? undefined : {
    command: 'npm run dev -- --host 127.0.0.1 --strictPort',
    url: 'http://127.0.0.1:5173',
    reuseExistingServer: true,
  },
});

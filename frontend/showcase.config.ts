import {defineConfig} from '@playwright/test';
export default defineConfig({
  testDir:'./showcase-tests',
  use:{baseURL:process.env.PUBLIC_URL || 'http://127.0.0.1:4174',channel:process.env.CHROME_CHANNEL},
  webServer:process.env.PUBLIC_URL ? undefined : {
    command:'vite preview --host 127.0.0.1 --port 4174 --strictPort --outDir dist/showcase',
    url:'http://127.0.0.1:4174'
  }
});

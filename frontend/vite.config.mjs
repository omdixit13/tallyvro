import { defineConfig } from 'vite';
import tailwindcss from '@tailwindcss/vite';

const proxy = { '/api': { target: process.env.TALLYVRO_API_TARGET || 'http://127.0.0.1:8000' } };

export default defineConfig({
  plugins: [tailwindcss(), {
    name: 'public-sample',
    apply: (_, env) => env.mode === 'showcase',
    transformIndexHtml: {
      order: 'pre',
      handler: html => html.replace('/src/main.tsx', '/src/showcase.tsx')
    }
  }],
  server: { host: '0.0.0.0', proxy },
  preview: { host: '0.0.0.0', proxy },
});

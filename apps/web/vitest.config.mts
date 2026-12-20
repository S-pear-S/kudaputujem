import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vitest/config';

export default defineConfig({
  resolve: { alias: { '@': fileURLToPath(new URL('.', import.meta.url)) } },
  // `tsconfig.json` ostavlja JSX Next-u, pa ga ovde prevodi Vite.
  oxc: { jsx: { runtime: 'automatic' } },
  // Testovi ne gledaju izgled; bez ovoga bi Vite tražio Tailwind iz `postcss.config.mjs`.
  css: { postcss: { plugins: [] } },
  test: {
    environment: 'jsdom',
    include: ['tests/**/*.test.{ts,tsx}'],
    setupFiles: ['tests/setup.ts'],
    restoreMocks: true,
    unstubGlobals: true,
    unstubEnvs: true,
  },
});

import { readFileSync, readdirSync } from 'node:fs';
import { join, relative, sep } from 'node:path';
import { describe, expect, it } from 'vitest';
import budget from '@/page-budget.json';
import { overBudget, pageSizes, routeOf } from '@/scripts/page-budget';

// G3: granica JavaScript-a po strani. Merenje posle `next build` radi `npm run budget`; ovde se
// proverava računanje i da svaka strana iz `app/` ima granicu, bez izgradnje.

const sizes: Record<string, number> = {
  'static/chunks/zajednicki.js': 100_000,
  'static/chunks/runtime.js': 5_000,
  'static/chunks/strana.js': 20_000,
  'static/chunks/druga.js': 1_000,
  'static/chunks/stil.css': 50_000,
};
const manifests = {
  app: {
    pages: {
      '/page': ['static/chunks/zajednicki.js', 'static/chunks/strana.js', 'static/chunks/stil.css'],
      '/poredi/page': ['static/chunks/druga.js'],
    },
  },
  build: { rootMainFiles: ['static/chunks/zajednicki.js', 'static/chunks/runtime.js'] },
};

describe('granica po strani', () => {
  it('ruta je kao u adresi', () => {
    expect(routeOf('/page')).toBe('/');
    expect(routeOf('/ponuda/[idSlug]/page')).toBe('/ponuda/[idSlug]');
    expect(routeOf('/_not-found/page')).toBe('/_not-found');
  });

  it('strana nosi svoje i zajedničke delove, svaki jednom, bez stilova', () => {
    expect(pageSizes(manifests, (file) => sizes[file])).toEqual({
      '/': 125_000,
      '/poredi': 106_000,
    });
  });

  it('prijavljuje stranu preko granice, stranu bez granice i granicu bez strane', () => {
    const measured = { '/': 125_000, '/poredi': 106_000, '/nova': 1 };
    expect(overBudget(measured, { '/': 125, '/poredi': 105.9, '/stara': 100 })).toEqual([
      '/poredi: 106.0 kB, granica 105.9 kB',
      '/nova: nema granice u page-budget.json',
      '/stara: granica za stranu koje nema u izgradnji',
    ]);
    expect(overBudget({ '/': 125_000 }, { '/': 125 })).toEqual([]);
  });

  it('svaka strana iz app/ ima granicu, i nijedna granica nije za stranu koje nema', () => {
    const app = join(process.cwd(), 'app');
    const pages = (readdirSync(app, { recursive: true }) as string[])
      .filter((file) => file.endsWith(`${sep}page.tsx`) || file === 'page.tsx')
      .map((file) => routeOf(`/${relative(app, join(app, file)).split(sep).join('/')}`.replace(/\.tsx$/, '')));
    // Next sam dodaje stranu za nepostojeću adresu.
    expect(Object.keys(budget).sort()).toEqual([...pages, '/_not-found'].sort());
    expect(readFileSync(join(process.cwd(), 'package.json'), 'utf8')).toContain(
      '"budget": "node scripts/page-budget.ts"',
    );
  });
});

// G3: granica JavaScript-a po strani, posle `next build` (funkcije-v1, 4.4). Pokreće se sa
// `npm run budget`. Strana nosi svoje delove iz `app-build-manifest.json` i zajedničke iz
// `build-manifest.json` (`rootMainFiles`); meri se gzip, isto kao "First Load JS" u izveštaju
// `next build`. `polyfillFiles` se ne broje: učitava ih samo stari pregledač (`nomodule`). Granice su u `page-budget.json`, u kB (1000 bajtova).
// Node pokreće ovaj fajl bez prevođenja, pa u njemu nema sintakse koja nije samo tip.

import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { gzipSync } from 'node:zlib';

export interface Manifests {
  /** `app-build-manifest.json`: `pages` po ruti, npr. `/pretraga/page`. */
  app: { pages: Record<string, string[]> };
  /** `build-manifest.json`. */
  build: { rootMainFiles?: string[] };
}

/** Ruta iz manifesta kao u adresi: `/pretraga/page` je `/pretraga`, `/page` je `/`. */
export function routeOf(entry: string): string {
  return entry.replace(/\/page$/, '') || '/';
}

/** Bajtovi JavaScript-a koje strana učitava, po ruti. Isti deo se broji jednom po strani. */
export function pageSizes(
  { app, build }: Manifests,
  sizeOf: (file: string) => number,
): Record<string, number> {
  const shared = build.rootMainFiles ?? [];
  return Object.fromEntries(
    Object.entries(app.pages).map(([entry, files]) => {
      const js = new Set([...shared, ...files].filter((file) => file.endsWith('.js')));
      return [routeOf(entry), [...js].reduce((sum, file) => sum + sizeOf(file), 0)];
    }),
  );
}

/** Šta ne valja: strana preko granice, strana bez granice i granica za stranu koje nema. */
export function overBudget(sizes: Record<string, number>, budget: Record<string, number>): string[] {
  const problems: string[] = [];
  for (const [route, bytes] of Object.entries(sizes)) {
    const limit = budget[route];
    if (limit === undefined) problems.push(`${route}: nema granice u page-budget.json`);
    else if (bytes > limit * 1000) {
      problems.push(`${route}: ${kb(bytes)} kB, granica ${limit} kB`);
    }
  }
  for (const route of Object.keys(budget)) {
    if (!(route in sizes)) problems.push(`${route}: granica za stranu koje nema u izgradnji`);
  }
  return problems;
}

const kb = (bytes: number) => (bytes / 1000).toFixed(1);

function main(): number {
  const root = join(import.meta.dirname, '..');
  const next = join(root, '.next');
  const read = (file: string) => JSON.parse(readFileSync(file, 'utf8'));
  const sizes = pageSizes(
    { app: read(join(next, 'app-build-manifest.json')), build: read(join(next, 'build-manifest.json')) },
    (file) => gzipSync(readFileSync(join(next, file))).length,
  );
  const budget: Record<string, number> = read(join(root, 'page-budget.json'));
  for (const [route, bytes] of Object.entries(sizes)) {
    console.log(`${route.padEnd(20)} ${kb(bytes).padStart(7)} kB   granica ${budget[route] ?? '-'} kB`);
  }
  const problems = overBudget(sizes, budget);
  for (const problem of problems) console.error(`PREKO: ${problem}`);
  return problems.length > 0 ? 1 : 0;
}

if (process.argv[1] && import.meta.filename === process.argv[1]) process.exit(main());

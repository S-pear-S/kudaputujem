// Pravi `lib/api-types.ts` iz šeme API-ja, bez pokrenutog API-ja. Pokreće se sa `npm run types`.
// Šema dolazi iz `app.openapi()` (Python iz `.venv` u korenu), isto kao u
// `apps/api/tests/test_web_types.py`, i ide samo u privremeni fajl: u repou nema njene kopije.
// Node pokreće ovaj fajl bez prevođenja, pa u njemu nema sintakse koja nije samo tip.
import { execFileSync } from 'node:child_process';
import { existsSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

const web = resolve(import.meta.dirname, '..');
const root = resolve(web, '..', '..');

/** Python iz `.venv` u korenu: na Windows-u `Scripts`, drugde `bin`. */
export function venvPython(base: string, exists: (path: string) => boolean = existsSync): string {
  const candidates = [join(base, '.venv', 'Scripts', 'python.exe'), join(base, '.venv', 'bin', 'python')];
  const found = candidates.find((path) => exists(path));
  if (!found) throw new Error(`nema Python-a u ${join(base, '.venv')}`);
  return found;
}

const DUMP = [
  'import json, sys',
  'from travelapi.app import app',
  'with open(sys.argv[1], "w", encoding="utf-8") as spec:',
  '    json.dump(app.openapi(), spec)',
].join('\n');

function main(): void {
  const work = mkdtempSync(join(tmpdir(), 'api-types-'));
  try {
    const spec = join(work, 'openapi.json');
    execFileSync(venvPython(root), ['-c', DUMP, spec], {
      cwd: join(root, 'apps', 'api'),
      // Greška pri izvozu šeme se ne šalje u Sentry ni kad je DSN u `.env`.
      env: { ...process.env, SENTRY_DSN: '' },
      stdio: 'inherit',
    });
    const cli = join(web, 'node_modules', 'openapi-typescript', 'bin', 'cli.js');
    execFileSync(process.execPath, [cli, spec, '-o', 'lib/api-types.ts'], { cwd: web, stdio: 'inherit' });
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
}

if (import.meta.filename === process.argv[1]) {
  try {
    main();
  } catch (error) {
    console.error(`npm run types: ${error instanceof Error ? error.message : String(error)}`);
    process.exit(1);
  }
}

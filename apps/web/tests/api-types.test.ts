import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { venvPython } from '@/scripts/api-types.mjs';

// `npm run types` pravi tipove iz `app.openapi()`, bez pokrenutog API-ja. Da tipovi odgovaraju
// API-ju proverava `apps/api/tests/test_web_types.py`; ovde se proverava izbor Python-a i skripta.

describe('Python iz .venv', () => {
  const base = join('koren');
  const windows = join(base, '.venv', 'Scripts', 'python.exe');
  const linux = join(base, '.venv', 'bin', 'python');

  it('na Windows-u je u Scripts, drugde u bin', () => {
    expect(venvPython(base, (path) => path === windows)).toBe(windows);
    expect(venvPython(base, (path) => path === linux)).toBe(linux);
  });

  it('bez .venv kaže gde ga je tražio', () => {
    expect(() => venvPython(base, () => false)).toThrow(`nema Python-a u ${join(base, '.venv')}`);
  });
});

it('npm run types ne traži pokrenut API', () => {
  const scripts = JSON.parse(readFileSync(join(__dirname, '..', 'package.json'), 'utf-8')).scripts;
  expect(scripts.types).toBe('node scripts/api-types.mts');
});

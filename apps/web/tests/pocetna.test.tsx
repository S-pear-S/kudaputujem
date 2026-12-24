import { readdirSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import HomePage from '@/app/page';

const WEB = resolve(import.meta.dirname, '..');

it('prva kartica nosi tekst koji je izabrao vlasnik', () => {
  render(<HomePage />);
  const heading = screen.getByRole('heading', { name: 'Tražimo ponude umesto vas' });
  expect(heading.nextElementSibling?.textContent).toBe(
    'Vi izaberite mesto i datum, a mi vam pokažemo šta agencije nude.',
  );
});

/** Nemamo sve agencije, pa to nigde ne sme da piše (ADR 0006 tačka 37). */
it('nigde se ne tvrdi da su tu sve agencije', () => {
  const files = ['app', 'components', 'lib'].flatMap((folder) =>
    readdirSync(join(WEB, folder), { recursive: true, encoding: 'utf-8' })
      .filter((name) => /\.tsx?$/.test(name))
      .map((name) => join(WEB, folder, name)),
  );
  expect(files.length).toBeGreaterThan(20);
  const claims = files.filter((file) => /sve agencije|svih (srpskih )?agencija|svih srpskih/i.test(readFileSync(file, 'utf-8')));
  expect(claims).toEqual([]);
});

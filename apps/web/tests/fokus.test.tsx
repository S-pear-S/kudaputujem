import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it } from 'vitest';
import Home from '@/app/page';
import CompareBar from '@/components/CompareBar';
import ResultControls from '@/components/ResultControls';

// Fokus koji se vidi (WCAG 2.4.7 i 2.4.11). Raspored meri samo pregledač (ZADATAK 139): do tada je
// na telefonu zaglavlje ili traka za poređenje umela da prekrije dugme na kom je fokus.

const css = readFileSync(resolve(import.meta.dirname, '../app/globals.css'), 'utf-8');

it('polje bez obruba pregledača ima svoj prsten', async () => {
  render(<Home />);
  render(<ResultControls params={{}} />);
  await userEvent.click(screen.getByRole('tab', { name: 'Filteri' }));
  const fields = [...document.querySelectorAll('.focus\\:outline-none')];
  expect(fields.length).toBeGreaterThan(8);
  expect(fields.filter((el) => !el.matches('.focus\\:ring-1.focus\\:ring-blue-500'))).toEqual([]);
});

it('pregledač ostavlja mesto za zaglavlje i za traku za poređenje', () => {
  window.history.replaceState(null, '', '/pretraga?ids=1-10');
  render(<CompareBar />);
  expect(screen.getByRole('region', { name: 'Poređenje' }).hasAttribute('data-sticky-bottom')).toBe(true);
  expect(css).toMatch(/html \{\s*scroll-padding-top: 4\.5rem;/);
  expect(css).toMatch(/html:has\(\[data-sticky-bottom\]\) \{\s*scroll-padding-bottom: 9rem;/);
});

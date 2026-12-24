import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it, vi } from 'vitest';

const geist = vi.hoisted(() => vi.fn<(options: { subsets: string[] }) => object>(() => ({ variable: 'font' })));
vi.mock('next/font/google', () => ({ Geist: geist }));

import RootLayout from '@/app/layout';

/** `html` ne može u `div` koji pravi testing-library, pa se strana čita iz teksta. */
function page(): Document {
  const html = renderToStaticMarkup(<RootLayout><p>sadržaj</p></RootLayout>);
  return new DOMParser().parseFromString(html, 'text/html');
}

it('font sa našim slovima se učitava unapred (ZADATAK 154)', () => {
  page();
  expect(geist.mock.calls[0][0].subsets).toContain('latin-ext');
});

it('prvi link preskače zaglavlje i vodi na sadržaj, koji prima fokus', () => {
  const doc = page();
  const first = doc.querySelector('a');
  expect(first?.textContent).toBe('Preskoči na sadržaj');
  const main = doc.querySelector('main');
  expect(first?.getAttribute('href')).toBe(`#${main?.id}`);
  expect(main?.id).toBeTruthy();
  expect(main?.getAttribute('tabindex')).toBe('-1');
  // Vidi se tek kad fokus dođe na njega.
  expect(first?.className).toContain('sr-only');
  expect(first?.className).toContain('focus:not-sr-only');
});

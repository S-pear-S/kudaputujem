import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import HomePage from '@/app/page';
import OfferCard from '@/components/OfferCard';
import OfferDetails from '@/components/OfferDetails';
import { SiteFooter } from '@/components/SiteChrome';
import Stars from '@/components/Stars';
import TransportOptions from '@/components/TransportOptions';
import { bus, departure, detail, offer } from './fixtures';

// Šta čuje posetilac sa čitačem ekrana (ZADATAK 154).

/** Tekst strane bez delova sakrivenih od čitača. */
function heard(): string {
  const copy = document.body.cloneNode(true) as HTMLElement;
  copy.querySelectorAll('[aria-hidden="true"]').forEach((el) => el.remove());
  return copy.textContent ?? '';
}
const EMOJI = /\p{Extended_Pictographic}/u;

describe('sličice', () => {
  it.each([
    ['početna', () => <HomePage />],
    ['kartica', () => <OfferCard offer={offer({ transportIncluded: true, departure: { ...offer().departure, transportType: 'BUS' } })} transportMode="AGENCY" />],
    ['detalji', () => <OfferDetails offer={detail({ departures: [departure()] })} />],
    ['prevoz', () => <TransportOptions options={[bus()]} heading="h3" />],
  ])('%s: vide se, a ne čitaju', (_, page) => {
    render(page());
    expect(document.body.textContent).toMatch(EMOJI);
    expect(heard()).not.toMatch(EMOJI);
  });
});

it.each([
  [1, '1 zvezdica'],
  [3, '3 zvezdice'],
  [5, '5 zvezdica'],
  [3.5, '3,5 zvezdice'],
])('%s zvezdica se čita rečju', (count, text) => {
  render(<Stars count={count} />);
  expect(heard().trim()).toBe(text);
});

describe('podnožje', () => {
  afterEach(() => vi.useRealTimers());
  it('godina je iz datuma', () => {
    vi.useFakeTimers({ now: new Date('2031-06-01T12:00:00Z') });
    render(<SiteFooter />);
    expect(screen.getByText(/^© 2031 Kuda putujem/)).toBeTruthy();
  });
});

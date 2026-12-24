import { render, screen, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import PonudaPage from '@/app/ponuda/[idSlug]/page';
import OfferCard from '@/components/OfferCard';
import { SiteFooter } from '@/components/SiteChrome';
import { formatDate } from '@/lib/utils';
import { departure, detail, offer } from './fixtures';

// Na 390 px (ZADATAK 139) su se lomili datum ("30. maj / 2027."), "10 / noćenja" i oznaka termina,
// a podnožje je išlo do same ivice ekrana. Raspored meri samo pregledač; ovde se čuva uzrok.

const fetchMock = vi.fn();
beforeEach(() => vi.stubGlobal('fetch', fetchMock));

const canBreak = (el: Element) => !el.closest('.whitespace-nowrap');

it('datum se ne lomi', () => {
  expect(formatDate('2027-05-20')).toBe('20.\u00a0maj\u00a02027.');
});

it('broj noćenja i oznaka stanja u rezultatima se ne lome', () => {
  render(<OfferCard offer={offer({ state: 'EXPIRED' })} transportMode="AGENCY" />);
  expect(canBreak(screen.getByText(/^\d+ noćenj[ae]$/))).toBe(false);
  expect(canBreak(screen.getByText('Isteklo'))).toBe(false);
});

it('oznake termina na detaljima se ne lome', async () => {
  fetchMock.mockResolvedValue(
    Response.json(detail({ departures: [departure({ state: 'SOLD_OUT' })] })),
  );
  const params = Promise.resolve({ idSlug: '1-vila' });
  render(await PonudaPage({ params, searchParams: Promise.resolve({ departureId: '10' }) }));
  const term = within(screen.getByRole('article'));
  expect(canBreak(term.getByText('Popunjena'))).toBe(false);
  expect(canBreak(term.getByText('Izabrani termin'))).toBe(false);
});

it('podnožje ima razmak od ivice ekrana', () => {
  render(<SiteFooter />);
  expect(screen.getByRole('contentinfo').className).toMatch(/\bpx-4\b/);
});

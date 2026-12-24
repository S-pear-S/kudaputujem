import { cleanup, render, screen, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import PonudaPage from '@/app/ponuda/[idSlug]/page';
import PorediPage from '@/app/poredi/page';
import OfferCard from '@/components/OfferCard';
import type { ComparedItem, OfferDetail } from '@/lib/types';
import { RATE, compared, departure, detail, offer, other } from './fixtures';

// Istekla ponuda ili termin: natpis "Isteklo", bez linka ka agenciji i ka novoj pretrazi
// (PORUKA 134). Popunjena zadržava oba.

const fetchMock = vi.fn();
beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
});

const toAgency = () =>
  screen.queryAllByRole('link', { name: /^Na sajt/ }).map((a) => a.getAttribute('href'));
const toSearch = () => screen.queryAllByRole('link', { name: /^Pretraži/ }).length;
const go = (...ids: number[]) => ids.map((id) => `http://localhost:8080/go/${id}`);

async function openDetails(offered: OfferDetail, departureId?: string) {
  fetchMock.mockImplementation(async () => Response.json(offered));
  render(
    await PonudaPage({
      params: Promise.resolve({ idSlug: '1-vila-proba-hanioti' }),
      searchParams: Promise.resolve({ departureId }),
    }),
  );
}

const expired = (departureId: number) => departure({ departureId, state: 'EXPIRED' });

it.each([
  ['EXPIRED', []],
  ['SOLD_OUT', go(10)],
] as const)('kartica: %s', (state, links) => {
  render(<OfferCard offer={offer({ state })} transportMode="AGENCY" />);
  expect(toAgency()).toEqual(links);
});

it.each([
  ['EXPIRED', [], 0],
  ['SOLD_OUT', go(10, 10), 1],
] as const)('detalji: %s, a link na rezultate ostaje', async (state, links, searches) => {
  await openDetails(detail({ state, departures: [departure({ state })] }));
  expect(toAgency()).toEqual(links);
  expect(toSearch()).toBe(searches);
  expect(screen.getByRole('link', { name: 'Na rezultate pretrage' })).toBeTruthy();
});

it('istekao termin aktivne ponude nema link, a dugme na vrhu vodi na važeći', async () => {
  await openDetails(detail({ departures: [expired(9), departure()] }));
  expect(toAgency()).toEqual(go(10, 10));
  const old = document.getElementById('termin-9') as HTMLElement;
  expect(within(old).getByText('Isteklo')).toBeTruthy();
});

it('kad je izabran baš istekao termin, dugme na vrhu vodi na prvi aktivan (ZADATAK 154)', async () => {
  await openDetails(detail({ departures: [expired(9), departure()] }), '9');
  expect(toAgency()).toEqual(go(10, 10));
});

it('isti smeštaj uz istekao termin i dalje vodi na važeće ponude drugih', async () => {
  const sameAccommodation = { departureId: 10, offers: [other()] };
  const departures = [departure({ state: 'EXPIRED' })];
  await openDetails(detail({ state: 'EXPIRED', departures, sameAccommodation }));
  expect(toAgency()).toEqual(go(other().departure.departureId));
});

it('poređenje', async () => {
  const open = async (items: ComparedItem[]) => {
    cleanup();
    fetchMock.mockImplementation(async () =>
      Response.json({ data: items, exchangeRate: RATE, surchargesInPrices: false }),
    );
    render(await PorediPage({ searchParams: Promise.resolve({ ids: '1-10' }) }));
  };
  await open([compared({ state: 'EXPIRED', departure: departure({ state: 'EXPIRED' }) })]);
  expect(toAgency()).toEqual([]);
  expect(screen.getByRole('row', { name: /^Kupovina/ }).textContent).toBe('Kupovina–');
  await open([compared({ state: 'SOLD_OUT', departure: departure({ state: 'SOLD_OUT' }) })]);
  expect(toAgency()).toEqual(go(10));
});

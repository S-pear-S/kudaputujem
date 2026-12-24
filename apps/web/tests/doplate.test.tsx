import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import PonudaPage from '@/app/ponuda/[idSlug]/page';
import PorediPage from '@/app/poredi/page';
import PretragaPage from '@/app/pretraga/page';
import {
  RATE,
  UNKNOWN_SURCHARGE,
  bus,
  compared,
  departure,
  detail,
  offer,
  other,
  results,
} from './fixtures';

// Cena od API-ja sadrži obavezne doplate. Tvrdnja da ih nema sme da stoji samo dok ih zaista nema
// ni u jednoj ponudi (`surchargesInPrices`). Novi tekstovi čekaju odluku vlasnika (izrada 8 i 9).

const CLAIM = /bez doplata|ne sadrži doplate|Doplate nisu uračunate/g;
const fetchMock = vi.fn();
const answer = (body: unknown) => fetchMock.mockImplementation(async () => Response.json(body));

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  window.history.replaceState(null, '', '/');
});

/** Koliko puta na strani piše da doplate nisu u ceni. */
const claims = () => document.body.textContent?.match(CLAIM)?.length ?? 0;

describe.each([
  [false, 2],
  [true, 0],
])('neka cena sadrži doplatu: %s', (surchargesInPrices, expected) => {
  it('rezultati i filter', async () => {
    answer(results({ surchargesInPrices }));
    render(await PretragaPage({ searchParams: Promise.resolve({}) }));
    await userEvent.click(screen.getByRole('tab', { name: /Filteri/ }));
    expect(screen.getByText(/Cena je za sve putnike zajedno/)).toBeTruthy();
    expect(claims()).toBe(expected);
  });

  it('detalji i isti smeštaj', async () => {
    const sameAccommodation = { departureId: 10, offers: [other()] };
    answer(detail({ surchargesInPrices, sameAccommodation }));
    render(
      await PonudaPage({
        params: Promise.resolve({ idSlug: '1-vila-proba-hanioti' }),
        searchParams: Promise.resolve({}),
      }),
    );
    expect(screen.getByText(/Procena služi za poređenje/)).toBeTruthy();
    expect(claims()).toBe(expected);
  });

  it('poređenje', async () => {
    answer({ data: [compared()], exchangeRate: RATE, surchargesInPrices });
    render(await PorediPage({ searchParams: Promise.resolve({ ids: '1-10' }) }));
    expect(screen.getByText(/Procena za 2 odraslih/)).toBeTruthy();
    expect(claims()).toBe(expected / 2);
  });
});

it('kad pretraga ne uspe, ne tvrdi se da je cena bez doplata', async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {});
  fetchMock.mockRejectedValue(new Error('pao'));
  render(await PretragaPage({ searchParams: Promise.resolve({}) }));
  await userEvent.click(screen.getByRole('tab', { name: /Filteri/ }));
  expect(claims()).toBe(0);
});

it('"+ doplate" stoji samo uz cenu kojoj neka doplata nedostaje', async () => {
  const known = {
    ...offer().price,
    surchargeItems: [
      {
        name: 'Taksa',
        payable: 'ON_SITE',
        amount: '30.00',
        agencyAmount: '30.00',
        agencyCurrency: 'EUR',
      },
    ],
  } as const;
  const price = { ...known, surchargeItems: [...known.surchargeItems] };
  const unknown = { ...price, unknownSurcharges: [UNKNOWN_SURCHARGE] };
  const line = bus();
  const transportOptions = [{ ...line, price: line.price && { ...line.price, ...unknown } }];
  answer(
    results({ data: [offer({ price }), offer({ offerId: 2, price: unknown, transportOptions })] }),
  );
  render(await PretragaPage({ searchParams: Promise.resolve({}) }));
  expect(document.body.textContent?.match(/\+ doplate/g)).toHaveLength(2); // druga ponuda i prevoz

  document.body.innerHTML = '';
  answer(detail({ departures: [departure({ estimate: price })], surchargesInPrices: true }));
  render(
    await PonudaPage({
      params: Promise.resolve({ idSlug: '1-vila-proba-hanioti' }),
      searchParams: Promise.resolve({}),
    }),
  );
  expect(document.body.textContent).not.toContain('+ doplate');
});

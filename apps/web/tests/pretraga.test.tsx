import { existsSync } from 'node:fs';
import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import PretragaPage from '@/app/pretraga/page';
import type { SearchParams, SearchResponse } from '@/lib/types';
import { offer, results } from './fixtures';

const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  vi.spyOn(console, 'error').mockImplementation(() => {});
});

async function open(result: SearchResponse | Response, params: SearchParams = {}) {
  fetchMock.mockImplementation(async () =>
    result instanceof Response ? result : Response.json(result),
  );
  render(await PretragaPage({ searchParams: Promise.resolve(params) }));
}

const pages = () => screen.queryByRole('navigation', { name: 'Strane' });
const href = (name: string) => screen.getByRole('link', { name }).getAttribute('href');

describe('broj ponuda', () => {
  it.each([
    [1, '1 ponuda.'],
    [3, '3 ponude.'],
    [12, '12 ponuda.'],
    [21, '21 ponuda.'],
  ])('%i', async (total, text) => {
    await open(results({ total }));
    expect(screen.getByText(text, { exact: false })).toBeTruthy();
    expect(screen.getAllByRole('article')).toHaveLength(1);
  });

  it('kaže koliko ponuda nema cenu', async () => {
    await open(results({ unpricedOffers: 2 }));
    expect(
      screen.getByText('2 ponude nemaju cenu za traženi sastav putnika.', { exact: false }),
    ).toBeTruthy();
  });
});

describe('istekle i popunjene', () => {
  const expired = () => offer({ offerId: 2, state: 'EXPIRED' });

  it.each([
    [1, '1 istekla ili popunjena ponuda'],
    [3, '3 istekle ili popunjene ponude'],
    [5, '5 isteklih ili popunjenih ponuda'],
  ])('%i se broji odvojeno od aktivnih', async (unavailableOffers, text) => {
    await open(results({ data: [offer(), expired()], total: 1, unavailableOffers }));
    expect(screen.getByText('1 ponuda.', { exact: false })).toBeTruthy();
    expect(screen.getByText(`Na kraju: ${text}, sa poslednjom poznatom cenom.`)).toBeTruthy();
    expect(screen.getAllByRole('article')[1].textContent).toContain('Istekla');
  });

  it('nema ih u tekstu kad ih nema u rezultatu', async () => {
    await open(results());
    expect(screen.queryByText(/Na kraju/)).toBeNull();
  });

  it('prikazuju se i kad nema nijedne aktivne', async () => {
    await open(results({ data: [expired()], total: 0, unavailableOffers: 1 }));
    expect(screen.getByText(/Nema aktivnih ponuda/)).toBeTruthy();
    expect(screen.queryByText(/Nema rezultata/)).toBeNull();
    expect(screen.getAllByRole('article')).toHaveLength(1);
  });

  it('strana posle poslednje nije prazan rezultat', async () => {
    await open(results({ data: [], total: 0, unavailableOffers: 1, page: 9 }), { page: '9' });
    expect(screen.getByText('Ova strana ne postoji')).toBeTruthy();
  });
});

describe('strane', () => {
  it('nema ih kad sve stane na jednu', async () => {
    await open(results());
    expect(pages()).toBeNull();
  });

  it('čuvaju ostale parametre i označavaju tekuću', async () => {
    await open(results({ total: 50, page: 2, totalPages: 3, hasNext: true }), {
      destinationSlug: 'hanioti',
      adults: '3',
      page: '2',
    });
    expect(href('‹ Prethodna')).toBe('/pretraga?destinationSlug=hanioti&adults=3&page=1');
    expect(href('Sledeća ›')).toBe('/pretraga?destinationSlug=hanioti&adults=3&page=3');
    expect(screen.getByRole('link', { current: 'page' }).textContent).toBe('2');
  });

  it('na prvoj nema prethodne, na poslednjoj nema sledeće', async () => {
    await open(results({ total: 200, page: 10, totalPages: 10 }), { page: '10' });
    expect(screen.queryByRole('link', { name: 'Sledeća ›' })).toBeNull();
    const numbers = [...(pages()?.querySelectorAll('a') ?? [])].map((a) => a.textContent);
    expect(numbers).toEqual(['‹ Prethodna', '4', '5', '6', '7', '8', '9', '10']);
  });
});

describe('prazan rezultat', () => {
  it('predlaže širu pretragu', async () => {
    await open(results({ data: [] }));
    // Na vrhu, pre svega ostalog (PORUKA 089, odluka 2).
    const box = screen.getByText('Nema ponuda za ovu pretragu.').parentElement as HTMLElement;
    expect(box.firstElementChild?.textContent).toBe('Nema ponuda za ovu pretragu.');
    expect(screen.getByText(/Probajte druge datume/)).toBeTruthy();
    expect(pages()).toBeNull();
  });

  it('razlikuje ponude bez cene od nikakvih ponuda', async () => {
    await open(results({ data: [], unpricedOffers: 1 }));
    expect(screen.getByText('1 ponuda nema cenu za traženi sastav putnika.')).toBeTruthy();
    expect(screen.queryByText(/Probajte druge datume/)).toBeNull();
  });

  it('za stranu posle poslednje vodi na prvu', async () => {
    await open(results({ data: [], total: 5, page: 9 }), { adults: '2', page: '9' });
    expect(screen.getByText('Ova strana ne postoji')).toBeTruthy();
    expect(href('Nazad na prvu stranu')).toBe('/pretraga?adults=2&page=1');
  });
});

describe('sortiranje i filteri', () => {
  it('filteri iz adrese stižu do API-ja', async () => {
    const filters = { priceMin: '100', priceMax: '700', nightsMin: '7', nightsMax: '10' };
    await open(results(), { ...filters, boardType: 'HB' });
    const url = fetchMock.mock.calls.map(([u]) => String(u)).find((u) => u.includes('/search'));
    const sent = Object.fromEntries(new URL(url ?? '').searchParams);
    expect(sent).toEqual({ ...filters, boardType: 'HB' });
  });

  it.each([
    ['prazan rezultat', results({ data: [] })],
    ['grešku', new Response(null, { status: 422 })],
  ])('stoje i uz %s, da filter može da se skine', async (_, result) => {
    await open(result, { priceMax: '1' });
    expect(screen.getByRole('tab', { name: 'Filteri (1)' })).toBeTruthy();
  });
});

it('greška API-ja nije prazan rezultat', async () => {
  await open(new Response(null, { status: 500 }));
  expect(screen.getByRole('alert').textContent).toContain('Pretraga trenutno nije dostupna');
  expect(screen.queryByText(/Nema rezultata/)).toBeNull();
});

const destinationInput = () =>
  screen.getByRole('combobox', { name: 'Destinacija ili smeštaj' }) as HTMLInputElement;

it('jedna pretraga je jedan zahtev, a ime mesta stiže u odgovoru', async () => {
  await open(results({ destination: offer().destination }), { destinationSlug: 'hanioti' });
  expect(destinationInput().value).toBe('Hanioti');
  expect(fetchMock).toHaveBeenCalledTimes(1);
});

it('uz grešku forma čuva mesto iz adrese', async () => {
  await open(new Response(null, { status: 503 }), { destinationSlug: 'hanioti' });
  expect(destinationInput().value).toBe('hanioti');
});

describe('pretraga po smeštaju', () => {
  const params = { accommodationId: '7', priceMax: '700' };

  it('ide u API, a ime stiže u istom odgovoru', async () => {
    await open(results({ accommodation: { id: 7, name: 'Hotel Plava Laguna' } }), params);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const sent = new URL(String(fetchMock.mock.calls[0][0])).searchParams;
    expect(Object.fromEntries(sent)).toEqual(params);
    expect(destinationInput().value).toBe('Hotel Plava Laguna');
    expect(screen.getByRole('tab', { name: 'Filteri (1)' })).toBeTruthy();
  });

  it('strane čuvaju smeštaj', async () => {
    await open(results({ total: 50, totalPages: 3, hasNext: true }), params);
    expect(href('Sledeća ›')).toBe('/pretraga?accommodationId=7&priceMax=700&page=2');
  });

  it('uz grešku se vidi da je smeštaj izabran', async () => {
    await open(new Response(null, { status: 404 }), params);
    expect(destinationInput().value).toBe('Smeštaj 7');
    expect(screen.getByRole('alert').textContent).toContain('Nepoznato mesto ili smeštaj');
  });
});

it('nema loading.tsx, jer sa njim promena adrese ne osvežava listu', () => {
  // Next 15.5.31 i React 19.1.0: posle `router.push` na istu stranu odgovor stigne, a prikaz
  // čeka sledeći klik. Provera je u pregledaču; ovde se samo čuva da se fajl ne vrati usput.
  expect(existsSync('app/pretraga/loading.tsx')).toBe(false);
});

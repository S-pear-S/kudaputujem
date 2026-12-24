import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import { renderToReadableStream } from 'react-dom/server.browser';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import PretragaPage from '@/app/pretraga/page';
import Suggestions from '@/components/Suggestions';
import { SUGGESTIONS_TIMEOUT_MS } from '@/lib/api';
import { SORTS } from '@/lib/refinements';
import type { SearchParams, SearchResponse, Suggestion } from '@/lib/types';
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
  await show(params);
}

/** Predlozi stižu kroz Suspense (ZADATAK 130); React ih u testu pušta samo uz `act`. */
async function show(params: SearchParams) {
  const page = await PretragaPage({ searchParams: Promise.resolve(params) });
  await act(async () => {
    render(page);
  });
}

const pages = () => screen.queryByRole('navigation', { name: 'Strane' });
const href = (name: string) => screen.getByRole('link', { name }).getAttribute('href');

describe('glavni naslov (ZADATAK 154)', () => {
  const place = { id: 1, nameSr: 'Hanioti', slug: 'hanioti', countryCode: 'GR' };
  it.each([
    ['mesto', () => Response.json(results({ destination: place })), 'Hanioti: ponude agencija'],
    ['bez mesta', () => Response.json(results()), 'Ponude agencija'],
    ['prazno', () => Response.json(results({ data: [] })), 'Ponude agencija'],
    ['greška', () => new Response(null, { status: 503 }), 'Rezultati pretrage'],
  ])('%s: tačno jedan h1', async (_, answer, text) => {
    vi.spyOn(console, 'error').mockImplementation(() => {});
    fetchMock.mockImplementation(async () => answer());
    render(await PretragaPage({ searchParams: Promise.resolve({}) }));
    expect(screen.getAllByRole('heading', { level: 1 }).map((h) => h.textContent)).toEqual([text]);
  });
});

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

/** Odluka vlasnika od 24.12.2026 (ADR 0006 tačka 37). */
describe('koliko agencija i kojim redom', () => {
  const sentence = () => screen.queryByText(/Prikazujemo ponude/)?.textContent;

  it.each([
    [1, 'jedne agencije'],
    [2, '2 agencije'],
    [5, '5 agencija'],
    [8, '8 agencija'],
    [11, '11 agencija'],
    [21, '21 agencije'],
    [22, '22 agencije'],
  ])('%i', async (agencyCount, text) => {
    await open(results({ agencyCount }));
    expect(sentence()).toBe(`Prikazujemo ponude ${text}, od najniže cene.`);
  });

  it('prati izabrani redosled', async () => {
    const seen: Record<string, string | undefined> = {};
    for (const { value, sortBy, sortDir } of SORTS) {
      await open(results({ agencyCount: 8 }), { sortBy, sortDir });
      seen[value] = sentence();
      cleanup();
    }
    expect(seen).toEqual({
      'PRICE-ASC': 'Prikazujemo ponude 8 agencija, od najniže cene.',
      'PRICE-DESC': 'Prikazujemo ponude 8 agencija, od najviše cene.',
      'DATE-ASC': 'Prikazujemo ponude 8 agencija, od najranijeg polaska.',
      'DATE-DESC': 'Prikazujemo ponude 8 agencija, od najkasnijeg polaska.',
      'NIGHTS-ASC': 'Prikazujemo ponude 8 agencija, od najmanjeg broja noćenja.',
      'NIGHTS-DESC': 'Prikazujemo ponude 8 agencija, od najvećeg broja noćenja.',
      'UPDATED-ASC': 'Prikazujemo ponude 8 agencija, od najdavnije ažuriranih.',
      'UPDATED-DESC': 'Prikazujemo ponude 8 agencija, od najskorije ažuriranih.',
    });
  });

  it('stoji i kad su u spisku samo ponude koje više nisu dostupne', async () => {
    const gone = offer({ state: 'EXPIRED' });
    await open(results({ data: [gone], total: 0, unavailableOffers: 1, agencyCount: 1 }));
    expect(sentence()).toBe('Prikazujemo ponude jedne agencije, od najniže cene.');
  });

  it.each([
    ['bez rezultata', results({ data: [], agencyCount: 0 })],
    ['na strani koje nema', results({ data: [], total: 3, page: 9, agencyCount: 2 })],
  ])('nema je %s', async (_, result) => {
    await open(result, { page: String(result.page) });
    expect(sentence()).toBeUndefined();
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
    expect(screen.getAllByRole('article')[1].textContent).toContain('Isteklo');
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
    expect(await screen.findByText('Probajte drugo mesto ili druge datume.')).toBeTruthy();
    expect(pages()).toBeNull();
  });

  it('razlikuje ponude bez cene od nikakvih ponuda', async () => {
    await open(results({ data: [], unpricedOffers: 1 }));
    expect(screen.getByText('1 ponuda nema cenu za traženi sastav putnika.')).toBeTruthy();
  });

  it('za stranu posle poslednje vodi na prvu', async () => {
    await open(results({ data: [], total: 5, page: 9 }), { adults: '2', page: '9' });
    expect(screen.getByText('Ova strana ne postoji')).toBeTruthy();
    expect(href('Nazad na prvu stranu')).toBe('/pretraga?adults=2&page=1');
  });
});

describe('predlozi uz prazan rezultat', () => {
  // ADR 0006 tačka 35. Broj uz predlog daje API i proverava ga prema stranici na koju link vodi
  // (apps/api/tests/test_search_suggestions.py); ovde se proverava tekst i adresa linka.
  const empty = results({ data: [] });
  const suggest = (...suggestions: Suggestion[]) => ({ suggestions, complete: true });
  const dates = (offers: number, dateFrom: string | null, dateTo: string | null): Suggestion => ({
    kind: 'DATES',
    offers,
    dateFrom,
    dateTo,
  });
  const area: Suggestion = {
    kind: 'AREA',
    offers: 12,
    destination: { id: 7, nameSr: 'Halkidiki', slug: 'halkidiki', countryCode: 'GR' },
  };

  /** Prazna pretraga, a ruta predloga odgovara sa `answer`. Adresa stranice je `params`. */
  async function openEmpty(answer: unknown, params: SearchParams, search: SearchResponse = empty) {
    window.history.replaceState(null, '', `/pretraga?${new URLSearchParams(params)}`);
    fetchMock.mockImplementation(async (url: string) => {
      if (!String(url).includes('/suggestions')) return Response.json(search);
      if (answer instanceof Error) throw answer;
      return answer instanceof Response ? answer : Response.json(answer);
    });
    await show(params);
    await settled();
  }

  /** Predlozi stižu posle strane (ZADATAK 130). */
  const settled = () =>
    waitFor(() => expect(screen.queryByText('Tražimo slične ponude…')).toBeNull());

  const query = (name: string) =>
    Object.fromEntries(
      new URL(href(name) ?? '', 'http://x').searchParams as unknown as [string, string][],
    );
  const asked = () => fetchMock.mock.calls.map(([url]) => String(url));

  it('datumi pa mesto, sa brojem, i link menja samo to', async () => {
    const params = {
      destinationSlug: 'hanioti',
      dateFrom: '2097-07-11',
      dateTo: '2097-07-11',
      flexibleDates: 'true',
      children: '1',
      currency: 'RSD',
      ids: '5-50',
      page: '1',
    };
    await openEmpty(suggest(dates(5, '2097-07-08', '2097-07-14'), area), params);
    const links = within(screen.getByRole('list', { name: 'Predlozi' })).getAllByRole('link');
    expect(links.map((link) => link.textContent)).toEqual([
      'Polazak od 8. do 14. jula: 5 ponuda',
      'Halkidiki: 12 ponuda',
    ]);
    const kept = { destinationSlug: 'hanioti', children: '1', currency: 'RSD', ids: '5-50' };
    // "+/- 1 dan" ne ide uz već proširen opseg, ni iz adrese stranice.
    expect(query('Polazak od 8. do 14. jula: 5 ponuda')).toEqual({
      ...kept,
      dateFrom: '2097-07-08',
      dateTo: '2097-07-14',
    });
    expect(query('Halkidiki: 12 ponuda')).toEqual({
      ...kept,
      destinationSlug: 'halkidiki',
      dateFrom: '2097-07-11',
      dateTo: '2097-07-11',
      flexibleDates: 'true',
    });
    expect(screen.queryByText('Probajte drugo mesto ili druge datume.')).toBeNull();
  });

  it('ruta predloga dobija isti upit kao pretraga', async () => {
    await openEmpty(suggest(), { destinationSlug: 'hanioti', childAges: '4', rooms: '1' });
    const [search, suggestions] = asked();
    expect(suggestions.split('?')[1]).toBe(search.split('?')[1]);
    expect(suggestions).toContain('/api/search/suggestions?');
  });

  it.each([
    [dates(1, '2097-06-30', '2097-07-03'), 'Polazak od 30. juna do 3. jula: 1 ponuda'],
    [dates(3, '2097-07-08', null), 'Polazak od 8. jula: 3 ponude'],
    [dates(21, null, '2097-01-04'), 'Polazak do 4. januara: 21 ponuda'],
  ])('tekst datuma %#', async (suggestion, text) => {
    await openEmpty(suggest(suggestion), { destinationSlug: 'hanioti' });
    expect(screen.getByRole('link', { name: text })).toBeTruthy();
  });

  it.each([
    [{ transportType: 'PLANE' }, 'AGENCY', null, 'Bilo koji prevoz: 3 ponude', {}],
    [{}, 'OWN', null, 'Samostalan prevoz: 3 ponude', { transportMode: 'OWN' }],
    [{ transportMode: 'OWN' }, 'AGENCY', null, 'Prevoz od agencije: 3 ponude', {}],
  ] as const)('drugi prevoz %#', async (params, mode, type, text, expected) => {
    const transport: Suggestion = {
      kind: 'TRANSPORT',
      offers: 3,
      transportMode: mode,
      transportType: type,
    };
    await openEmpty(suggest(transport), { destinationSlug: 'hanioti', ...params });
    expect(query(text)).toEqual({
      destinationSlug: 'hanioti',
      transportMode: mode,
      ...expected,
    });
  });

  it('bez filtera skida sve filtere, a valutu i sastav ostavlja', async () => {
    const params = {
      destinationSlug: 'hanioti',
      priceMax: '100',
      nightsMin: '7',
      boardType: 'AI',
      transportType: 'BUS',
      currency: 'RSD',
      adults: '3',
    };
    await openEmpty(suggest({ kind: 'NO_FILTERS', offers: 8 }), params);
    expect(query('Bez filtera: 8 ponuda')).toEqual({
      destinationSlug: 'hanioti',
      currency: 'RSD',
      adults: '3',
    });
  });

  it.each([
    ['nema predloga', suggest()],
    ['ruta vraća grešku', new Response(null, { status: 500 })],
    ['ruta ne odgovara', new Error('mreža')],
    ['odgovor bez spiska', { complete: true }],
  ])('%s: kratak tekst, a stranica stoji', async (_, answer) => {
    await openEmpty(answer, { destinationSlug: 'hanioti' });
    expect(screen.getByText('Nema ponuda za ovu pretragu.')).toBeTruthy();
    expect(screen.getByText('Probajte drugo mesto ili druge datume.')).toBeTruthy();
    expect(screen.queryByRole('list', { name: 'Predlozi' })).toBeNull();
  });

  it('predlog sa nulom se ne prikazuje', async () => {
    await openEmpty(suggest(dates(0, '2097-07-08', '2097-07-14'), area), {});
    expect(screen.getAllByRole('link', { name: /ponud/ }).map((l) => l.textContent)).toEqual([
      'Halkidiki: 12 ponuda',
    ]);
  });

  it('uz ponude bez cene stoje i predlozi', async () => {
    await openEmpty(suggest(area), {}, results({ data: [], unpricedOffers: 2 }));
    expect(screen.getByText('2 ponude nemaju cenu za traženi sastav putnika.')).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Halkidiki: 12 ponuda' })).toBeTruthy();
  });

  it.each([
    ['ima ponuda', results()],
    [
      'ima samo isteklih',
      results({ data: [offer({ state: 'EXPIRED' })], total: 0, unavailableOffers: 1 }),
    ],
    ['strana posle poslednje', results({ data: [], total: 5, page: 9 })],
    ['prazna druga strana', results({ data: [], total: 0, page: 2 })],
  ])('ne traže se kad %s', async (_, search) => {
    await openEmpty(suggest(area), {}, search);
    expect(asked().some((url) => url.includes('/suggestions'))).toBe(false);
  });
});

describe('predlozi ne zadržavaju stranu', () => {
  // ZADATAK 130: forma, filteri i "Nema ponuda" idu odmah, predlozi stižu kad ih API nađe.
  const empty = results({ data: [] });
  const area: Suggestion = {
    kind: 'AREA',
    offers: 12,
    destination: { id: 7, nameSr: 'Halkidiki', slug: 'halkidiki', countryCode: 'GR' },
  };
  const params = { destinationSlug: 'hanioti' };

  /** Ruta predloga odgovara tek kad test pozove `answer`, ili kad fetch otkaže njegov signal. */
  function slowSuggestions() {
    let answer: (body: unknown) => void = () => {};
    let signal: AbortSignal | undefined;
    fetchMock.mockImplementation((url: string, init?: RequestInit) => {
      if (!String(url).includes('/suggestions')) return Promise.resolve(Response.json(empty));
      signal = init?.signal ?? undefined;
      return new Promise((resolve, reject) => {
        answer = (body) => resolve(Response.json(body));
        signal?.addEventListener('abort', () => reject(signal?.reason));
      });
    });
    return { answer: (body: unknown) => answer(body), signal: () => signal };
  }

  /** Strana mora da se vrati dok predlozi još nisu stigli; inače bi test čekao zauvek. */
  async function openWithin(ms: number) {
    const page = await Promise.race([
      PretragaPage({ searchParams: Promise.resolve(params) }),
      new Promise<never>((_, reject) =>
        setTimeout(() => reject(new Error(`strana čeka predloge duže od ${ms} ms`)), ms),
      ),
    ]);
    await act(async () => {
      render(page);
    });
  }

  it('strana stiže pre predloga, sa formom, filterima i tekstom na vrhu', async () => {
    slowSuggestions();
    await openWithin(500);
    expect(screen.getByRole('combobox', { name: 'Destinacija ili smeštaj' })).toBeTruthy();
    expect(screen.getByText('Nema ponuda za ovu pretragu.')).toBeTruthy();
    const pending = screen.getByText('Tražimo slične ponude…');
    expect(pending.closest('[aria-live="polite"]')).toBeTruthy();
    expect(screen.queryByRole('list', { name: 'Predlozi' })).toBeNull();
    expect(screen.queryByText('Probajte drugo mesto ili druge datume.')).toBeNull();
  });

  it('predlozi zamene tekst u istoj oblasti za čitač ekrana', async () => {
    const route = slowSuggestions();
    await openWithin(500);
    const region = screen.getByText('Tražimo slične ponude…').closest('[aria-live="polite"]');
    await act(async () => route.answer({ suggestions: [area], complete: true }));
    const list = await screen.findByRole('list', { name: 'Predlozi' });
    expect(list.closest('[aria-live="polite"]')).toBe(region);
    expect(screen.queryByText('Tražimo slične ponude…')).toBeNull();
    expect(screen.getByRole('link', { name: 'Halkidiki: 12 ponuda' })).toBeTruthy();
  });

  it('posle roka weba stoji kratak tekst', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    try {
      const route = slowSuggestions();
      const page = await PretragaPage({ searchParams: Promise.resolve(params) });
      await act(async () => {
        render(page);
      });
      expect(route.signal()?.aborted).toBe(false);
      await act(async () => vi.advanceTimersByTime(SUGGESTIONS_TIMEOUT_MS - 1));
      expect(screen.getByText('Tražimo slične ponude…')).toBeTruthy();
      await act(async () => vi.advanceTimersByTime(1));
      expect(route.signal()?.aborted).toBe(true);
    } finally {
      vi.useRealTimers();
    }
    expect(await screen.findByText('Slične ponude nisu stigle na vreme.')).toBeTruthy();
    expect(screen.getByText('Probajte drugo mesto ili druge datume.')).toBeTruthy();
    expect(screen.queryByText('Tražimo slične ponude…')).toBeNull();
  });

  it('bez JavaScript-a stoji savet umesto teksta o traženju', async () => {
    // Prvi deo odgovora servera, dok se predlozi čekaju; bez skripti se kasniji deo ne pokaže.
    const pending = new Promise<never>(() => {});
    const stream = await renderToReadableStream(<Suggestions outcome={pending} params={params} />);
    const box = document.createElement('div');
    box.innerHTML = new TextDecoder().decode((await stream.getReader().read()).value);
    expect(box.querySelector('noscript')?.innerHTML).toContain(
      'Probajte drugo mesto ili druge datume.',
    );
    expect(box.querySelector('p')?.textContent).toBe('Tražimo slične ponude…');
    expect(box.querySelector('p')?.className).toContain('noscript:hidden');
  });

  it('rok weba je malo duži od roka API-ja', () => {
    const config = readFileSync(
      join(__dirname, '..', '..', 'api', 'src', 'travelapi', 'config.py'),
      'utf-8',
    );
    const api = Number(/public_query_timeout_seconds: float = ([\d.]+)/.exec(config)?.[1]) * 1000;
    expect(api).toBeGreaterThan(0);
    expect(SUGGESTIONS_TIMEOUT_MS).toBeGreaterThan(api);
    expect(SUGGESTIONS_TIMEOUT_MS).toBeLessThanOrEqual(api + 2000);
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

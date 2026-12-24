import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import PonudaPage from '@/app/ponuda/[idSlug]/page';
import PorediPage from '@/app/poredi/page';
import PretragaPage from '@/app/pretraga/page';
import { carry, idsIn, selectedIn } from '@/lib/compare';
import type { ComparedItem } from '@/lib/types';
import {
  RATE,
  UNKNOWN_SURCHARGE,
  compared,
  departure,
  detail,
  offer,
  other,
  results,
} from './fixtures';

const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  vi.spyOn(console, 'error').mockImplementation(() => {});
});

const answer = (body: unknown) => fetchMock.mockImplementation(async () => Response.json(body));
const params = () => Object.fromEntries(new URLSearchParams(window.location.search));
const goTo = (address: string) => window.history.replaceState(null, '', address);
const button = (name: string | RegExp) => screen.getByRole('button', { name });
const href = (name: string | RegExp) => screen.getByRole('link', { name }).getAttribute('href');
const query = (name: string | RegExp) =>
  Object.fromEntries(new URL(href(name) ?? '', 'http://x').searchParams);

describe('oznake u adresi', () => {
  it.each([
    [undefined, []],
    ['', []],
    ['12-34,5', ['12-34', '5']],
    ['1-2,1-2', ['1-2']],
    ['0-1,abc,1-,<b>,7-8', ['7-8']],
    [['1-2', '3-4,5-6'], ['1-2', '3-4', '5-6']],
  ])('%j', (value, ids) => expect(idsIn(value)).toEqual(ids));

  it('važe prve četiri', () => {
    const search = new URLSearchParams({ ids: '1,2,3,4,5' });
    expect(selectedIn(search)).toEqual(['1', '2', '3', '4']);
  });

  it('link nosi pretragu i izbor, a svoje parametre ne menja', () => {
    const current = new URLSearchParams('adults=3&departureId=9&priceMax=700&ids=1-2');
    expect(carry('/ponuda/5?adults=2&departureId=6', current, ['7-8'])).toBe(
      '/ponuda/5?adults=2&departureId=6&priceMax=700&ids=7-8',
    );
    expect(carry('/pretraga', current, [])).toBe('/pretraga?adults=3&priceMax=700');
  });
});

const five = [1, 2, 3, 4, 5].map((n) =>
  offer({
    offerId: n,
    accommodation: { name: `Vila ${n}`, stars: null },
    departure: { ...offer().departure, departureId: n * 10 },
  }),
);

describe('izbor iz rezultata', () => {
  async function open(address = '/pretraga?adults=2&page=1') {
    goTo(address);
    answer(results({ data: five, total: 50, totalPages: 3 }));
    render(await PretragaPage({ searchParams: Promise.resolve(params()) }));
    fetchMock.mockClear();
  }

  it('stoji u adresi, bez novog zahteva i bez promene strane', async () => {
    await open('/pretraga?adults=2&page=2');
    expect(screen.queryByRole('region', { name: 'Poređenje' })).toBeNull();
    await userEvent.click(button('Uporedi: Vila 1, Prva agencija'));
    expect(params()).toEqual({ adults: '2', page: '2', ids: '1-10' });
    expect(screen.getByRole('status').textContent).toContain('Za poređenje: 1 od 4');
    expect(screen.queryByRole('link', { name: 'Uporedi izabrane' })).toBeNull();

    await userEvent.click(button('Uporedi: Vila 3, Prva agencija'));
    expect(params().ids).toBe('1-10,3-30');
    expect(query('Uporedi izabrane')).toEqual({ adults: '2', page: '2', ids: '1-10,3-30' });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('ide sa posetiocem na detalje i na sledeću stranu', async () => {
    await open();
    await userEvent.click(button('Uporedi: Vila 1, Prva agencija'));
    expect(query('Vila 2').ids).toBe('1-10');
    expect(query('Vila 2').departureId).toBe('20');
    expect(query('2')).toEqual({ adults: '2', page: '2', ids: '1-10' });
  });

  it('peta se ne dodaje, uz poruku', async () => {
    await open('/pretraga?ids=1-10,2-20,3-30,4-40');
    await userEvent.click(button('Uporedi: Vila 5, Prva agencija'));
    expect(params().ids).toBe('1-10,2-20,3-30,4-40');
    expect(screen.getByRole('alert').textContent).toBe(
      'Porede se najviše 4 ponude. Uklonite jednu, pa dodajte ovu.',
    );

    await userEvent.click(button('Ukloni iz poređenja: Vila 2, Prva agencija'));
    expect(screen.queryByRole('alert')).toBeNull();
    await userEvent.click(button('Uporedi: Vila 5, Prva agencija'));
    expect(params().ids).toBe('1-10,3-30,4-40,5-50');
  });

  it('dva klika pre novog prikaza ne poništavaju jedan drugi', async () => {
    await open();
    const [first, second] = [button(/^Uporedi: Vila 1/), button(/^Uporedi: Vila 2/)];
    act(() => {
      first.click();
      second.click();
    });
    expect(params().ids).toBe('1-10,2-20');
  });

  it('poništava se odjednom', async () => {
    await open('/pretraga?adults=2&ids=1-10,2-20');
    await userEvent.click(button('Poništi izbor'));
    expect(params()).toEqual({ adults: '2' });
    expect(screen.queryByRole('region', { name: 'Poređenje' })).toBeNull();
  });
});

it('sa detalja se bira termin, a izbor ostaje i na povratku', async () => {
  goTo('/ponuda/1-vila?adults=2&departureId=10&priceMax=700&ids=7-70');
  const departures = [departure(), departure({ departureId: 11, startDate: '2099-08-01' })];
  answer(detail({ departures, sameAccommodation: { departureId: 10, offers: [other()] } }));
  render(
    await PonudaPage({
      params: Promise.resolve({ idSlug: '1-vila' }),
      searchParams: Promise.resolve(params()),
    }),
  );
  const term = document.getElementById('termin-11') as HTMLElement;
  await userEvent.click(within(term).getByRole('button', { name: /^Uporedi: termin 1\.\savg/ }));
  expect(params().ids).toBe('7-70,1-11');
  const kept = { adults: '2', priceMax: '700', ids: '7-70,1-11' };
  expect(query('Na rezultate pretrage')).toEqual(kept);
  expect(query('Uporedi izabrane')).toEqual(kept);
  expect(query('Druga agencija')).toEqual({ ...kept, departureId: '30' });
});

describe('strana poređenja', () => {
  async function open(address: string, data: ComparedItem[] = []) {
    goTo(address);
    answer({ data, exchangeRate: RATE });
    render(await PorediPage({ searchParams: Promise.resolve(params()) }));
  }
  const row = (name: string) =>
    within(screen.getByRole('row', { name: new RegExp(`^${name}`) }))
      .getAllByRole('cell')
      .map((cell) => cell.textContent?.replace(/\u00a0/g, ' '));
  const sent = () => new URL(String(fetchMock.mock.calls[0][0]));

  const tax = {
    name: 'Taksa',
    kind: 'MANDATORY',
    unit: 'PER_PERSON',
    amount: '1.50',
    currency: 'EUR',
    payable: 'ON_SITE',
  } as const;
  const second = () =>
    compared({
      offerId: 2,
      accommodation: { name: 'Vila Druga', stars: null },
      agency: { name: 'Druga agencija', slug: 'druga' },
      surcharges: [tax],
      departure: departure({
        departureId: 20,
        startDate: '2099-08-01',
        endDate: '2099-08-08',
        nights: 7,
        boardType: 'NONE',
        transportIncluded: false,
        estimate: {
          totalAmount: '333.33',
          perPersonAmount: '166.67',
          currency: 'EUR',
          agencyTotalAmount: '333.33',
          agencyCurrency: 'EUR',
          adults: 2,
          childAges: [],
          baseAmount: '333.33',
          surchargeItems: [],
          unknownSurcharges: [UNKNOWN_SURCHARGE],
          inAdvanceAmount: '333.33',
          onSiteAmount: '0.00',
          notStatedAmount: '0.00',
          rooms: [{ roomCode: '1/2', roomName: 'Studio', count: 1 }],
        },
        surcharges: [{ ...tax, name: 'Izlet', kind: 'OPTIONAL', amount: null, currency: null }],
      }),
    });

  it('isti redovi za sve ponude, jednim zahtevom', async () => {
    await open('/poredi?ids=1-10,2-20&adults=2', [compared(), second()]);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(sent().pathname).toBe('/api/compare');
    expect(Object.fromEntries(sent().searchParams)).toEqual({ ids: '1-10,2-20', adults: '2' });

    expect(row('Ukupna cena')).toEqual(['400 €', '333,33 €+ putno osiguranje, iznos nije naveden']);
    expect(row('Cena po osobi')).toEqual(['200 €', '166,67 €']);
    expect(row('Termin')).toEqual(['1. jul 2099. – 11. jul 2099.', '1. avg 2099. – 8. avg 2099.']);
    expect(row('Broj noćenja')).toEqual(['10 noćenja', '7 noćenja']);
    expect(row('Usluga')).toEqual(['Bez ishrane', 'Nije navedena']);
    expect(row('Prevoz')).toEqual(['Autobus, polazak: Niš', 'Nije u ceni']);
    expect(row('Soba')).toEqual(['–', '1 × Studio']);
    expect(row('Obavezne doplate')).toEqual([
      'Nisu navedene',
      'Taksa: 1,50 € po osobi, plaća se na licu mesta',
    ]);
    expect(row('Opcione doplate')[1]).toContain('Izlet: iznos nije naveden');
    expect(row('Agencija')).toEqual(['Prva agencija', 'Druga agencija']);
    expect(row('Ažurirano')).toEqual(['pre manje od sata', 'pre manje od sata']);
    expect(href('Na sajt: Druga agencija, Vila Druga')).toBe('http://localhost:8080/go/20');
    expect(
      screen.getByText('Razlikuje se: termin, usluga, prevoz, obavezne doplate.'),
    ).toBeTruthy();
  });

  it('iste uslove ne prijavljuje kao razliku', async () => {
    await open('/poredi?ids=1-10,3-10', [compared(), compared({ offerId: 3 })]);
    expect(screen.queryByText(/Razlikuje se/)).toBeNull();
  });

  it('ukloni izbacuje samo tu ponudu, a ostalo čuva', async () => {
    await open('/poredi?ids=1-10,2-20&adults=2&priceMax=700', [compared(), second()]);
    const kept = { adults: '2', priceMax: '700' };
    expect(query('Ukloni iz poređenja: Vila Proba')).toEqual({ ...kept, ids: '2-20' });
    expect(query('Nazad na rezultate')).toEqual({ ...kept, ids: '1-10,2-20' });
  });

  it('ono čega više nema ostaje u tabeli, bez cene i bez linka na sajt', async () => {
    const gone = { departure: null };
    await open('/poredi?ids=1-10,4-40,5-50,6-60', [
      compared({ ...gone, accommodation: { name: 'Bez termina', stars: null } }, { departureId: 10 }),
      compared({ ...gone, offerId: 4, state: 'STALE' }, { departureId: 40 }),
      compared({ ...gone, offerId: 5, state: 'GONE' }, { departureId: 50 }),
      { offerId: 6, departureId: 60, offer: null },
    ]);
    const heads = screen.getAllByRole('columnheader').slice(1).map((h) => h.textContent);
    expect(heads[0]).toContain('Izabranog termina više nema u ponudi');
    expect(heads[1]).toContain('Podaci o ovoj ponudi su zastareli');
    expect(heads[2]).toContain('Ova ponuda više nije na sajtu agencije');
    expect(heads[3]).toContain('Ove ponude više nema');
    expect(row('Ukupna cena')).toEqual(['–', '–', '–', '–']);
    expect(screen.queryByRole('link', { name: /Na sajt/ })).toBeNull();
    expect(query('Ukloni iz poređenja: Ponuda 6').ids).toBe('1-10,4-40,5-50');
  });

  it('istekla nosi oznaku i poslednju cenu, a bez procene piše da cene nema', async () => {
    await open('/poredi?ids=1-10,2-20', [
      compared({ state: 'EXPIRED', departure: departure({ state: 'EXPIRED' }) }),
      compared({ offerId: 2, departure: departure({ departureId: 20, estimate: null }) }),
    ]);
    expect(screen.getAllByRole('columnheader')[1].textContent).toContain('Istekla');
    expect(row('Ukupna cena')).toEqual([
      'Poslednja cena pre isteka400 €',
      'Nema cene za traženi sastav putnika',
    ]);
  });

  it('peta iz adrese se ne poredi, uz poruku', async () => {
    await open('/poredi?ids=1,2,3,4,5', [compared()]);
    expect(sent().searchParams.get('ids')).toBe('1,2,3,4');
    expect(screen.getByRole('alert').textContent).toContain('Prikazane su prve 4');
  });

  it('bez izbora ne pita API', async () => {
    await open('/poredi?ids=abc');
    expect(fetchMock).not.toHaveBeenCalled();
    expect(screen.getByText(/Nijedna ponuda nije izabrana/)).toBeTruthy();
  });

  it('neispravan broj odraslih je kao da ga nema', async () => {
    await open('/poredi?ids=1-10&adults=99', [compared()]);
    // API tada uzima podrazumevana dva odrasla, isto što piše i iznad tabele.
    expect(sent().searchParams.get('adults')).toBeNull();
    expect(screen.getByText(/Procena za 2 odraslih,/)).toBeTruthy();
  });

  it('kad solver nije stigao sve termine, strana to kaže', async () => {
    goTo('/poredi?ids=1-10');
    answer({ data: [compared()], exchangeRate: RATE, estimatesIncomplete: true });
    render(await PorediPage({ searchParams: Promise.resolve(params()) }));
    expect(screen.getByRole('status').textContent).toBe(
      'Procena nije izračunata za sve termine; probajte manji sastav ili drugi termin.',
    );
  });

  it('bez te oznake nema napomene', async () => {
    await open('/poredi?ids=1-10', [compared()]);
    expect(screen.queryByText(/nije izračunata za sve termine/)).toBeNull();
  });

  it('greška API-ja nije prazno poređenje', async () => {
    goTo('/poredi?ids=1-10');
    fetchMock.mockImplementation(async () => new Response(null, { status: 503 }));
    render(await PorediPage({ searchParams: Promise.resolve(params()) }));
    expect(screen.getByRole('alert').textContent).toContain('Poređenje trenutno nije dostupno');
  });
});

import { cleanup, render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import PonudaPage from '@/app/ponuda/[idSlug]/page';
import type { OfferDetail, Surcharge } from '@/lib/types';
import { UNKNOWN_SURCHARGE, bus, departure, detail, other, roomPrice } from './fixtures';

const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  vi.spyOn(console, 'error').mockImplementation(() => {});
});

async function open(
  result: OfferDetail | Response,
  {
    idSlug = '1-vila-proba-hanioti',
    ...query
  }: { idSlug?: string; adults?: string; departureId?: string | string[] } = {},
) {
  fetchMock.mockImplementation(async () =>
    result instanceof Response ? result : Response.json(result),
  );
  render(
    await PonudaPage({
      params: Promise.resolve({ idSlug }),
      searchParams: Promise.resolve(query),
    }),
  );
}

const term = (id = 10) => document.getElementById(`termin-${id}`) as HTMLElement;
const tax = (changes: Partial<Surcharge> = {}): Surcharge => ({
  name: 'Taksa',
  kind: 'MANDATORY',
  unit: 'PER_PERSON',
  amount: '1.50',
  currency: 'EUR',
  payable: 'ON_SITE',
  ...changes,
});

describe('aktivna ponuda', () => {
  it('nosi smeštaj, termin, prevoz, agenciju i svežinu', async () => {
    await open(detail());
    expect(screen.getByRole('heading', { level: 1, name: 'Vila Proba' })).toBeTruthy();
    const link = screen.getByRole('link', { name: 'Na sajt: Prva agencija' });
    expect(link.getAttribute('href')).toBe('http://localhost:8080/go/10');
    expect(screen.getByText(/Ažurirano pre manje od sata/)).toBeTruthy();
    expect(term().textContent).toContain('10 noćenja');
    expect(term().textContent).toContain('Autobus, polazak: Niš');
    expect(term().textContent).toContain('Procena za 2 odraslih');
    expect(screen.queryByText(/Istekla|Popunjena|oslednja cena/)).toBeNull();
  });

  it('cene stoje po sobi i slotu, sa osnovom', async () => {
    const prices = [
      roomPrice({ originalAmount: '250.00', discountLabel: 'first minute' }),
      roomPrice({ slot: 'CHILD', childAgeFrom: 2, childAgeTo: 11, amount: '99.90' }),
      roomPrice({
        roomCode: 'A4',
        roomName: null,
        slot: 'UNIT',
        pricingBasis: 'PER_UNIT_PER_NIGHT',
        boardType: 'HB',
        minStayNights: 7,
      }),
    ];
    await open(detail({ departures: [departure({ prices })] }));
    const [, adult, child, unit] = within(term()).getAllByRole('row').map((r) => r.textContent);
    expect(adult).toMatch(/Studio.*Odrasli.*200.*po osobi za boravak.*250.*first minute/);
    expect(child).toMatch(/Dete od 2 do 11 god\..*99,90/);
    expect(unit).toMatch(/A4.*Polupansion.*Cela jedinica.*po jedinici za noć.*najmanje 7 noćenja/);
    expect(child).not.toContain('250');
  });

  it('doplata bez iznosa piše se bez iznosa, obavezne odvojeno od opcionih', async () => {
    await open(
      detail({
        surcharges: [tax(), tax({ name: 'Izlet', kind: 'OPTIONAL', amount: null, currency: null })],
      }),
    );
    const list = (name: string) =>
      screen.getByRole('heading', { name }).nextElementSibling?.textContent;
    expect(list('Obavezne doplate')).toMatch(/Taksa.*1,50.*po osobi.*na licu mesta/);
    expect(list('Obavezne doplate')).not.toContain('Izlet');
    expect(list('Opcione doplate')).toMatch(/Izlet.*iznos nije naveden/);
    expect(list('Opcione doplate')).not.toContain('0');
  });

  it('prazni odeljci se ne prikazuju', async () => {
    await open(detail());
    const headings = screen.getAllByRole('heading').map((h) => h.textContent);
    for (const name of ['Uključeno', 'Nije uključeno', 'Opis', 'Pogodnosti', 'Obavezne doplate']) {
      expect(headings).not.toContain(name);
    }
  });

  it('popunjeni odeljci se prikazuju', async () => {
    await open(detail({ included: ['Prevoz'], notIncluded: ['Osiguranje'] }));
    expect(screen.getByRole('heading', { name: 'Uključeno' }).nextElementSibling?.textContent).toBe(
      'Prevoz',
    );
    expect(
      screen.getByRole('heading', { name: 'Nije uključeno' }).nextElementSibling?.textContent,
    ).toBe('Osiguranje');
  });

  it('termin bez procene to i kaže', async () => {
    await open(detail({ departures: [departure({ estimate: null })] }));
    expect(term().textContent).toContain('Nema procene za traženi sastav putnika');
    expect(screen.queryByText(/nije izračunata za sve termine/)).toBeNull();
  });

  it('kad solver nije stigao sve termine, strana to kaže jednom', async () => {
    await open(
      detail({ departures: [departure({ estimate: null })], estimatesIncomplete: true }),
    );
    expect(term().textContent).toContain('Nema procene za traženi sastav putnika');
    expect(screen.getByRole('status').textContent).toBe(
      'Procena nije izračunata za sve termine; probajte manji sastav ili drugi termin.',
    );
  });

  it('link koji nije http se ne prikazuje', async () => {
    await open(detail({ url: 'javascript:alert(1)' }));
    expect(screen.queryByRole('link', { name: /Na sajt/ })).toBeNull();
  });
});

it('broj klikova stoji uz ponudu, a nula se ne piše', async () => {
  await open(detail({ clicks: 21 }));
  expect(screen.getByText('21 klik u poslednjih 30 dana')).toBeTruthy();
  cleanup();
  await open(detail());
  expect(screen.queryByText(/klik/)).toBeNull();
});

describe('istekla i popunjena', () => {
  it.each([
    ['EXPIRED', 'Isteklo', 'Poslednja cena pre isteka'],
    ['SOLD_OUT', 'Popunjena', 'Poslednja cena pre popunjavanja'],
  ] as const)('%s je označena, sa poslednjom cenom', async (state, label, price) => {
    await open(detail({ state, departures: [departure({ state })] }));
    expect(screen.getByRole('status').textContent).toContain(label);
    expect(term().textContent).toContain(price);
    expect(term().textContent).toContain('400');
  });

  it('slug odredišta se kodira u adresi pretrage (nalaz C5)', async () => {
    const destination = { id: 1, nameSr: 'Hanioti', slug: 'a&b=c d', countryCode: 'GR' };
    const departures = [departure({ state: 'SOLD_OUT' })];
    await open(detail({ state: 'SOLD_OUT', destination, departures }));
    expect(
      screen.getByRole('link', { name: 'Pretraži: Hanioti' }).getAttribute('href'),
    ).toBe('/pretraga?destinationSlug=a%26b%3Dc%20d');
  });

  it('nestao termin uz aktivan ne označava celu ponudu', async () => {
    const old = departure({ departureId: 11, state: 'EXPIRED' });
    await open(detail({ departures: [departure(), old] }));
    expect(screen.queryByRole('status')).toBeNull();
    expect(term(10).textContent).not.toContain('Poslednja cena');
    expect(term(11).textContent).toContain('Poslednja cena pre isteka');
  });

  it.each([
    ['GONE', 'Ova ponuda više nije na sajtu agencije'],
    ['STALE', 'Podaci o ovoj ponudi su zastareli'],
  ] as const)('%s nema cenu ni termine', async (state, text) => {
    await open(detail({ state, departures: [], included: ['Prevoz'] }));
    expect(screen.getByRole('status').textContent).toContain(text);
    expect(document.body.textContent).not.toMatch(/€|EUR/);
    expect(screen.queryByRole('heading', { name: 'Termini i cene' })).toBeNull();
    expect(screen.queryByRole('heading', { name: 'Uključeno' })).toBeNull();
    expect(screen.getByRole('link', { name: 'Pretraži: Hanioti' })).toBeTruthy();
  });
});

it('svaki termin ima link ka sajtu agencije', async () => {
  const later = departure({ departureId: 11, startDate: '2099-08-01', endDate: '2099-08-11' });
  await open(detail({ departures: [departure(), later] }));
  for (const id of [10, 11]) {
    const link = within(term(id)).getByRole('link', { name: /^Na sajt: Prva agencija, termin/ });
    expect(link.getAttribute('href')).toBe(`http://localhost:8080/go/${id}`);
  }
});

describe('izabrani termin', () => {
  const two = () => detail({ departures: [departure(), departure({ departureId: 11 })] });
  const marked = () =>
    screen.queryAllByText('Izabrani termin').map((label) => label.closest('article')?.id);

  it('oznaku nosi samo termin iz adrese, a strana ne skače na njega', async () => {
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    await open(two(), { departureId: '11' });
    expect(marked()).toEqual(['termin-11']);
    expect(term(11).getAttribute('aria-current')).toBe('true');
    expect(term(10).getAttribute('aria-current')).toBeNull();
    expect(scroll).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(document.body);
  });

  it.each([
    ['11', 11],
    [undefined, 10],
    ['99', 10],
  ])('departureId=%s: glavni link broji termin %i', async (departureId, id) => {
    await open(two(), { departureId });
    const link = screen.getByRole('link', { name: 'Na sajt: Prva agencija' });
    expect(link.getAttribute('href')).toBe(`http://localhost:8080/go/${id}`);
  });

  it.each([
    ['izabran aktivan', '12', ['EXPIRED', 'SOLD_OUT', 'ACTIVE', 'ACTIVE'], 12],
    ['izabran popunjen', '11', ['EXPIRED', 'SOLD_OUT', 'ACTIVE', 'ACTIVE'], 11],
    ['izabran istekao: prvi aktivan, a ne popunjen pre njega', '10', ['EXPIRED', 'SOLD_OUT', 'ACTIVE', 'ACTIVE'], 12],
    ['nijedan izabran: prvi aktivan, a ne popunjen pre njega', undefined, ['EXPIRED', 'SOLD_OUT', 'ACTIVE', 'ACTIVE'], 12],
    ['izabran istekao, aktivnog nema: popunjen', '10', ['EXPIRED', 'SOLD_OUT'], 11],
    ['nijedan izabran, aktivnog nema: popunjen', undefined, ['EXPIRED', 'SOLD_OUT'], 11],
    ['svi istekli: nema dugmeta', '10', ['EXPIRED', 'EXPIRED'], null],
  ] as const)('dugme na vrhu, %s (ZADATAK 154)', async (_, departureId, states, id) => {
    const departures = states.map((state, i) => departure({ departureId: 10 + i, state }));
    const state = states.find((s) => s === 'ACTIVE') ?? states.find((s) => s === 'SOLD_OUT') ?? 'EXPIRED';
    await open(detail({ state, departures }), { departureId });
    const link = screen.queryByRole('link', { name: 'Na sajt: Prva agencija' });
    expect(link?.getAttribute('href') ?? null).toBe(id && `http://localhost:8080/go/${id}`);
  });

  it.each([undefined, '99', 'x', '', ['10', '11']])('departureId=%s: nema oznake', async (id) => {
    await open(two(), { departureId: id });
    expect(marked()).toEqual([]);
    expect(term(10)).toBeTruthy();
  });
});

describe('isti smeštaj kod drugih agencija', () => {
  const HEADING = 'Isti smeštaj kod drugih agencija';
  const section = () =>
    screen.getByRole('heading', { name: HEADING }).closest('section') as HTMLElement;
  const compare = (...offers: ReturnType<typeof other>[]) =>
    open(detail({ sameAccommodation: { departureId: 10, offers } }));

  it('nosi cenu, razliku, uslugu, prevoz i oba linka', async () => {
    await compare(other());
    expect(section().textContent).toMatch(/Druga agencija.*10 noćenja.*Autobus · Bez ishrane/);
    expect(section().textContent).toMatch(/370.*185.*po osobi.*30.*jeftinije/);
    expect(section().textContent).toContain('Isti termin i uslovi');
    const link = (name: string) =>
      within(section()).getByRole('link', { name }).getAttribute('href');
    expect(link('Druga agencija')).toBe('/ponuda/3-vila-proba?adults=2&departureId=30');
    expect(link('Na sajt: Druga agencija, Vila Proba')).toBe('http://localhost:8080/go/30');
  });

  it.each([
    ['12.50', /12,50.*skuplje/],
    ['0.00', /Ista cena/],
  ])('razlika %s', async (priceDifference, text) => {
    await compare(other({ priceDifference }));
    expect(section().textContent).toMatch(text);
    expect(section().textContent).not.toContain('jeftinije');
  });

  it('piše sve po čemu se uslovi razlikuju', async () => {
    const { departure: term, price } = other();
    await compare(
      other({
        departure: { ...term, startDate: '2099-07-08', endDate: '2099-07-15', boardType: 'HB' },
        transportIncluded: false,
        price: price && { ...price, unknownSurcharges: [UNKNOWN_SURCHARGE] },
      }),
    );
    expect(section().textContent).toContain('Razlikuje se: termin, usluga, prevoz, doplate');
    expect(section().textContent).toContain('Prevoz nije u ceni · Polupansion');
  });

  it('bez cene ili razlike ništa ne izmišlja', async () => {
    await compare(other({ price: null, priceDifference: null }));
    expect(section().textContent).toContain('Nema cene za traženi sastav putnika');
    expect(section().textContent).not.toMatch(/€|jeftinije|skuplje|Ista cena/);
  });

  it('kad ih nema, to i kaže', async () => {
    await compare();
    expect(section().textContent).toContain('Trenutno nema aktivnih ponuda drugih agencija');
  });

  it('ponuda bez smeštaja nema ovaj odeljak', async () => {
    await open(detail({ sameAccommodation: null }));
    expect(screen.queryByRole('heading', { name: HEADING })).toBeNull();
  });
});

describe('prevoz drugih agencija', () => {
  const HEADING = 'Prevoz drugih agencija (kupuje se posebno)';

  it('stoji uz termin bez prevoza, sa cenom i linkom na prevoznika', async () => {
    const alone = departure({ transportIncluded: false, transportOptions: [bus()] });
    await open(detail({ departures: [alone, departure({ departureId: 11 })] }));
    const shown = within(term(10));
    expect(shown.getByRole('heading', { level: 4, name: HEADING })).toBeTruthy();
    expect(term(10).textContent).toMatch(/Prevoz nije u ceni/);
    expect(term(10).textContent).toMatch(/Druga agencija · polazak 30\.\sjun\s2099\., Beograd/);
    expect(term(10).textContent).toMatch(/Beograd120\s€/);
    const link = shown.getByRole('link', { name: 'Na sajt: Druga agencija, prevoz' });
    expect(link.getAttribute('href')).toBe('http://localhost:8080/go/20');
    expect(within(term(11)).queryByText(HEADING)).toBeNull();
  });

  it('bez ponuda prevoza nema ni naslova', async () => {
    await open(detail({ departures: [departure({ transportIncluded: false })] }));
    expect(screen.queryByText(HEADING)).toBeNull();
  });
});

describe('adresa', () => {
  it.each([
    ['1-vila-proba-hanioti', '4', '/api/offers/1?adults=4'],
    ['1', undefined, '/api/offers/1'],
    ['1-a', '99', '/api/offers/1'],
    ['1', '4', '/api/offers/1?adults=4&departureId=11', '11'],
    ['1', undefined, '/api/offers/1?departureId=11', '11'],
    ['1', undefined, '/api/offers/1', '0'],
    ['1', undefined, '/api/offers/1', '9'.repeat(30)],
  ])('%s uz adults=%s: %s', async (idSlug, adults, path, departureId = undefined) => {
    await open(detail(), { idSlug, adults, departureId });
    expect(fetchMock.mock.calls[0][0]).toMatch(new RegExp(`${path.replace('?', '\\?')}$`));
  });

  it.each(['abc', 'vila-1', '1vila', '-1', ''])('%j nije ponuda', async (idSlug) => {
    await expect(open(detail(), { idSlug })).rejects.toThrow('NOT_FOUND');
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it.each([404, 422])('odgovor %i je "nema ponude"', async (status) => {
    await expect(open(new Response(null, { status }))).rejects.toThrow('NOT_FOUND');
  });

  it('kvar API-ja nije "nema ponude"', async () => {
    await open(new Response(null, { status: 500 }));
    expect(screen.getByRole('alert').textContent).toContain('Ponuda trenutno nije dostupna');
  });
});

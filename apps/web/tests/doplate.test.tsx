import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import PonudaPage from '@/app/ponuda/[idSlug]/page';
import PorediPage from '@/app/poredi/page';
import PretragaPage from '@/app/pretraga/page';
import { unknownSurchargesText } from '@/lib/surcharges';
import type { OfferDeparture, OfferDetail } from '@/lib/types';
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

// Cena od API-ja sadrži obavezne doplate. Šta piše uz nju: docs/design/cena-sa-doplatama-v1.md,
// odeljak 6, i odluke vlasnika iz PORUKE 134.

const WITHOUT = /bez doplata|ne sadrži doplate|Doplate nisu uračunate/g;
const WITH = /obavezn\p{L}+ doplat\p{L}+ koje agencij\p{L}+ navod/gu;
const fetchMock = vi.fn();
const answer = (body: unknown) => fetchMock.mockImplementation(async () => Response.json(body));

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  window.history.replaceState(null, '', '/');
});

const text = () => document.body.textContent?.replaceAll('\u00a0', ' ') ?? '';
const count = (pattern: RegExp) => text().match(pattern)?.length ?? 0;

type Price = OfferDeparture['estimate'] & object;
type Item = Price['surchargeItems'][number];
type Unknown = Price['unknownSurcharges'][number];

const item = (changes: Partial<Item> = {}): Item => ({
  name: 'Boravišna taksa',
  unit: 'PER_PERSON_PER_NIGHT',
  payable: 'ON_SITE',
  amount: '30.00',
  agencyAmount: '30.00',
  agencyCurrency: 'EUR',
  ...changes,
});
const unknown = (changes: Partial<Unknown> = {}): Unknown => ({ ...UNKNOWN_SURCHARGE, ...changes });
const price = (changes: Partial<Price> = {}): Price => ({ ...offer().price, ...changes });

async function openDetails(changes: Partial<OfferDetail>) {
  answer(detail(changes));
  render(
    await PonudaPage({
      params: Promise.resolve({ idSlug: '1-vila-proba-hanioti' }),
      searchParams: Promise.resolve({}),
    }),
  );
}

async function openResults(changes: Parameters<typeof results>[0]) {
  answer(results(changes));
  render(await PretragaPage({ searchParams: Promise.resolve({}) }));
}

describe.each([
  [false, 1, 0],
  [true, 0, 1],
])('neka cena sadrži doplatu: %s, tvrdnja stoji jednom po strani', (surchargesInPrices, no, yes) => {
  it('rezultati: samo ispod liste', async () => {
    await openResults({ surchargesInPrices });
    await userEvent.click(screen.getByRole('tab', { name: /Filteri/ }));
    expect(screen.getByText(/Cena je za sve putnike zajedno\./)).toBeTruthy();
    expect([count(WITHOUT), count(WITH)]).toEqual([no, yes]);
    expect(screen.getByText(/Prikazane su ponude/).textContent).toMatch(
      surchargesInPrices
        ? /U cenu su uračunate obavezne doplate koje agencija navodi\.$/
        : /Doplate nisu uračunate u cenu\.$/,
    );
  });

  it('detalji, i kad ima istog smeštaja', async () => {
    const sameAccommodation = { departureId: 10, offers: [other()] };
    await openDetails({ surchargesInPrices, sameAccommodation });
    expect([count(WITHOUT), count(WITH)]).toEqual([no, yes]);
    expect(text()).toContain(
      `Procena služi za poređenje i ${
        surchargesInPrices ? 'sadrži obavezne doplate koje agencija navodi' : 'ne sadrži doplate'
      }. Konačnu cenu potvrđuje agencija.`,
    );
  });

  it('poređenje', async () => {
    answer({ data: [compared()], exchangeRate: RATE, surchargesInPrices });
    render(await PorediPage({ searchParams: Promise.resolve({ ids: '1-10' }) }));
    expect([count(WITHOUT), count(WITH)]).toEqual([no, yes]);
    expect(text()).toContain(
      `Procena za 2 odraslih, ${
        surchargesInPrices ? 'sa obaveznim doplatama koje agencija navodi' : 'bez doplata'
      }. Konačnu cenu`,
    );
  });
});

it('kad pretraga ne uspe, ne tvrdi se ništa o doplatama', async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {});
  fetchMock.mockRejectedValue(new Error('pao'));
  render(await PretragaPage({ searchParams: Promise.resolve({}) }));
  await userEvent.click(screen.getByRole('tab', { name: /Filteri/ }));
  expect([count(WITHOUT), count(WITH)]).toEqual([0, 0]);
});

describe('nepoznata doplata, kratko uz cenu', () => {
  const long = 'Naknada za pripremu i završno čišćenje apartmana sa posteljinom';
  it.each<[string, Unknown[], string | null]>([
    ['nema je', [], null],
    ['bez iznosa', [unknown()], '+ putno osiguranje, iznos nije naveden'],
    [
      'dve bez iznosa',
      [unknown(), unknown({ name: 'Taksa' })],
      '+ 2 doplate, iznos nije naveden',
    ],
    [
      'pet bez iznosa',
      Array.from({ length: 5 }, () => unknown()),
      '+ 5 doplata, iznos nije naveden',
    ],
    [
      'iznos postoji, a nema kursa',
      [unknown({ name: 'Taksa', reason: 'NO_RATE', agencyAmount: '240.00', agencyCurrency: 'TND' })],
      '+ taksa, 240 TND',
    ],
    [
      'dve bez kursa',
      ['Taksa', 'Viza'].map((name) =>
        unknown({ name, reason: 'NO_RATE', agencyAmount: '240.00', agencyCurrency: 'TND' }),
      ),
      '+ 2 doplate, nisu preračunate',
    ],
    [
      'različiti razlozi',
      [unknown(), unknown({ reason: 'NO_RATE', agencyAmount: '240.00', agencyCurrency: 'TND' })],
      '+ 2 doplate, nisu u ceni',
    ],
    ['bez valute', [unknown({ reason: 'NO_CURRENCY' })], '+ putno osiguranje, valuta nije navedena'],
    ['nesigurna jeste u ceni', [unknown({ reason: 'AMBIGUOUS' })], 'putno osiguranje, iznos nije siguran'],
    ['skraćenica ostaje', [unknown({ name: 'AC uređaj' })], '+ AC uređaj, iznos nije naveden'],
    [
      'dug naziv',
      [unknown({ name: long })],
      '+ naknada za pripremu i završno čišćenje…, iznos nije naveden',
    ],
  ])('%s', (_, unknownSurcharges, expected) => {
    const shown = unknownSurchargesText(unknownSurcharges);
    expect(shown && shown.replaceAll('\u00a0', ' ')).toBe(expected);
  });

  it('isti red na kartici, uz prevoz i uz isti smeštaj', async () => {
    const missing = { unknownSurcharges: [unknown()] };
    const line = bus();
    const transportOptions = [{ ...line, price: line.price && { ...line.price, ...missing } }];
    await openResults({ data: [offer({ price: price(missing), transportOptions })] });
    expect(count(/\+ putno osiguranje, iznos nije naveden/g)).toBe(2);
    expect(text()).not.toContain('+ doplate');

    document.body.innerHTML = '';
    const same = other();
    const offers = [{ ...same, price: same.price && { ...same.price, ...missing } }];
    await openDetails({ sameAccommodation: { departureId: 10, offers } });
    expect(count(/\+ putno osiguranje, iznos nije naveden/g)).toBe(1);
  });
});

const FULL = price({
  totalAmount: '730.00',
  baseAmount: '600.00',
  surchargeItems: [
    item({ name: 'Avio-takse', unit: 'PER_PERSON', payable: 'IN_ADVANCE', amount: '100.00' }),
    item(),
  ],
  inAdvanceAmount: '700.00',
  onSiteAmount: '30.00',
});

it('kartica i poređenje nemaju razlaganje ni cenu po noćenju', async () => {
  await openResults({ data: [offer({ price: FULL })], surchargesInPrices: true });
  expect(text()).toContain('730 €');
  expect(text()).not.toMatch(/taks|Osnovna cena|po noćenju|Uračunato/);

  document.body.innerHTML = '';
  answer({
    data: [compared({ departure: departure({ estimate: FULL }) })],
    exchangeRate: RATE,
    surchargesInPrices: true,
  });
  render(await PorediPage({ searchParams: Promise.resolve({ ids: '1-10' }) }));
  expect(text()).toContain('730 €');
  expect(text()).not.toMatch(/Osnovna cena|po noćenju/);
});

describe('razlaganje u detaljima', () => {
  const open = (estimate: Price, changes: Partial<OfferDeparture> = {}) =>
    openDetails({ departures: [departure({ estimate, ...changes })], surchargesInPrices: true });
  const lines = () =>
    Array.from(document.querySelectorAll('dl > div'), (line) =>
      Array.from(line.children, (cell) => cell.textContent?.replaceAll('\u00a0', ' ')),
    );

  it('osnovna cena, svaka doplata, ukupno i gde se plaća', async () => {
    await open(FULL);
    expect(lines()).toEqual([
      ['Osnovna cena', '600 €'],
      ['Avio-takse', '100 €'],
      ['Boravišna taksa', '30 €'],
      ['Ukupno', '730 €'],
    ]);
    expect(screen.getByText('Agenciji 700 €, na licu mesta 30 €')).toBeTruthy();
  });

  it('kad agencija ne kaže gde se plaća, to i piše', async () => {
    await open({ ...FULL, onSiteAmount: '0.00', notStatedAmount: '30.00' });
    expect(text()).toContain('Agenciji 700 €, za 30 € agencija ne navodi gde se plaća');
    expect(text()).not.toContain('na licu mesta');
  });

  it('iznos agencije u drugoj valuti i doplate koje nisu u zbiru', async () => {
    await open({
      ...FULL,
      surchargeItems: [item({ agencyAmount: '33.00', agencyCurrency: 'USD' })],
      unknownSurcharges: [
        unknown(),
        unknown({ name: 'Taksa', reason: 'NO_RATE', agencyAmount: '240.00', agencyCurrency: 'TND' }),
      ],
    });
    expect(lines().slice(1)).toEqual([
      ['Boravišna taksa', '30 € (33 US$)'],
      ['Ukupno', '730 €'],
      ['Putno osiguranje', 'iznos nije naveden'],
      ['Taksa', '240 TND, nije u zbiru jer nemamo kurs'],
    ]);
  });

  it('bez obaveznih doplata nema razlaganja', async () => {
    await open(price());
    expect(lines()).toEqual([]);
  });

  it.each<[string | null, string | null]>([
    ['73.00', '73 € po noćenju za sve putnike'],
    ['73.33', '73,33 € po noćenju za sve putnike'],
    [null, null],
  ])('cena po noćenju: %s', async (perNightAmount, expected) => {
    await open(FULL, { perNightAmount });
    if (expected) expect(text()).toContain(expected);
    else expect(text()).not.toContain('po noćenju');
    expect(text()).not.toContain('oko 73');
  });

  const CHILDREN = 'Doplate su računate i za decu, jer agencija ne navodi drugačije.';
  it.each<[string, Partial<Price>, number]>([
    ['deca i doplata po osobi', { childAges: [5] }, 1],
    ['bez dece', {}, 0],
    ['doplata po sobi', { childAges: [5], surchargeItems: [item({ unit: 'PER_UNIT' })] }, 0],
    ['samo nepoznata', { childAges: [5], surchargeItems: [], unknownSurcharges: [unknown()] }, 0],
  ])('rečenica o deci: %s', async (_, changes, expected) => {
    const estimate = { ...FULL, ...changes };
    await openDetails({
      departures: [departure({ estimate }), departure({ departureId: 11, estimate })],
      surchargesInPrices: true,
    });
    expect(text().split(CHILDREN).length - 1).toBe(expected);
  });
});

import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import PonudaPage from '@/app/ponuda/[idSlug]/page';
import PorediPage from '@/app/poredi/page';
import PretragaPage from '@/app/pretraga/page';
import SearchForm from '@/components/SearchForm';
import { partyOf, partyParams } from '@/lib/party';
import { RATE, compared, departure, detail, offer, other, results } from './fixtures';

// Deca i broj soba u formi, na detaljima i u poređenju (search-v2, odeljak 8; zadatak 089).

const push = vi.hoisted(() => vi.fn());
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push }),
  useSearchParams: () => new URLSearchParams(window.location.search),
  usePathname: () => window.location.pathname,
  notFound: () => {
    throw new Error('NEXT_NOT_FOUND');
  },
}));

const fetchMock = vi.fn();

beforeEach(() => {
  push.mockReset();
  fetchMock.mockReset();
  fetchMock.mockImplementation(async () => Response.json({ data: [], accommodations: [] }));
  vi.stubGlobal('fetch', fetchMock);
  vi.spyOn(console, 'error').mockImplementation(() => {});
  window.history.replaceState(null, '', '/');
});

const pax = () => screen.getByRole('button', { name: /^Putnici/ });
const submit = () => userEvent.click(screen.getByRole('button', { name: 'Traži' }));
const pushed = () => new URLSearchParams((push.mock.calls[0][0] as string).split('?')[1]);

describe('forma', () => {
  it('deca se biraju samo brojem, do 12 godina, i šalje se samo broj', async () => {
    render(<SearchForm apiBaseUrl="https://api.example" />);
    await userEvent.click(pax());
    expect(screen.getByText('Deca (do 12 godina)')).toBeTruthy();
    expect(screen.getByText('Dete od 12 godina i starije unesite kao odraslog.')).toBeTruthy();
    await userEvent.click(screen.getByRole('button', { name: 'Više dece' }));
    // Ni uzrast deteta ni posebno polje ili tekst za bebe (PORUKA 093).
    expect(screen.queryByRole('combobox', { name: /Uzrast/ })).toBeNull();
    expect(screen.queryByText(/uzrast/i)).toBeNull();
    expect(screen.queryByText(/beb/i)).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Potvrdi' }));
    expect(pax().textContent).toBe('2 odraslih, 1 dete');
    await userEvent.click(pax());
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Broj soba' }), '1');
    await submit();
    const sent = pushed();
    expect(sent.get('adults')).toBe('2');
    expect(sent.get('children')).toBe('1');
    expect(sent.has('childAges')).toBe(false);
    expect(sent.get('rooms')).toBe('1');
  });

  it('bez dece adresa ne nosi decu', async () => {
    render(<SearchForm apiBaseUrl="https://api.example" />);
    await submit();
    expect(pushed().has('children')).toBe(false);
  });

  it('najviše četvoro dece, a soba najviše koliko i odraslih', async () => {
    render(<SearchForm apiBaseUrl="https://api.example" />);
    await userEvent.click(pax());
    const more = screen.getByRole('button', { name: 'Više dece' });
    for (let i = 0; i < 6; i++) await userEvent.click(more);
    const rooms = () =>
      within(screen.getByRole('combobox', { name: 'Broj soba' }))
        .getAllByRole('option')
        .map((o) => o.textContent);
    expect(rooms()).toEqual(['Nije bitno', '1', '2']);
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Broj soba' }), '2');
    await userEvent.click(screen.getByRole('button', { name: 'Manje odraslih' }));
    expect(rooms()).toEqual(['Nije bitno', '1']);
    expect(pax().textContent).toBe('1 odrasli, 4 deteta, 1 soba');
  });

  it('sastav iz adrese ostaje; stara adresa sa uzrastima daje isti broj dece', async () => {
    render(
      <SearchForm
        apiBaseUrl="https://api.example"
        defaults={{ adults: '3', childAges: ['5', 'x'] as unknown as string, rooms: '2' }}
      />,
    );
    expect(pax().textContent).toBe('3 odraslih, 2 deteta, 2 sobe');
    await submit();
    const sent = pushed();
    expect(sent.get('children')).toBe('2');
    expect(sent.has('childAges')).toBe(false);
  });
});

describe('sastav iz adrese', () => {
  it('za formu: šta nije ispravno se ne popunjava', () => {
    expect(partyOf({ adults: '9', children: '5', rooms: '3' })).toEqual({
      adults: 2,
      children: 0,
      rooms: null,
    });
    expect(partyOf({ adults: '4', children: '3', rooms: '4' })).toEqual({
      adults: 4,
      children: 3,
      rooms: 4,
    });
    // Stara adresa: broji se svako dete, uzrast se više ne koristi.
    expect(partyOf({ childAges: ['17', '18', '-1', '3', '4'] })).toEqual({
      adults: 2,
      children: 4,
      rooms: null,
    });
  });

  it('za API: deca i sobe idu kako piše, da neispravno da 422, a ne cenu bez deteta', () => {
    expect(partyParams({ adults: '2', children: 'x', rooms: '9' })).toEqual([
      ['adults', '2'],
      ['children', 'x'],
      ['rooms', '9'],
    ]);
    // Stara adresa sa uzrastima: API dobija samo broj dece.
    expect(partyParams({ childAges: ['5', 'x'] })).toEqual([['children', '2']]);
    expect(partyParams({ adults: '99' })).toEqual([]);
  });
});

const sentTo = () => new URL(String(fetchMock.mock.calls[0][0]));
const withChild = {
  ...offer().price,
  totalAmount: '300.00',
  perPersonAmount: '100.00',
  childAges: [11],
  childPricing: 'AS_ADULT' as const,
  assumedChildAge: 11,
  rooms: [{ roomCode: '1/2+1', roomName: null, count: 1 }],
};

describe('detalji ponude', () => {
  it('šalju decu i sobe iz adrese i pišu procenu za ceo sastav', async () => {
    fetchMock.mockImplementation(async () =>
      Response.json(detail({ departures: [departure({ estimate: withChild })] })),
    );
    render(
      await PonudaPage({
        params: Promise.resolve({ idSlug: '1-vila-proba' }),
        searchParams: Promise.resolve({ adults: '2', children: '1', rooms: '1' }),
      }),
    );
    const sent = sentTo().searchParams;
    expect(sent.get('children')).toBe('1');
    expect(sent.has('childAges')).toBe(false);
    expect(sent.get('rooms')).toBe('1');
    const term = document.getElementById('termin-10') as HTMLElement;
    expect(term.textContent).toContain('Procena za 2 odraslih i 1 dete');
    expect(term.textContent).toContain('Dete računato po ceni za odraslog');
    expect(term.textContent).toContain('Cena za decu računata kao za dete od 11 godina');
    expect(term.textContent).not.toContain('dan povratka');
  });

  it('bez sastava u adresi API dobija samo ono što piše', async () => {
    fetchMock.mockImplementation(async () => Response.json(detail()));
    render(
      await PonudaPage({
        params: Promise.resolve({ idSlug: '1-vila-proba' }),
        searchParams: Promise.resolve({}),
      }),
    );
    const sent = sentTo().searchParams;
    expect([...sent.keys()]).toEqual([]);
    expect(screen.queryByText(/Dete računato/)).toBeNull();
    expect(screen.queryByText(/Cena za decu/)).toBeNull();
  });
});

describe('poređenje', () => {
  it('šalje decu i sobe i piše sastav i napomene', async () => {
    window.history.replaceState(null, '', '/poredi?ids=1-10&children=1&rooms=1');
    fetchMock.mockImplementation(async () =>
      Response.json({
        data: [compared({ departure: departure({ estimate: withChild }) })],
        exchangeRate: RATE,
      }),
    );
    render(
      await PorediPage({
        searchParams: Promise.resolve({ ids: '1-10', children: '1', rooms: '1' }),
      }),
    );
    const sent = sentTo().searchParams;
    expect(sent.get('children')).toBe('1');
    expect(sent.has('childAges')).toBe(false);
    expect(sent.get('rooms')).toBe('1');
    expect(screen.getByText(/Procena za 2 odraslih i 1 dete, bez doplata/)).toBeTruthy();
    const price = within(screen.getByRole('row', { name: /^Ukupna cena/ })).getAllByRole('cell');
    expect(price[0].textContent).toContain('Dete računato po ceni za odraslog');
    expect(price[0].textContent).toContain('Cena za decu računata kao za dete od 11 godina');
  });
});

describe('link na detalje', () => {
  // Posle pretrage sa decom i sobama detalji računaju cenu za isti sastav: `offerHref` daje samo
  // odrasle i termin, a ostatak pretrage nosi `CompareLink` (ZADATAK 120).
  const party = 'adults=2&children=2&rooms=1';
  const open = (address: string) => window.history.replaceState(null, '', address);
  const params = () => Object.fromEntries(new URLSearchParams(window.location.search));
  const linkQuery = (name: string) => {
    const link = screen.getByRole('link', { name }).getAttribute('href') ?? '';
    return Object.fromEntries(new URL(link, 'http://x').searchParams);
  };
  const answer = (body: unknown) => fetchMock.mockImplementation(async () => Response.json(body));
  const carried = { adults: '2', children: '2', rooms: '1' };

  it('sa kartice u rezultatima nosi decu i sobe', async () => {
    open(`/pretraga?${party}&page=1`);
    answer(results({ data: [offer()] }));
    render(await PretragaPage({ searchParams: Promise.resolve(params()) }));
    expect(linkQuery('Vila Proba')).toMatchObject({ ...carried, departureId: '10' });
  });

  it('iz poređenja nosi decu i sobe', async () => {
    open(`/poredi?ids=1-10&${party}`);
    answer({ data: [compared()], exchangeRate: RATE });
    render(await PorediPage({ searchParams: Promise.resolve(params()) }));
    expect(linkQuery('Vila Proba')).toMatchObject({ ...carried, departureId: '10' });
  });

  it('kod istog smeštaja nosi decu i sobe', async () => {
    open(`/ponuda/1-vila-proba?${party}&departureId=10`);
    answer(detail({ sameAccommodation: { departureId: 10, offers: [other()] } }));
    render(
      await PonudaPage({
        params: Promise.resolve({ idSlug: '1-vila-proba' }),
        searchParams: Promise.resolve(params()),
      }),
    );
    expect(linkQuery('Druga agencija')).toEqual({ ...carried, departureId: '30' });
  });
});

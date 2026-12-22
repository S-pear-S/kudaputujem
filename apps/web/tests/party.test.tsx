import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import PonudaPage from '@/app/ponuda/[idSlug]/page';
import PorediPage from '@/app/poredi/page';
import SearchForm from '@/components/SearchForm';
import { partyOf, partyParams } from '@/lib/party';
import { RATE, compared, departure, detail, offer } from './fixtures';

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
  it('dete bez uzrasta zaustavlja pretragu i vodi na prazno polje', async () => {
    render(<SearchForm apiBaseUrl="https://api.example" />);
    await userEvent.click(pax());
    await userEvent.click(screen.getByRole('button', { name: 'Više dece' }));
    await userEvent.click(screen.getByRole('button', { name: 'Potvrdi' }));
    expect(pax().textContent).toBe('2 odraslih, 1 dete');
    await submit();
    expect(push).not.toHaveBeenCalled();
    expect(screen.getByRole('alert').textContent).toBe('Izaberite uzrast za svako dete.');
    const age = screen.getByRole('combobox', { name: 'Uzrast deteta 1' });
    expect(document.activeElement).toBe(age);
    expect(age.getAttribute('aria-invalid')).toBe('true');
    // Ponovno slanje bez uzrasta ponovo otvara izbor, i kad je bio zatvoren.
    await userEvent.click(screen.getByRole('button', { name: 'Potvrdi' }));
    await submit();
    expect(document.activeElement).toBe(screen.getByRole('combobox', { name: 'Uzrast deteta 1' }));

    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Uzrast deteta 1' }), '0');
    expect(screen.queryByRole('alert')).toBeNull();
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Broj soba' }), '1');
    await submit();
    const sent = pushed();
    expect(sent.get('adults')).toBe('2');
    expect(sent.getAll('childAges')).toEqual(['0']);
    expect(sent.get('rooms')).toBe('1');
  });

  it('uzrast "manje od 1" je 0, a ponuđeno je od 0 do 17', async () => {
    render(<SearchForm apiBaseUrl="https://api.example" />);
    await userEvent.click(pax());
    await userEvent.click(screen.getByRole('button', { name: 'Više dece' }));
    const options = within(screen.getByRole('combobox', { name: 'Uzrast deteta 1' }))
      .getAllByRole('option')
      .map((o) => [o.getAttribute('value'), o.textContent]);
    expect(options[0]).toEqual(['', 'Izaberite']);
    expect(options[1]).toEqual(['0', 'manje od 1']);
    expect(options.at(-1)).toEqual(['17', '17']);
    expect(options).toHaveLength(19);
    expect(screen.getByText('Uzrast na dan polaska')).toBeTruthy();
  });

  it('najviše četvoro dece, a soba najviše koliko i odraslih', async () => {
    render(<SearchForm apiBaseUrl="https://api.example" />);
    await userEvent.click(pax());
    const more = screen.getByRole('button', { name: 'Više dece' });
    for (let i = 0; i < 6; i++) await userEvent.click(more);
    expect(screen.getAllByRole('combobox', { name: /^Uzrast deteta/ })).toHaveLength(4);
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

  it('sastav iz adrese ostaje, a neispravan uzrast se bira ponovo', async () => {
    render(
      <SearchForm
        apiBaseUrl="https://api.example"
        defaults={{ adults: '3', childAges: ['5', 'x'] as unknown as string, rooms: '2' }}
      />,
    );
    expect(pax().textContent).toBe('3 odraslih, 2 deteta, 2 sobe');
    await submit();
    expect(push).not.toHaveBeenCalled();
    expect(
      (screen.getByRole('combobox', { name: 'Uzrast deteta 1' }) as HTMLSelectElement).value,
    ).toBe('5');
    expect(document.activeElement).toBe(screen.getByRole('combobox', { name: 'Uzrast deteta 2' }));
  });
});

describe('sastav iz adrese', () => {
  it('za formu: šta nije ispravno se ne popunjava', () => {
    expect(partyOf({ adults: '9', childAges: ['17', '18', '-1'], rooms: '3' })).toEqual({
      adults: 2,
      childAges: [17, null, null],
      rooms: null,
    });
    expect(partyOf({ adults: '4', childAges: '3', rooms: '4' })).toEqual({
      adults: 4,
      childAges: [3],
      rooms: 4,
    });
  });

  it('za API: deca i sobe idu kako piše, da neispravno da 422, a ne cenu bez deteta', () => {
    expect(partyParams({ adults: '2', childAges: ['5', 'x'], rooms: '9' })).toEqual([
      ['adults', '2'],
      ['childAges', '5'],
      ['childAges', 'x'],
      ['rooms', '9'],
    ]);
    expect(partyParams({ adults: '99' })).toEqual([]);
  });
});

const sentTo = () => new URL(String(fetchMock.mock.calls[0][0]));
const withChild = {
  ...offer().price,
  totalAmount: '300.00',
  perPersonAmount: '100.00',
  childAges: [5],
  childPricing: 'AS_ADULT' as const,
  childAgeOn: 'RETURN' as const,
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
        searchParams: Promise.resolve({ adults: '2', childAges: ['5', '9'], rooms: '1' }),
      }),
    );
    const sent = sentTo().searchParams;
    expect(sent.getAll('childAges')).toEqual(['5', '9']);
    expect(sent.get('rooms')).toBe('1');
    const term = document.getElementById('termin-10') as HTMLElement;
    expect(term.textContent).toContain('Procena za 2 odraslih i 1 dete');
    expect(term.textContent).toContain('Dete računato po ceni za odraslog');
    expect(term.textContent).toContain('Agencija računa uzrast na dan povratka');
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
  });
});

describe('poređenje', () => {
  it('šalje decu i sobe i piše sastav i napomene', async () => {
    window.history.replaceState(null, '', '/poredi?ids=1-10&childAges=5&rooms=1');
    fetchMock.mockImplementation(async () =>
      Response.json({
        data: [compared({ departure: departure({ estimate: withChild }) })],
        exchangeRate: RATE,
      }),
    );
    render(
      await PorediPage({
        searchParams: Promise.resolve({ ids: '1-10', childAges: '5', rooms: '1' }),
      }),
    );
    const sent = sentTo().searchParams;
    expect(sent.getAll('childAges')).toEqual(['5']);
    expect(sent.get('rooms')).toBe('1');
    expect(screen.getByText(/Procena za 2 odraslih i 1 dete, bez doplata/)).toBeTruthy();
    const price = within(screen.getByRole('row', { name: /^Ukupna cena/ })).getAllByRole('cell');
    expect(price[0].textContent).toContain('Dete računato po ceni za odraslog');
  });
});

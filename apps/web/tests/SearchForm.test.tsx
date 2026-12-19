import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import SearchForm from '@/components/SearchForm';

const push = vi.hoisted(() => vi.fn());
vi.mock('next/navigation', () => ({ useRouter: () => ({ push }) }));

const API = 'https://api.example';
const CHOOSE = 'Izaberite destinaciju sa liste ili obrišite polje.';
const HANIOTI = {
  slug: 'hanioti',
  nameSr: 'Hanioti',
  kind: 'RESORT',
  similar: false,
  parent: { slug: 'halkidiki', nameSr: 'Halkidiki' },
};

const fetchMock = vi.fn();

beforeEach(() => {
  push.mockReset();
  fetchMock.mockReset();
  fetchMock.mockImplementation(async () => Response.json({ data: [HANIOTI] }));
  vi.stubGlobal('fetch', fetchMock);
});

const destination = () => screen.getByRole('combobox', { name: 'Destinacija' });
const submit = () => userEvent.click(screen.getByRole('button', { name: 'Traži' }));

function pushed(): URLSearchParams {
  expect(push).toHaveBeenCalledTimes(1);
  const [path, query] = (push.mock.calls[0][0] as string).split('?');
  expect(path).toBe('/pretraga');
  return new URLSearchParams(query);
}

describe('destinacija', () => {
  it('upisana a neizabrana ne pokreće pretragu', async () => {
    render(<SearchForm apiBaseUrl={API} />);
    await userEvent.type(destination(), 'Hanioti');
    await submit();

    expect(push).not.toHaveBeenCalled();
    expect(screen.getByRole('alert').textContent).toBe(CHOOSE);
  });

  it('izabrana sa liste ide u adresu kao slug', async () => {
    render(<SearchForm apiBaseUrl={API} />);
    await userEvent.type(destination(), 'hani');
    await userEvent.click(await screen.findByRole('option', { name: /Hanioti/ }));
    await submit();

    expect(fetchMock.mock.calls.at(-1)?.[0]).toBe(`${API}/api/destinations?q=hani`);
    expect(pushed().get('destinationSlug')).toBe('hanioti');
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('bira se i tastaturom, a Enter tada ne šalje formu', async () => {
    render(<SearchForm apiBaseUrl={API} />);
    await userEvent.type(destination(), 'hani');
    await screen.findByRole('option', { name: /Hanioti/ });
    await userEvent.keyboard('{ArrowDown}{Enter}');

    expect((destination() as HTMLInputElement).value).toBe('Hanioti');
    expect(push).not.toHaveBeenCalled();
  });

  it('kad nema tačnog imena pita "da li ste mislili", a ništa ne bira sama', async () => {
    fetchMock.mockImplementation(async () =>
      Response.json({ data: [{ ...HANIOTI, similar: true }] }),
    );
    render(<SearchForm apiBaseUrl={API} />);
    await userEvent.type(destination(), 'hanoti');
    expect((await screen.findByRole('status')).textContent).toBe(
      'Nema takve destinacije. Da li ste mislili:',
    );
    await submit();
    expect(push).not.toHaveBeenCalled();

    await userEvent.click(destination());
    await userEvent.click(await screen.findByRole('option', { name: /Hanioti/ }));
    await submit();
    expect(pushed().get('destinationSlug')).toBe('hanioti');
  });

  it('uz tačan predlog ne pita "da li ste mislili"', async () => {
    const similar = { ...HANIOTI, slug: 'x', nameSr: 'Slično', similar: true };
    fetchMock.mockImplementation(async () => Response.json({ data: [HANIOTI, similar] }));
    render(<SearchForm apiBaseUrl={API} />);
    await userEvent.type(destination(), 'hani');
    expect(within(await screen.findByRole('listbox')).getAllByRole('option')).toHaveLength(2);
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('izmenjena posle izbora mora ponovo da se izabere', async () => {
    render(
      <SearchForm
        apiBaseUrl={API}
        defaults={{ destinationSlug: 'hanioti' }}
        destinationName="Hanioti"
      />,
    );
    await userEvent.type(destination(), 'x');
    await submit();
    expect(push).not.toHaveBeenCalled();

    await userEvent.clear(destination());
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('prazna znači sve destinacije', async () => {
    render(<SearchForm apiBaseUrl={API} />);
    await submit();
    expect(Object.fromEntries(pushed())).toEqual({ adults: '2', transportMode: 'AGENCY' });
  });

  it('bez predloga kaže da je nema, a kad API padne da predlozi nisu dostupni', async () => {
    fetchMock.mockImplementation(async () => Response.json({ data: [] }));
    render(<SearchForm apiBaseUrl={API} />);
    await userEvent.type(destination(), 'xyz');
    expect(await screen.findByText('Nema takve destinacije.')).toBeTruthy();

    fetchMock.mockImplementation(async () => new Response(null, { status: 500 }));
    await userEvent.type(destination(), 'q');
    expect(await screen.findByText('Predlozi trenutno nisu dostupni.')).toBeTruthy();
  });
});

it('neispravne vrednosti iz adrese zamenjuju se podrazumevanim', async () => {
  render(
    <SearchForm
      apiBaseUrl={API}
      defaults={{
        adults: '99',
        transportMode: 'RAKETA',
        sortBy: 'DROP',
        boardType: 'XX',
        priceMax: 'abc',
      }}
    />,
  );
  await submit();
  expect(Object.fromEntries(pushed())).toEqual({ adults: '2', transportMode: 'AGENCY' });
});

it('ne bira sortiranje, jer je ono na stranici rezultata', () => {
  render(<SearchForm apiBaseUrl={API} />);
  expect(screen.queryByText(/Sortira/)).toBeNull();
});

describe('nova pretraga sa stranice rezultata', () => {
  const refined = {
    adults: '3',
    sortBy: 'DATE',
    sortDir: 'DESC',
    priceMax: '700',
    nightsMin: '7',
    boardType: 'HB',
    transportType: 'BUS',
    page: '4',
  };

  it('čuva sortiranje i filtere, a kreće od prve strane', async () => {
    render(<SearchForm apiBaseUrl={API} defaults={refined} />);
    await submit();
    const { page, ...kept } = refined;
    expect(page).toBe('4');
    expect(Object.fromEntries(pushed())).toEqual({ ...kept, transportMode: 'AGENCY' });
  });

  it('samostalan prevoz skida vrstu prevoza', async () => {
    render(<SearchForm apiBaseUrl={API} defaults={refined} />);
    await userEvent.selectOptions(screen.getByDisplayValue('Prevoz od agencije'), 'OWN');
    await submit();
    expect(pushed().get('transportType')).toBeNull();
  });
});

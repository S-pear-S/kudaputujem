import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import SearchForm from '@/components/SearchForm';

const push = vi.hoisted(() => vi.fn());
vi.mock('next/navigation', () => ({ useRouter: () => ({ push }) }));

const API = 'https://api.example';
const CHOOSE = 'Izaberite mesto ili smeštaj sa liste, ili obrišite polje.';
const NOT_FOUND = 'Nema takvog mesta ni smeštaja.';
const HANIOTI = {
  slug: 'hanioti',
  nameSr: 'Hanioti',
  kind: 'RESORT',
  similar: false,
  parent: { slug: 'halkidiki', nameSr: 'Halkidiki' },
  activeOffers: 4,
};

const LAGUNA = {
  id: 7,
  name: 'Hotel Plava Laguna',
  kind: 'HOTEL',
  stars: 4,
  place: 'Hanioti',
  country: 'Grčka',
  activeOffers: 3,
  similar: false,
};

const suggestions = (data: object[], accommodations: object[] = []) => async () =>
  Response.json({ data, accommodations });

const fetchMock = vi.fn();

beforeEach(() => {
  push.mockReset();
  fetchMock.mockReset();
  fetchMock.mockImplementation(suggestions([HANIOTI]));
  vi.stubGlobal('fetch', fetchMock);
});

const destination = () => screen.getByRole('combobox', { name: 'Destinacija ili smeštaj' });
const submit = () => userEvent.click(screen.getByRole('button', { name: 'Traži' }));

function pushed(): URLSearchParams {
  expect(push).toHaveBeenCalledTimes(1);
  const [path, query] = (push.mock.calls[0][0] as string).split('?');
  expect(path).toBe('/pretraga');
  return new URLSearchParams(query);
}

describe('dok nova strana ne stigne (ZADATAK 154)', () => {
  it('dugme to kaže, a drugi klik ne šalje isti upit ponovo', async () => {
    let arrive = () => {};
    push.mockReturnValueOnce(new Promise<void>((resolve) => (arrive = resolve)));
    render(<SearchForm apiBaseUrl={API} />);
    await submit();
    const button = screen.getByRole('button', { name: 'Tražim…' });
    expect(button.getAttribute('aria-disabled')).toBe('true');
    expect(document.querySelector('[aria-live]')?.textContent).toBe('Tražim…');
    await userEvent.click(button);
    expect(push).toHaveBeenCalledTimes(1);

    await act(async () => arrive());
    await submit();
    expect(push).toHaveBeenCalledTimes(2);
  });
});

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
    fetchMock.mockImplementation(suggestions([{ ...HANIOTI, similar: true }]));
    render(<SearchForm apiBaseUrl={API} />);
    await userEvent.type(destination(), 'hanoti');
    expect((await screen.findByRole('status')).textContent).toBe(
      `${NOT_FOUND} Da li ste mislili:`,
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
    fetchMock.mockImplementation(suggestions([HANIOTI, similar]));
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
    fetchMock.mockImplementation(suggestions([]));
    render(<SearchForm apiBaseUrl={API} />);
    await userEvent.type(destination(), 'xyz');
    expect(await screen.findByText(NOT_FOUND)).toBeTruthy();

    fetchMock.mockImplementation(async () => new Response(null, { status: 500 }));
    await userEvent.type(destination(), 'q');
    expect(await screen.findByText('Predlozi trenutno nisu dostupni.')).toBeTruthy();
  });
});

describe('mesto', () => {
  it('nosi broj ponuda, a mesto bez ponuda piše "nema ponuda"', async () => {
    const empty = { ...HANIOTI, slug: 'pefkohori', nameSr: 'Pefkohori', activeOffers: 0 };
    const one = { ...HANIOTI, slug: 'kalitea', nameSr: 'Kalitea', activeOffers: 1 };
    fetchMock.mockImplementation(suggestions([HANIOTI, one, empty]));
    render(<SearchForm apiBaseUrl={API} />);
    await userEvent.type(destination(), 'ha');
    const places = within(await screen.findByRole('group', { name: 'Mesta' }));
    expect(places.getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Hanioti mesto, Halkidiki, 4 ponude',
      'Kalitea mesto, Halkidiki, 1 ponuda',
      'Pefkohori mesto, Halkidiki, nema ponuda',
    ]);
  });
});

it('lista ne treperi: stari predlozi stoje dok novi ne stignu (ZADATAK 154)', async () => {
  let answer: (res: Response) => void = () => {};
  render(<SearchForm apiBaseUrl={API} />);
  await userEvent.type(destination(), 'ha');
  await screen.findByRole('option', { name: /Hanioti/ });

  fetchMock.mockImplementation(() => new Promise((resolve) => (answer = resolve)));
  await userEvent.type(destination(), 'l');
  await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
  expect(screen.getByRole('option', { name: /Hanioti/ })).toBeTruthy();

  // Strelicom izabran iz stare liste ne sme da postane drugi predlog u novoj.
  await userEvent.keyboard('{ArrowDown}');
  await act(async () => answer(Response.json({ data: [{ ...HANIOTI, slug: 'halkidiki', nameSr: 'Halkidiki' }], accommodations: [] })));
  expect(screen.getByRole('option', { name: /^Halkidiki/ }).getAttribute('aria-selected')).toBe('false');
  expect(screen.queryByRole('option', { name: /^Hanioti/ })).toBeNull();

  await userEvent.clear(destination());
  expect(screen.queryByRole('listbox')).toBeNull();
});

describe('smeštaj', () => {
  it('stoji odvojeno od mesta, sa mestom, zvezdicama i brojem ponuda', async () => {
    const bare = { ...LAGUNA, id: 8, kind: 'OTHER', stars: null, country: null, activeOffers: 1 };
    fetchMock.mockImplementation(suggestions([HANIOTI], [LAGUNA, bare]));
    render(<SearchForm apiBaseUrl={API} />);
    await userEvent.type(destination(), 'ha');

    const places = within(await screen.findByRole('group', { name: 'Mesta' }));
    expect(places.getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Hanioti mesto, Halkidiki, 4 ponude',
    ]);
    const accommodations = within(screen.getByRole('group', { name: 'Smeštaji' }));
    expect(accommodations.getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Hotel Plava Laguna44 zvezdice hotel, Hanioti, Grčka, 3 ponude',
      'Hotel Plava Laguna Hanioti, 1 ponuda',
    ]);
  });

  it('bez mesta nema ni naslova za mesta', async () => {
    fetchMock.mockImplementation(suggestions([], [LAGUNA]));
    render(<SearchForm apiBaseUrl={API} />);
    await userEvent.type(destination(), 'laguna');
    await screen.findByRole('group', { name: 'Smeštaji' });
    expect(screen.queryByRole('group', { name: 'Mesta' })).toBeNull();
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('izabran ide u adresu kao accommodationId, bez mesta', async () => {
    fetchMock.mockImplementation(suggestions([HANIOTI], [LAGUNA]));
    render(<SearchForm apiBaseUrl={API} defaults={{ destinationSlug: 'krf' }} />);
    await userEvent.type(destination(), 'laguna');
    await userEvent.click(await screen.findByRole('option', { name: /Laguna/ }));
    expect((destination() as HTMLInputElement).value).toBe('Hotel Plava Laguna');
    await submit();
    expect(pushed().get('accommodationId')).toBe('7');
    expect(pushed().get('destinationSlug')).toBeNull();
  });

  it('strelica prelazi sa mesta na smeštaj', async () => {
    fetchMock.mockImplementation(suggestions([HANIOTI], [LAGUNA]));
    render(<SearchForm apiBaseUrl={API} />);
    await userEvent.type(destination(), 'ha');
    await screen.findByRole('listbox');
    await userEvent.keyboard('{ArrowDown}{ArrowDown}');
    const option = within(screen.getByRole('listbox')).getByRole('option', { selected: true });
    expect(option.textContent).toContain('Laguna');
    expect(destination().getAttribute('aria-activedescendant')).toBe(option.id);
    await userEvent.keyboard('{Enter}');
    await submit();
    expect(pushed().get('accommodationId')).toBe('7');
  });

  it('samo slični smeštaji su pitanje, a tačan smeštaj uz slično mesto nije', async () => {
    const similarPlace = { ...HANIOTI, similar: true };
    fetchMock.mockImplementation(suggestions([similarPlace], [{ ...LAGUNA, similar: true }]));
    render(<SearchForm apiBaseUrl={API} />);
    await userEvent.type(destination(), 'lagna');
    expect((await screen.findByRole('status')).textContent).toBe(`${NOT_FOUND} Da li ste mislili:`);

    fetchMock.mockImplementation(suggestions([similarPlace], [LAGUNA]));
    await userEvent.type(destination(), 'x');
    await screen.findByRole('listbox');
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('iz adrese ostaje izabran, a izmena imena ga poništava', async () => {
    render(
      <SearchForm
        apiBaseUrl={API}
        defaults={{ accommodationId: '7' }}
        destinationName="Hotel Plava Laguna"
      />,
    );
    await submit();
    expect(pushed().get('accommodationId')).toBe('7');

    push.mockReset();
    await userEvent.type(destination(), 'x');
    await submit();
    expect(push).not.toHaveBeenCalled();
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

it('nova pretraga čuva izbor za poređenje kakav je u trenutku klika', async () => {
  render(<SearchForm apiBaseUrl={API} defaults={{ adults: '2' }} />);
  window.history.replaceState(null, '', '/pretraga?adults=2&ids=1-10,2-20');
  await submit();
  expect(pushed().get('ids')).toBe('1-10,2-20');
});

describe('"+/- 1 dan" (ZADATAK 113)', () => {
  const flexible = () => screen.getByRole('checkbox', { name: '+/- 1 dan' }) as HTMLInputElement;

  it('uz datum šalje polazak i dan ranije ili kasnije', async () => {
    render(<SearchForm apiBaseUrl={API} />);
    expect(flexible().disabled).toBe(true); // bez datuma nema šta da se pomeri
    await userEvent.type(screen.getByLabelText(/^Od/), '2099-07-10');
    expect(flexible().disabled).toBe(false);
    await userEvent.click(flexible());
    await submit();
    const sent = pushed();
    expect(sent.get('dateFrom')).toBe('2099-07-10');
    expect(sent.get('flexibleDates')).toBe('true');
  });

  it('bez izbora i bez datuma adresa ga ne nosi', async () => {
    render(<SearchForm apiBaseUrl={API} defaults={{ flexibleDates: 'true' }} />);
    await submit();
    expect(pushed().has('flexibleDates')).toBe(false);
  });

  it('izbor iz adrese ostaje', async () => {
    render(
      <SearchForm apiBaseUrl={API} defaults={{ dateTo: '2099-07-20', flexibleDates: 'true' }} />,
    );
    expect(flexible().checked).toBe(true);
    await userEvent.click(flexible());
    await submit();
    expect(pushed().has('flexibleDates')).toBe(false);
  });
});

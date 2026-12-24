import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import PonudaPage from '@/app/ponuda/[idSlug]/page';
import PorediPage from '@/app/poredi/page';
import PretragaPage from '@/app/pretraga/page';
import CurrencySelector from '@/components/CurrencySelector';
import ResultControls from '@/components/ResultControls';
import SearchForm from '@/components/SearchForm';
import { rateNote } from '@/lib/currency';
import { RATE, compared, departure, detail, offer, results } from './fixtures';

const push = vi.hoisted(() => vi.fn());
// Kao u tests/setup.ts, uz ruter koji pamti kuda vodi.
vi.mock('next/navigation', () => ({
  useSearchParams: () => new URLSearchParams(window.location.search),
  usePathname: () => window.location.pathname,
  useRouter: () => ({ push }),
  notFound: () => {
    throw new Error('NOT_FOUND');
  },
}));

const fetchMock = vi.fn();

beforeEach(() => {
  push.mockReset();
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  vi.spyOn(console, 'error').mockImplementation(() => {});
});

const answer = (body: unknown) => fetchMock.mockImplementation(async () => Response.json(body));
const sent = () => new URL(String(fetchMock.mock.calls[0][0]));
const goTo = (address: string) => window.history.replaceState(null, '', address);
const params = () => Object.fromEntries(new URLSearchParams(window.location.search));
const queryOf = (href: string | null) => new URL(String(href), 'http://x').searchParams;

describe('napomena o kursu', () => {
  it('okvirni kurs kaže da je okvirni i da nije dnevni kurs, bez datuma', () => {
    // Rezervni kurs je broj unet 19.12, a ne kurs tog dana, pa datum ne sme da stoji uz njega.
    expect(rateNote(RATE)).toBe(
      'Preračunato po okvirnom kursu 1 EUR = 117,20 RSD (nije dnevni kurs NBS).',
    );
  });

  it('kurs Narodne banke kaže srednji kurs i dan', () => {
    const nbs = { eurRsd: '117.172500', source: 'NBS', published: '2026-12-21' } as const;
    expect(rateNote(nbs)).toBe(
      'Preračunato po srednjem kursu Narodne banke Srbije na dan 21.\u00a0dec\u00a02026.: 1 EUR = 117,1725 RSD.',
    );
  });
});

describe('izbor u podnožju', () => {
  it('menja valutu, briše granice cene i stranu, ostalo ostaje', () => {
    goTo('/pretraga?adults=3&priceMin=100&priceMax=900&page=2&currency=RSD');
    render(<CurrencySelector />);
    const eur = screen.getByRole('link', { name: 'EUR' });
    const rsd = screen.getByRole('link', { name: 'RSD' });
    expect(eur.getAttribute('href')).toBe('/pretraga?adults=3');
    expect(rsd.getAttribute('href')).toBe('/pretraga?adults=3&currency=RSD');
    expect(rsd.getAttribute('aria-current')).toBe('true');
    expect(eur.getAttribute('aria-current')).toBeNull();
  });

  it('evro je podrazumevan', () => {
    goTo('/');
    render(<CurrencySelector />);
    expect(screen.getByRole('link', { name: 'EUR' }).getAttribute('aria-current')).toBe('true');
    expect(screen.getByRole('link', { name: 'RSD' }).getAttribute('href')).toBe('/?currency=RSD');
  });
});

describe('rezultati', () => {
  it('traže dinare od API-ja i nose napomenu o kursu', async () => {
    answer(results());
    render(await PretragaPage({ searchParams: Promise.resolve({ currency: 'RSD' }) }));
    expect(sent().searchParams.get('currency')).toBe('RSD');
    expect(screen.getByText(/okvirnom kursu 1 EUR = 117,20 RSD/)).toBeTruthy();
  });

  it('bez izbora ne šalju valutu', async () => {
    answer(results());
    render(await PretragaPage({ searchParams: Promise.resolve({}) }));
    expect(sent().searchParams.has('currency')).toBe(false);
  });

  it('filter cene je u izabranoj valuti', async () => {
    render(<ResultControls params={{ currency: 'RSD' }} />);
    await userEvent.click(screen.getByRole('tab', { name: /Filteri/ }));
    expect(screen.getByLabelText('Ukupna cena od (RSD)')).toBeTruthy();
    expect(screen.getByLabelText('Ukupna cena do (RSD)')).toBeTruthy();
  });

  it('link na ponudu čuva valutu', async () => {
    answer(results({ data: [offer()] }));
    goTo('/pretraga?currency=RSD');
    render(await PretragaPage({ searchParams: Promise.resolve(params()) }));
    const link = screen.getByRole('link', { name: 'Vila Proba' });
    expect(queryOf(link.getAttribute('href')).get('currency')).toBe('RSD');
  });
});

describe('detalji', () => {
  const inRsd = {
    ...offer().price,
    totalAmount: '46880.00',
    perPersonAmount: '23440.00',
    currency: 'RSD',
    agencyTotalAmount: '400.00',
    agencyCurrency: 'EUR',
  } as const;
  const openDetail = async (query: Record<string, string>) =>
    render(
      await PonudaPage({
        params: Promise.resolve({ idSlug: '1-vila-proba-hanioti' }),
        searchParams: Promise.resolve(query),
      }),
    );

  it('traže dinare i pokazuju i cenu agencije u njenoj valuti', async () => {
    answer(detail({ departures: [departure({ estimate: inRsd })] }));
    await openDetail({ currency: 'RSD' });
    expect(sent().searchParams.get('currency')).toBe('RSD');
    const term = document.getElementById('termin-10') as HTMLElement;
    expect(term.textContent?.replace(/\u00a0/g, ' ')).toMatch(/46\.880.*Kod agencije: 400 €/);
    expect(screen.getByText(/okvirnom kursu/)).toBeTruthy();
  });

  it('cena agencije se ne ponavlja kad je ista valuta', async () => {
    answer(detail());
    await openDetail({});
    expect(sent().searchParams.has('currency')).toBe(false);
    expect(screen.queryByText(/Kod agencije/)).toBeNull();
  });
});

describe('popunjena ponuda', () => {
  it('link na pretragu čuva valutu', async () => {
    goTo('/ponuda/1-vila-proba-hanioti?currency=RSD');
    answer(detail({ state: 'SOLD_OUT' }));
    render(
      await PonudaPage({
        params: Promise.resolve({ idSlug: '1-vila-proba-hanioti' }),
        searchParams: Promise.resolve(params()),
      }),
    );
    const link = screen.getByRole('link', { name: 'Pretraži: Hanioti' });
    expect(link.getAttribute('href')).toBe('/pretraga?destinationSlug=hanioti&currency=RSD');
  });
});

describe('poređenje', () => {
  it('traži dinare', async () => {
    goTo('/poredi?ids=1-10&currency=RSD');
    answer({ data: [compared()], exchangeRate: RATE });
    render(await PorediPage({ searchParams: Promise.resolve(params()) }));
    expect(sent().searchParams.get('currency')).toBe('RSD');
  });
});

describe('nova pretraga', () => {
  it('sa početne strane nosi izabranu valutu', async () => {
    goTo('/?currency=RSD');
    render(<SearchForm apiBaseUrl="https://api.example" />);
    await userEvent.click(screen.getByRole('button', { name: 'Traži' }));
    expect(push).toHaveBeenCalledTimes(1);
    expect(queryOf(push.mock.calls[0][0] as string).get('currency')).toBe('RSD');
  });
});

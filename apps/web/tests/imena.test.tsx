import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import PonudaPage, { generateMetadata } from '@/app/ponuda/[idSlug]/page';
import PorediPage from '@/app/poredi/page';
import PretragaPage from '@/app/pretraga/page';
import SearchForm from '@/components/SearchForm';
import { displayName, displayTitle } from '@/lib/names';
import { RATE, compared, detail, offer, results } from './fixtures';

it.each([
  // Sa sačuvanih strana i iz docs/recon
  ['VILA PENNY', 'Vila Penny'],
  ['TSILIVI BEACH HOTEL', 'Tsilivi Beach Hotel'],
  ['BANDARA SPA RESORT & POOL VILLAS', 'Bandara SPA Resort & Pool Villas'],
  // Skraćenice i rimski brojevi
  ['HOTEL MGM VIP', 'Hotel MGM VIP'],
  ['VILA ELENA II', 'Vila Elena II'],
  ['VILA ANA I', 'Vila Ana I'],
  ['VILA ANA XIV, BLOK B', 'Vila Ana XIV, Blok B'],
  ['HOTEL MI DI', 'Hotel Mi Di'],
  // Naše slovo i dvoslovi
  ['KUĆA ŽIVKOVIĆ ĐURĐA', 'Kuća Živković Đurđa'],
  ['LJILJANA NJEGOŠ DŽUNGLA', 'Ljiljana Njegoš Džungla'],
  ['ǇILJANA', 'ǈiljana'],
  ['KRF VRT', 'Krf Vrt'],
  ['SV. ĐORĐE', 'Sv. Đorđe'],
  // Mala reč usred imena, apostrof, crtica, cifra
  ['SUNCE I MORE NA OBALI', 'Sunce i More na Obali'],
  ["ANDREW'S STUDIOS D'ORO", "Andrew's Studios D'Oro"],
  ['PAPADOPULOS-KONSTANTINIDIS 4U', 'Papadopulos-Konstantinidis 4U'],
  // Izvor je već pisao kako treba
  ['Vila PENNY', 'Vila PENNY'],
  ['iKos Dassia', 'iKos Dassia'],
  ['Kassandra Palace Hotel & SPA', 'Kassandra Palace Hotel & SPA'],
  ['', ''],
])('%s', (name, shown) => {
  expect(displayName(name)).toBe(shown);
  expect(displayName(shown)).toBe(shown);
});

it('u naslovu se menja samo deo pisan velikim slovima', () => {
  expect(displayTitle('VILA PENNY, Hanioti, autobus')).toBe('Vila Penny, Hanioti, autobus');
});

describe('svuda isto ime, sa zvezdicama odmah posle njega', () => {
  const fetchMock = vi.fn();
  const answer = (body: unknown) => fetchMock.mockImplementation(async () => Response.json(body));
  const loud = {
    title: 'VILA PENNY, Hanioti',
    accommodation: { name: 'VILA PENNY', stars: 3 },
  };
  const text = () => document.body.textContent;

  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal('fetch', fetchMock);
    window.history.replaceState(null, '', '/');
  });

  it('rezultati', async () => {
    answer(results({ data: [offer(loud)] }));
    render(await PretragaPage({ searchParams: Promise.resolve({}) }));
    expect(screen.getByRole('heading', { name: 'Vila Penny' }).nextSibling?.textContent).toBe('33 zvezdice');
    expect(document.body.innerHTML).not.toContain('PENNY');
  });

  it('detalji i naslov strane', async () => {
    answer(detail(loud));
    const props = {
      params: Promise.resolve({ idSlug: '1-vila-penny' }),
      searchParams: Promise.resolve({}),
    };
    render(await PonudaPage(props));
    expect(screen.getByRole('heading', { level: 1 }).nextSibling?.textContent).toBe('33 zvezdice');
    expect(text()).toContain('Vila Penny, Hanioti');
    expect(document.body.innerHTML).not.toContain('PENNY');
    expect((await generateMetadata(props)).title).toBe('Vila Penny, Hanioti');
  });

  it('poređenje', async () => {
    answer({ data: [compared(loud)], exchangeRate: RATE, surchargesInPrices: false });
    render(await PorediPage({ searchParams: Promise.resolve({ ids: '1-10' }) }));
    expect(screen.getAllByRole('columnheader')[1].textContent).toMatch(/^Vila Penny3/);
    expect(document.body.innerHTML).not.toContain('PENNY');
  });

  it('predlozi u polju za pretragu', async () => {
    cleanup();
    const suggestion = { id: 7, name: 'VILA PENNY', kind: 'VILLA', stars: 3, place: 'Hanioti' };
    answer({
      data: [],
      accommodations: [{ ...suggestion, country: 'Grčka', activeOffers: 2, similar: false }],
    });
    render(<SearchForm apiBaseUrl="http://api" />);
    await userEvent.type(screen.getByRole('combobox', { name: /Destinacija/ }), 'penny');
    const option = await screen.findByRole('option', { name: /Penny/ });
    expect(option.textContent).toBe('Vila Penny33 zvezdice vila, Hanioti, Grčka, 2 ponude');
  });
});

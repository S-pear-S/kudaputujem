import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import axe from 'axe-core';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import Home from '@/app/page';
import PonudaPage from '@/app/ponuda/[idSlug]/page';
import PorediPage from '@/app/poredi/page';
import OSajtuPage from '@/app/o-sajtu/page';
import PretragaPage from '@/app/pretraga/page';
import CurrencySelector from '@/components/CurrencySelector';
import { SiteFooter, SiteHeader } from '@/components/SiteChrome';
import { RATE, bus, compared, departure, detail, offer, other, results, roomPrice } from './fixtures';

/** Predlozi uz prazan rezultat (ADR 0006 tačka 35), svih vrsta. */
const SUGGESTIONS = {
  complete: true,
  suggestions: [
    { kind: 'DATES', offers: 5, dateFrom: '2097-07-08', dateTo: '2097-07-14' },
    {
      kind: 'AREA',
      offers: 12,
      destination: { id: 7, nameSr: 'Halkidiki', slug: 'halkidiki', countryCode: 'GR' },
    },
    { kind: 'TRANSPORT', offers: 3, transportMode: 'AGENCY', transportType: null },
    { kind: 'NO_FILTERS', offers: 8 },
  ],
};

// F3: automatska provera pristupačnosti (axe-core) nad glavnim stranama, pravila WCAG 2.0 i 2.1, nivoi
// A i AA. Kontrast se ovde ne proverava: jsdom ne računa boje ni raspored, a boje se menjaju u M6
// (funkcije-v1, F4). Svako drugo kršenje obara test, sa imenom pravila i elementom.

const WCAG = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'];
const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  vi.spyOn(console, 'error').mockImplementation(() => {});
  window.history.replaceState(null, '', '/');
});

const answer = (body: unknown) => fetchMock.mockImplementation(async () => Response.json(body));

/** Kršenja na celoj strani, kao "pravilo: element, element". */
async function violations(root: Element = document.body): Promise<string[]> {
  const result = await axe.run(root, {
    runOnly: { type: 'tag', values: WCAG },
    rules: { 'color-contrast': { enabled: false } },
  });
  return result.violations.map(
    ({ id, nodes }) => `${id}: ${nodes.map((node) => node.target.join(' ')).join(', ')}`,
  );
}

describe('pristupačnost', () => {
  it('početna strana sa otvorenim izborom putnika i decom', async () => {
    render(<Home />);
    await userEvent.click(screen.getByRole('button', { name: /^Putnici/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Više dece' }));
    expect(await violations()).toEqual([]);
  });

  it('rezultati sa otvorenim filterima i prevozom druge agencije', async () => {
    const card = offer({ transportOptions: [bus()], transportIncluded: false });
    answer(results({ data: [card, offer({ offerId: 2, title: 'Druga vila' })], totalPages: 3 }));
    render(await PretragaPage({ searchParams: Promise.resolve({ page: '2' }) }));
    await userEvent.click(screen.getByRole('tab', { name: /Filteri/ }));
    expect(await violations()).toEqual([]);
  });

  it('prazan rezultat sa predlozima', async () => {
    fetchMock.mockImplementation(async (url: string) =>
      Response.json(String(url).includes('/suggestions') ? SUGGESTIONS : results({ data: [] })),
    );
    const page = await PretragaPage({ searchParams: Promise.resolve({ destinationSlug: 'hanioti' }) });
    await act(async () => {
      render(page);
    });
    expect(await screen.findByRole('list', { name: 'Predlozi' })).toBeTruthy();
    expect(await violations()).toEqual([]);
  });

  it('prazan rezultat dok se predlozi traže', async () => {
    fetchMock.mockImplementation((url: string) =>
      String(url).includes('/suggestions')
        ? new Promise(() => {})
        : Promise.resolve(Response.json(results({ data: [] }))),
    );
    const page = await PretragaPage({ searchParams: Promise.resolve({ destinationSlug: 'hanioti' }) });
    await act(async () => {
      render(page);
    });
    expect(screen.getByText('Tražimo slične ponude…')).toBeTruthy();
    expect(await violations()).toEqual([]);
  });

  it('detalji ponude sa cenama, doplatama, prevozom i istim smeštajem', async () => {
    const prices = [roomPrice(), roomPrice({ slot: 'CHILD', childAgeFrom: 2, childAgeTo: 11 })];
    const departures = [
      departure({ prices, transportIncluded: false, transportOptions: [bus()] }),
      departure({ departureId: 11 }),
    ];
    answer(detail({ departures, sameAccommodation: { departureId: 10, offers: [other()] } }));
    render(
      await PonudaPage({
        params: Promise.resolve({ idSlug: '1-vila-proba-hanioti' }),
        searchParams: Promise.resolve({ departureId: '10' }),
      }),
    );
    expect(await violations()).toEqual([]);
  });

  it('poređenje', async () => {
    window.history.replaceState(null, '', '/poredi?ids=1-10,2-20');
    answer({ data: [compared(), compared({ offerId: 2 })], exchangeRate: RATE });
    render(await PorediPage({ searchParams: Promise.resolve({ ids: '1-10,2-20' }) }));
    expect(await violations()).toEqual([]);
  });

  it('o sajtu, sa zaglavljem, podnožjem i kontakt adresom', async () => {
    vi.stubEnv('CONTACT_EMAIL', 'kontakt@primer.rs');
    render(
      <>
        <SiteHeader />
        <main>
          <OSajtuPage />
        </main>
        <SiteFooter />
      </>,
    );
    expect(await violations()).toEqual([]);
    vi.unstubAllEnvs();
  });

  it('izbor valute u podnožju', async () => {
    render(<CurrencySelector />);
    expect(await violations()).toEqual([]);
  });
});

describe('sama provera', () => {
  it('prijavljuje polje bez natpisa, dugme bez imena i sliku bez opisa', async () => {
    render(
      <main>
        <input type="text" />
        <button type="button" />
        {/* Namerno bez opisa: proverava se da ga axe prijavi. */}
        {/* eslint-disable-next-line @next/next/no-img-element, jsx-a11y/alt-text */}
        <img src="x.png" />
      </main>,
    );
    const found = await violations();
    expect(found.map((v) => v.split(':')[0]).sort()).toEqual(['button-name', 'image-alt', 'label']);
  });

  it('kontrast ne proverava', async () => {
    render(<p style={{ color: '#eee', background: '#fff' }}>bledo</p>);
    expect(await violations()).toEqual([]);
  });
});

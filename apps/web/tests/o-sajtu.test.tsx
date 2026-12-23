import { render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import OSajtuPage, { generateMetadata } from '@/app/o-sajtu/page';
import { SiteFooter, SiteHeader } from '@/components/SiteChrome';
import nextConfig from '@/next.config';

// Stranica "O sajtu" (ZADATAK 129, ADR 0006 tačka 36). Tekst je odobren i ne menja se bez vlasnika.

vi.hoisted(() => {
  process.env.SITE_URL = 'https://primer.rs/';
});

beforeEach(() => {
  window.history.replaceState(null, '', '/');
});

afterEach(() => {
  vi.unstubAllEnvs();
});

const text = () => document.body.textContent?.replace(/\s+/g, ' ') ?? '';

describe('tekst', () => {
  it('odobren tekst, sa našim slovima', () => {
    render(<OSajtuPage />);
    expect(screen.getByRole('heading', { level: 1, name: 'O sajtu Kuda putujem' })).toBeTruthy();
    expect(text()).toContain(
      'Kuda putujem okuplja ponude srpskih turističkih agencija na jednom mestu, da lakše ' +
        'uporedite cene i termine. Ne prodajemo putovanja i ne naplaćujemo ništa. Rezervacija i ' +
        'plaćanje idu direktno kod agencije, a ona potvrđuje konačnu cenu.',
    );
    expect(text()).toContain(
      'Prikazujemo samo ponude koje agencije javno objavljuju, uz link ka njihovom sajtu. Naš ' +
        'program se predstavlja kao KudaPutujemBot. Poštuje pravila iz fajla robots.txt i ne ' +
        'opterećuje sajt.',
    );
    expect(text()).toContain(
      'Ako ne želite da ponude vaše agencije budu kod nas, pišite nam sa zvanične mejl adrese ' +
        'agencije. Kad potvrdimo da je zahtev zaista od agencije, uklonićemo ih. Možete i sami ' +
        'da zabranite pristup programu KudaPutujemBot u fajlu robots.txt.',
    );
  });

  it('deo za agencije ima svoju adresu', () => {
    render(<OSajtuPage />);
    const agencies = screen.getByRole('heading', { name: 'Za agencije i vlasnike sajtova' });
    expect(agencies.id).toBe('agencije');
    expect(screen.getByRole('heading', { level: 2, name: 'Kontakt' })).toBeTruthy();
  });
});

describe('kontakt adresa', () => {
  it.each([[''], ['   '], ['nije-adresa'], ['a@b'], ['x@primer.rs<script>']])(
    'bez ispravne adrese (%j) piše da još nije objavljena, a strana ne ide u pretraživač',
    async (value) => {
      vi.stubEnv('CONTACT_EMAIL', value);
      render(<OSajtuPage />);
      expect(screen.getByText('Kontakt adresa još nije objavljena.')).toBeTruthy();
      expect(screen.queryByRole('link')).toBeNull();
      const metadata = await generateMetadata();
      expect(metadata.robots).toEqual({ index: false });
      expect(metadata.alternates).toBeUndefined();
    },
  );

  it('bez podešavanja nema ni podrazumevane adrese', async () => {
    vi.stubEnv('CONTACT_EMAIL', undefined);
    render(<OSajtuPage />);
    expect(screen.getByText('Kontakt adresa još nije objavljena.')).toBeTruthy();
    expect((await generateMetadata()).robots).toEqual({ index: false });
  });

  it('zadata adresa je mejl link, a strana ide u pretraživač', async () => {
    vi.stubEnv('CONTACT_EMAIL', ' kontakt@primer.rs ');
    render(<OSajtuPage />);
    const link = screen.getByRole('link', { name: 'kontakt@primer.rs' });
    expect(link.getAttribute('href')).toBe('mailto:kontakt@primer.rs');
    expect(screen.queryByText('Kontakt adresa još nije objavljena.')).toBeNull();
    const metadata = await generateMetadata();
    expect(metadata.robots).toBeUndefined();
    expect(metadata.alternates).toEqual({ canonical: 'https://primer.rs/o-sajtu' });
  });
});

describe('mapa sajta', () => {
  const fetchMock = vi.fn(async () => Response.json({ destinations: [], offers: [] }));

  beforeEach(() => {
    vi.stubGlobal('fetch', fetchMock);
  });

  it('bez kontakt adrese strana nije u mapi', async () => {
    vi.stubEnv('CONTACT_EMAIL', '');
    const sitemap = (await import('@/app/sitemap')).default;
    expect(await sitemap()).toEqual([{ url: 'https://primer.rs/' }]);
  });

  it('sa kontakt adresom jeste', async () => {
    vi.stubEnv('CONTACT_EMAIL', 'kontakt@primer.rs');
    const sitemap = (await import('@/app/sitemap')).default;
    expect(await sitemap()).toEqual([
      { url: 'https://primer.rs/' },
      { url: 'https://primer.rs/o-sajtu' },
    ]);
  });
});

it('/bot trajno vodi na deo za agencije', async () => {
  expect(await nextConfig.redirects?.()).toEqual([
    { source: '/bot', destination: '/o-sajtu#agencije', permanent: true },
  ]);
});

describe('link "O sajtu"', () => {
  it('u meniju pored "Pretraga", i u podnožju jer je meni na telefonu sakriven', () => {
    render(
      <>
        <SiteHeader />
        <SiteFooter />
      </>,
    );
    const menu = screen.getByRole('navigation', { name: 'Glavni meni' });
    expect(within(menu).getAllByRole('link').map((link) => link.textContent)).toEqual([
      'Pretraga',
      'O sajtu',
    ]);
    const footer = screen.getByRole('contentinfo');
    expect(within(footer).getByRole('link', { name: 'O sajtu' }).getAttribute('href')).toBe(
      '/o-sajtu',
    );
  });

  it('čuva izabranu valutu', () => {
    window.history.replaceState(null, '', '/pretraga?currency=RSD&adults=3');
    render(
      <>
        <SiteHeader />
        <SiteFooter />
      </>,
    );
    const links = screen.getAllByRole('link', { name: 'O sajtu' });
    expect(links.map((link) => link.getAttribute('href'))).toEqual([
      '/o-sajtu?currency=RSD',
      '/o-sajtu?currency=RSD',
    ]);
  });
});

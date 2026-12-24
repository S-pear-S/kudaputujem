import { cleanup, render } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import PonudaPage from '@/app/ponuda/[idSlug]/page';
import PretragaPage from '@/app/pretraga/page';
import type { OfferDetail, SearchResponse } from '@/lib/types';
import { UNKNOWN_SURCHARGE, departure, detail, offer, results } from './fixtures';

// `SITE_URL` se čita pri uvozu, pa mora da postoji pre njega.
vi.hoisted(() => {
  process.env.SITE_URL = 'https://primer.rs/';
});

const fetchMock = vi.fn();

beforeEach(() => {
  cleanup();
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  vi.spyOn(console, 'error').mockImplementation(() => {});
});

type Thing = { '@type': string; [key: string]: unknown };

const answer = (body: unknown) => fetchMock.mockImplementation(async () => Response.json(body));

function scripts(): HTMLScriptElement[] {
  return [...document.querySelectorAll<HTMLScriptElement>('script[type="application/ld+json"]')];
}

function things(): Thing[] {
  const found = scripts();
  expect(found).toHaveLength(1);
  const data = JSON.parse(found[0].textContent ?? '') as { '@context': string; '@graph': Thing[] };
  expect(data['@context']).toBe('https://schema.org');
  return data['@graph'];
}

const ofType = (type: string) => things().filter((thing) => thing['@type'] === type);
const crumbs = () =>
  (ofType('BreadcrumbList')[0].itemListElement as { name: string; item: string }[]).map(
    ({ name, item }) => [name, item],
  );

async function openOffer(shown: OfferDetail, query: Record<string, string> = {}) {
  answer(shown);
  render(
    await PonudaPage({
      params: Promise.resolve({ idSlug: `${shown.offerId}-${shown.slug}` }),
      searchParams: Promise.resolve(query),
    }),
  );
}

async function openSearch(found: SearchResponse, params: Record<string, string>) {
  answer(found);
  render(await PretragaPage({ searchParams: Promise.resolve(params) }));
}

const price = (totalAmount: string, currency = 'EUR') => ({
  ...offer().price,
  totalAmount,
  currency,
});

describe('ponuda', () => {
  it('putanja do ponude i organizacija sajta', async () => {
    const shown = detail();
    await openOffer(shown);
    expect(crumbs()).toEqual([
      ['Početna', 'https://primer.rs/'],
      ['Hanioti', 'https://primer.rs/pretraga?destinationSlug=hanioti'],
      [shown.title, `https://primer.rs/ponuda/${shown.offerId}-${shown.slug}`],
    ]);
    expect(ofType('Organization')).toEqual([
      expect.objectContaining({ name: 'Kuda putujem', url: 'https://primer.rs/' }),
    ]);
  });

  it('raspon cena čine iznosi važećih termina koje strana ispisuje, uz datum svežine', async () => {
    const shown = detail({
      departures: [
        departure({ departureId: 10, estimate: price('400.00') }),
        departure({ departureId: 11, estimate: price('1250.50') }),
        departure({ departureId: 12, estimate: price('99.00'), state: 'SOLD_OUT' }),
        departure({ departureId: 13, estimate: price('80.00'), state: 'EXPIRED' }),
        departure({ departureId: 14, estimate: null }),
        // Uz ovu cenu na strani stoji da nije cela, a ovde nema gde to da piše.
        departure({
          departureId: 15,
          estimate: { ...price('90.00'), unknownSurcharges: [UNKNOWN_SURCHARGE] },
        }),
      ],
    });
    await openOffer(shown);
    const [page] = ofType('WebPage');
    expect(page).toEqual({
      '@type': 'WebPage',
      url: `https://primer.rs/ponuda/${shown.offerId}-${shown.slug}`,
      dateModified: shown.lastSeenAt,
      mainEntity: {
        '@type': 'TouristTrip',
        name: shown.title,
        offers: {
          '@type': 'AggregateOffer',
          lowPrice: '400.00',
          highPrice: '1250.50',
          priceCurrency: 'EUR',
          offerCount: 2,
          offeredBy: { '@type': 'Organization', name: shown.agency.name },
        },
      },
    });
    // Isti iznosi stoje na strani.
    expect(document.getElementById('termin-10')?.textContent).toMatch(/400/);
    expect(document.getElementById('termin-11')?.textContent).toMatch(/1[.\s]?250,50/);
  });

  it.each(['EXPIRED', 'SOLD_OUT', 'GONE', 'STALE'] as const)(
    '%s ponuda nosi putanju, ali ne i cenu',
    async (state) => {
      await openOffer(detail({ state }));
      expect(ofType('BreadcrumbList')).toHaveLength(1);
      expect(ofType('WebPage')).toEqual([]);
    },
  );

  it('cene u dve valute ne daju raspon', async () => {
    await openOffer(
      detail({
        departures: [
          departure({ departureId: 10, estimate: price('400.00', 'EUR') }),
          departure({ departureId: 11, estimate: price('47000.00', 'RSD') }),
        ],
      }),
    );
    expect(ofType('WebPage')).toEqual([]);
  });

  it('naslov agencije ne može da zatvori skriptu', async () => {
    await openOffer(detail({ title: 'Vila </script><script>alert(1)</script>' }));
    expect(scripts()[0].innerHTML).not.toContain('</script');
    expect(crumbs()[2][0]).toBe('Vila </script><script>alert(1)</script>');
  });
});

describe('pretraga', () => {
  const hanioti = { id: 1, nameSr: 'Hanioti', slug: 'hanioti', countryCode: 'GR' };

  it('putanja do mesta, bez cene', async () => {
    await openSearch(results({ destination: hanioti }), { destinationSlug: 'hanioti', sortBy: 'DATE' });
    expect(crumbs()).toEqual([
      ['Početna', 'https://primer.rs/'],
      ['Hanioti', 'https://primer.rs/pretraga?destinationSlug=hanioti'],
    ]);
    expect(ofType('Organization')).toHaveLength(1);
    expect(scripts()[0].textContent).not.toMatch(/[Pp]rice|Offer/);
  });

  it('putanja do smeštaja ide preko mesta, a strana ostaje u adresi', async () => {
    await openSearch(
      results({ destination: hanioti, accommodation: { id: 7, name: 'Vila Proba' }, page: 2 } as Partial<SearchResponse>),
      { accommodationId: '7', page: '2' },
    );
    expect(crumbs()).toEqual([
      ['Početna', 'https://primer.rs/'],
      ['Hanioti', 'https://primer.rs/pretraga?destinationSlug=hanioti'],
      ['Vila Proba', 'https://primer.rs/pretraga?accommodationId=7&page=2'],
    ]);
  });

  it('pretraga bez mesta je samo "Pretraga"', async () => {
    await openSearch(results(), {});
    expect(crumbs()).toEqual([
      ['Početna', 'https://primer.rs/'],
      ['Pretraga', 'https://primer.rs/pretraga'],
    ]);
  });
});

it('bez javne adrese sajta nema strukturiranih podataka', async () => {
  vi.stubEnv('SITE_URL', '');
  vi.resetModules();
  const bare = (await import('@/app/ponuda/[idSlug]/page')).default;
  const shown = detail();
  answer(shown);
  render(
    await bare({
      params: Promise.resolve({ idSlug: `${shown.offerId}-${shown.slug}` }),
      searchParams: Promise.resolve({}),
    }),
  );
  expect(document.getElementById('termin-10')).not.toBeNull();
  expect(scripts()).toEqual([]);
  vi.unstubAllEnvs();
});

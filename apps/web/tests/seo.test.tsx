import type { Metadata } from 'next';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { metadata as compareMetadata } from '@/app/poredi/page';
import { generateMetadata as offerMetadata } from '@/app/ponuda/[idSlug]/page';
import { generateMetadata as searchMetadata } from '@/app/pretraga/page';
import robots from '@/app/robots';
import sitemap from '@/app/sitemap';
import { detail, offer, results } from './fixtures';

// `SITE_URL` se čita pri uvozu, pa mora da postoji pre njega.
vi.hoisted(() => {
  process.env.SITE_URL = 'https://primer.rs/';
});

const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  vi.spyOn(console, 'error').mockImplementation(() => {});
});

const answer = (body: unknown) =>
  fetchMock.mockImplementation(async () => (body instanceof Response ? body : Response.json(body)));
const canonicalOf = (metadata: Metadata) => metadata.alternates?.canonical;

async function search(params: Record<string, string>, body: unknown = results()) {
  answer(body);
  return searchMetadata({ searchParams: Promise.resolve(params) });
}

async function offerPage(body: unknown, query: Record<string, string> = {}) {
  answer(body);
  return offerMetadata({
    params: Promise.resolve({ idSlug: '1-star-naslov' }),
    searchParams: Promise.resolve(query),
  });
}

describe('pretraga', () => {
  const krf = { id: 1, nameSr: 'Krf', slug: 'krf', countryCode: 'GR' };

  it('naslov i opis nose mesto', async () => {
    const metadata = await search({ destinationSlug: 'krf' }, results({ destination: krf }));
    expect(metadata.title).toBe('Krf: ponude agencija');
    expect(metadata.description).toContain('Krf: termini i cene');
    expect(metadata.robots).toBeUndefined();
  });

  it('filteri, datumi i sortiranje vode na istu adresu, a strana na svoju', async () => {
    const params = { destinationSlug: 'krf', sortBy: 'DATE', adults: '3', dateFrom: '2027-07-01' };
    expect(canonicalOf(await search({ ...params, page: '1' }))).toBe(
      'https://primer.rs/pretraga?destinationSlug=krf',
    );
    const second = await search({ ...params, page: '2' }, results({ destination: krf, page: 2 }));
    expect(canonicalOf(second)).toBe('https://primer.rs/pretraga?destinationSlug=krf&page=2');
    expect(second.title).toBe('Krf: ponude agencija, strana 2');
    const everywhere = await search({ adults: '2' });
    expect(canonicalOf(everywhere)).toBe('https://primer.rs/pretraga');
    expect(everywhere.title).toBe('Ponude agencija');
  });

  it('prazna pretraga i greška ne idu u pretraživač', async () => {
    expect((await search({}, results({ data: [], total: 0 }))).robots).toEqual({ index: false });
    expect((await search({}, new Response(null, { status: 503 }))).robots).toEqual({ index: false });
  });
});

describe('ponuda', () => {
  it('naslov, opis i adresa bez termina i broja putnika', async () => {
    const shown = detail();
    const metadata = await offerPage(shown, { adults: '3', departureId: '10' });
    expect(metadata.title).toContain(shown.title);
    expect(metadata.description).toContain(shown.agency.name);
    expect(canonicalOf(metadata)).toBe(`https://primer.rs/ponuda/${shown.offerId}-${shown.slug}`);
    expect(metadata.robots).toBeUndefined();
  });

  it.each(['EXPIRED', 'SOLD_OUT', 'GONE', 'STALE'] as const)('%s ne ide u pretraživač', async (state) => {
    expect((await offerPage(detail({ state }))).robots).toEqual({ index: false });
  });
});

it('poređenje ne ide u pretraživač', () => {
  expect(compareMetadata.robots).toEqual({ index: false });
});

describe('mapa sajta i robots.txt', () => {
  it('početna, mesta i ponude', async () => {
    const { offerId, slug } = offer();
    answer({ destinations: ['krf'], offers: [{ offerId, slug, updatedAt: '2026-12-18T10:00:00Z' }] });
    expect(await sitemap()).toEqual([
      { url: 'https://primer.rs/' },
      { url: 'https://primer.rs/pretraga?destinationSlug=krf' },
      { url: `https://primer.rs/ponuda/${offerId}-${slug}`, lastModified: '2026-12-18T10:00:00Z' },
    ]);
    expect(robots()).toEqual({
      rules: { userAgent: '*', allow: '/' },
      sitemap: 'https://primer.rs/sitemap.xml',
    });
  });

  it('greška API-ja nije prazna mapa', async () => {
    answer(new Response(null, { status: 503 }));
    await expect(sitemap()).rejects.toThrow('503');
  });

  it('bez javne adrese sajt se ne nudi pretraživaču', async () => {
    vi.stubEnv('SITE_URL', '');
    vi.resetModules();
    const bare = {
      robots: (await import('@/app/robots')).default,
      sitemap: (await import('@/app/sitemap')).default,
      canonical: (await import('@/lib/seo')).canonical,
    };
    expect(bare.robots()).toEqual({ rules: { userAgent: '*', disallow: '/' } });
    expect(await bare.sitemap()).toEqual([]);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(bare.canonical('/pretraga')).toBeUndefined();
  });
});

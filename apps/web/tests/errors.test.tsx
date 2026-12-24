import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import SearchError from '@/components/SearchError';
import { fetchOffer, fetchOffers } from '@/lib/api';
import { requestHeaders } from './setup';

describe('poruka o grešci', () => {
  it.each([
    [404, null, 'Nepoznato mesto ili smeštaj', 'sa liste predloga'],
    [422, null, 'Pretraga nije ispravno zadata', 'Proverite datume i sastav putnika'],
    [429, 30, 'Previše pretraga za kratko vreme', 'za 30 s.'],
    [429, null, 'Previše pretraga za kratko vreme', 'za minut.'],
    [503, null, 'Pretraga je predugo trajala', 'Izaberite mesto ili kraći period'],
    [500, null, 'Pretraga trenutno nije dostupna', 'za nekoliko minuta'],
    [null, null, 'Pretraga trenutno nije dostupna', 'za nekoliko minuta'],
  ])('za status %s i Retry-After %s', (status, retryAfter, title, text) => {
    render(<SearchError failure={{ status, retryAfter, code: null }} />);
    const alert = screen.getByRole('alert').textContent;
    expect(alert).toContain(title);
    expect(alert).toContain(text);
  });

  it('preširoka pretraga traži mesto ili datum, a ne ispravku upita', () => {
    render(<SearchError failure={{ status: 422, retryAfter: null, code: 'search_too_broad' }} />);
    const alert = screen.getByRole('alert');
    expect(alert.textContent).toBe('Izaberite odredište ili datum');
  });

  it('ne tvrdi da pretraga ne podržava decu, sobe i noćenja', () => {
    render(<SearchError failure={{ status: 422, retryAfter: null, code: 'validation_error' }} />);
    expect(screen.getByRole('alert').textContent).not.toMatch(/ne podržava/);
  });
});

describe('fetchOffers', () => {
  const fetchMock = vi.fn();

  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal('fetch', fetchMock);
    vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  it('prenosi status i Retry-After, ne telo odgovora', async () => {
    fetchMock.mockResolvedValue(
      new Response('tajna poruka', { status: 429, headers: { 'Retry-After': '30' } }),
    );
    expect(await fetchOffers({})).toEqual({
      ok: false,
      failure: { status: 429, retryAfter: 30, code: null },
    });
  });

  it('prenosi šifru greške iz tela, ali ne i njen tekst', async () => {
    const body = { error: 'tajna poruka', code: 'search_too_broad', path: '/api/search' };
    fetchMock.mockResolvedValue(Response.json(body, { status: 422 }));
    const outcome = await fetchOffers({});
    expect(outcome).toEqual({
      ok: false,
      failure: { status: 422, retryAfter: null, code: 'search_too_broad' },
    });
    expect(JSON.stringify(outcome)).not.toContain('tajna');
  });

  it.each([
    ['tekst umesto šifre', { code: 'Izaberite <b>odredište</b>' }],
    ['šifra koja nije tekst', { code: 7 }],
    ['telo bez šifre', { error: 'x' }],
  ])('%s daje praznu šifru', async (_, body) => {
    fetchMock.mockResolvedValue(Response.json(body, { status: 422 }));
    expect(await fetchOffers({})).toMatchObject({ failure: { code: null } });
  });

  it.each([
    ['pretraga', () => fetchOffers({})],
    ['detalji', () => fetchOffer('1')],
  ])('%s prosleđuje adresu posetioca', async (_, load) => {
    fetchMock.mockResolvedValue(new Response(null, { status: 500 }));
    const sent = (call: number) =>
      new Headers(fetchMock.mock.calls[call][1].headers).get('X-Forwarded-For');
    await load();
    expect(sent(0)).toBeNull();
    requestHeaders.set('X-Forwarded-For', '9.9.9.9, 1.1.1.1');
    await load();
    expect(sent(1)).toBe('9.9.9.9, 1.1.1.1');
  });

  it('prosleđuje i po čemu API prepoznaje robota i učitavanje unapred', async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 500 }));
    const sent = async () => {
      await fetchOffers({});
      return new Headers(fetchMock.mock.lastCall?.[1].headers);
    };
    // Bez vrednosti bi `fetch` poslao svoje ime, a API bi zahtev bez imena brojao kao posetu.
    let got = await sent();
    expect(got.get('User-Agent')).toBe('');
    expect([got.has('Sec-Purpose'), got.has('Purpose')]).toEqual([false, false]);

    requestHeaders.set('User-Agent', 'Mozilla/5.0 (compatible; Googlebot/2.1)');
    requestHeaders.set('Sec-Purpose', 'prefetch;prerender');
    requestHeaders.set('Purpose', 'prefetch');
    requestHeaders.set('Cookie', 'tajna=1');
    got = await sent();
    expect(got.get('User-Agent')).toBe('Mozilla/5.0 (compatible; Googlebot/2.1)');
    expect(got.get('Sec-Purpose')).toBe('prefetch;prerender');
    expect(got.get('Purpose')).toBe('prefetch');
    expect(got.has('Cookie')).toBe(false);
  });

  it('kad API ne odgovara, status je prazan', async () => {
    fetchMock.mockRejectedValue(new TypeError('fetch failed'));
    expect(await fetchOffers({})).toEqual({
      ok: false,
      failure: { status: null, retryAfter: null, code: null },
    });
  });

  it('prosleđuje decu iz adrese, da cena ne bi bila za pogrešan sastav', async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 422 }));
    await fetchOffers({ adults: '2', children: 'x', dateFrom: '' });
    const query = new URL(fetchMock.mock.calls[0][0]).searchParams;
    expect(query.get('children')).toBe('x');
    expect(query.has('dateFrom')).toBe(false);
  });

  it('stara adresa sa uzrastima šalje samo broj dece', async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 422 }));
    const params = { adults: '2', childAges: ['5', '7'] };
    await fetchOffers(params as unknown as Parameters<typeof fetchOffers>[0]);
    const query = new URL(fetchMock.mock.calls[0][0]).searchParams;
    expect(query.get('children')).toBe('2');
    expect(query.has('childAges')).toBe(false);
  });
});

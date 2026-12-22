import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import SearchError from '@/components/SearchError';
import { fetchOffer, fetchOffers } from '@/lib/api';
import { requestHeaders } from './setup';

describe('poruka o grešci', () => {
  it.each([
    [404, null, 'Nepoznato mesto ili smeštaj', 'sa liste predloga'],
    [422, null, 'Pretraga nije ispravno zadata', 'Proverite datume'],
    [429, 30, 'Previše pretraga za kratko vreme', 'za 30 s.'],
    [429, null, 'Previše pretraga za kratko vreme', 'za minut.'],
    [503, null, 'Pretraga je predugo trajala', 'Izaberite mesto ili kraći period'],
    [500, null, 'Pretraga trenutno nije dostupna', 'za nekoliko minuta'],
    [null, null, 'Pretraga trenutno nije dostupna', 'za nekoliko minuta'],
  ])('za status %s i Retry-After %s', (status, retryAfter, title, text) => {
    render(<SearchError failure={{ status, retryAfter }} />);
    const alert = screen.getByRole('alert').textContent;
    expect(alert).toContain(title);
    expect(alert).toContain(text);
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
      failure: { status: 429, retryAfter: 30 },
    });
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

  it('kad API ne odgovara, status je prazan', async () => {
    fetchMock.mockRejectedValue(new TypeError('fetch failed'));
    expect(await fetchOffers({})).toEqual({
      ok: false,
      failure: { status: null, retryAfter: null },
    });
  });

  it('prosleđuje decu i sobe iz adrese, da cena ne bi bila za pogrešan sastav', async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 422 }));
    const params = { adults: '2', childAges: ['5', '7'], dateFrom: '' };
    await fetchOffers(params as unknown as Parameters<typeof fetchOffers>[0]);
    const query = new URL(fetchMock.mock.calls[0][0]).searchParams;
    expect(query.getAll('childAges')).toEqual(['5', '7']);
    expect(query.has('dateFrom')).toBe(false);
  });
});

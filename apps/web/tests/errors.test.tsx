import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import SearchError from '@/components/SearchError';
import { fetchOffers } from '@/lib/api';

describe('poruka o grešci', () => {
  it.each([
    [404, null, 'Nepoznata destinacija', 'sa liste predloga'],
    [422, null, 'Pretraga nije ispravno zadata', 'Proverite datume'],
    [429, 30, 'Previše pretraga za kratko vreme', 'za 30 s.'],
    [429, null, 'Previše pretraga za kratko vreme', 'za minut.'],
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

  it('kad API ne odgovara, status je prazan', async () => {
    fetchMock.mockRejectedValue(new TypeError('fetch failed'));
    expect(await fetchOffers({})).toEqual({
      ok: false,
      failure: { status: null, retryAfter: null },
    });
  });

  it('prosleđuje i parametre koje API odbija, da cena ne bi bila za pogrešan sastav', async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 422 }));
    const params = { adults: '2', childAges: ['5', '7'], dateFrom: '' };
    await fetchOffers(params as Parameters<typeof fetchOffers>[0]);
    const query = new URL(fetchMock.mock.calls[0][0]).searchParams;
    expect(query.getAll('childAges')).toEqual(['5', '7']);
    expect(query.has('dateFrom')).toBe(false);
  });
});

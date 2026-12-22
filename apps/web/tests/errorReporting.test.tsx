import { beforeEach, describe, expect, it, vi } from 'vitest';
import { requestHeaders } from './setup';

const DSN = 'https://javni@greske.primer.rs/1';
const IP = '203.0.113.77';
const context = {
  routerKind: 'App Router',
  routePath: '/ponuda/[id]',
  routeType: 'render',
  revalidateReason: undefined,
} as const;
const request = {
  path: '/ponuda/5?ime=upit-posetioca',
  method: 'GET',
  headers: { cookie: 'id=kolacic-posetioca', 'x-forwarded-for': IP, 'user-agent': 'Pregledac/1.0' },
};

const fetchMock = vi.fn();

/** Svaki test dobija nov modul, kao nov server: klijent se pravi jednom. */
async function start(dsn: string) {
  vi.stubEnv('SENTRY_DSN', dsn);
  vi.resetModules();
  const server = await import('@/instrumentation');
  server.register();
  return server;
}

const sent = () => fetchMock.mock.calls.filter(([url]) => String(url).includes('greske.primer.rs'));
/** Telo poruke: zaglavlje, zaglavlje događaja, događaj. */
const events = () => sent().map(([, init]) => JSON.parse(String(init.body).split('\n')[2]));

beforeEach(() => {
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (url) => {
    if (String(url).includes('greske.primer.rs')) return new Response('{}');
    throw new TypeError(`fetch failed ${IP}`, { cause: new Error('ECONNREFUSED') });
  });
  vi.stubGlobal('fetch', fetchMock);
  vi.spyOn(console, 'error').mockImplementation(() => {});
});

describe('praćenje grešaka', () => {
  it('šalje grešku bez podataka o posetiocu', async () => {
    const server = await start(DSN);
    const error = new Error(
      `pada za ${IP}, 2001:db8::77 i posetilac@primer.rs na https://primer.rs/pretraga?ime=upit-posetioca`,
    );
    Object.assign(error, { zahtev: request });
    await server.onRequestError(error, request, context);
    await vi.waitFor(() => expect(sent()).toHaveLength(1));

    const [event] = events();
    const [exception] = event.exception.values;
    expect(exception.type).toBe('Error');
    expect(exception.value).toBe(
      'pada za [sklonjeno], [sklonjeno] i [sklonjeno] na https://primer.rs/pretraga?[sklonjeno]',
    );
    expect(exception.stacktrace.frames.length).toBeGreaterThan(0);
    expect(event.transaction).toBe('/ponuda/[id]');
    expect(event.environment).toBe('development');
    expect(Object.keys(event).sort()).toEqual([
      'environment',
      'event_id',
      'exception',
      'level',
      'platform',
      'timestamp',
      'transaction',
    ]);
    const everything = JSON.stringify(sent());
    for (const value of [IP, '2001:db8', 'posetilac@', 'upit-', 'kolacic-', 'Pregledac']) {
      expect(everything).not.toContain(value);
    }
  });

  it.each([
    ['pretraga', 'Pretraga: API nije dostupan', 'fetchOffers'],
    ['poređenje', 'Poređenje: API nije dostupan', 'fetchComparison'],
    ['detalji', 'Detalji: API nije dostupan', 'fetchOffer'],
  ] as const)('%s: javlja kad API ne odgovara', async (_, place, name) => {
    await start(DSN);
    requestHeaders.set('X-Forwarded-For', IP);
    const api = await import('@/lib/api');
    if (name === 'fetchOffers') await api.fetchOffers({ destinationSlug: 'upit-posetioca' });
    if (name === 'fetchComparison') await api.fetchComparison(['5'], [['adults', '2']]);
    if (name === 'fetchOffer') await api.fetchOffer('5');
    await vi.waitFor(() => expect(sent()).toHaveLength(1));
    const [event] = events();
    expect(event.transaction).toBe(place);
    expect(event.exception.values.map(({ value }: { value: string }) => value)).toEqual([
      'ECONNREFUSED',
      'fetch failed [sklonjeno]',
    ]);
    expect(JSON.stringify(sent())).not.toContain(IP);
    expect(JSON.stringify(sent())).not.toContain('upit-posetioca');
  });

  it('bez SENTRY_DSN ne šalje ništa', async () => {
    const server = await start('');
    await server.onRequestError(new Error('pada'), request, context);
    const { fetchOffers } = await import('@/lib/api');
    await fetchOffers({});
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(fetchMock.mock.calls.map(([url]) => String(url))).toEqual([
      'http://localhost:8080/api/search',
    ]);
  });

  it('ne pokreće se sa neispravnim SENTRY_DSN', async () => {
    await expect(start('nije-adresa')).rejects.toThrow('SENTRY_DSN nije ispravan');
  });

  it.each([
    ['veza sa 10.0.0.7:5432 pukla', 'veza sa [sklonjeno]:5432 pukla'],
    ['od ::1 i fe80::1.', 'od [sklonjeno] i [sklonjeno].'],
    ['u 12:30:45, verzija 1.2.3', 'u 12:30:45, verzija 1.2.3'],
    ['http://app:tajna@baza/x', 'http://[sklonjeno]@baza/x'],
    ['Da li radi? Ne.', 'Da li radi? Ne.'],
  ])('sklanja iz teksta: %s', async (text, expected) => {
    const { scrub } = await import('@/lib/errorReporting');
    expect(scrub(text)).toBe(expected);
  });
});

import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { NextRequest } from 'next/server';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import PonudaPage, { generateMetadata } from '@/app/ponuda/[idSlug]/page';
import PorediPage from '@/app/poredi/page';
import PretragaPage from '@/app/pretraga/page';
import SearchForm from '@/components/SearchForm';
import { contentSecurityPolicy } from '@/lib/csp';
import { middleware } from '@/middleware';
import nextConfig from '@/next.config';
import { RATE, bus, compared, departure, detail, offer, other, results, roomPrice } from './fixtures';

describe('zaglavlja', () => {
  const policyOf = (header: string | null) =>
    Object.fromEntries(
      (header ?? '').split('; ').map((part) => {
        const [name, ...values] = part.split(' ');
        return [name, values];
      }),
    );
  const policy = () =>
    middleware(new NextRequest('http://localhost/pretraga')).headers.get('Content-Security-Policy');

  it('skripta bez `nonce` iz ovog odgovora ne radi', () => {
    const [first, second] = [policyOf(policy()), policyOf(policy())];
    const nonce = (p: typeof first) => p['script-src'].find((v) => v.startsWith("'nonce-"));
    expect(nonce(first)).toMatch(/^'nonce-[A-Za-z0-9+/=]{32,}'$/);
    expect(nonce(first)).not.toBe(nonce(second));
    expect(first['script-src']).not.toContain("'unsafe-inline'");
    expect(first['script-src']).not.toContain("'unsafe-eval'");
  });

  it('strana ne može u tuđi okvir, ni da šalje podatke drugde', () => {
    const csp = policyOf(policy());
    expect(csp['frame-ancestors']).toEqual(["'none'"]);
    expect(csp['object-src']).toEqual(["'none'"]);
    expect(csp['base-uri']).toEqual(["'none'"]);
    expect(csp['form-action']).toEqual(["'self'"]);
    expect(csp['connect-src']).toEqual(["'self'", 'http://localhost:8080']);
  });

  it('od adrese API-ja uzima samo poreklo, a eval dozvoljava samo u razvoju', () => {
    const csp = policyOf(contentSecurityPolicy('x', 'https://api.primer.rs/v1;img-src *', true));
    expect(csp['connect-src']).toEqual(["'self'", 'https://api.primer.rs', 'ws:']);
    expect(csp['script-src']).toContain("'unsafe-eval'");
    expect(csp['img-src']).toEqual(["'self'", 'data:']);
  });

  it('ostala zaglavlja važe za sve adrese', async () => {
    const [rule, ...rest] = (await nextConfig.headers?.()) ?? [];
    expect(rest).toEqual([]);
    expect(rule.source).toBe('/:path*');
    const values = Object.fromEntries(rule.headers.map(({ key, value }) => [key, value]));
    expect(values).toMatchObject({
      'X-Content-Type-Options': 'nosniff',
      'X-Frame-Options': 'DENY',
      'Referrer-Policy': 'strict-origin-when-cross-origin',
      'Strict-Transport-Security': 'max-age=31536000',
    });
    expect(values['Permissions-Policy']).toContain('geolocation=()');
    expect(nextConfig.poweredByHeader).toBe(false);
  });
});

/** Vrednosti koje naš API bira sam (enum, datum, iznos, valuta, broj). Sve ostalo je tekst agencije. */
const OURS = new Set([
  ...['state', 'transportType', 'boardType', 'slot', 'pricingBasis', 'kind', 'unit', 'payable'],
  ...['startDate', 'endDate', 'lastSeenAt', 'currency', 'amount', 'originalAmount'],
  ...['totalAmount', 'perPersonAmount', 'priceDifference', 'url', 'agencyTotalAmount'],
  ...['agencyCurrency', 'eurRsd', 'source', 'published', 'reason', 'agencyAmount'],
  ...['baseAmount', 'inAdvanceAmount', 'onSiteAmount', 'notStatedAmount'],
]);

/** Isti podatak sa napadom u svakom tekstu, pa i u polju koje neko tek bude dodao. */
function poison<T>(value: T, attack: string, key = ''): T {
  if (Array.isArray(value)) return value.map((item) => poison(item, attack, key)) as T;
  if (value !== null && typeof value === 'object') {
    const entries = Object.entries(value).map(([k, v]) => [k, poison(v, attack, k)]);
    return Object.fromEntries(entries) as T;
  }
  if (key === 'url' && attack.startsWith('javascript:')) return attack as T;
  return typeof value === 'string' && !OURS.has(key) ? (attack as T) : value;
}

const ATTACKS = [
  '<script>window.hacked=1</script>',
  '"><img src=x onerror="window.hacked=1">',
  "'><svg/onload=window.hacked=1>",
  '<a href="javascript:window.hacked=1">klik</a>',
  'javascript:window.hacked=1',
];

describe.each(ATTACKS)('tekst agencije %s', (attack) => {
  const surcharge = {
    name: 'Taksa',
    kind: 'MANDATORY',
    unit: 'PER_PERSON',
    amount: '1.50',
    currency: 'EUR',
    payable: 'ON_SITE',
  } as const;
  const price = { ...offer().price, rooms: [{ roomCode: 'A', roomName: 'Soba', count: 1 }] };
  const full = departure({
    estimate: price,
    surcharges: [surcharge],
    prices: [roomPrice({ notes: 'n', discountLabel: 'd', originalAmount: '250.00' })],
  });
  const fetchMock = vi.fn();
  const answer = (body: unknown) =>
    fetchMock.mockImplementation(async () => Response.json(poison(body, attack)));

  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    // Napad je na strani, ali samo kao tekst.
    expect(document.body.innerHTML).toContain(attack.slice(0, 6).replace(/[<>]/g, (c) => (c === '<' ? '&lt;' : '&gt;')));
    expect(document.querySelectorAll('script, img, [onerror], [onload]')).toHaveLength(0);
    // Svg pravi samo naša biblioteka ikona.
    expect(document.querySelectorAll('svg:not(.lucide)')).toHaveLength(0);
    for (const link of document.querySelectorAll('a')) {
      expect(new URL(link.href).protocol).toBe('http:');
    }
    expect((window as { hacked?: number }).hacked).toBeUndefined();
  });

  it('u rezultatima', async () => {
    const data = [
      offer({ transportOptions: [bus()], transportIncluded: false, price }),
      offer({ offerId: 2, transportIncluded: true, departure: full }),
    ];
    answer(
      results({ data, destination: offer().destination, accommodation: { id: 1, name: 'Vila' } }),
    );
    render(await PretragaPage({ searchParams: Promise.resolve({}) }));
  });

  it('na detaljima i u naslovu strane', async () => {
    answer(
      detail({
        description: 'Opis',
        highlights: ['a'],
        included: ['b'],
        notIncluded: ['c'],
        surcharges: [surcharge],
        departures: [full],
        sameAccommodation: { departureId: 10, offers: [other()] },
      }),
    );
    const props = {
      params: Promise.resolve({ idSlug: '1' }),
      searchParams: Promise.resolve({}),
    };
    expect((await generateMetadata(props)).title).toBe(attack);
    render(await PonudaPage(props));
  });

  it('u poređenju', async () => {
    answer({
      data: [compared({ departure: full, surcharges: [surcharge] })],
      exchangeRate: RATE,
    });
    render(await PorediPage({ searchParams: Promise.resolve({ ids: '1-10' }) }));
  });

  it('u predlozima', async () => {
    answer({
      data: [{ slug: 's', nameSr: 'Mesto', kind: 'RESORT', similar: false, parent: null }],
      accommodations: [],
    });
    render(<SearchForm apiBaseUrl="http://api.example" />);
    await userEvent.type(screen.getByRole('combobox', { name: 'Destinacija ili smeštaj' }), 'ab');
    await screen.findByRole('listbox', { name: 'Predlozi' });
  });
});

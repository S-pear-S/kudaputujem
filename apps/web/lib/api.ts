import { headers } from 'next/headers';
import { API_BASE_URL } from './config';
import { reportError } from './errorReporting';
import type { ComparedItem, OfferDetail, SearchParams, SearchResponse, Sitemap } from './types';

const QUERY_KEYS: Record<keyof SearchParams, true> = {
  destinationId: true,
  destinationSlug: true,
  accommodationId: true,
  dateFrom: true,
  dateTo: true,
  adults: true,
  transportMode: true,
  transportType: true,
  boardType: true,
  priceMin: true,
  priceMax: true,
  nightsMin: true,
  nightsMax: true,
  sortBy: true,
  sortDir: true,
  page: true,
  pageSize: true,
};

// Next ne gleda `Cache-Control` iz odgovora API-ja. Sa `revalidate` posle isteka roka prvom
// posetiocu ipak daje stari odgovor, ma koliko star, pa tek onda traži nov. Zato bez keša ovde:
// stara cena je gora od jednog zahteva više. Keš, ako zatreba, ide u API.
const NO_STORE: RequestCache = 'no-store';

/** API ograničava broj zahteva po posetiocu, a konekcija mu stiže sa adrese web servera. Zaglavlje
 * ide neizmenjeno: koje adrese u njemu važe odlučuje API (`rate_limit.py`). */
async function visitorHeaders(): Promise<HeadersInit> {
  const forwarded = (await headers()).get('X-Forwarded-For');
  return forwarded ? { 'X-Forwarded-For': forwarded } : {};
}

// Deca i sobe dolaze u M2. Forma ih ne šalje, ali stari link može da ih nosi.
// Prosleđuju se da bi API vratio 422: bez njih bi stigla cena za pogrešan sastav putnika,
// bez ikakvog upozorenja.
const UNSUPPORTED_KEYS = ['childAges', 'rooms'];

function buildSearchQuery(params: SearchParams): string {
  const q = new URLSearchParams();
  const values: Record<string, string | string[] | undefined> = params;
  for (const key of [...Object.keys(QUERY_KEYS), ...UNSUPPORTED_KEYS]) {
    for (const value of [values[key] ?? []].flat()) {
      if (value !== '') q.append(key, value);
    }
  }
  return q.toString();
}

export interface SearchFailure {
  /** `null` kad API nije odgovorio. */
  status: number | null;
  /** Sekunde iz `Retry-After`, uz 429. */
  retryAfter: number | null;
}

export type SearchOutcome =
  | { ok: true; result: SearchResponse }
  | { ok: false; failure: SearchFailure };

export async function fetchOffers(params: SearchParams): Promise<SearchOutcome> {
  const qs = buildSearchQuery(params);
  const url = `${API_BASE_URL}/api/search${qs ? `?${qs}` : ''}`;

  try {
    const res = await fetch(url, { cache: NO_STORE, headers: await visitorHeaders() });
    if (!res.ok) {
      console.error(`Pretraga: API je vratio ${res.status} za ${url}`);
      const retryAfter = Number(res.headers.get('Retry-After')) || null;
      return { ok: false, failure: { status: res.status, retryAfter } };
    }
    return { ok: true, result: (await res.json()) as SearchResponse };
  } catch (err) {
    console.error(`Pretraga: API nije dostupan na ${API_BASE_URL}`, err);
    reportError(err, 'Pretraga: API nije dostupan');
    return { ok: false, failure: { status: null, retryAfter: null } };
  }
}

export type OfferOutcome = { ok: true; offer: OfferDetail } | { ok: false; status: number | null };

/** Šta nije zadato izostaje; tada API uzima podrazumevani broj odraslih i prvi aktivan termin. */
export async function fetchOffer(
  id: string,
  { adults, departureId }: { adults?: string; departureId?: string } = {},
): Promise<OfferOutcome> {
  const query = new URLSearchParams({
    ...(adults && { adults }),
    ...(departureId && { departureId }),
  }).toString();
  const url = `${API_BASE_URL}/api/offers/${id}${query && `?${query}`}`;
  try {
    const res = await fetch(url, { cache: NO_STORE, headers: await visitorHeaders() });
    if (!res.ok) {
      if (res.status !== 404) console.error(`Detalji: API je vratio ${res.status} za ${url}`);
      return { ok: false, status: res.status };
    }
    return { ok: true, offer: (await res.json()) as OfferDetail };
  } catch (err) {
    console.error(`Detalji: API nije dostupan na ${API_BASE_URL}`, err);
    reportError(err, 'Detalji: API nije dostupan');
    return { ok: false, status: null };
  }
}

/** Diže izuzetak kad API ne odgovori. */
export async function fetchSitemap(): Promise<Sitemap> {
  const res = await fetch(`${API_BASE_URL}/api/sitemap`, {
    cache: NO_STORE,
    headers: await visitorHeaders(),
  });
  if (!res.ok) throw new Error(`Mapa sajta: API je vratio ${res.status}`);
  return (await res.json()) as Sitemap;
}

export type CompareOutcome = { ok: true; items: ComparedItem[] } | { ok: false };

/** `ids` su oznake iz `lib/compare.ts`, najviše četiri. Jedan zahtev za sve ponude. */
export async function fetchComparison(ids: string[], adults: string): Promise<CompareOutcome> {
  const url = `${API_BASE_URL}/api/compare?${new URLSearchParams({ ids: ids.join(','), adults })}`;
  try {
    const res = await fetch(url, { cache: NO_STORE, headers: await visitorHeaders() });
    if (!res.ok) {
      console.error(`Poređenje: API je vratio ${res.status} za ${url}`);
      return { ok: false };
    }
    return { ok: true, items: ((await res.json()) as { data: ComparedItem[] }).data };
  } catch (err) {
    console.error(`Poređenje: API nije dostupan na ${API_BASE_URL}`, err);
    reportError(err, 'Poređenje: API nije dostupan');
    return { ok: false };
  }
}

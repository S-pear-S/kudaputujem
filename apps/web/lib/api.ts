import type { DestinationsResponse, OfferDetail, SearchParams, SearchResponse } from './types';

// Adresa API-ja. Čita se samo na serveru; forma je dobija kao prop, pa nema NEXT_PUBLIC_
// varijante. Zato adresa mora da bude dostupna i iz pregledača.
export const API_BASE_URL = process.env.API_BASE_URL ?? 'http://localhost:8080';

const QUERY_KEYS: Record<keyof SearchParams, true> = {
  destinationId: true,
  destinationSlug: true,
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
    const res = await fetch(url, {
      cache: NO_STORE,
    });
    if (!res.ok) {
      console.error(`Pretraga: API je vratio ${res.status} za ${url}`);
      const retryAfter = Number(res.headers.get('Retry-After')) || null;
      return { ok: false, failure: { status: res.status, retryAfter } };
    }
    return { ok: true, result: (await res.json()) as SearchResponse };
  } catch (err) {
    console.error(`Pretraga: API nije dostupan na ${API_BASE_URL}`, err);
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
    const res = await fetch(url, { cache: NO_STORE });
    if (!res.ok) {
      if (res.status !== 404) console.error(`Detalji: API je vratio ${res.status} za ${url}`);
      return { ok: false, status: res.status };
    }
    return { ok: true, offer: (await res.json()) as OfferDetail };
  } catch (err) {
    console.error(`Detalji: API nije dostupan na ${API_BASE_URL}`, err);
    return { ok: false, status: null };
  }
}

/** Ime destinacije za formu, jer adresa stranice nosi samo slug. */
export async function fetchDestinationName(slug: string): Promise<string | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/destinations?q=${encodeURIComponent(slug)}`, {
      cache: NO_STORE,
    });
    if (!res.ok) return null;
    const { data } = (await res.json()) as DestinationsResponse;
    return data.find((d) => d.slug === slug)?.nameSr ?? null;
  } catch {
    return null; // forma tada pokazuje slug, a grešku API-ja prijavljuje sama pretraga
  }
}

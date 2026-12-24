import { headers } from 'next/headers';
import { API_BASE_URL } from './config';
import { reportError } from './errorReporting';
import { childrenParam } from './children';
import type {
  ComparedItem,
  DisplayCurrency,
  ExchangeRate,
  OfferDetail,
  SearchParams,
  SearchResponse,
  Sitemap,
  Suggestion,
} from './types';

const QUERY_KEYS: Record<keyof SearchParams, true> = {
  destinationId: true,
  destinationSlug: true,
  accommodationId: true,
  dateFrom: true,
  dateTo: true,
  flexibleDates: true,
  adults: true,
  // Prosleđuju se i kad su neispravni: bez njih bi stigla cena za pogrešan sastav putnika, bez
  // ikakvog upozorenja, a ovako API vraća 422. Stara adresa sa uzrastima daje samo broj dece.
  children: true,
  childAges: true,
  rooms: true,
  currency: true,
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

/** API ograničava broj zahteva po posetiocu, a konekcija mu stiže sa adrese web servera. Zaglavlja
 * idu neizmenjena: koje adrese važe odlučuje API (`rate_limit.py`), a ostala mu govore da li je to
 * robot ili učitavanje unapred, koji se ne broje (`visitor.py`). */
async function visitorHeaders(): Promise<HeadersInit> {
  const visitor = await headers();
  // I prazno: bez vrednosti bi `fetch` poslao svoje ime, a API bi to brojao kao posetu.
  const sent: Record<string, string> = { 'User-Agent': visitor.get('User-Agent') ?? '' };
  for (const name of ['X-Forwarded-For', 'Sec-Purpose', 'Purpose']) {
    const value = visitor.get(name);
    if (value) sent[name] = value;
  }
  return sent;
}

function buildSearchQuery(params: SearchParams): string {
  const q = new URLSearchParams();
  // Web šalje samo broj dece (ADR 0006 tačka 34), i za staru adresu sa uzrastima.
  const values: Record<string, string | string[] | undefined> = {
    ...params,
    children: childrenParam(params),
    childAges: undefined,
  };
  for (const key of Object.keys(QUERY_KEYS)) {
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
  /** Šifra greške iz tela odgovora (npr. `search_too_broad`). Tekst greške se ne prenosi. */
  code: string | null;
}

/** Samo šifra, i to samo ako liči na šifru: poruka iz tela ne ide posetiocu. */
function errorCode(body: unknown): string | null {
  const code = body && typeof body === 'object' ? (body as { code?: unknown }).code : null;
  return typeof code === 'string' && /^[a-z_]{1,40}$/.test(code) ? code : null;
}

/** Rok za pretragu, detalje i poređenje. Duži je od najduže pretrage koju API dozvoljava: čekanje na
 * isti upit, do tri reda (ceo svet, država, ukupno), na vezu i sam upit, svako najviše
 * `public_query_timeout_seconds` (5 s), i 2 s računanja za decu i sobe, ukupno 32 s. Šta API sam
 * prekine, dobija njegovu poruku (503); ovaj rok je za API koji uopšte ne odgovara. */
export const API_TIMEOUT_MS = 40_000;

/** Bez `signal` u `fetch`: sa njim React ne spaja isti zahtev iz `generateMetadata` i strane, pa bi
 * svaka strana slala dva. Rok zato prekida čekanje, a ne sam zahtev. */
async function withinDeadline<T>(work: Promise<T>): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const deadline = new Promise<never>((_, reject) => {
    timer = setTimeout(
      () => reject(new DOMException('API nije odgovorio u roku', 'TimeoutError')),
      API_TIMEOUT_MS,
    );
  });
  try {
    return await Promise.race([work, deadline]);
  } finally {
    clearTimeout(timer);
  }
}

/** Odgovor sa pročitanim telom, sve u roku. `body` je `null` kad telo nije JSON, npr. uz grešku. */
async function getJson(url: string): Promise<{ res: Response; body: unknown }> {
  const sent = await visitorHeaders();
  return withinDeadline(
    (async () => {
      const res = await fetch(url, { cache: NO_STORE, headers: sent });
      return { res, body: res.ok ? await res.json() : await res.json().catch(() => null) };
    })(),
  );
}

export type SearchOutcome =
  | { ok: true; result: SearchResponse }
  | { ok: false; failure: SearchFailure };

export async function fetchOffers(params: SearchParams): Promise<SearchOutcome> {
  const qs = buildSearchQuery(params);
  const url = `${API_BASE_URL}/api/search${qs ? `?${qs}` : ''}`;

  try {
    const { res, body } = await getJson(url);
    if (!res.ok) {
      console.error(`Pretraga: API je vratio ${res.status} za ${url}`);
      const retryAfter = Number(res.headers.get('Retry-After')) || null;
      return { ok: false, failure: { status: res.status, retryAfter, code: errorCode(body) } };
    }
    return { ok: true, result: body as SearchResponse };
  } catch (err) {
    console.error(`Pretraga: API nije dostupan na ${API_BASE_URL}`, err);
    reportError(err, 'Pretraga: API nije dostupan');
    return { ok: false, failure: { status: null, retryAfter: null, code: null } };
  }
}

/** Rok za predloge u webu: malo duži od roka API-ja (`public_query_timeout_seconds`, 5 s), da
 * odgovor koji API završi na vreme stigne i do strane, a da strana ne čeka zauvek (ZADATAK 130). */
export const SUGGESTIONS_TIMEOUT_MS = 6000;

/** `late`: predlozi nisu stigli u rok, pa strana to kaže umesto da ćuti. */
export type SuggestionsOutcome =
  | { ok: true; suggestions: Suggestion[] }
  | { ok: false; late: boolean };

/** Predlozi uz praznu prvu stranu (ADR 0006 tačka 35), sa istim parametrima kao pretraga.
 * Nikad ne baca: greška ove rute ne sme da obori stranicu rezultata. */
export async function fetchSuggestions(params: SearchParams): Promise<SuggestionsOutcome> {
  const url = `${API_BASE_URL}/api/search/suggestions?${buildSearchQuery(params)}`;
  const controller = new AbortController();
  const timer = setTimeout(
    () => controller.abort(new DOMException('rok za predloge', 'TimeoutError')),
    SUGGESTIONS_TIMEOUT_MS,
  );
  try {
    const res = await fetch(url, {
      cache: NO_STORE,
      headers: await visitorHeaders(),
      signal: controller.signal,
    });
    if (!res.ok) {
      console.error(`Predlozi: API je vratio ${res.status} za ${url}`);
      return { ok: false, late: false };
    }
    const body: unknown = await res.json();
    const suggestions =
      body && typeof body === 'object' ? (body as { suggestions?: unknown }).suggestions : null;
    return Array.isArray(suggestions)
      ? { ok: true, suggestions: (suggestions as Suggestion[]).filter((s) => s.offers > 0) }
      : { ok: false, late: false };
  } catch (err) {
    if (controller.signal.aborted) {
      console.error(`Predlozi: nisu stigli za ${SUGGESTIONS_TIMEOUT_MS} ms sa ${url}`);
      return { ok: false, late: true };
    }
    console.error(`Predlozi: API nije dostupan na ${API_BASE_URL}`, err);
    reportError(err, 'Predlozi: API nije dostupan');
    return { ok: false, late: false };
  } finally {
    clearTimeout(timer);
  }
}

export type OfferOutcome = { ok: true; offer: OfferDetail } | { ok: false; status: number | null };

/** Šta nije zadato izostaje; tada API uzima podrazumevani sastav (2 odrasla), prvi aktivan termin i
 * cene u evrima. `party` je iz `partyParams` (`lib/party.ts`). */
export async function fetchOffer(
  id: string,
  {
    party = [],
    departureId,
    currency,
  }: { party?: [string, string][]; departureId?: string; currency?: DisplayCurrency } = {},
): Promise<OfferOutcome> {
  const query = new URLSearchParams([
    ...party,
    ...(departureId ? [['departureId', departureId]] : []),
    ...(currency ? [['currency', currency]] : []),
  ]).toString();
  const url = `${API_BASE_URL}/api/offers/${id}${query && `?${query}`}`;
  try {
    const { res, body } = await getJson(url);
    if (!res.ok) {
      if (res.status !== 404) console.error(`Detalji: API je vratio ${res.status} za ${url}`);
      return { ok: false, status: res.status };
    }
    return { ok: true, offer: body as OfferDetail };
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

export type CompareOutcome =
  | {
      ok: true;
      items: ComparedItem[];
      exchangeRate: ExchangeRate;
      surchargesInPrices: boolean;
      estimatesIncomplete: boolean;
    }
  | { ok: false };

/** `ids` su oznake iz `lib/compare.ts`, najviše četiri. Jedan zahtev za sve ponude. */
export async function fetchComparison(
  ids: string[],
  party: [string, string][],
  currency?: DisplayCurrency,
): Promise<CompareOutcome> {
  const query = new URLSearchParams([
    ['ids', ids.join(',')],
    ...party,
    ...(currency ? [['currency', currency]] : []),
  ]);
  const url = `${API_BASE_URL}/api/compare?${query}`;
  try {
    const { res, body } = await getJson(url);
    if (!res.ok) {
      console.error(`Poređenje: API je vratio ${res.status} za ${url}`);
      return { ok: false };
    }
    const found = body as {
      data: ComparedItem[];
      exchangeRate: ExchangeRate;
      surchargesInPrices: boolean;
      estimatesIncomplete?: boolean;
    };
    return {
      ok: true,
      items: found.data,
      exchangeRate: found.exchangeRate,
      surchargesInPrices: found.surchargesInPrices,
      estimatesIncomplete: found.estimatesIncomplete === true,
    };
  } catch (err) {
    console.error(`Poređenje: API nije dostupan na ${API_BASE_URL}`, err);
    reportError(err, 'Poređenje: API nije dostupan');
    return { ok: false };
  }
}

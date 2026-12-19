import type { SearchParams, SearchResponse } from './types';

// Adresa API-ja. Čita se samo na serveru (SSR), pa nema NEXT_PUBLIC_ varijante.
const API_BASE_URL = process.env.API_BASE_URL ?? 'http://localhost:8080';

const QUERY_KEYS: Record<keyof SearchParams, true> = {
  destinationId: true,
  destinationSlug: true,
  dateFrom: true,
  dateTo: true,
  adults: true,
  transportMode: true,
  transportType: true,
  boardType: true,
  sortBy: true,
  sortDir: true,
  page: true,
  pageSize: true,
};

// Forma ih još šalje, a API ih ne prima. Prosleđuju se da bi API vratio 422: bez njih bi
// stigla cena za pogrešan sastav putnika, bez ikakvog upozorenja.
const UNSUPPORTED_KEYS = ['childAges', 'rooms', 'nightsMin', 'nightsMax'];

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

export async function fetchOffers(params: SearchParams): Promise<SearchResponse> {
  const qs = buildSearchQuery(params);
  const url = `${API_BASE_URL}/api/search${qs ? `?${qs}` : ''}`;

  const res = await fetch(url, {
    // Pretraga se kešira 5 minuta — cene se retko menjaju, upiti se ponavljaju.
    next: { revalidate: 300 },
  });

  if (!res.ok) {
    throw new Error(`API greška ${res.status}: ${await res.text()}`);
  }

  return res.json() as Promise<SearchResponse>;
}

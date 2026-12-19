import type { DestinationsResponse, SearchParams, SearchResponse } from './types';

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
  sortBy: true,
  sortDir: true,
  page: true,
  pageSize: true,
};

// Deca, sobe i noćenja dolaze u M2. Forma ih ne šalje, ali stari link može da ih nosi.
// Prosleđuju se da bi API vratio 422: bez njih bi stigla cena za pogrešan sastav putnika, bez ikakvog upozorenja.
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

/** Ime destinacije za formu, jer adresa stranice nosi samo slug. */
export async function fetchDestinationName(slug: string): Promise<string | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/destinations?q=${encodeURIComponent(slug)}`, {
      next: { revalidate: 3600 },
    });
    if (!res.ok) return null;
    const { data } = (await res.json()) as DestinationsResponse;
    return data.find((d) => d.slug === slug)?.nameSr ?? null;
  } catch {
    return null; // forma tada pokazuje slug, a grešku API-ja prijavljuje sama pretraga
  }
}

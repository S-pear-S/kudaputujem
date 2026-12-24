import type { BoardType, SearchParams, SortBy, TransportMode, TransportType } from './types';
import { BOARD_LABEL, TRANSPORT_LABEL } from './utils';

// Sortiranje i filteri stoje samo u adresi stranice, pa link može da se podeli. Vrednosti iz
// adrese mogu da budu bilo šta.

interface Option<T extends string> {
  value: T;
  label: string;
}

export const TRANSPORT_MODES: Option<TransportMode>[] = [
  { value: 'AGENCY', label: 'Prevoz od agencije' },
  { value: 'OWN', label: 'Samostalno' },
];

const transportTypes: TransportType[] = ['BUS', 'PLANE', 'TRAIN', 'FERRY', 'MINIVAN'];
export const TRANSPORT_TYPES: Option<TransportType>[] = transportTypes.map((value) => ({
  value,
  label: TRANSPORT_LABEL[value],
}));

const boardTypes: BoardType[] = ['RO', 'BB', 'HB', 'FB', 'AI', 'UAI'];
export const BOARD_TYPES: Option<BoardType>[] = boardTypes.map((value) => ({
  value,
  label: BOARD_LABEL[value],
}));

type SortDir = 'ASC' | 'DESC';

type Sort = Option<`${SortBy}-${SortDir}`> & {
  sortBy: SortBy;
  sortDir: SortDir;
  /** Nastavak rečenice iznad rezultata (ADR 0006 tačka 37). */
  phrase: string;
};

export const SORTS: Sort[] = [
  ...sortPair(
    'PRICE',
    ['Cena: od najniže', 'od najniže cene'],
    ['Cena: od najviše', 'od najviše cene'],
  ),
  ...sortPair(
    'DATE',
    ['Polazak: od najranijeg', 'od najranijeg polaska'],
    ['Polazak: od najkasnijeg', 'od najkasnijeg polaska'],
  ),
  ...sortPair(
    'NIGHTS',
    ['Broj noćenja: od najmanjeg', 'od najmanjeg broja noćenja'],
    ['Broj noćenja: od najvećeg', 'od najvećeg broja noćenja'],
  ),
  ...sortPair(
    'UPDATED',
    ['Ažurirano: od najstarijeg', 'od najdavnije ažuriranih'],
    ['Ažurirano: od najskorijeg', 'od najskorije ažuriranih'],
  ),
];

type Wording = [label: string, phrase: string];

function sortPair(sortBy: SortBy, ascending: Wording, descending: Wording): Sort[] {
  const [up, upPhrase] = ascending;
  const [down, downPhrase] = descending;
  return [
    { value: `${sortBy}-ASC`, label: up, phrase: upPhrase, sortBy, sortDir: 'ASC' },
    { value: `${sortBy}-DESC`, label: down, phrase: downPhrase, sortBy, sortDir: 'DESC' },
  ];
}

/** Vrednost iz adrese ako je među ponuđenima, inače `fallback`. */
export function oneOf<T extends string, F>(
  options: { value: T }[],
  value: string | undefined,
  fallback: F,
): T | F {
  return options.find((o) => o.value === value)?.value ?? fallback;
}

export function sortOf(params: SearchParams): (typeof SORTS)[number] {
  const value = `${params.sortBy ?? 'PRICE'}-${params.sortDir ?? 'ASC'}`;
  return SORTS.find((s) => s.value === value) ?? SORTS[0];
}

/** Filteri koje bira kartica "Filteri". Način prevoza je i u formi za pretragu. */
export const FILTER_KEYS = [
  'priceMin',
  'priceMax',
  'nightsMin',
  'nightsMax',
  'boardType',
  'transportType',
] as const satisfies (keyof SearchParams)[];

const isNumber = (value: string) => value !== '' && Number(value) >= 0;

/** Ispravno sortiranje, filteri i valuta iz adrese, za novu pretragu. */
export function refinementsOf(params: SearchParams): Record<string, string> {
  const { priceMin, priceMax, nightsMin, nightsMax } = params;
  const sort = sortOf(params);
  const kept: Record<string, string | null> = {
    boardType: oneOf(BOARD_TYPES, params.boardType, null),
    // Uz samostalan prevoz nijedna ponuda nema vrstu prevoza.
    transportType:
      params.transportMode === 'OWN' ? null : oneOf(TRANSPORT_TYPES, params.transportType, null),
    sortBy: sort === SORTS[0] ? null : sort.sortBy,
    sortDir: sort === SORTS[0] ? null : sort.sortDir,
    // Granice cene važe u izabranoj valuti, pa ona ide uz njih.
    currency: params.currency === 'RSD' ? 'RSD' : null,
  };
  for (const [key, value] of Object.entries({ priceMin, priceMax, nightsMin, nightsMax })) {
    kept[key] = typeof value === 'string' && isNumber(value) ? value : null;
  }
  return Object.fromEntries(
    Object.entries(kept).filter((entry): entry is [string, string] => entry[1] !== null),
  );
}

/** Adresa rezultata sa izmenama. Ostali parametri ostaju, a prikaz kreće od prve strane. */
export function resultsHref(
  params: SearchParams,
  changes: { [K in keyof SearchParams | 'ids']?: string | null },
): string {
  const q = new URLSearchParams();
  const values: Record<string, string | string[] | undefined> = params;
  for (const [key, value] of Object.entries(values)) {
    if (key === 'page' || key in changes) continue;
    for (const one of [value ?? []].flat()) q.append(key, one);
  }
  for (const [key, value] of Object.entries(changes)) {
    if (value) q.set(key, value);
  }
  return `/pretraga?${q.toString()}`;
}

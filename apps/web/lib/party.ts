// Sastav putnika: odrasli, uzrast svakog deteta i broj soba (docs/design/search-v2.md, odeljak 8).
// Stoji samo u adresi stranice, kao i ostala pretraga; ne upisuje se nigde drugde.
import { plural } from './utils';

export const MAX_ADULTS = 8;
export const MAX_CHILDREN = 4;
export const MAX_ROOMS = 6;
export const MAX_CHILD_AGE = 17;

export interface Party {
  adults: number;
  /** `null` je dete kome uzrast još nije izabran; takva forma se ne šalje. */
  childAges: (number | null)[];
  /** Tačno toliko soba; `null` je "nije bitno". */
  rooms: number | null;
}

type Raw = string | string[] | undefined;

const ADULTS = /^[1-8]$/;
const AGE = /^(\d|1[0-7])$/;
const ROOMS = /^[1-6]$/;

const first = (value: Raw) => [value ?? []].flat()[0];

/** Sastav iz adrese, za formu. Šta nije ispravno ne popunjava se: forma ga traži ponovo. */
export function partyOf(query: { adults?: Raw; childAges?: Raw; rooms?: Raw }): Party {
  const adultsValue = first(query.adults);
  const adults = adultsValue && ADULTS.test(adultsValue) ? Number(adultsValue) : 2;
  const childAges = [query.childAges ?? []]
    .flat()
    .slice(0, MAX_CHILDREN)
    .map((age) => (AGE.test(age) ? Number(age) : null));
  const roomsValue = first(query.rooms);
  const rooms = roomsValue && ROOMS.test(roomsValue) && Number(roomsValue) <= adults
    ? Number(roomsValue)
    : null;
  return { adults, childAges, rooms };
}

/** Parametri za API sa stranice detalja i poređenja. Deca i sobe idu kako piše u adresi: proveru
 * radi API (422), jer bi izbačena vrednost dala cenu za drugi sastav, bez ikakvog upozorenja. */
export function partyParams(query: { adults?: Raw; childAges?: Raw; rooms?: Raw }): [string, string][] {
  const adults = first(query.adults);
  const rooms = first(query.rooms);
  return [
    ...(adults && ADULTS.test(adults) ? [['adults', adults] as [string, string]] : []),
    ...[query.childAges ?? []].flat().map((age): [string, string] => ['childAges', age]),
    ...(rooms !== undefined ? [['rooms', rooms] as [string, string]] : []),
  ];
}

/** Parametri za adresu pretrage. Uzrast mora da bude izabran za svako dete. */
export function partySearch({ adults, childAges, rooms }: Party): [string, string][] {
  return [
    ['adults', String(adults)],
    ...childAges.map((age): [string, string] => ['childAges', String(age)]),
    ...(rooms === null ? [] : [['rooms', String(rooms)] as [string, string]]),
  ];
}

/** "2 odraslih i 1 dete", u obliku posle "za". */
export function partyText(adults: number, children: number): string {
  const grown = `${adults} ${adults === 1 ? 'odraslog' : 'odraslih'}`;
  return children > 0 ? `${grown} i ${children} ${plural(children, 'dete', 'deteta', 'dece')}` : grown;
}

/** Solver nije stigao sve termine u roku (ZADATAK 107, PORUKA 087). Termin bez procene ima isti tekst
 * kao termin u koji sastav ne staje; ova napomena kaže zašto ih može biti više. */
export const ESTIMATES_INCOMPLETE =
  'Procena nije izračunata za sve termine; probajte manji sastav ili drugi termin.';

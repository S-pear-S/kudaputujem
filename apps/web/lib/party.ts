// Sastav putnika: odrasli, broj dece i broj soba (docs/design/search-v2.md, odeljak 8).
// Deca se zadaju samo brojem, bez uzrasta: svako se računa kao dete od 11 godina (ADR 0006 tačka 34).
// Stoji samo u adresi stranice, kao i ostala pretraga; ne upisuje se nigde drugde.
import { childrenParam } from './children';
import { plural } from './utils';

export const MAX_ADULTS = 8;
export const MAX_CHILDREN = 4;
export const MAX_ROOMS = 6;

// Tekst je odluka vlasnika (PORUKE 089 i 093): bez posebnog polja ili teksta za bebe.
export const CHILDREN_LABEL = 'Deca (do 12 godina)';
export const OLDER_CHILD = 'Dete od 12 godina i starije unesite kao odraslog.';

export interface Party {
  adults: number;
  children: number;
  /** Tačno toliko soba; `null` je "nije bitno". */
  rooms: number | null;
}

type Raw = string | string[] | undefined;
type PartyQuery = { adults?: Raw; children?: Raw; childAges?: Raw; rooms?: Raw };

const ADULTS = /^[1-8]$/;
const CHILDREN = /^[0-4]$/;
const ROOMS = /^[1-6]$/;

const first = (value: Raw) => [value ?? []].flat()[0];

/** Broj dece iz stare adrese, koja je nosila uzrast svakog deteta. Uzrast se više ne koristi. */
const legacyChildren = (childAges: Raw) => Math.min([childAges ?? []].flat().length, MAX_CHILDREN);

/** Sastav iz adrese, za formu. Šta nije ispravno ne popunjava se: forma ga traži ponovo. */
export function partyOf(query: PartyQuery): Party {
  const adultsValue = first(query.adults);
  const adults = adultsValue && ADULTS.test(adultsValue) ? Number(adultsValue) : 2;
  const childrenValue = first(query.children);
  const children =
    childrenValue === undefined
      ? legacyChildren(query.childAges)
      : CHILDREN.test(childrenValue)
        ? Number(childrenValue)
        : 0;
  const roomsValue = first(query.rooms);
  const rooms = roomsValue && ROOMS.test(roomsValue) && Number(roomsValue) <= adults
    ? Number(roomsValue)
    : null;
  return { adults, children, rooms };
}

/** Parametri za API sa stranice detalja i poređenja. Deca i sobe idu kako piše u adresi: proveru
 * radi API (422), jer bi izbačena vrednost dala cenu za drugi sastav, bez ikakvog upozorenja. */
export function partyParams(query: PartyQuery): [string, string][] {
  const adults = first(query.adults);
  const children = childrenParam(query);
  const rooms = first(query.rooms);
  return [
    ...(adults && ADULTS.test(adults) ? [['adults', adults] as [string, string]] : []),
    ...(children !== undefined ? [['children', children] as [string, string]] : []),
    ...(rooms !== undefined ? [['rooms', rooms] as [string, string]] : []),
  ];
}

/** Parametri za adresu pretrage. */
export function partySearch({ adults, children, rooms }: Party): [string, string][] {
  return [
    ['adults', String(adults)],
    ...(children > 0 ? [['children', String(children)] as [string, string]] : []),
    ...(rooms === null ? [] : [['rooms', String(rooms)] as [string, string]]),
  ];
}

/** "2 odrasla i 1 dete", u obliku posle "za". */
export function partyText(adults: number, children: number): string {
  const grown = `${adults} ${plural(adults, 'odraslog', 'odrasla', 'odraslih')}`;
  return children > 0 ? `${grown} i ${children} ${plural(children, 'dete', 'deteta', 'dece')}` : grown;
}

/** Solver nije stigao sve termine u roku (ZADATAK 107, PORUKA 087). Termin bez procene ima isti tekst
 * kao termin u koji sastav ne staje; ova napomena kaže zašto ih može biti više. */
export const ESTIMATES_INCOMPLETE =
  'Procena nije izračunata za sve termine; probajte manji sastav ili drugi termin.';

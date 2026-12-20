// Ponude izabrane za poređenje stoje samo u adresi stranice, u parametru `ids`, bez kolačića i
// naloga. Jedna je `ponuda-termin`, pa se poredi baš termin koji je posetilac video.

/** Isti broj je u API-ju (`offer/models.py`), koji petu odbija. */
export const MAX_COMPARED = 4;

const ITEM = /^[1-9]\d{0,17}(-[1-9]\d{0,17})?$/;

export function compareId(offerId: number, departureId: number): string {
  return `${offerId}-${departureId}`;
}

/** Sve ispravne oznake iz adrese, bez ponavljanja. Može da ih bude više nego što se poredi. */
export function idsIn(value: string | string[] | null | undefined): string[] {
  const items = [value ?? []].flat().join(',').split(',');
  return [...new Set(items.filter((item) => ITEM.test(item)))];
}

/** Izbor koji važi: prve četiri. */
export function selectedIn(search: URLSearchParams): string[] {
  return idsIn(search.getAll('ids')).slice(0, MAX_COMPARED);
}

/** Parametri koje za sobom nosi svaki `href`: cela pretraga i izbor za poređenje. Ono što već piše
 * u `href` je preče. */
export function carry(href: string, current: URLSearchParams, selected: string[]): string {
  const [path, query] = href.split('?');
  const result = new URLSearchParams(query);
  for (const key of new Set(current.keys())) {
    // `departureId` važi samo za stranicu na kojoj je.
    if (key === 'departureId' || result.has(key)) continue;
    for (const value of current.getAll(key)) result.append(key, value);
  }
  result.delete('ids');
  if (selected.length > 0) result.set('ids', selected.join(','));
  const all = result.toString();
  return all ? `${path}?${all}` : path;
}

/** Izbor u trenutku klika. Menja se bez servera, pa parametri koje je server dobio kasne za njim. */
export function currentIds(): string | null {
  return selectedIn(new URLSearchParams(window.location.search)).join(',') || null;
}

/** Menja izbor u adresi bez novog zahteva. Dugme "nazad" i dalje vodi na prethodnu stranu. */
export function select(selected: string[]): void {
  const { pathname, search } = window.location;
  const current = new URLSearchParams(search);
  if (selected.length > 0) current.set('ids', selected.join(','));
  else current.delete('ids');
  const query = current.toString();
  window.history.replaceState(null, '', query ? `${pathname}?${query}` : pathname);
}

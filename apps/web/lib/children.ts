// Broj dece za API (ADR 0006 tačka 34). Bez uvoza, jer ga koristi i `api.ts` na serveru.

type Raw = string | string[] | undefined;

/** Broj dece kako piše u adresi; stara adresa sa uzrastom svakog deteta daje samo njihov broj. */
export function childrenParam(query: { children?: Raw; childAges?: Raw }): string | undefined {
  const children = [query.children ?? []].flat()[0];
  if (children !== undefined) return children;
  const count = [query.childAges ?? []].flat().length;
  return count > 0 ? String(count) : undefined;
}

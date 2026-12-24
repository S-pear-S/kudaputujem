import { SITE_URL } from './config';
import { displayName, displayTitle } from './names';
import { destinationPath, offerPath } from './seo';
import type { OfferDetail, SearchResponse } from './types';

/** Strukturirani podaci (schema.org, JSON-LD) za pretraživače. Bez javne adrese sajta ih nema, kao
 * ni mape sajta: adrese u njima moraju da budu prave. */

type Crumb = { name: string; path: string };
type Thing = Record<string, unknown>;

export const SITE_NAME = 'Kuda putujem';

function organization(site: string): Thing {
  return { '@type': 'Organization', '@id': `${site}/#organizacija`, name: SITE_NAME, url: `${site}/` };
}

function breadcrumbs(site: string, crumbs: Crumb[]): Thing {
  return {
    '@type': 'BreadcrumbList',
    itemListElement: [{ name: 'Početna', path: '/' }, ...crumbs].map((crumb, index) => ({
      '@type': 'ListItem',
      position: index + 1,
      name: crumb.name,
      item: `${site}${crumb.path}`,
    })),
  };
}

const graph = (things: Thing[]): Thing => ({ '@context': 'https://schema.org', '@graph': things });

/** Putanja do rezultata: mesto, pa smeštaj ako je pretraga za njega. */
export function searchData(result: SearchResponse, path: string): Thing | null {
  if (!SITE_URL) return null;
  const { destination, accommodation } = result;
  const crumbs: Crumb[] = [];
  if (destination) crumbs.push({ name: destination.nameSr, path: destinationPath(destination.slug) });
  if (accommodation) crumbs.push({ name: displayName(accommodation.name), path });
  if (crumbs.length === 0) crumbs.push({ name: 'Pretraga', path });
  else crumbs[crumbs.length - 1].path = path;
  return graph([organization(SITE_URL), breadcrumbs(SITE_URL, crumbs)]);
}

/** Raspon cena čine samo termini koje strana prikazuje kao važeće, sa istim iznosima i valutom koje
 * strana ispisuje. Poslednja viđena cena isteklog ili popunjenog termina ne ide, jer je pretraživač
 * ne bi razlikovao od važeće; ni cena sa nepoznatom doplatom, jer ovde ne može da stoji oznaka; ni
 * cene u dve valute, jer raspon ima jednu. Datum svežine je
 * `dateModified` strane: kad smo ponudu poslednji put videli kod agencije. */
export function offerData(offer: OfferDetail): Thing | null {
  if (!SITE_URL) return null;
  const path = offerPath(offer);
  const crumbs: Crumb[] = [];
  if (offer.destination) {
    crumbs.push({ name: offer.destination.nameSr, path: destinationPath(offer.destination.slug) });
  }
  crumbs.push({ name: displayTitle(offer.title), path });
  const things = [organization(SITE_URL), breadcrumbs(SITE_URL, crumbs)];
  const prices =
    offer.state === 'ACTIVE'
      ? offer.departures.flatMap(({ state, estimate }) =>
          state === 'ACTIVE' && estimate?.unknownSurcharges.length === 0 ? [estimate] : [],
        )
      : [];
  const currencies = new Set(prices.map((price) => price.currency));
  if (prices.length > 0 && currencies.size === 1) {
    // Iznos se samo poredi, a ispisuje se tekst iz API-ja, isti kao na strani.
    const sorted = [...prices].sort((a, b) => Number(a.totalAmount) - Number(b.totalAmount));
    things.push({
      '@type': 'WebPage',
      url: `${SITE_URL}${path}`,
      dateModified: offer.lastSeenAt,
      mainEntity: {
        '@type': 'TouristTrip',
        name: displayTitle(offer.title),
        offers: {
          '@type': 'AggregateOffer',
          lowPrice: sorted[0].totalAmount,
          highPrice: sorted[sorted.length - 1].totalAmount,
          priceCurrency: sorted[0].currency,
          offerCount: sorted.length,
          offeredBy: { '@type': 'Organization', name: offer.agency.name },
        },
      },
    });
  }
  return graph(things);
}

import type { MetadataRoute } from 'next';
import { ABOUT_PATH, contactEmail } from '@/lib/about';
import { fetchSitemap } from '@/lib/api';
import { SITE_URL } from '@/lib/config';
import { destinationPath, offerPath } from '@/lib/seo';

export const dynamic = 'force-dynamic';

/** Greška API-ja daje 500: prazna mapa bi pretraživaču rekla da strana više nema. */
export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  if (!SITE_URL) return [];
  const { destinations, offers } = await fetchSitemap();
  return [
    { url: `${SITE_URL}/` },
    // Bez kontakt adrese strana "O sajtu" nije gotova (noindex), pa nije ni u mapi.
    ...(contactEmail() ? [{ url: `${SITE_URL}${ABOUT_PATH}` }] : []),
    ...destinations.map((slug) => ({ url: `${SITE_URL}${destinationPath(slug)}` })),
    ...offers.map((offer) => ({
      url: `${SITE_URL}${offerPath(offer)}`,
      lastModified: offer.updatedAt,
    })),
  ];
}

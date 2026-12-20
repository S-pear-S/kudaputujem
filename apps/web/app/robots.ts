import type { MetadataRoute } from 'next';
import { SITE_URL } from '@/lib/config';

export const dynamic = 'force-dynamic'; // `SITE_URL` se čita pri pokretanju, ne pri build-u

/** Strane koje ne treba da se vide u pretraživaču nose `noindex`. Ovde nisu, jer pretraživač
 * mora da pročita stranu da bi to video. */
export default function robots(): MetadataRoute.Robots {
  return SITE_URL
    ? { rules: { userAgent: '*', allow: '/' }, sitemap: `${SITE_URL}/sitemap.xml` }
    : { rules: { userAgent: '*', disallow: '/' } };
}

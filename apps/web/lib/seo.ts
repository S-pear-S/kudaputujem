import type { Metadata } from 'next';
import { SITE_URL } from './config';

/** Adresa pod kojom strana treba da se vodi u pretraživaču. */
export const canonical = (path: string): Metadata['alternates'] =>
  SITE_URL ? { canonical: `${SITE_URL}${path}` } : undefined;

export const NO_INDEX: Metadata['robots'] = { index: false };

export const destinationPath = (slug: string) =>
  `/pretraga?${new URLSearchParams({ destinationSlug: slug })}`;

export const offerPath = (offer: { offerId: number; slug: string }) =>
  `/ponuda/${[offer.offerId, offer.slug].filter(Boolean).join('-')}`;

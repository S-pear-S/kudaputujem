'use client';

import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { carry, selectedIn } from '@/lib/compare';

/** Link koji čuva pretragu i izbor za poređenje. `without` iz izbora izbacuje jednu ponudu.
 * `exact`: `href` već nosi celu pretragu, i bez onoga što je namerno skinuto (predlozi uz prazan
 * rezultat), pa se dodaje samo izbor za poređenje. */
export default function CompareLink({
  href,
  without,
  exact = false,
  ...rest
}: Omit<React.ComponentProps<typeof Link>, 'href'> & {
  href: string;
  without?: string;
  exact?: boolean;
}) {
  const current = new URLSearchParams(useSearchParams());
  const selected = selectedIn(current).filter((id) => id !== without);
  return <Link href={carry(href, exact ? new URLSearchParams() : current, selected)} {...rest} />;
}

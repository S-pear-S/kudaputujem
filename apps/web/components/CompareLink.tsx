'use client';

import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { carry, selectedIn } from '@/lib/compare';

/** Link koji čuva pretragu i izbor za poređenje. `without` iz izbora izbacuje jednu ponudu. */
export default function CompareLink({
  href,
  without,
  ...rest
}: Omit<React.ComponentProps<typeof Link>, 'href'> & { href: string; without?: string }) {
  const current = new URLSearchParams(useSearchParams());
  const selected = selectedIn(current).filter((id) => id !== without);
  return <Link href={carry(href, current, selected)} {...rest} />;
}

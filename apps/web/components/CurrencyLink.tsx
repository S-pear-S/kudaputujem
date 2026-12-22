'use client';

import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { keepCurrency } from '@/lib/currency';

/** Link koji čuva samo izabranu valutu, za linkove koji ne nose pretragu. */
export default function CurrencyLink({
  href,
  ...rest
}: Omit<React.ComponentProps<typeof Link>, 'href'> & { href: string }) {
  const search = new URLSearchParams(useSearchParams());
  return <Link href={keepCurrency(href, search)} {...rest} />;
}

'use client';

import Link from 'next/link';
import { usePathname, useSearchParams } from 'next/navigation';
import { CURRENCIES, currencyOf, inCurrency } from '@/lib/currency';

/** Izbor valute u podnožju svake strane. Izbor stoji u adresi (`lib/currency.ts`). */
export default function CurrencySelector() {
  const path = usePathname();
  const search = new URLSearchParams(useSearchParams());
  const chosen = currencyOf(search.get('currency'));
  return (
    <nav aria-label="Valuta cena" className="flex justify-center gap-3">
      <span>Cene u:</span>
      {CURRENCIES.map((currency) => (
        <Link
          key={currency}
          href={inCurrency(path, search, currency)}
          aria-current={currency === chosen ? 'true' : undefined}
          className={currency === chosen ? 'font-semibold text-slate-700' : 'text-blue-600'}
        >
          {currency}
        </Link>
      ))}
    </nav>
  );
}

import type { Metadata } from 'next';
import CurrencyLink from '@/components/CurrencyLink';

export const metadata: Metadata = { title: 'Strana ne postoji' };

export default function NotFound() {
  return (
    <div className="max-w-4xl mx-auto px-4 py-8 text-sm text-slate-600">
      <h1 className="text-xl font-bold text-slate-900 mb-2">Ova strana ne postoji</h1>
      <p className="mb-4">Adresa nije ispravna, ili je strana uklonjena.</p>
      <CurrencyLink href="/pretraga" className="inline-block py-1 text-blue-600 font-medium">
        Pretraži ponude
      </CurrencyLink>
    </div>
  );
}

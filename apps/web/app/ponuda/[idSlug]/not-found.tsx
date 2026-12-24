import type { Metadata } from 'next';
import CurrencyLink from '@/components/CurrencyLink';

export const metadata: Metadata = { title: 'Ponuda nije dostupna' };

export default function OfferNotFound() {
  return (
    <div className="max-w-4xl mx-auto px-4 py-8 text-sm text-slate-600">
      <h1 className="text-xl font-bold text-slate-900 mb-2">Ova ponuda nije dostupna</h1>
      <p className="mb-4">Uklonjena je, ili adresa nije ispravna.</p>
      <CurrencyLink href="/pretraga" className="inline-block py-1 text-blue-600 font-medium">
        Pretraži ostale ponude
      </CurrencyLink>
    </div>
  );
}

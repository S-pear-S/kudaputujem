import type { Metadata } from 'next';
import CompareLink from '@/components/CompareLink';
import Comparison from '@/components/Comparison';
import RateNote from '@/components/RateNote';
import { fetchComparison } from '@/lib/api';
import { MAX_COMPARED, idsIn } from '@/lib/compare';
import { requestedCurrency } from '@/lib/currency';
import { ESTIMATES_INCOMPLETE, partyOf, partyParams } from '@/lib/party';
import { NO_INDEX } from '@/lib/seo';

type PageProps = {
  searchParams: Promise<{
    ids?: string | string[];
    adults?: string | string[];
    children?: string | string[];
    /** Stara adresa: uzrast svakog deteta. Broji se samo koliko ih je. */
    childAges?: string | string[];
    rooms?: string | string[];
    currency?: string | string[];
  }>;
};

export const metadata: Metadata = {
  title: 'Poređenje ponuda',
  description: 'Izabrane ponude jedna pored druge: cena, termin, prevoz, usluga i doplate.',
  robots: NO_INDEX, // sadržaj je lični izbor iz adrese
};

export default async function PorediPage({ searchParams }: PageProps) {
  const params = await searchParams;
  const ids = idsIn(params.ids);
  const outcome =
    ids.length > 0
      ? await fetchComparison(
          ids.slice(0, MAX_COMPARED),
          partyParams(params),
          requestedCurrency(params.currency),
        )
      : null;

  return (
    <div className="max-w-6xl mx-auto px-4 py-8">
      <h1 className="text-2xl font-bold text-slate-900 mb-1">Poređenje ponuda</h1>
      <p className="mb-4 text-sm">
        <CompareLink href="/pretraga" className="inline-block py-1 text-blue-600 font-medium">
          {ids.length > 0 ? 'Nazad na rezultate' : 'Pretraži ponude'}
        </CompareLink>
      </p>
      {ids.length > MAX_COMPARED && (
        <p role="alert" className="mb-4 text-sm text-red-600">
          Porede se najviše {MAX_COMPARED} ponude. Prikazane su prve {MAX_COMPARED}.
        </p>
      )}
      {outcome === null && (
        <p className="text-sm text-slate-600">
          Nijedna ponuda nije izabrana. U rezultatima pretrage kliknite na &quot;Uporedi&quot;.
        </p>
      )}
      {outcome?.ok === false && (
        <div
          role="alert"
          className="bg-red-50 border border-red-200 text-red-700 rounded-xl p-6 text-sm"
        >
          <p className="font-semibold mb-1">Poređenje trenutno nije dostupno</p>
          <p>Pokušajte ponovo za nekoliko minuta.</p>
        </div>
      )}
      {outcome?.ok && (
        <>
          {outcome.estimatesIncomplete && (
            <p role="status" className="mb-4 text-sm text-amber-800">
              {ESTIMATES_INCOMPLETE}
            </p>
          )}
          <Comparison
            items={outcome.items}
            party={partyOf(params)}
            surchargesInPrices={outcome.surchargesInPrices}
          />
          {outcome.items.some((item) => item.offer?.departure?.estimate) && (
            <div className="mt-4">
              <RateNote rate={outcome.exchangeRate} />
            </div>
          )}
        </>
      )}
    </div>
  );
}

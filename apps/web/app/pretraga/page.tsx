import CompareBar from '@/components/CompareBar';
import CompareLink from '@/components/CompareLink';
import OfferCard from '@/components/OfferCard';
import ResultControls from '@/components/ResultControls';
import SearchError from '@/components/SearchError';
import SearchForm from '@/components/SearchForm';
import { fetchOffers } from '@/lib/api';
import { API_BASE_URL } from '@/lib/config';
import { resultsHref } from '@/lib/refinements';
import type { SearchParams, SearchResponse, TransportMode } from '@/lib/types';
import { plural } from '@/lib/utils';

// Next.js 15: searchParams je Promise
type PageProps = {
  searchParams: Promise<SearchParams>;
};

export const metadata = {
  title: 'Rezultati pretrage',
};

export default async function PretragaPage({ searchParams }: PageProps) {
  const params = await searchParams;

  const outcome = await fetchOffers(params);
  const found = outcome.ok ? outcome.result : null;
  // Uz grešku nema imena, pa forma pokazuje ono što piše u adresi.
  const destinationName =
    found?.accommodation?.name ??
    found?.destination?.nameSr ??
    params.destinationSlug ??
    (params.accommodationId ? `Smeštaj ${params.accommodationId}` : '');
  const transportMode = params.transportMode === 'OWN' ? 'OWN' : 'AGENCY';

  return (
    <div className="max-w-6xl mx-auto px-4 py-8">
      {/* Forma za refinement pretrage */}
      <div className="mb-8">
        <SearchForm
          // Izmena adrese kroz filtere ili "nazad" mora da se vidi i u formi.
          key={JSON.stringify(params)}
          apiBaseUrl={API_BASE_URL}
          defaults={params}
          destinationName={destinationName}
        />
      </div>

      {/* Stoji i uz prazan rezultat i grešku, da filter može da se ukloni */}
      <ResultControls params={params} />

      {outcome.ok ? (
        <Results result={outcome.result} params={params} transportMode={transportMode} />
      ) : (
        <SearchError failure={outcome.failure} />
      )}
      <CompareBar />
    </div>
  );
}

function Results({
  result,
  params,
  transportMode,
}: {
  result: SearchResponse;
  params: SearchParams;
  transportMode: TransportMode;
}) {
  const { total, unpricedOffers, unavailableOffers } = result;
  const listed = total + unavailableOffers;
  const unpriced =
    unpricedOffers > 0 &&
    `${unpricedOffers} ${plural(unpricedOffers, 'ponuda nema', 'ponude nemaju', 'ponuda nema')} cenu za traženi broj odraslih.`;

  if (result.data.length === 0) {
    return (
      <div className="border border-slate-200 rounded-xl p-6 text-sm text-slate-600">
        <p className="font-semibold text-slate-900 mb-1">
          {listed === 0 ? 'Nema rezultata za zadate kriterijume' : 'Ova strana ne postoji'}
        </p>
        {listed === 0 ? (
          <p>{unpriced || 'Probajte druge datume, širu destinaciju, drugi način prevoza ili manje filtera.'}</p>
        ) : (
          <CompareLink href={pageHref(params, 1)} className="text-blue-600 font-medium">
            Nazad na prvu stranu
          </CompareLink>
        )}
      </div>
    );
  }

  return (
    <>
      <p className="text-sm text-slate-500 mb-4">
        {total === 0
          ? 'Nema aktivnih ponuda za zadate kriterijume.'
          : `${total} ${plural(total, 'ponuda', 'ponude', 'ponuda')}.`}{' '}
        {unpriced}
        {unavailableOffers > 0 && (
          <span className="block">
            {`Na kraju: ${unavailableOffers} ${plural(
              unavailableOffers,
              'istekla ili popunjena ponuda',
              'istekle ili popunjene ponude',
              'isteklih ili popunjenih ponuda',
            )}, sa poslednjom poznatom cenom.`}
          </span>
        )}
      </p>

      <div className="space-y-4">
        {result.data.map((offer) => (
          <OfferCard key={offer.offerId} offer={offer} transportMode={transportMode} />
        ))}
      </div>

      {result.totalPages > 1 && (
        <nav aria-label="Strane" className="mt-8 flex flex-wrap justify-center gap-2">
          <Pagination current={result.page} total={result.totalPages} params={params} />
        </nav>
      )}

      <p className="mt-8 text-xs text-slate-400 text-center">
        Prikazane su ponude viđene na sajtovima agencija u poslednjih 96 sati, a istekle i popunjene
        su označene. Doplate nisu uračunate u cenu.
      </p>
    </>
  );
}

const pageHref = (params: SearchParams, page: number) => resultsHref(params, { page: String(page) });

function Pagination({
  current,
  total,
  params,
}: {
  current: number;
  total: number;
  params: SearchParams;
}) {
  const pages = Array.from({ length: Math.min(total, 7) }, (_, i) => {
    if (total <= 7) return i + 1;
    if (current <= 4) return i + 1;
    if (current >= total - 3) return total - 6 + i;
    return current - 3 + i;
  });

  return (
    <>
      {current > 1 && (
        <CompareLink
          href={pageHref(params, current - 1)}
          className="px-3 py-2 rounded border border-slate-200 text-sm hover:bg-slate-50"
        >
          ‹ Prethodna
        </CompareLink>
      )}
      {pages.map((p) => (
        <CompareLink
          key={p}
          href={pageHref(params, p)}
          aria-current={p === current ? 'page' : undefined}
          className={`px-3 py-2 rounded border text-sm ${
            p === current
              ? 'bg-blue-600 border-blue-600 text-white'
              : 'border-slate-200 hover:bg-slate-50'
          }`}
        >
          {p}
        </CompareLink>
      ))}
      {current < total && (
        <CompareLink
          href={pageHref(params, current + 1)}
          className="px-3 py-2 rounded border border-slate-200 text-sm hover:bg-slate-50"
        >
          Sledeća ›
        </CompareLink>
      )}
    </>
  );
}

import type { Metadata } from 'next';
import CompareBar from '@/components/CompareBar';
import CompareLink from '@/components/CompareLink';
import JsonLd from '@/components/JsonLd';
import OfferCard from '@/components/OfferCard';
import RateNote from '@/components/RateNote';
import ResultControls from '@/components/ResultControls';
import SearchError from '@/components/SearchError';
import SearchForm from '@/components/SearchForm';
import Suggestions from '@/components/Suggestions';
import { type SearchOutcome, type SuggestionsOutcome, fetchOffers, fetchSuggestions } from '@/lib/api';
import { API_BASE_URL } from '@/lib/config';
import { resultsHref, sortOf } from '@/lib/refinements';
import { displayName } from '@/lib/names';
import { NO_INDEX, canonical } from '@/lib/seo';
import { searchData } from '@/lib/structuredData';
import type { SearchParams, SearchResponse, TransportMode } from '@/lib/types';
import { plural } from '@/lib/utils';

// Next.js 15: searchParams je Promise
type PageProps = {
  searchParams: Promise<SearchParams>;
};

/** Mesto, smeštaj i strana daju različit spisak. Filteri, datumi i sortiranje su samo drugačiji
 * pogled na isti, pa u pretraživač ne idu kao posebne strane. */
function canonicalPath(params: SearchParams): string {
  const kept = new URLSearchParams();
  if (params.accommodationId) kept.set('accommodationId', params.accommodationId);
  else if (params.destinationSlug) kept.set('destinationSlug', params.destinationSlug);
  if (params.page && params.page !== '1') kept.set('page', params.page);
  return `/pretraga${kept.size > 0 ? `?${kept}` : ''}`;
}

/** Naslov strane, isti u kartici pregledača i u `h1`. */
function headingOf(outcome: SearchOutcome): string {
  if (!outcome.ok) return 'Rezultati pretrage';
  const { destination, accommodation } = outcome.result;
  const name = accommodation ? displayName(accommodation.name) : destination?.nameSr;
  return name ? `${name}: ponude agencija` : 'Ponude agencija';
}

export async function generateMetadata({ searchParams }: PageProps): Promise<Metadata> {
  const params = await searchParams;
  // Next spaja isti zahtev odavde i iz stranice u jedan.
  const outcome = await fetchOffers(params);
  if (!outcome.ok) return { title: headingOf(outcome), robots: NO_INDEX };
  const { total, page, destination, accommodation } = outcome.result;
  const name = accommodation ? displayName(accommodation.name) : destination?.nameSr;
  return {
    title: `${headingOf(outcome)}${page > 1 ? `, strana ${page}` : ''}`,
    description: name
      ? `${name}: termini i cene iz ponuda srpskih turističkih agencija na jednom mestu.`
      : 'Termini i cene iz ponuda srpskih turističkih agencija na jednom mestu.',
    alternates: canonical(canonicalPath(params)),
    ...(total === 0 && { robots: NO_INDEX }),
  };
}

export default async function PretragaPage({ searchParams }: PageProps) {
  const params = await searchParams;

  const outcome = await fetchOffers(params);
  const found = outcome.ok ? outcome.result : null;
  // Uz grešku nema imena, pa forma pokazuje ono što piše u adresi.
  const destinationName =
    (found?.accommodation && displayName(found.accommodation.name)) ??
    found?.destination?.nameSr ??
    params.destinationSlug ??
    (params.accommodationId ? `Smeštaj ${params.accommodationId}` : '');
  const transportMode = params.transportMode === 'OWN' ? 'OWN' : 'AGENCY';
  // Predlozi samo uz praznu prvu stranu, pa obična pretraga ne košta više (ADR 0006 tačka 35).
  // Ne čekaju se ovde: strana ide odmah, a predlozi stižu kad ih API nađe (ZADATAK 130).
  const suggestions =
    found && found.page === 1 && found.total + found.unavailableOffers === 0
      ? fetchSuggestions(params)
      : null;

  return (
    <div className="max-w-6xl mx-auto px-4 py-8">
      <h1 className="sr-only">{headingOf(outcome)}</h1>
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

      {outcome.ok && <JsonLd data={searchData(outcome.result, canonicalPath(params))} />}
      {outcome.ok ? (
        <Results
          result={outcome.result}
          params={params}
          transportMode={transportMode}
          suggestions={suggestions}
        />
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
  suggestions,
}: {
  result: SearchResponse;
  params: SearchParams;
  transportMode: TransportMode;
  suggestions: Promise<SuggestionsOutcome> | null;
}) {
  const { total, unpricedOffers, unavailableOffers, agencyCount } = result;
  const listed = total + unavailableOffers;
  const unpriced =
    unpricedOffers > 0 &&
    `${unpricedOffers} ${plural(unpricedOffers, 'ponuda nema', 'ponude nemaju', 'ponuda nema')} cenu za traženi sastav putnika.`;

  if (result.data.length === 0) {
    return (
      <div className="border border-slate-200 rounded-xl p-6 text-sm text-slate-600">
        <p className="font-semibold text-slate-900 mb-1">
          {listed === 0 ? 'Nema ponuda za ovu pretragu.' : 'Ova strana ne postoji'}
        </p>
        {listed === 0 ? (
          <>
            {unpriced && <p>{unpriced}</p>}
            {suggestions ? (
              <Suggestions outcome={suggestions} params={params} />
            ) : (
              <p>Probajte drugo mesto ili druge datume.</p>
            )}
          </>
        ) : (
          <CompareLink href={pageHref(params, 1)} className="inline-block py-1 text-blue-600 font-medium">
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
        <span className="block">
          {`Prikazujemo ponude ${
            agencyCount === 1
              ? 'jedne agencije'
              : `${agencyCount} ${plural(agencyCount, 'agencije', 'agencije', 'agencija')}`
          }, ${sortOf(params).phrase}.`}
        </span>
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

      <p className="mt-8 text-xs text-slate-500 text-center">
        Prikazane su ponude viđene na sajtovima agencija u poslednjih 96 sati, a istekle i popunjene
        su označene.{' '}
        {result.surchargesInPrices
          ? 'U cenu su uračunate obavezne doplate koje agencija navodi.'
          : 'Doplate nisu uračunate u cenu.'}
      </p>
      <div className="mt-2 text-center">
        <RateNote rate={result.exchangeRate} />
      </div>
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

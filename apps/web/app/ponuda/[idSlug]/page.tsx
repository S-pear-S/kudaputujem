import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import CompareBar from '@/components/CompareBar';
import CompareLink from '@/components/CompareLink';
import JsonLd from '@/components/JsonLd';
import OfferDetails from '@/components/OfferDetails';
import RateNote from '@/components/RateNote';
import { fetchOffer, type OfferOutcome } from '@/lib/api';
import { requestedCurrency } from '@/lib/currency';
import { displayTitle } from '@/lib/names';
import { partyParams } from '@/lib/party';
import { NO_INDEX, canonical, offerPath } from '@/lib/seo';
import { offerData } from '@/lib/structuredData';
import type { OfferDetail } from '@/lib/types';
import { matching } from '@/lib/utils';

type PageProps = {
  params: Promise<{ idSlug: string }>;
  searchParams: Promise<{
    adults?: string | string[];
    children?: string | string[];
    /** Stara adresa: uzrast svakog deteta. Broji se samo koliko ih je. */
    childAges?: string | string[];
    rooms?: string | string[];
    departureId?: string | string[];
    currency?: string | string[];
  }>;
};

function selectedDeparture(value: string | string[] | undefined): string | undefined {
  return matching(value, /^[1-9]\d{0,17}$/);
}

/** Ponudu određuje samo broj na početku adrese, pa stari link radi i kad agencija promeni naslov. */
async function load({ params, searchParams }: PageProps): Promise<OfferOutcome> {
  const id = /^(\d+)(-|$)/.exec((await params).idSlug)?.[1];
  if (id === undefined) notFound();
  const query = await searchParams;
  // Next spaja isti zahtev iz `generateMetadata` i stranice u jedan.
  const outcome = await fetchOffer(id, {
    party: partyParams(query),
    departureId: selectedDeparture(query.departureId),
    currency: requestedCurrency(query.currency),
  });
  if (!outcome.ok && (outcome.status === 404 || outcome.status === 422)) notFound();
  return outcome;
}

export async function generateMetadata(props: PageProps): Promise<Metadata> {
  const outcome = await load(props);
  if (!outcome.ok) return { title: 'Ponuda', robots: NO_INDEX };
  const { offer } = outcome;
  const place = offer.destination?.nameSr;
  const shown = displayTitle(offer.title);
  const title = place && !shown.includes(place) ? `${shown}, ${place}` : shown;
  return {
    title,
    // Bez cene: opis u pretraživaču može da bude star nedeljama.
    description: `${title}. Termini, cene, prevoz i doplate iz ponude agencije ${offer.agency.name}.`,
    // Termin i broj putnika iz adrese menjaju prikaz, ali ne i ponudu.
    alternates: canonical(offerPath(offer)),
    ...(offer.state !== 'ACTIVE' && { robots: NO_INDEX }),
  };
}

/** Napomena o kursu stoji samo uz cene. */
function hasPrice(offer: OfferDetail): boolean {
  return (
    offer.departures.some((d) => d.estimate !== null) ||
    (offer.sameAccommodation?.offers.some((o) => o.price !== null) ?? false)
  );
}

export default async function PonudaPage(props: PageProps) {
  const outcome = await load(props);
  const { departureId } = await props.searchParams;
  return (
    <div className="max-w-4xl mx-auto px-4 py-8">
      {/* Dugme "nazad" u pregledaču vraća i stari izbor za poređenje, a ovaj link čuva nov. */}
      <p className="mb-4 text-sm">
        <CompareLink href="/pretraga" className="inline-block py-1 text-blue-600 font-medium">
          Na rezultate pretrage
        </CompareLink>
      </p>
      {outcome.ok ? (
        <>
          <JsonLd data={offerData(outcome.offer)} />
          <OfferDetails offer={outcome.offer} selectedId={selectedDeparture(departureId)} />
          {hasPrice(outcome.offer) && (
            <div className="mt-6">
              <RateNote rate={outcome.offer.exchangeRate} />
            </div>
          )}
        </>
      ) : (
        <div
          role="alert"
          className="bg-red-50 border border-red-200 text-red-700 rounded-xl p-6 text-sm"
        >
          <p className="font-semibold mb-1">Ponuda trenutno nije dostupna</p>
          <p>Pokušajte ponovo za nekoliko minuta.</p>
        </div>
      )}
      <CompareBar />
    </div>
  );
}

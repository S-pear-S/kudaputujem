import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import OfferDetails from '@/components/OfferDetails';
import { fetchOffer, type OfferOutcome } from '@/lib/api';

type PageProps = {
  params: Promise<{ idSlug: string }>;
  searchParams: Promise<{ adults?: string | string[] }>;
};

/** Ponudu određuje samo broj na početku adrese, pa stari link radi i kad agencija promeni naslov. */
async function load({ params, searchParams }: PageProps): Promise<OfferOutcome> {
  const id = /^(\d+)(-|$)/.exec((await params).idSlug)?.[1];
  if (id === undefined) notFound();
  const { adults } = await searchParams;
  const isValid = typeof adults === 'string' && /^[1-8]$/.test(adults);
  // Next spaja isti zahtev iz `generateMetadata` i stranice u jedan.
  const outcome = await fetchOffer(id, isValid ? adults : undefined);
  if (!outcome.ok && (outcome.status === 404 || outcome.status === 422)) notFound();
  return outcome;
}

export async function generateMetadata(props: PageProps): Promise<Metadata> {
  const outcome = await load(props);
  return { title: outcome.ok ? outcome.offer.title : 'Ponuda' };
}

export default async function PonudaPage(props: PageProps) {
  const outcome = await load(props);
  return (
    <div className="max-w-4xl mx-auto px-4 py-8">
      {outcome.ok ? (
        <OfferDetails offer={outcome.offer} />
      ) : (
        <div
          role="alert"
          className="bg-red-50 border border-red-200 text-red-700 rounded-xl p-6 text-sm"
        >
          <p className="font-semibold mb-1">Ponuda trenutno nije dostupna</p>
          <p>Pokušajte ponovo za nekoliko minuta.</p>
        </div>
      )}
    </div>
  );
}

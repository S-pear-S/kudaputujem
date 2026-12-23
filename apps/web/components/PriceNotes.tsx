import type { OfferCard } from '@/lib/types';

// Tekst je odluka vlasnika (docs/design/search-v2.md, odeljak 9, tačka 2).
export const CHILD_AS_ADULT = 'Dete računato po ceni za odraslog; kod agencije može biti niža';
// Uzrast iz pretrage važi na dan polaska (ADR 0006, tačke 3 i 32).
export const AGE_ON_RETURN =
  'Agencija računa uzrast na dan povratka: dete koje tokom boravka puni godine računato je kao starije';
// Deca zadata samo brojem (ADR 0006 tačka 34); tekst je odluka vlasnika (PORUKA 089).
export const assumedAge = (age: number) => `Cena za decu računata kao za dete od ${age} godina`;

/** Napomene uz cenu sa decom, iste u rezultatima, na detaljima i u poređenju. */
export default function PriceNotes({
  price,
}: {
  price: Pick<OfferCard['price'], 'childPricing' | 'childAgeOn' | 'assumedChildAge'>;
}) {
  return (
    <>
      {price.assumedChildAge != null && (
        <p className="text-xs text-slate-500">{assumedAge(price.assumedChildAge)}</p>
      )}
      {price.childPricing === 'AS_ADULT' && (
        <p className="text-xs text-slate-500">{CHILD_AS_ADULT}</p>
      )}
      {price.childAgeOn === 'RETURN' && <p className="text-xs text-slate-500">{AGE_ON_RETURN}</p>}
    </>
  );
}

import { unknownSurchargesText } from '@/lib/surcharges';
import type { OfferCard } from '@/lib/types';

/** Obavezne doplate kojih nema u prikazanoj ceni, u jednom kratkom redu. */
export default function UnknownSurcharges({
  price,
}: {
  price: Pick<OfferCard['price'], 'unknownSurcharges'>;
}) {
  const text = unknownSurchargesText(price.unknownSurcharges);
  return (
    text && <span className="block text-xs font-medium text-slate-600 wrap-anywhere">{text}</span>
  );
}

import { unknownSurchargeText } from '@/lib/surcharges';
import type { OfferCard } from '@/lib/types';
import { formatPrice } from '@/lib/utils';

/** Od čega je cena, samo kad postoji bar jedna obavezna doplata. */
export default function PriceBreakdown({ price }: { price: OfferCard['price'] }) {
  const { surchargeItems, unknownSurcharges, currency } = price;
  if (surchargeItems.length === 0 && unknownSurcharges.length === 0) return null;
  const inCurrency = (amount: string) => formatPrice(amount, currency);
  return (
    <div className="mt-2 text-xs">
      <dl className="space-y-0.5">
        <Line name="Osnovna cena">{inCurrency(price.baseAmount)}</Line>
        {surchargeItems.map((item, i) => (
          <Line key={i} name={item.name}>
            {inCurrency(item.amount)}
            {item.agencyCurrency !== currency &&
              ` (${formatPrice(item.agencyAmount, item.agencyCurrency)})`}
          </Line>
        ))}
        <Line name="Ukupno" strong>
          {inCurrency(price.totalAmount)}
        </Line>
        {unknownSurcharges.map((surcharge, i) => (
          <Line key={i} name={surcharge.name}>
            {unknownSurchargeText(surcharge)}
          </Line>
        ))}
      </dl>
      {surchargeItems.length > 0 && <p className="mt-1">{whereToPay(price)}</p>}
    </div>
  );
}

function Line({
  name,
  strong = false,
  children,
}: {
  name: string;
  strong?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div
      className={`flex justify-between gap-4 text-left ${strong ? 'font-semibold text-slate-900' : ''}`}
    >
      <dt className="min-w-0 wrap-anywhere">{name}</dt>
      <dd className="text-right">{children}</dd>
    </div>
  );
}

/** Za deo za koji agencija ne kaže gde se plaća, to i piše. */
function whereToPay({
  inAdvanceAmount,
  onSiteAmount,
  notStatedAmount,
  currency,
}: OfferCard['price']): string {
  const isPaid = (amount: string) => Number(amount) !== 0;
  const parts = [`Agenciji ${formatPrice(inAdvanceAmount, currency)}`];
  if (isPaid(onSiteAmount)) parts.push(`na licu mesta ${formatPrice(onSiteAmount, currency)}`);
  if (isPaid(notStatedAmount)) {
    parts.push(`za ${formatPrice(notStatedAmount, currency)} agencija ne navodi gde se plaća`);
  }
  return parts.join(', ');
}

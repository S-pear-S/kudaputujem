import CompareLink from '@/components/CompareLink';
import PriceNotes from '@/components/PriceNotes';
import SiteLink from '@/components/SiteLink';
import type { OfferDeparture, OtherOffer, SameAccommodation as Comparison } from '@/lib/types';
import {
  BOARD_LABEL,
  TRANSPORT_LABEL,
  formatDate,
  formatPrice,
  offerHref,
  plural,
} from '@/lib/utils';

/** Ponude drugih agencija za isti smeštaj, u odnosu na jedan termin ove ponude. */
export default function SameAccommodation({
  comparison,
  departure,
  surchargesInPrices,
}: {
  comparison: Comparison;
  departure: OfferDeparture;
  surchargesInPrices: boolean;
}) {
  return (
    <section>
      <h2 className="text-lg font-semibold text-slate-900 mb-1">Isti smeštaj kod drugih agencija</h2>
      {comparison.offers.length === 0 ? (
        <p>Trenutno nema aktivnih ponuda drugih agencija za ovaj smeštaj.</p>
      ) : (
        <>
          <p className="text-xs text-slate-500 mb-4">
            U odnosu na termin {formatDate(departure.startDate)} – {formatDate(departure.endDate)}{' '}
            iz ove ponude.{!surchargesInPrices && ' Doplate nisu uračunate u cene.'}
          </p>
          <ul className="space-y-4">
            {comparison.offers.map((offer) => (
              <Other key={offer.offerId} offer={offer} compared={departure} />
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

function Other({ offer, compared }: { offer: OtherOffer; compared: OfferDeparture }) {
  const { agency, departure, price } = offer;
  const different = differences(offer, compared);
  return (
    <li className="border border-slate-200 rounded-xl p-4 flex flex-col sm:flex-row sm:justify-between gap-2">
      <div>
        <h3 className="font-semibold text-slate-900">
          <CompareLink
            href={offerHref(offer, compared.estimate?.adults ?? price?.adults ?? 2)}
            className="inline-block py-0.5"
          >
            {agency.name}
          </CompareLink>
        </h3>
        <p>
          {formatDate(departure.startDate)} – {formatDate(departure.endDate)} · {departure.nights}{' '}
          {plural(departure.nights, 'noćenje', 'noćenja', 'noćenja')}
        </p>
        <p>
          {transportText(offer)} · {boardText(departure)}
        </p>
        <p className="text-xs text-slate-500">
          {different.length > 0 ? `Razlikuje se: ${different.join(', ')}` : 'Isti termin i uslovi'}
        </p>
      </div>
      <div className="sm:text-right shrink-0 space-y-1">
        {price ? (
          <>
            <p className="text-lg font-bold text-slate-900">
              {formatPrice(price.totalAmount, price.currency)}
              {price.unknownSurcharges.length > 0 && (
                <span className="ml-1 text-sm font-medium text-slate-500">+ doplate</span>
              )}
            </p>
            <p>{formatPrice(price.perPersonAmount, price.currency)} po osobi</p>
            <PriceNotes price={price} />
            {offer.priceDifference !== null && (
              <p className="text-xs font-medium">
                {differenceText(offer.priceDifference, price.currency)}
              </p>
            )}
          </>
        ) : (
          <p className="text-xs text-slate-500">Nema cene za traženi sastav putnika</p>
        )}
        <SiteLink
          url={offer.url}
          departureId={departure.departureId}
          label={`Na sajt: ${agency.name}, ${offer.title}`}
        />
      </div>
    </li>
  );
}

/** Cene se porede pošteno samo na istoj osnovi, pa sve što nije isto mora da piše. */
function differences({ departure, transportIncluded, price }: OtherOffer, compared: OfferDeparture) {
  return [
    (departure.startDate !== compared.startDate || departure.endDate !== compared.endDate) &&
      'termin',
    departure.boardType !== compared.boardType && 'usluga',
    (transportIncluded !== compared.transportIncluded ||
      (transportIncluded && departure.transportType !== compared.transportType)) &&
      'prevoz',
    price &&
      compared.estimate &&
      price.unknownSurcharges.length > 0 !== compared.estimate.unknownSurcharges.length > 0 &&
      'doplate',
  ].filter((item) => typeof item === 'string');
}

function transportText({ transportIncluded, departure }: OtherOffer): string {
  return transportIncluded ? TRANSPORT_LABEL[departure.transportType] : 'Prevoz nije u ceni';
}

function boardText({ boardType }: OtherOffer['departure']): string {
  return BOARD_LABEL[boardType] || 'usluga nije navedena';
}

/** Razliku računa API; ovde se samo čita znak. */
function differenceText(difference: string, currency: string): string {
  const amount = difference.replace('-', '');
  if (Number(amount) === 0) return 'Ista cena';
  return `${formatPrice(amount, currency)} ${difference.startsWith('-') ? 'jeftinije' : 'skuplje'}`;
}

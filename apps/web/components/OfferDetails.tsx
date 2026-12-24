import { Clock, Star } from 'lucide-react';
import CurrencyLink from '@/components/CurrencyLink';
import Clicks from '@/components/Clicks';
import CompareToggle from '@/components/CompareToggle';
import PriceBreakdown from '@/components/PriceBreakdown';
import PriceNotes from '@/components/PriceNotes';
import SameAccommodation from '@/components/SameAccommodation';
import SiteLink from '@/components/SiteLink';
import TransportOptions from '@/components/TransportOptions';
import type { OfferDeparture, OfferDetail, RoomPrice, Surcharge } from '@/lib/types';
import { compareId } from '@/lib/compare';
import { ESTIMATES_INCOMPLETE, partyText } from '@/lib/party';
import { childrenPaySurcharge } from '@/lib/surcharges';
import {
  BASIS_LABEL,
  BOARD_LABEL,
  LAST_PRICE_LABEL,
  SLOT_LABEL,
  STATE_LABEL,
  TRANSPORT_ICON,
  TRANSPORT_LABEL,
  formatDate,
  formatPrice,
  plural,
  relativeTime,
  surchargeText,
} from '@/lib/utils';

export const NOTICE: Partial<Record<OfferDetail['state'], [string, string]>> = {
  EXPIRED: ['Isteklo', 'Termini su prošli ili ih više nema na sajtu agencije. Cene su poslednje koje smo videli.'],
  SOLD_OUT: ['Popunjena', 'Agencija navodi da nema mesta. Cene su poslednje koje smo videli.'],
  GONE: ['Ova ponuda više nije na sajtu agencije', 'Pogledajte šta je trenutno u ponudi.'],
  STALE: ['Podaci o ovoj ponudi su zastareli', 'Zato ne prikazujemo cenu.'],
};

const CHILDREN_PAY = 'Doplate su računate i za decu, jer agencija ne navodi drugačije.';

/** Prazan odeljak se ne prikazuje: to što agencija nešto ne navodi ne znači da nije uključeno.
 * `selectedId` je termin iz adrese; ako ga ponuda više nema, nijedan nije označen. */
export default function OfferDetails({
  offer,
  selectedId,
}: {
  offer: OfferDetail;
  selectedId?: string;
}) {
  const { accommodation, agency, destination } = offer;
  const notice = NOTICE[offer.state];
  const hasDetails = offer.state !== 'GONE' && offer.state !== 'STALE';
  const comparison = offer.sameAccommodation;
  const linked =
    offer.departures.find((d) => String(d.departureId) === selectedId) ??
    offer.departures.find((d) => d.state !== 'EXPIRED') ??
    offer.departures[0];
  const compared = offer.departures.find((d) => d.departureId === comparison?.departureId);

  return (
    <div className="space-y-8 text-sm text-slate-600">
      <header className="flex flex-col sm:flex-row sm:justify-between gap-4">
        <div className="min-w-0">
          {destination && (
            <p className="text-xs text-blue-600 font-medium mb-0.5">{destination.nameSr}</p>
          )}
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-bold text-slate-900">
              {accommodation?.name ?? offer.title}
            </h1>
            {accommodation?.stars != null && (
              <span className="flex items-center gap-0.5 text-amber-400 shrink-0">
                <Star size={15} fill="currentColor" />
                <span className="font-medium text-slate-600">{accommodation.stars}</span>
              </span>
            )}
          </div>
          <p className="mt-1">{offer.title}</p>
          <p className="mt-2 text-xs text-slate-500 flex flex-wrap items-center gap-x-3 gap-y-1">
            <span>Agencija: {agency.name}</span>
            <span className="flex items-center gap-1">
              <Clock size={11} />
              Ažurirano {relativeTime(offer.lastSeenAt)}
            </span>
          </p>
        </div>
        {hasDetails && (
          <div className="sm:text-right shrink-0">
            <SiteLink
              url={offer.url}
              departureId={linked.departureId}
              state={linked.state}
              label={`Na sajt: ${agency.name}`}
              primary
            />
            <Clicks count={offer.clicks} />
          </div>
        )}
      </header>

      {notice && (
        <div role="status" className="border border-slate-200 rounded-xl p-6">
          <p className="font-semibold text-slate-900 mb-1">{notice[0]}</p>
          <p>{notice[1]}</p>
          {offer.state !== 'EXPIRED' && (
            <CurrencyLink
              href={
                destination
                  ? `/pretraga?destinationSlug=${encodeURIComponent(destination.slug)}`
                  : '/pretraga'
              }
              className="mt-2 inline-block py-1 text-blue-600 font-medium"
            >
              {destination ? `Pretraži: ${destination.nameSr}` : 'Pretraži ostale ponude'}
            </CurrencyLink>
          )}
        </div>
      )}

      {hasDetails && (
        <>
          <section>
            <h2 className="text-lg font-semibold text-slate-900 mb-1">Termini i cene</h2>
            <p className="text-xs text-slate-500 mb-4">
              Procena služi za poređenje i{' '}
              {offer.surchargesInPrices
                ? 'sadrži obavezne doplate koje agencija navodi'
                : 'ne sadrži doplate'}
              . Konačnu cenu potvrđuje agencija.
              {offer.departures.some((d) => d.estimate && childrenPaySurcharge(d.estimate)) &&
                ` ${CHILDREN_PAY}`}
            </p>
            {offer.estimatesIncomplete && (
              <p role="status" className="text-sm text-amber-800 mb-4">
                {ESTIMATES_INCOMPLETE}
              </p>
            )}
            <div className="space-y-4">
              {offer.departures.map((departure) => (
                <Departure
                  key={departure.departureId}
                  departure={departure}
                  offer={offer}
                  isSelected={String(departure.departureId) === selectedId}
                />
              ))}
            </div>
          </section>

          {comparison && compared && (
            <SameAccommodation
              comparison={comparison}
              departure={compared}
            />
          )}

          <Surcharges heading="h2" surcharges={offer.surcharges} />
          <TextList heading="h2" title="Uključeno" items={offer.included} />
          <TextList heading="h2" title="Nije uključeno" items={offer.notIncluded} />
          <TextList heading="h2" title="Pogodnosti" items={offer.highlights} />
          {offer.description && (
            <section>
              <h2 className="font-semibold text-slate-900 mb-1">Opis</h2>
              <p className="whitespace-pre-line">{offer.description}</p>
            </section>
          )}
        </>
      )}
    </div>
  );
}

function Departure({
  departure,
  offer,
  isSelected,
}: {
  departure: OfferDeparture;
  offer: OfferDetail;
  isSelected: boolean;
}) {
  const { estimate, state } = departure;
  const board = BOARD_LABEL[departure.boardType];
  const label = STATE_LABEL[state];

  return (
    <article
      id={`termin-${departure.departureId}`}
      aria-current={isSelected || undefined}
      className={`border rounded-xl p-4 space-y-3 ${
        isSelected ? 'border-blue-600 ring-1 ring-blue-600' : 'border-slate-200'
      }`}
    >
      <div className="flex flex-col sm:flex-row sm:justify-between gap-2">
        <div>
          <h3 className="font-semibold text-slate-900 flex flex-wrap items-center gap-x-2 gap-y-1">
            {formatDate(departure.startDate)} – {formatDate(departure.endDate)}
            {label && (
              <span className="px-2 py-0.5 rounded bg-slate-100 whitespace-nowrap text-xs font-medium text-slate-600">
                {label}
              </span>
            )}
            {isSelected && (
              <span className="px-2 py-0.5 rounded bg-blue-600 whitespace-nowrap text-xs font-medium text-white">
                Izabrani termin
              </span>
            )}
          </h3>
          <p>
            {departure.nights} {plural(departure.nights, 'noćenje', 'noćenja', 'noćenja')}
            {board && ` · ${board}`}
          </p>
          <p>
            {departure.transportIncluded ? (
              <>
                {TRANSPORT_ICON[departure.transportType]} {TRANSPORT_LABEL[departure.transportType]}
                {departure.departurePlaceRaw && `, polazak: ${departure.departurePlaceRaw}`}
              </>
            ) : (
              'Prevoz nije u ceni'
            )}
          </p>
        </div>
        <div className="sm:text-right shrink-0">
          {LAST_PRICE_LABEL[state] && <p className="text-xs font-medium">{LAST_PRICE_LABEL[state]}</p>}
          {estimate ? (
            <>
              <p className="text-lg font-bold text-slate-900">
                {formatPrice(estimate.totalAmount, estimate.currency)}
              </p>
              <p>{formatPrice(estimate.perPersonAmount, estimate.currency)} po osobi</p>
              {departure.perNightAmount !== null && (
                <p>
                  {formatPrice(departure.perNightAmount, estimate.currency)} po noćenju
                  {estimate.adults + estimate.childAges.length > 1 && ' za sve putnike'}
                </p>
              )}
              {estimate.agencyCurrency !== estimate.currency && (
                <p className="text-xs text-slate-500">
                  Kod agencije: {formatPrice(estimate.agencyTotalAmount, estimate.agencyCurrency)}
                </p>
              )}
              <p className="text-xs text-slate-500">
                Procena za {partyText(estimate.adults, estimate.childAges.length)}
              </p>
              <PriceNotes price={estimate} />
              <PriceBreakdown price={estimate} />
            </>
          ) : (
            <p className="text-xs text-slate-500">Nema procene za traženi sastav putnika</p>
          )}
          <SiteLink
            url={offer.url}
            departureId={departure.departureId}
            state={state}
            label={`Na sajt: ${offer.agency.name}, termin ${formatDate(departure.startDate)}`}
          />
          <CompareToggle
            id={compareId(offer.offerId, departure.departureId)}
            name={`termin ${formatDate(departure.startDate)} – ${formatDate(departure.endDate)}`}
          />
        </div>
      </div>

      {departure.prices.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-left">
            <thead className="text-xs text-slate-500">
              <tr>
                <th className="py-1 pr-4 font-medium">Soba</th>
                <th className="py-1 pr-4 font-medium">Za koga</th>
                <th className="py-1 font-medium">{LAST_PRICE_LABEL[state] ?? 'Cena'}</th>
              </tr>
            </thead>
            <tbody>
              {departure.prices.map((price, i) => (
                <PriceRow key={i} price={price} termBoard={departure.boardType} />
              ))}
            </tbody>
          </table>
        </div>
      )}

      {departure.transportOptions.length > 0 && (
        <div>
          <TransportOptions options={departure.transportOptions} heading="h4" />
        </div>
      )}

      <Surcharges heading="h4" surcharges={departure.surcharges} />
    </article>
  );
}

function PriceRow({
  price,
  termBoard,
}: {
  price: RoomPrice;
  termBoard: OfferDeparture['boardType'];
}) {
  const board =
    price.boardType && price.boardType !== termBoard ? BOARD_LABEL[price.boardType] : '';
  const details = [
    price.discountLabel,
    price.minStayNights !== null &&
      `najmanje ${price.minStayNights} ${plural(price.minStayNights, 'noćenje', 'noćenja', 'noćenja')}`,
    price.minPaying !== null &&
      `plaća se najmanje za ${price.minPaying} ${plural(price.minPaying, 'osobu', 'osobe', 'osoba')}`,
    price.notes,
  ].filter(Boolean);

  return (
    <tr className="border-t border-slate-100 align-top">
      <td className="py-2 pr-4">
        {price.roomName ?? price.roomCode}
        {board && ` · ${board}`}
      </td>
      <td className="py-2 pr-4">
        {SLOT_LABEL[price.slot]}
        {ageRange(price)}
      </td>
      <td className="py-2">
        <span className="font-medium text-slate-900">
          {formatPrice(price.amount, price.currency)}
        </span>{' '}
        {BASIS_LABEL[price.pricingBasis]}
        {price.originalAmount !== null && (
          <>
            {' '}
            <s className="text-slate-500">{formatPrice(price.originalAmount, price.currency)}</s>
          </>
        )}
        {details.length > 0 && (
          <span className="block text-xs text-slate-500">{details.join(' · ')}</span>
        )}
      </td>
    </tr>
  );
}

function ageRange({ childAgeFrom, childAgeTo }: RoomPrice): string {
  if (childAgeTo === null) return childAgeFrom === null ? '' : ` od ${childAgeFrom} god.`;
  return childAgeFrom === null
    ? ` do ${childAgeTo} god.`
    : ` od ${childAgeFrom} do ${childAgeTo} god.`;
}

type HeadingLevel = 'h2' | 'h4';

function Surcharges({
  heading,
  surcharges,
}: {
  heading: HeadingLevel;
  surcharges: Surcharge[];
}) {
  return (
    <>
      <TextList
        heading={heading}
        title="Obavezne doplate"
        items={surcharges.filter((s) => s.kind === 'MANDATORY').map(surchargeText)}
      />
      <TextList
        heading={heading}
        title="Opcione doplate"
        items={surcharges.filter((s) => s.kind === 'OPTIONAL').map(surchargeText)}
      />
    </>
  );
}

function TextList({
  heading: Heading,
  title,
  items,
}: {
  heading: HeadingLevel;
  title: string;
  items: string[];
}) {
  if (items.length === 0) return null;
  return (
    <section>
      <Heading className="font-semibold text-slate-900 mb-1">{title}</Heading>
      <ul className="list-disc pl-5">
        {items.map((item, i) => (
          <li key={i}>{item}</li>
        ))}
      </ul>
    </section>
  );
}

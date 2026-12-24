import CompareLink from '@/components/CompareLink';
import { NOTICE } from '@/components/OfferDetails';
import PriceNotes from '@/components/PriceNotes';
import SiteLink from '@/components/SiteLink';
import Stars from '@/components/Stars';
import UnknownSurcharges from '@/components/UnknownSurcharges';
import { offerName } from '@/lib/names';
import { type Party, partyText } from '@/lib/party';
import type { ComparedDeparture, ComparedItem, ComparedOffer, Surcharge } from '@/lib/types';
import {
  BOARD_LABEL,
  LAST_PRICE_LABEL,
  STATE_LABEL,
  TRANSPORT_LABEL,
  formatDate,
  formatPrice,
  offerHref,
  plural,
  relativeTime,
  surchargeText,
} from '@/lib/utils';

type Shown = ComparedOffer & { departure: ComparedDeparture };

/** Svaki red važi za sve ponude. Ono što agencija ne navodi piše da nije navedeno. */
const ROWS: [string, (offer: Shown) => React.ReactNode][] = [
  ['Ukupna cena', TotalPrice],
  [
    'Cena po osobi',
    ({ departure: { estimate } }) =>
      estimate ? formatPrice(estimate.perPersonAmount, estimate.currency) : '–',
  ],
  ['Termin', ({ departure }) => termOf(departure)],
  [
    'Broj noćenja',
    ({ departure: { nights } }) =>
      `${nights} ${plural(nights, 'noćenje', 'noćenja', 'noćenja')}`,
  ],
  ['Usluga', ({ departure }) => BOARD_LABEL[departure.boardType] || 'Nije navedena'],
  ['Prevoz', ({ departure }) => transportOf(departure)],
  ['Soba', ({ departure }) => roomsOf(departure) || '–'],
  ['Obavezne doplate', (offer) => <Surcharges of={offer} kind="MANDATORY" />],
  ['Opcione doplate', (offer) => <Surcharges of={offer} kind="OPTIONAL" />],
];

const CELL = 'py-3 pr-4 text-left align-top font-normal';

export default function Comparison({
  items,
  party,
  surchargesInPrices,
}: {
  items: ComparedItem[];
  party: Party;
  surchargesInPrices: boolean;
}) {
  const { adults } = party;
  const shown = items.flatMap(({ offer }) => (offer && isShown(offer) ? [offer] : []));
  const different = differences(shown);

  return (
    <>
      <p className="text-sm text-slate-600 mb-4">
        Procena za {partyText(adults, party.children)}
        {surchargesInPrices ? ', sa obaveznim doplatama koje agencija navodi' : ', bez doplata'}.
        Konačnu cenu potvrđuje agencija.
        {shown.length > 1 && (
          <span className="block">
            {different.length > 0
              ? `Razlikuje se: ${different.join(', ')}.`
              : 'Isti su termin, usluga i prevoz.'}
          </span>
        )}
      </p>
      <div className="overflow-x-auto">
        <table className="w-full text-sm text-slate-600">
          <thead>
            <tr>
              <th scope="col" className={CELL}>
                <span className="sr-only">Podatak</span>
              </th>
              {items.map((item) => (
                <th key={idOf(item)} scope="col" className={`${CELL} min-w-48`}>
                  <Heading item={item} adults={adults} />
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {ROWS.map(([label, Value]) => (
              <Row key={label} label={label} items={items}>
                {(offer) => (isShown(offer) ? Value(offer) : '–')}
              </Row>
            ))}
            <Row label="Agencija" items={items}>
              {({ agency }) => agency.name}
            </Row>
            <Row label="Ažurirano" items={items}>
              {({ lastSeenAt }) => relativeTime(lastSeenAt)}
            </Row>
            <Row label="Kupovina" items={items}>
              {(offer) =>
                isShown(offer) && offer.departure.state !== 'EXPIRED' ? (
                  <SiteLink
                    url={offer.url}
                    departureId={offer.departure.departureId}
                    label={`Na sajt: ${offer.agency.name}, ${offerName(offer)}`}
                    primary
                  />
                ) : (
                  '–'
                )
              }
            </Row>
          </tbody>
        </table>
      </div>
    </>
  );
}

function Row({
  label,
  items,
  children,
}: {
  label: string;
  items: ComparedItem[];
  children: (offer: ComparedOffer) => React.ReactNode;
}) {
  return (
    <tr className="border-t border-slate-100">
      <th scope="row" className={`${CELL} text-slate-500`}>
        {label}
      </th>
      {items.map((item) => (
        <td key={idOf(item)} className={CELL}>
          {item.offer ? children(item.offer) : '–'}
        </td>
      ))}
    </tr>
  );
}

function Heading({ item, adults }: { item: ComparedItem; adults: number }) {
  const { offer } = item;
  const name = offer ? offerName(offer) : `Ponuda ${item.offerId}`;
  return (
    <div className="space-y-1">
      <p className="font-semibold text-slate-900">
        {offer ? (
          <CompareLink href={detailsOf(offer, adults)} className="inline-block py-0.5">
            {name}
          </CompareLink>
        ) : (
          name
        )}
        <Stars count={offer?.accommodation?.stars} />
      </p>
      {offer?.destination && <p className="text-xs">{offer.destination.nameSr}</p>}
      {statusOf(offer) && <p className="text-xs font-medium">{statusOf(offer)}</p>}
      <CompareLink
        href="/poredi"
        without={idOf(item)}
        aria-label={`Ukloni iz poređenja: ${name}`}
        className="inline-block py-1 text-xs text-blue-600 font-medium"
      >
        Ukloni
      </CompareLink>
    </div>
  );
}

function TotalPrice({ departure: { estimate, state } }: Shown) {
  if (!estimate) return 'Nema cene za traženi sastav putnika';
  return (
    <>
      {LAST_PRICE_LABEL[state] && (
        <span className="block text-xs font-medium">{LAST_PRICE_LABEL[state]}</span>
      )}
      <span className="text-lg font-bold text-slate-900">
        {formatPrice(estimate.totalAmount, estimate.currency)}
      </span>
      <UnknownSurcharges price={estimate} />
      <PriceNotes price={estimate} />
    </>
  );
}

function Surcharges({ of: offer, kind }: { of: Shown; kind: Surcharge['kind'] }) {
  const all = [...offer.surcharges, ...offer.departure.surcharges].filter((s) => s.kind === kind);
  // Ne "nema": agencija možda samo ne navodi.
  if (all.length === 0) return 'Nisu navedene';
  return (
    <ul>
      {all.map((surcharge, i) => (
        <li key={i}>{surchargeText(surcharge)}</li>
      ))}
    </ul>
  );
}

const isShown = (offer: ComparedOffer): offer is Shown => offer.departure !== null;

/** Oznaka iz adrese, a ne termin koji je prikazan: po njoj se ponuda uklanja iz izbora. */
const idOf = ({ offerId, departureId }: ComparedItem) =>
  departureId === null ? String(offerId) : `${offerId}-${departureId}`;

function detailsOf(offer: ComparedOffer, adults: number): string {
  const { departure, offerId, slug } = offer;
  return departure
    ? offerHref({ offerId, slug, departure }, adults)
    : `/ponuda/${offerId}?adults=${adults}`;
}

function statusOf(offer: ComparedOffer | null): string | null {
  if (!offer) return 'Ove ponude više nema';
  if (offer.departure) return STATE_LABEL[offer.departure.state];
  if (offer.state === 'GONE' || offer.state === 'STALE') return NOTICE[offer.state]?.[0] ?? null;
  return 'Izabranog termina više nema u ponudi';
}

const termOf = ({ startDate, endDate }: ComparedDeparture) =>
  `${formatDate(startDate)} – ${formatDate(endDate)}`;

function transportOf(departure: ComparedDeparture): string {
  if (!departure.transportIncluded) return 'Nije u ceni';
  const place = departure.departurePlaceRaw;
  return `${TRANSPORT_LABEL[departure.transportType]}${place ? `, polazak: ${place}` : ''}`;
}

const roomsOf = ({ estimate }: ComparedDeparture) =>
  (estimate?.rooms ?? [])
    .map(({ count, roomName, roomCode }) => `${count} × ${roomName ?? roomCode}`)
    .join(', ');

/** Cene se porede pošteno samo na istoj osnovi, pa sve što nije isto mora da piše. */
function differences(offers: Shown[]): string[] {
  const aspects: [string, (departure: ComparedDeparture) => unknown][] = [
    ['termin', termOf],
    ['usluga', (d) => d.boardType],
    ['prevoz', (d) => d.transportIncluded && d.transportType],
    ['obavezne doplate', (d) => d.estimate && d.estimate.unknownSurcharges.length > 0],
    ['valuta', (d) => d.estimate?.currency],
  ];
  return aspects
    .filter(([, of]) => {
      const known = offers.map(({ departure }) => of(departure)).filter((v) => v !== undefined);
      return new Set(known).size > 1;
    })
    .map(([label]) => label);
}

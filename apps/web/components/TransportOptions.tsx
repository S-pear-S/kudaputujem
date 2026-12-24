import SiteLink from '@/components/SiteLink';
import UnknownSurcharges from '@/components/UnknownSurcharges';
import type { TransportOption } from '@/lib/types';
import { TRANSPORT_ICON, formatDate, formatPrice } from '@/lib/utils';

/** Prevoz drugih agencija uz smeštaj bez prevoza; svaki deo se kupuje posebno, pa nema zbira. */
export default function TransportOptions({
  options,
  heading: Heading,
}: {
  options: TransportOption[];
  heading: 'h3' | 'h4';
}) {
  return (
    <>
      <Heading className="text-xs font-medium text-slate-500 mb-2">
        Prevoz drugih agencija (kupuje se posebno)
      </Heading>
      <ul className="space-y-2">
        {options.map((option) => (
          <TransportRow key={option.offerId} option={option} />
        ))}
      </ul>
    </>
  );
}

function TransportRow({ option }: { option: TransportOption }) {
  const { agency, departure, price } = option;
  return (
    <li className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-sm text-slate-600">
      <span>
        <span aria-hidden="true">{TRANSPORT_ICON[departure.transportType]}</span> {agency.name}
        <span className="text-slate-500"> · </span>
        polazak {formatDate(departure.startDate)}
        {departure.departurePlaceRaw && `, ${departure.departurePlaceRaw}`}
      </span>
      <span className="flex items-center gap-3">
        <span className="font-medium text-slate-900">
          {price ? (
            <>
              {formatPrice(price.totalAmount, price.currency)}
              <UnknownSurcharges price={price} />
            </>
          ) : (
            'cena na upit'
          )}
        </span>
        <SiteLink
          url={option.url}
          departureId={departure.departureId}
          label={`Na sajt: ${agency.name}, prevoz`}
        />
      </span>
    </li>
  );
}

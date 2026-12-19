import { Clock, ExternalLink, Star } from 'lucide-react';
import type { OfferCard as OfferCardType, TransportMode, TransportOption } from '@/lib/types';
import {
  BOARD_LABEL,
  TRANSPORT_ICON,
  TRANSPORT_LABEL,
  formatDate,
  formatPrice,
  plural,
  relativeTime,
  safeUrl,
} from '@/lib/utils';

interface Props {
  offer: OfferCardType;
  transportMode: TransportMode;
}

/** Jedan red je jedna ponuda jedne agencije (docs/decisions/0005). Kupuje se na sajtu agencije. */
export default function OfferCard({ offer, transportMode }: Props) {
  const { accommodation, destination, departure, price, agency } = offer;
  const board = BOARD_LABEL[departure.boardType];

  return (
    <article className="bg-white rounded-xl border border-slate-200 overflow-hidden hover:shadow-md transition-shadow p-4">
      <div className="flex flex-col sm:flex-row sm:justify-between gap-4">
        {/* Smeštaj, termin, agencija */}
        <div className="min-w-0 space-y-2">
          <div>
            {destination && (
              <p className="text-xs text-blue-600 font-medium mb-0.5">{destination.nameSr}</p>
            )}
            <div className="flex items-center gap-2">
              <h2 className="font-semibold text-slate-900 leading-snug">
                {accommodation?.name ?? offer.title}
              </h2>
              {accommodation?.stars != null && (
                <span className="flex items-center gap-0.5 text-amber-400 shrink-0">
                  <Star size={13} fill="currentColor" />
                  <span className="text-xs font-medium text-slate-600">{accommodation.stars}</span>
                </span>
              )}
            </div>
          </div>

          <p className="text-sm text-slate-600">
            {formatDate(departure.startDate)} – {formatDate(departure.endDate)}
            <span className="text-slate-400"> · </span>
            {departure.nights} {plural(departure.nights, 'noćenje', 'noćenja', 'noćenja')}
          </p>

          <p className="text-sm text-slate-600">
            {offer.transportIncluded ? (
              <>
                {TRANSPORT_ICON[departure.transportType]} {TRANSPORT_LABEL[departure.transportType]}
                {departure.departurePlaceRaw && `, polazak: ${departure.departurePlaceRaw}`}
              </>
            ) : (
              'Prevoz nije u ceni'
            )}
            {board && (
              <>
                <span className="text-slate-400"> · </span>
                {board}
              </>
            )}
          </p>

          <p className="text-xs text-slate-500 flex flex-wrap items-center gap-x-3 gap-y-1">
            <span>Agencija: {agency.name}</span>
            <span className="flex items-center gap-1 text-slate-400">
              <Clock size={11} />
              Ažurirano {relativeTime(offer.lastSeenAt)}
            </span>
          </p>
        </div>

        {/* Cena i link */}
        <div className="sm:text-right sm:max-w-60 shrink-0 space-y-1">
          <p className="text-xl font-bold text-slate-900">
            {formatPrice(price.totalAmount, price.currency)}
            {price.hasMandatorySurcharges && (
              <span className="ml-1 text-sm font-medium text-slate-500">+ doplate</span>
            )}
          </p>
          <p className="text-sm text-slate-600">
            {formatPrice(price.perPersonAmount, price.currency)} po osobi
          </p>
          <p className="text-xs text-slate-400">
            Procena za {price.adults} {price.adults === 1 ? 'odraslog' : 'odraslih'}, konačnu cenu
            potvrđuje agencija
          </p>
          <div className="pt-2">
            <SiteLink url={offer.url} label={`Na sajt: ${agency.name}`} primary />
          </div>
        </div>
      </div>

      {transportMode === 'AGENCY' && !offer.transportIncluded && (
        <div className="mt-4 pt-3 border-t border-slate-100">
          {offer.transportOptions.length > 0 ? (
            <>
              <h3 className="text-xs font-medium text-slate-500 mb-2">
                Prevoz drugih agencija (kupuje se posebno)
              </h3>
              <ul className="space-y-2">
                {offer.transportOptions.map((option) => (
                  <TransportRow key={option.offerId} option={option} />
                ))}
              </ul>
            </>
          ) : (
            <p className="text-sm text-slate-500">Prevoz nije u ponudi, putujete samostalno</p>
          )}
        </div>
      )}
    </article>
  );
}

function TransportRow({ option }: { option: TransportOption }) {
  const { agency, departure, price } = option;
  return (
    <li className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-sm text-slate-600">
      <span>
        {TRANSPORT_ICON[departure.transportType]} {agency.name}
        <span className="text-slate-400"> · </span>
        polazak {formatDate(departure.startDate)}
        {departure.departurePlaceRaw && `, ${departure.departurePlaceRaw}`}
      </span>
      <span className="flex items-center gap-3">
        <span className="font-medium text-slate-900">
          {price ? (
            <>
              {formatPrice(price.totalAmount, price.currency)}
              {price.hasMandatorySurcharges && ' + doplate'}
            </>
          ) : (
            'cena na upit'
          )}
        </span>
        <SiteLink url={option.url} label={`Na sajt: ${agency.name}, prevoz`} />
      </span>
    </li>
  );
}

function SiteLink({ url, label, primary }: { url: string; label: string; primary?: boolean }) {
  const href = safeUrl(url);
  if (href === null) return null;
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={label}
      className={
        primary
          ? 'inline-flex items-center gap-1.5 bg-blue-600 hover:bg-blue-700 text-white text-sm font-semibold px-4 py-2.5 rounded-lg transition-colors whitespace-nowrap'
          : 'inline-flex items-center gap-1 text-blue-600 hover:text-blue-700 font-medium whitespace-nowrap'
      }
    >
      Na sajt
      <ExternalLink size={14} />
    </a>
  );
}

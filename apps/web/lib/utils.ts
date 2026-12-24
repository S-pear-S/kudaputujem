import { format, parseISO } from 'date-fns';
import { srLatn } from 'date-fns/locale';
import { offerPath } from './seo';
import type { BoardType, DepartureState, RoomPrice, Surcharge, TransportType } from './types';

/** Razmaci su neprelomivi, da se datum na telefonu ne podeli u dva reda. */
export function formatDate(iso: string): string {
  return format(parseISO(iso), 'd.\u00a0MMM\u00a0yyyy.', { locale: srLatn });
}

export function formatDateShort(iso: string): string {
  return format(parseISO(iso), 'd.M.', { locale: srLatn });
}

// Iznos iz API-ja je string. U broj se pretvara samo ovde, za prikaz, nikad za računanje.
// Decimale se vide kad postoje: 333.33 ne sme da izgleda kao 333.
export function formatPrice(amount: string, currency: string): string {
  const digits = /\.0*[1-9]/.test(amount) ? 2 : 0;
  return new Intl.NumberFormat('sr-Latn-RS', {
    style: 'currency',
    currency,
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(Number(amount));
}

export function formatPriceRsd(rsd: number): string {
  return new Intl.NumberFormat('sr-RS', {
    style: 'currency',
    currency: 'RSD',
    maximumFractionDigits: 0,
  }).format(rsd);
}

export const BOARD_LABEL: Record<BoardType, string> = {
  RO: 'Bez ishrane',
  BB: 'Noćenje s doručkom',
  HB: 'Polupansion',
  FB: 'Pun pansion',
  AI: 'All inclusive',
  UAI: 'Ultra all inclusive',
  NONE: '',
};

/** Oznaka termina koji više ne može da se kupi. */
export const STATE_LABEL: Record<DepartureState, string | null> = {
  ACTIVE: null,
  EXPIRED: 'Isteklo',
  SOLD_OUT: 'Popunjena',
};

export const LAST_PRICE_LABEL: Record<DepartureState, string | null> = {
  ACTIVE: null,
  EXPIRED: 'Poslednja cena pre isteka',
  SOLD_OUT: 'Poslednja cena pre popunjavanja',
};

export const SLOT_LABEL: Record<RoomPrice['slot'], string> = {
  ADULT: 'Odrasli',
  CHILD: 'Dete',
  INFANT: 'Beba',
  EXTRA_BED: 'Pomoćni ležaj',
  UNIT: 'Cela jedinica',
  SINGLE_SUPPLEMENT: 'Doplata za jednokrevetno korišćenje',
};

export const BASIS_LABEL: Record<RoomPrice['pricingBasis'], string> = {
  PER_PERSON_PER_STAY: 'po osobi za boravak',
  PER_PERSON_PER_NIGHT: 'po osobi za noć',
  PER_UNIT_PER_STAY: 'po jedinici za boravak',
  PER_UNIT_PER_NIGHT: 'po jedinici za noć',
};

export const SURCHARGE_UNIT_LABEL: Record<Surcharge['unit'], string> = {
  PER_PERSON: 'po osobi',
  PER_PERSON_PER_NIGHT: 'po osobi za noć',
  PER_UNIT: 'po jedinici',
  PER_UNIT_PER_NIGHT: 'po jedinici za noć',
  PER_BOOKING: 'po rezervaciji',
};

export const TRANSPORT_LABEL: Record<TransportType, string> = {
  BUS: 'Autobus',
  PLANE: 'Avion',
  TRAIN: 'Voz',
  FERRY: 'Brod',
  MINIVAN: 'Kombi',
  OWN: 'Sopstveni prevoz',
  NONE: '',
};

export const TRANSPORT_ICON: Record<TransportType, string> = {
  BUS: '🚌',
  PLANE: '✈️',
  TRAIN: '🚂',
  FERRY: '⛴️',
  MINIVAN: '🚐',
  OWN: '🚗',
  NONE: '',
};

/** Doplata bez iznosa se piše bez iznosa: nepoznato nije nula. */
export function surchargeText({ name, amount, currency, unit, payable }: Surcharge): string {
  const price =
    amount === null
      ? 'iznos nije naveden'
      : `${currency ? formatPrice(amount, currency) : amount} ${SURCHARGE_UNIT_LABEL[unit]}`;
  return `${name}: ${price}${payable === 'ON_SITE' ? ', plaća se na licu mesta' : ''}`;
}

/** Vrednost parametra iz adrese. Neispravna je kao da je nema. */
export function matching(
  value: string | string[] | undefined,
  pattern: RegExp,
): string | undefined {
  return typeof value === 'string' && pattern.test(value) ? value : undefined;
}

/** Srpska množina: 1 ponuda, 2 ponude, 5 ponuda, 21 ponuda. */
export function plural(n: number, one: string, few: string, many: string): string {
  const lastTwo = n % 100;
  const last = n % 10;
  if (last === 1 && lastTwo !== 11) return one;
  if (last >= 2 && last <= 4 && (lastTwo < 12 || lastTwo > 14)) return few;
  return many;
}

/** Link dolazi sa tuđeg sajta, pa se prihvata samo http(s), npr. nikad `javascript:`. */
export function safeUrl(url: string): string | null {
  return /^https?:\/\//i.test(url) ? url : null;
}

export function starsLabel(stars: number | null): string {
  if (!stars) return '';
  return '★'.repeat(Math.floor(stars));
}

export function relativeTime(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime();
  const hours = Math.floor(diff / 3_600_000);
  if (hours < 1) return 'pre manje od sata';
  if (hours < 24) return `pre ${hours}h`;
  const days = Math.floor(hours / 24);
  return `pre ${days} ${plural(days, 'dan', 'dana', 'dana')}`;
}

/** Naša stranica detalja. Ponudu određuje broj, ime je za čitanje. Termin ide kao
 * parametar, da bude označen, a ne kao sidro, da strana počne od vrha. */
export function offerHref(
  offer: { offerId: number; slug: string; departure: { departureId: number } },
  adults: number,
): string {
  return `${offerPath(offer)}?adults=${adults}&departureId=${offer.departure.departureId}`;
}

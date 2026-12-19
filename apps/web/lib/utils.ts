import { format, parseISO } from 'date-fns';
import { srLatn } from 'date-fns/locale';
import type { BoardType, TransportType } from './types';

export function formatDate(iso: string): string {
  return format(parseISO(iso), 'd. MMM yyyy.', { locale: srLatn });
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
  return `pre ${days} dan${days === 1 ? '' : 'a'}`;
}

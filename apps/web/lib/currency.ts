import type { DisplayCurrency, ExchangeRate } from './types';
import { formatDate } from './utils';

// Valuta prikaza stoji u adresi (`currency=RSD`), a ne u localStorage: strane pravi server, koji
// localStorage ne vidi, pa bi prvo stigle cene u evrima, a link poslat drugome ne bi nosio izbor.
// Kolačić ne koristimo (ADR 0006, tačka 31). Evro je podrazumevan i ne piše se u adresi.

export const CURRENCIES: DisplayCurrency[] = ['EUR', 'RSD'];

export function currencyOf(value: string | string[] | null | undefined): DisplayCurrency {
  return value === 'RSD' ? 'RSD' : 'EUR';
}

/** Valuta za zahtev ka API-ju: samo dinari se navode, a bez njih API daje evre. */
export function requestedCurrency(value: string | string[] | null | undefined): 'RSD' | undefined {
  return currencyOf(value) === 'RSD' ? 'RSD' : undefined;
}

/** Isti put i parametri, u drugoj valuti. Granice cene važe u jednoj valuti, pa se brišu. */
export function inCurrency(path: string, search: URLSearchParams, currency: DisplayCurrency): string {
  const query = new URLSearchParams(search);
  query.delete('priceMin');
  query.delete('priceMax');
  query.delete('page');
  if (currency === 'EUR') query.delete('currency');
  else query.set('currency', currency);
  const all = query.toString();
  return all ? `${path}?${all}` : path;
}

/** Dodaje izabranu valutu na link koji inače ne nosi parametre trenutne strane. */
export function keepCurrency(href: string, search: URLSearchParams): string {
  const currency = currencyOf(search.get('currency'));
  if (currency === 'EUR') return href;
  const [path, query] = href.split('?');
  const result = new URLSearchParams(query);
  result.set('currency', currency);
  return `${path}?${result.toString()}`;
}

function formatRate(rsd: string): string {
  return new Intl.NumberFormat('sr-Latn-RS', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 4,
  }).format(Number(rsd));
}

/** Napomena uz cene. Mora da kaže tačan izvor kursa: okvirni iz podešavanja ili kursna lista NBS. */
export function rateNote(rate: ExchangeRate): string {
  const pair = `1 EUR = ${formatRate(rate.eurRsd)} RSD`;
  if (rate.source === 'NBS') {
    return `Preračunato po srednjem kursu Narodne banke Srbije na dan ${formatDate(rate.published)}: ${pair}.`;
  }
  // Rezervni kurs je broj iz podešavanja, ne kurs nekog dana, pa bez datuma.
  return `Preračunato po okvirnom kursu ${pair} (nije dnevni kurs NBS).`;
}

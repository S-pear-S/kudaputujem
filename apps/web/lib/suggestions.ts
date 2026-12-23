import { FILTER_KEYS, resultsHref } from './refinements';
import type { SearchParams, Suggestion } from './types';
import { plural } from './utils';

// Predlozi uz prazan rezultat (ADR 0006 tačka 35). API daje šta predlog menja i broj ponuda, a
// ovde se od toga pravi tekst i link. Link je tražena pretraga sa tom jednom izmenom, pa je broj
// jednak broju na stranici na koju vodi (apps/api/tests/test_search_suggestions.py, `_opened`).

const MONTHS = [
  'januara',
  'februara',
  'marta',
  'aprila',
  'maja',
  'juna',
  'jula',
  'avgusta',
  'septembra',
  'oktobra',
  'novembra',
  'decembra',
];

/** "2097-07-07" u "7. jula"; `withMonth: false` daje samo "7.". */
function day(iso: string, withMonth = true): string {
  const [, month, date] = iso.split('-').map(Number);
  return withMonth ? `${date}. ${MONTHS[month - 1]}` : `${date}.`;
}

function departure(from: string | null, to: string | null): string {
  if (from && to) {
    const sameMonth = from.slice(0, 7) === to.slice(0, 7);
    return `Polazak od ${day(from, !sameMonth)} do ${day(to)}`;
  }
  if (from) return `Polazak od ${day(from)}`;
  return `Polazak do ${day(to ?? '')}`;
}

function label(params: SearchParams, s: Suggestion): string {
  switch (s.kind) {
    case 'DATES':
      return departure(s.dateFrom ?? null, s.dateTo ?? null);
    case 'AREA':
      return s.destination?.nameSr ?? '';
    case 'TRANSPORT':
      if (params.transportType && !s.transportType && s.transportMode === 'AGENCY') {
        return 'Bilo koji prevoz';
      }
      return s.transportMode === 'OWN' ? 'Samostalan prevoz' : 'Prevoz od agencije';
    case 'NO_FILTERS':
      return 'Bez filtera';
  }
}

export function suggestionText(params: SearchParams, s: Suggestion): string {
  return `${label(params, s)}: ${s.offers} ${plural(s.offers, 'ponuda', 'ponude', 'ponuda')}`;
}

/** Ostalo iz adrese ostaje (sastav, valuta, izbor za poređenje), a prikaz kreće od prve strane. */
export function suggestionHref(params: SearchParams, s: Suggestion): string {
  switch (s.kind) {
    case 'DATES':
      // Opseg je već proširen, pa "+/- 1 dan" ne sme da ga proširi još jednom.
      return resultsHref(params, {
        dateFrom: s.dateFrom ?? null,
        dateTo: s.dateTo ?? null,
        flexibleDates: null,
      });
    case 'AREA':
      return resultsHref(params, { destinationSlug: s.destination?.slug, destinationId: null });
    case 'TRANSPORT':
      return resultsHref(params, {
        transportMode: s.transportMode,
        transportType: s.transportType ?? null,
      });
    case 'NO_FILTERS':
      return resultsHref(params, Object.fromEntries(FILTER_KEYS.map((key) => [key, null])));
  }
}

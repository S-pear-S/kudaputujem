'use client';

import { Search } from 'lucide-react';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import type { SearchParams, SortBy, TransportMode } from '@/lib/types';
import DestinationInput, { type DestinationValue } from './DestinationInput';
import PaxSelector from './PaxSelector';

// Deca, broj soba i broj noćenja dolaze u M2: API v1 ih ne prima.

const TRANSPORT_OPTIONS: { value: TransportMode; label: string }[] = [
  { value: 'AGENCY', label: 'Prevoz od agencije' },
  { value: 'OWN', label: 'Samostalno' },
];

const SORT_OPTIONS: { value: SortBy; label: string }[] = [
  { value: 'PRICE', label: 'Cena' },
  { value: 'DATE', label: 'Datum polaska' },
  { value: 'NIGHTS', label: 'Broj noćenja' },
  { value: 'UPDATED', label: 'Najsvežije' },
];

const MAX_ADULTS = 8;

/** Vrednosti dolaze iz adrese stranice, pa mogu da budu bilo šta. */
function oneOf<T extends string>(
  options: { value: T }[],
  value: string | undefined,
  fallback: T,
): T {
  return options.find((o) => o.value === value)?.value ?? fallback;
}

function adultsOf(value: string | undefined): number {
  const n = Number(value);
  return Number.isInteger(n) && n >= 1 && n <= MAX_ADULTS ? n : 2;
}

interface Props {
  apiBaseUrl: string;
  defaults?: SearchParams;
  /** Ime za `defaults.destinationSlug`. */
  destinationName?: string;
}

export default function SearchForm({ apiBaseUrl, defaults = {}, destinationName = '' }: Props) {
  const router = useRouter();
  const [destination, setDestination] = useState<DestinationValue>({
    text: destinationName,
    slug: defaults.destinationSlug || null,
  });
  const [destinationError, setDestinationError] = useState(false);
  const [dateFrom, setDateFrom] = useState(defaults.dateFrom ?? '');
  const [dateTo, setDateTo] = useState(defaults.dateTo ?? '');
  const [adults, setAdults] = useState(adultsOf(defaults.adults));
  const [transportMode, setTransportMode] = useState(
    oneOf(TRANSPORT_OPTIONS, defaults.transportMode, 'AGENCY'),
  );
  const [sortBy, setSortBy] = useState(oneOf(SORT_OPTIONS, defaults.sortBy, 'PRICE'));

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (destination.slug === null && destination.text.trim() !== '') {
      // Inače bi pretraga prošla kroz sve destinacije kao da ništa nije upisano.
      setDestinationError(true);
      return;
    }
    const params = new URLSearchParams();
    if (destination.slug) params.set('destinationSlug', destination.slug);
    if (dateFrom) params.set('dateFrom', dateFrom);
    if (dateTo) params.set('dateTo', dateTo);
    params.set('adults', String(adults));
    params.set('transportMode', transportMode);
    params.set('sortBy', sortBy);
    router.push(`/pretraga?${params.toString()}`);
  }

  return (
    <form
      onSubmit={handleSubmit}
      className="bg-white rounded-2xl shadow-lg border border-slate-100 p-5 space-y-4"
    >
      {/* Red 1: destinacija */}
      <div>
        <DestinationInput
          apiBaseUrl={apiBaseUrl}
          value={destination}
          onChange={(v) => {
            setDestination(v);
            setDestinationError(false);
          }}
        />
        {destinationError && (
          <p role="alert" className="mt-1 text-xs text-red-600">
            Izaberite destinaciju sa liste ili obrišite polje.
          </p>
        )}
      </div>

      {/* Red 2: datumi */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label className="block text-xs font-medium text-slate-500 mb-1">Od</label>
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            className="w-full px-3 py-2.5 border border-slate-300 rounded-lg text-sm text-slate-900 focus:outline-none focus:border-blue-500"
          />
        </div>
        <div>
          <label className="block text-xs font-medium text-slate-500 mb-1">Do</label>
          <input
            type="date"
            value={dateTo}
            min={dateFrom}
            onChange={(e) => setDateTo(e.target.value)}
            className="w-full px-3 py-2.5 border border-slate-300 rounded-lg text-sm text-slate-900 focus:outline-none focus:border-blue-500"
          />
        </div>
      </div>

      {/* Red 3: putnici, prevoz i sortiranje */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div>
          <label className="block text-xs font-medium text-slate-500 mb-1">Putnici</label>
          <PaxSelector value={adults} onChange={setAdults} />
        </div>
        <div>
          <label className="block text-xs font-medium text-slate-500 mb-1">Prevoz</label>
          <select
            value={transportMode}
            onChange={(e) => setTransportMode(e.target.value as TransportMode)}
            className="w-full px-3 py-2.5 border border-slate-300 rounded-lg text-sm text-slate-900 bg-white focus:outline-none focus:border-blue-500"
          >
            {TRANSPORT_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-xs font-medium text-slate-500 mb-1">Sortiraj po</label>
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as SortBy)}
            className="w-full px-3 py-2.5 border border-slate-300 rounded-lg text-sm text-slate-900 bg-white focus:outline-none focus:border-blue-500"
          >
            {SORT_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Dugme */}
      <button
        type="submit"
        className="w-full flex items-center justify-center gap-2 bg-blue-600 hover:bg-blue-700 text-white font-semibold py-3 px-6 rounded-xl transition-colors"
      >
        <Search size={18} />
        Traži
      </button>
    </form>
  );
}

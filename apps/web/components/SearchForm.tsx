'use client';

import { Search } from 'lucide-react';
import { useRouter } from 'next/navigation';
import { useId, useState, useTransition } from 'react';
import { currentIds } from '@/lib/compare';
import { requestedCurrency } from '@/lib/currency';
import { type Party, partyOf, partySearch } from '@/lib/party';
import { TRANSPORT_MODES, oneOf, refinementsOf } from '@/lib/refinements';
import type { SearchParams, TransportMode } from '@/lib/types';
import DestinationInput, { type DestinationValue } from './DestinationInput';
import PaxSelector from './PaxSelector';

// Sortiranje i filteri su na stranici rezultata (components/ResultControls.tsx).

const LABEL = 'block text-xs font-medium text-slate-500 mb-1';

function chosenIn({ destinationSlug, accommodationId }: SearchParams): DestinationValue['chosen'] {
  if (accommodationId) return { accommodationId };
  return destinationSlug ? { destinationSlug } : null;
}

interface Props {
  apiBaseUrl: string;
  defaults?: SearchParams;
  /** Ime mesta ili smeštaja iz `defaults`. */
  destinationName?: string;
}

export default function SearchForm({ apiBaseUrl, defaults = {}, destinationName = '' }: Props) {
  const router = useRouter();
  // Traje dok nova strana ne stigne; za to vreme drugi klik ne šalje isti upit ponovo.
  const [searching, startSearch] = useTransition();
  const id = useId();
  const [destination, setDestination] = useState<DestinationValue>({
    text: destinationName,
    chosen: chosenIn(defaults),
  });
  const [destinationError, setDestinationError] = useState(false);
  const [dateFrom, setDateFrom] = useState(defaults.dateFrom ?? '');
  const [dateTo, setDateTo] = useState(defaults.dateTo ?? '');
  // "+/- 1 dan": polazak i dan ranije ili kasnije (ZADATAK 113). Bez datuma nema šta da pomeri.
  const [flexible, setFlexible] = useState(defaults.flexibleDates === 'true');
  const hasDate = dateFrom !== '' || dateTo !== '';
  // Stara adresa može da nosi i više uzrasta, iako je tip parametra jedan string.
  const [party, setParty] = useState<Party>(() =>
    partyOf(defaults as SearchParams & { childAges?: string | string[] }),
  );
  const [transportMode, setTransportMode] = useState(
    oneOf(TRANSPORT_MODES, defaults.transportMode, 'AGENCY'),
  );

  function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (searching) return;
    if (destination.chosen === null && destination.text.trim() !== '') {
      // Inače bi pretraga prošla kroz sva mesta kao da ništa nije upisano.
      setDestinationError(true);
      e.currentTarget.querySelector<HTMLInputElement>('[role=combobox]')?.focus();
      return;
    }
    // Nova pretraga ne briše sortiranje i filtere izabrane na stranici rezultata.
    const params = new URLSearchParams(refinementsOf({ ...defaults, transportMode }));
    for (const [key, value] of Object.entries(destination.chosen ?? {})) params.set(key, value);
    if (dateFrom) params.set('dateFrom', dateFrom);
    if (dateTo) params.set('dateTo', dateTo);
    if (flexible && hasDate) params.set('flexibleDates', 'true');
    for (const [key, value] of partySearch(party)) params.append(key, value);
    params.set('transportMode', transportMode);
    const ids = currentIds();
    if (ids) params.set('ids', ids);
    // Valuta izabrana u podnožju važi i za novu pretragu, i sa početne strane.
    const currency = requestedCurrency(new URLSearchParams(window.location.search).get('currency'));
    if (currency) params.set('currency', currency);
    startSearch(() => router.push(`/pretraga?${params.toString()}`));
  }

  return (
    <form
      onSubmit={handleSubmit}
      className="bg-white text-slate-900 rounded-2xl shadow-lg border border-slate-100 p-5 space-y-4"
    >
      {/* Red 1: mesto ili smeštaj */}
      <div>
        <DestinationInput
          apiBaseUrl={apiBaseUrl}
          value={destination}
          errorId={destinationError ? `${id}-error` : undefined}
          onChange={(v) => {
            setDestination(v);
            setDestinationError(false);
          }}
        />
        {destinationError && (
          <p id={`${id}-error`} role="alert" className="mt-1 text-xs text-red-600">
            Izaberite mesto ili smeštaj sa liste, ili obrišite polje.
          </p>
        )}
      </div>

      {/* Red 2: datumi */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label htmlFor={`${id}-from`} className={LABEL}>
            Od<span className="sr-only"> datuma polaska</span>
          </label>
          <input
            id={`${id}-from`}
            type="date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            className="w-full px-3 py-2.5 border border-slate-300 rounded-lg text-sm text-slate-900 focus:outline-none focus:border-blue-500 focus:ring-1 focus:ring-blue-500"
          />
        </div>
        <div>
          <label htmlFor={`${id}-to`} className={LABEL}>
            Do<span className="sr-only"> datuma polaska</span>
          </label>
          <input
            id={`${id}-to`}
            type="date"
            value={dateTo}
            min={dateFrom}
            onChange={(e) => setDateTo(e.target.value)}
            className="w-full px-3 py-2.5 border border-slate-300 rounded-lg text-sm text-slate-900 focus:outline-none focus:border-blue-500 focus:ring-1 focus:ring-blue-500"
          />
        </div>
        <label className="sm:col-span-2 flex items-center gap-2 text-sm text-slate-700 has-[:disabled]:text-slate-400">
          <input
            type="checkbox"
            checked={flexible && hasDate}
            disabled={!hasDate}
            onChange={(e) => setFlexible(e.target.checked)}
            aria-describedby={`${id}-flexible`}
            className="h-6 w-6"
          />
          +/- 1 dan
        </label>
        <span id={`${id}-flexible`} className="sr-only">polazak i dan ranije ili kasnije</span>
      </div>

      {/* Red 3: putnici i prevoz */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label id={`${id}-pax-label`} htmlFor={`${id}-pax`} className={LABEL}>
            Putnici
          </label>
          <PaxSelector id={`${id}-pax`} value={party} onChange={setParty} />
        </div>
        <div>
          <label htmlFor={`${id}-transport`} className={LABEL}>
            Prevoz
          </label>
          <select
            id={`${id}-transport`}
            value={transportMode}
            onChange={(e) => setTransportMode(e.target.value as TransportMode)}
            className="w-full px-3 py-2.5 border border-slate-300 rounded-lg text-sm text-slate-900 bg-white focus:outline-none focus:border-blue-500 focus:ring-1 focus:ring-blue-500"
          >
            {TRANSPORT_MODES.map((o) => (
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
        aria-disabled={searching}
        className="w-full flex items-center justify-center gap-2 bg-blue-600 hover:bg-blue-700 text-white font-semibold py-3 px-6 rounded-xl transition-colors"
      >
        <Search size={18} />
        {searching ? 'Tražim…' : 'Traži'}
      </button>
      <span aria-live="polite" className="sr-only">
        {searching && 'Tražim…'}
      </span>
    </form>
  );
}

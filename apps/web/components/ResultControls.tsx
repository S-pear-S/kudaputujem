'use client';

import { useRouter } from 'next/navigation';
import { useState, useTransition } from 'react';
import { currentIds } from '@/lib/compare';
import { currencyOf } from '@/lib/currency';
import {
  BOARD_TYPES,
  FILTER_KEYS,
  SORTS,
  TRANSPORT_MODES,
  TRANSPORT_TYPES,
  oneOf,
  resultsHref,
  sortOf,
} from '@/lib/refinements';
import type { SearchParams } from '@/lib/types';

const TABS = ['Sortiranje', 'Filteri'] as const;
const FIELD =
  'w-full px-3 py-2.5 border border-slate-300 rounded-lg text-sm text-slate-900 bg-white focus:outline-none focus:border-blue-500 focus:ring-1 focus:ring-blue-500';
const LABEL = 'block text-xs font-medium text-slate-500 mb-1';

/** Nova adresa rezultata. Dok strana za nju ne stigne, `loading` je `true` i drugi klik ne šalje
 * još jedan upit. */
interface Controls {
  params: SearchParams;
  loading: boolean;
  go: (href: string) => void;
}

/** Sortiranje i filteri nad rezultatima. Stanje je u adresi, ovde je samo otvorena kartica. */
export default function ResultControls({ params }: { params: SearchParams }) {
  const [tab, setTab] = useState<(typeof TABS)[number]>('Sortiranje');
  const router = useRouter();
  const [loading, startLoading] = useTransition();
  const go = (href: string) => {
    if (!loading) startLoading(() => router.push(href));
  };
  const active = FILTER_KEYS.filter((key) => params[key]).length;

  /** Strelice menjaju karticu, a Tab ide dalje na njen sadržaj. */
  function onKeyDown(e: React.KeyboardEvent) {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    const other = TABS[tab === TABS[0] ? 1 : 0]; // dve kartice, pa je smer svejedno
    setTab(other);
    document.getElementById(`kartica-${other}`)?.focus();
  }

  return (
    <section className="mb-6 border border-slate-200 rounded-xl p-4">
      <div role="tablist" aria-label="Sortiranje i filteri" onKeyDown={onKeyDown} className="flex gap-4 mb-4 border-b border-slate-200">
        {TABS.map((name) => (
          <button
            key={name}
            id={`kartica-${name}`}
            type="button"
            role="tab"
            aria-selected={tab === name}
            aria-controls="kartica-sadrzaj"
            tabIndex={tab === name ? 0 : -1}
            onClick={() => setTab(name)}
            className={`pb-2 text-sm font-medium border-b-2 ${
              tab === name
                ? 'border-blue-600 text-blue-600'
                : 'border-transparent text-slate-500 hover:text-slate-900'
            }`}
          >
            {name}
            {name === 'Filteri' && active > 0 && ` (${active})`}
          </button>
        ))}
      </div>
      <p aria-live="polite" className="text-xs text-slate-500">
        {loading && 'Učitavam…'}
      </p>
      <div id="kartica-sadrzaj" role="tabpanel" aria-labelledby={`kartica-${tab}`}>
        {tab === 'Sortiranje' ? (
          <Sorting params={params} loading={loading} go={go} />
        ) : (
          // Nova adresa znači nova polazna polja, npr. posle "nazad" u pregledaču.
          <Filters key={JSON.stringify(params)} params={params} loading={loading} go={go} />
        )}
      </div>
    </section>
  );
}

function Sorting({ params, loading, go }: Controls) {
  return (
    <label className="block sm:max-w-xs">
      <span className={LABEL}>Sortiraj po</span>
      <select
        value={sortOf(params).value}
        aria-disabled={loading}
        onChange={(e) => {
          const [sortBy, sortDir] = e.target.value.split('-');
          go(resultsHref(params, { sortBy, sortDir, ids: currentIds() }));
        }}
        className={FIELD}
      >
        {SORTS.map((s) => (
          <option key={s.value} value={s.value}>
            {s.label}
          </option>
        ))}
      </select>
    </label>
  );
}

function Filters({ params, loading, go }: Controls) {
  const [mode, setMode] = useState(oneOf(TRANSPORT_MODES, params.transportMode, 'AGENCY'));
  const [error, setError] = useState<string | null>(null);
  const currency = currencyOf(params.currency);

  function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const value = (key: string) => String(form.get(key) ?? '');
    if (isReversed(value('priceMin'), value('priceMax'))) {
      setError('Najniža cena je veća od najviše.');
      return;
    }
    if (isReversed(value('nightsMin'), value('nightsMax'))) {
      setError('Najmanji broj noćenja je veći od najvećeg.');
      return;
    }
    const filters = Object.fromEntries(FILTER_KEYS.map((key) => [key, value(key)]));
    go(resultsHref(params, { ...filters, transportMode: mode, ids: currentIds() }));
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-3">
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <NumberField name="priceMin" label={`Ukupna cena od (${currency})`} min={0} step="0.01" params={params} />
        <NumberField name="priceMax" label={`Ukupna cena do (${currency})`} min={0} step="0.01" params={params} />
        <NumberField name="nightsMin" label="Noćenja od" min={1} max={365} params={params} />
        <NumberField name="nightsMax" label="Noćenja do" min={1} max={365} params={params} />
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <label>
          <span className={LABEL}>Usluga</span>
          <select
            name="boardType"
            defaultValue={oneOf(BOARD_TYPES, params.boardType, '')}
            className={FIELD}
          >
            <option value="">Sve</option>
            <Options of={BOARD_TYPES} />
          </select>
        </label>
        <label>
          <span className={LABEL}>Način prevoza</span>
          <select
            value={mode}
            onChange={(e) => setMode(oneOf(TRANSPORT_MODES, e.target.value, 'AGENCY'))}
            className={FIELD}
          >
            <Options of={TRANSPORT_MODES} />
          </select>
        </label>
        {/* Uz samostalan prevoz nema vrste, pa je nema ni u adresi. */}
        {mode === 'AGENCY' && (
          <label>
            <span className={LABEL}>Vrsta prevoza</span>
            <select
              name="transportType"
              defaultValue={oneOf(TRANSPORT_TYPES, params.transportType, '')}
              className={FIELD}
            >
              <option value="">Sve</option>
              <Options of={TRANSPORT_TYPES} />
            </select>
          </label>
        )}
      </div>
      <p className="text-xs text-slate-500">
        Cena je za sve putnike zajedno. Cene u drugim valutama se porede po kursu.
      </p>
      {error && (
        <p role="alert" className="text-xs text-red-600">
          {error}
        </p>
      )}
      <div className="flex items-center gap-4">
        <button
          type="submit"
          aria-disabled={loading}
          className="bg-blue-600 hover:bg-blue-700 text-white text-sm font-semibold px-4 py-2.5 rounded-lg transition-colors"
        >
          Primeni filtere
        </button>
        {FILTER_KEYS.some((key) => params[key]) && (
          <button
            type="button"
            aria-disabled={loading}
            onClick={() =>
              go(
                resultsHref(params, {
                  ...Object.fromEntries(FILTER_KEYS.map((key) => [key, null])),
                  ids: currentIds(),
                }),
              )
            }
            className="py-1 text-sm text-blue-600 font-medium"
          >
            Ukloni filtere
          </button>
        )}
      </div>
    </form>
  );
}

const isReversed = (low: string, high: string) =>
  low !== '' && high !== '' && Number(low) > Number(high);

function Options({ of: options }: { of: { value: string; label: string }[] }) {
  return options.map((o) => (
    <option key={o.value} value={o.value}>
      {o.label}
    </option>
  ));
}

function NumberField({
  name,
  label,
  params,
  ...limits
}: {
  name: (typeof FILTER_KEYS)[number];
  label: string;
  params: SearchParams;
  min: number;
  max?: number;
  step?: string;
}) {
  return (
    <label>
      <span className={LABEL}>{label}</span>
      <input type="number" name={name} defaultValue={params[name]} {...limits} className={FIELD} />
    </label>
  );
}

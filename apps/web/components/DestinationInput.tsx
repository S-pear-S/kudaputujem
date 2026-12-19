'use client';

import { useEffect, useId, useState } from 'react';
import type { DestinationSuggestion, DestinationsResponse } from '@/lib/types';

const KIND_LABEL: Record<string, string> = {
  COUNTRY: 'država',
  REGION: 'regija',
  CITY: 'grad',
  RESORT: 'mesto',
  ISLAND: 'ostrvo',
};

const MIN_CHARS = 2;
const DEBOUNCE_MS = 250;

export interface DestinationValue {
  text: string;
  /** `null` dok korisnik ne izabere predlog: po slobodnom tekstu se ne pretražuje. */
  slug: string | null;
}

interface Props {
  apiBaseUrl: string;
  value: DestinationValue;
  onChange: (v: DestinationValue) => void;
}

export default function DestinationInput({ apiBaseUrl, value, onChange }: Props) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [suggestions, setSuggestions] = useState<DestinationSuggestion[]>([]);
  const [message, setMessage] = useState('');

  const query = value.slug === null ? value.text.trim() : '';

  useEffect(() => {
    setSuggestions([]);
    setActive(-1);
    setMessage('');
    if (query.length < MIN_CHARS) return;

    const abort = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const res = await fetch(`${apiBaseUrl}/api/destinations?q=${encodeURIComponent(query)}`, {
          signal: abort.signal,
        });
        if (!res.ok) throw new Error(`API greška ${res.status}`);
        const { data } = (await res.json()) as DestinationsResponse;
        setSuggestions(data);
        if (data.length === 0) setMessage('Nema takve destinacije.');
        else if (data.every((d) => d.similar)) {
          setMessage('Nema takve destinacije. Da li ste mislili:');
        }
      } catch {
        if (!abort.signal.aborted) setMessage('Predlozi trenutno nisu dostupni.');
      }
    }, DEBOUNCE_MS);

    return () => {
      clearTimeout(timer);
      abort.abort();
    };
  }, [apiBaseUrl, query]);

  function choose(d: DestinationSuggestion) {
    onChange({ text: d.nameSr, slug: d.slug });
    setOpen(false);
  }

  function onKeyDown(e: React.KeyboardEvent) {
    if (e.key === 'Escape') setOpen(false);
    if (!open || suggestions.length === 0) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const step = e.key === 'ArrowDown' ? 1 : -1;
      const from = active === -1 && step === -1 ? 0 : active;
      setActive((from + step + suggestions.length) % suggestions.length);
    } else if (e.key === 'Enter' && active >= 0) {
      e.preventDefault(); // bira predlog, ne šalje formu
      choose(suggestions[active]);
    }
  }

  const listOpen = open && suggestions.length > 0;

  return (
    <div className="relative">
      <label htmlFor={id} className="block text-xs font-medium text-slate-500 mb-1">
        Destinacija
      </label>
      <input
        id={id}
        type="text"
        role="combobox"
        aria-expanded={listOpen}
        aria-controls={`${id}-list`}
        aria-autocomplete="list"
        aria-activedescendant={listOpen && active >= 0 ? `${id}-${active}` : undefined}
        autoComplete="off"
        maxLength={100}
        placeholder="Sve destinacije"
        value={value.text}
        onChange={(e) => {
          onChange({ text: e.target.value, slug: null });
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={onKeyDown}
        className="w-full px-3 py-2.5 border border-slate-300 rounded-lg text-sm text-slate-900 focus:outline-none focus:border-blue-500"
      />

      {open && message && (
        <p role="status" className="mt-1 text-xs text-slate-500">
          {message}
        </p>
      )}

      {listOpen && (
        <ul
          id={`${id}-list`}
          role="listbox"
          className="absolute top-full mt-1 left-0 right-0 z-50 bg-white border border-slate-200 rounded-xl shadow-lg py-1 max-h-72 overflow-y-auto"
        >
          {suggestions.map((d, i) => (
            <li
              key={d.slug}
              id={`${id}-${i}`}
              role="option"
              aria-selected={i === active}
              onMouseDown={(e) => {
                e.preventDefault(); // pre `blur`, inače se lista zatvori pre izbora
                choose(d);
              }}
              className={`px-3 py-2 text-sm cursor-pointer hover:bg-slate-50 ${
                i === active ? 'bg-slate-50' : ''
              }`}
            >
              <span className="text-slate-900">{d.nameSr}</span>
              <span className="ml-2 text-xs text-slate-400">
                {[KIND_LABEL[d.kind], d.parent?.nameSr].filter(Boolean).join(', ')}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

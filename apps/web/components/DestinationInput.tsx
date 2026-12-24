'use client';

import { useEffect, useId, useState } from 'react';
import Stars from '@/components/Stars';
import type {
  AccommodationSuggestion,
  DestinationSuggestion,
  DestinationsResponse,
} from '@/lib/types';
import { displayName } from '@/lib/names';
import { plural } from '@/lib/utils';

const KIND_LABEL: Record<string, string> = {
  COUNTRY: 'država',
  REGION: 'regija',
  CITY: 'grad',
  RESORT: 'mesto',
  ISLAND: 'ostrvo',
};

const ACCOMMODATION_LABEL: Record<AccommodationSuggestion['kind'], string | null> = {
  HOTEL: 'hotel',
  APARTMENT: 'apartman',
  VILLA: 'vila',
  HOSTEL: 'hostel',
  RESORT: 'rizort',
  ROOM: 'soba',
  CAMP: 'kamp',
  OTHER: null,
};

const MIN_CHARS = 2;
const DEBOUNCE_MS = 250;

export interface DestinationValue {
  text: string;
  /** Parametar pretrage. `null` dok korisnik ne izabere predlog: po slobodnom tekstu se ne
   * pretražuje. */
  chosen: { destinationSlug: string } | { accommodationId: string } | null;
}

interface Option {
  value: DestinationValue;
  stars?: number | null;
  detail: string;
  similar: boolean;
}

/** Smeštaj se nudi samo sa ponudama, a mesto i bez njih (ADR 0006, prihvaćeno po predlogu). */
const offersLabel = (count: number, none: string | null) =>
  count === 0 ? none : `${count} ${plural(count, 'ponuda', 'ponude', 'ponuda')}`;

const detail = (parts: (string | null | undefined)[]) => parts.filter(Boolean).join(', ');

const placeOption = (d: DestinationSuggestion): Option => ({
  value: { text: d.nameSr, chosen: { destinationSlug: d.slug } },
  detail: detail([KIND_LABEL[d.kind], d.parent?.nameSr, offersLabel(d.activeOffers, 'nema ponuda')]),
  similar: d.similar,
});

const accommodationOption = (a: AccommodationSuggestion): Option => ({
  value: { text: displayName(a.name), chosen: { accommodationId: String(a.id) } },
  stars: a.stars,
  detail: detail([
    ACCOMMODATION_LABEL[a.kind],
    a.place,
    a.country,
    offersLabel(a.activeOffers, null),
  ]),
  similar: a.similar,
});

interface Props {
  apiBaseUrl: string;
  value: DestinationValue;
  onChange: (v: DestinationValue) => void;
  /** `id` poruke o grešci, kad je ima. */
  errorId?: string;
}

export default function DestinationInput({ apiBaseUrl, value, onChange, errorId }: Props) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [places, setPlaces] = useState<Option[]>([]);
  const [accommodations, setAccommodations] = useState<Option[]>([]);
  const [message, setMessage] = useState('');

  const options = [...places, ...accommodations];
  const query = value.chosen === null ? value.text.trim() : '';

  useEffect(() => {
    const show = (places: Option[], accommodations: Option[], message: string) => {
      setPlaces(places);
      setAccommodations(accommodations);
      setActive(-1); // redni broj iz stare liste bi u novoj bio drugi predlog
      setMessage(message);
    };
    setActive(-1);
    if (query.length < MIN_CHARS) {
      show([], [], '');
      return;
    }
    // Stari predlozi ostaju dok novi ne stignu, inače lista treperi na svako slovo. Poruka o starom
    // upisu ne ostaje, jer za novi još ne važi.
    setMessage('');

    const abort = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const res = await fetch(`${apiBaseUrl}/api/destinations?q=${encodeURIComponent(query)}`, {
          signal: abort.signal,
        });
        if (!res.ok) throw new Error(`API greška ${res.status}`);
        const found = (await res.json()) as DestinationsResponse;
        const all = [...found.data, ...found.accommodations];
        show(
          found.data.map(placeOption),
          found.accommodations.map(accommodationOption),
          all.length === 0
            ? 'Nema takvog mesta ni smeštaja.'
            : all.every((s) => s.similar)
              ? 'Nema takvog mesta ni smeštaja. Da li ste mislili:'
              : '',
        );
      } catch {
        if (!abort.signal.aborted) show([], [], 'Predlozi trenutno nisu dostupni.');
      }
    }, DEBOUNCE_MS);

    return () => {
      clearTimeout(timer);
      abort.abort();
    };
  }, [apiBaseUrl, query]);

  // Lista je niža od svih predloga, pa izabrani strelicom mora da se dovede u vidno polje.
  useEffect(() => {
    if (active >= 0) document.getElementById(`${id}-${active}`)?.scrollIntoView?.({ block: 'nearest' });
  }, [active, id]);

  function choose(option: Option) {
    onChange(option.value);
    setOpen(false);
  }

  function onKeyDown(e: React.KeyboardEvent) {
    if (e.key === 'Escape') setOpen(false);
    if (!open || options.length === 0) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const step = e.key === 'ArrowDown' ? 1 : -1;
      const from = active === -1 && step === -1 ? 0 : active;
      setActive((from + step + options.length) % options.length);
    } else if (e.key === 'Enter' && active >= 0) {
      e.preventDefault(); // bira predlog, ne šalje formu
      choose(options[active]);
    }
  }

  /** `first` je redni broj prve stavke u celoj listi, jer strelice idu kroz obe grupe. */
  function group(title: string, items: Option[], first: number) {
    if (items.length === 0) return null;
    return (
      <ul role="group" aria-label={title}>
        <li role="presentation" className="px-3 pt-2 pb-1 text-xs font-medium text-slate-500">
          {title}
        </li>
        {items.map((option, i) => {
          const index = first + i;
          return (
            <li
              key={index}
              id={`${id}-${index}`}
              role="option"
              aria-selected={index === active}
              onMouseDown={(e) => {
                e.preventDefault(); // pre `blur`, inače se lista zatvori pre izbora
                choose(option);
              }}
              className={`px-3 py-2 text-sm cursor-pointer hover:bg-slate-50 ${
                index === active ? 'bg-slate-50' : ''
              }`}
            >
              <span className="text-slate-900">{option.value.text}</span>
              <Stars count={option.stars} />{' '}
              <span className="ml-1 text-xs text-slate-500">{option.detail}</span>
            </li>
          );
        })}
      </ul>
    );
  }

  const listOpen = open && options.length > 0;

  return (
    <div className="relative">
      <label htmlFor={id} className="block text-xs font-medium text-slate-500 mb-1">
        Destinacija ili smeštaj
      </label>
      <input
        id={id}
        type="text"
        role="combobox"
        aria-expanded={listOpen}
        aria-controls={`${id}-list`}
        aria-invalid={errorId !== undefined}
        aria-describedby={errorId}
        aria-autocomplete="list"
        aria-activedescendant={listOpen && active >= 0 ? `${id}-${active}` : undefined}
        autoComplete="off"
        maxLength={100}
        placeholder="Sve destinacije"
        value={value.text}
        onChange={(e) => {
          onChange({ text: e.target.value, chosen: null });
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={onKeyDown}
        className="w-full px-3 py-2.5 border border-slate-300 rounded-lg text-sm text-slate-900 placeholder:text-slate-500 focus:outline-none focus:border-blue-500 focus:ring-1 focus:ring-blue-500"
      />

      {open && message && (
        <p role="status" className="mt-1 text-xs text-slate-500">
          {message}
        </p>
      )}

      {listOpen && (
        <div
          id={`${id}-list`}
          role="listbox"
          aria-label="Predlozi"
          className="absolute top-full mt-1 left-0 right-0 z-50 bg-white border border-slate-200 rounded-xl shadow-lg py-1 max-h-72 overflow-y-auto"
        >
          {group('Mesta', places, 0)}
          {group('Smeštaji', accommodations, places.length)}
        </div>
      )}
    </div>
  );
}

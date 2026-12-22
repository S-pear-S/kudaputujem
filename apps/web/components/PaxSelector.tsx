'use client';

import { Minus, Plus, Users } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { MAX_ADULTS, MAX_CHILDREN, MAX_CHILD_AGE, MAX_ROOMS, type Party } from '@/lib/party';
import { plural } from '@/lib/utils';

// Polja i vrednosti su iz docs/design/search-v2.md, odeljak 8. Izgled je M6.
interface PaxSelectorProps {
  /** Za natpis izvan komponente. */
  id: string;
  value: Party;
  onChange: (party: Party) => void;
  /** Koji put je forma poslata bez uzrasta za neko dete, 0 kad nije. Svaki put se deo otvara, a
   * fokus ide na prvo prazno polje. */
  missingAge?: number;
}

const AGES = Array.from({ length: MAX_CHILD_AGE + 1 }, (_, age) => age);

function Counter({
  label,
  less,
  more,
  value,
  min,
  max,
  onChange,
}: {
  label: string;
  less: string;
  more: string;
  value: number;
  min: number;
  max: number;
  onChange: (v: number) => void;
}) {
  return (
    <div className="flex items-center justify-between py-2">
      <span className="text-sm text-slate-700">{label}</span>
      {/* `aria-disabled`, jer dugme sa `disabled` na granici gubi fokus. */}
      <div className="flex items-center gap-3">
        <button
          type="button"
          aria-label={less}
          onClick={() => onChange(Math.max(min, value - 1))}
          aria-disabled={value <= min}
          className="w-7 h-7 rounded-full border border-slate-300 flex items-center justify-center aria-disabled:opacity-40 hover:border-blue-500"
        >
          <Minus size={14} />
        </button>
        <span role="status" className="w-4 text-center text-sm font-medium">{value}</span>
        <button
          type="button"
          aria-label={more}
          onClick={() => onChange(Math.min(max, value + 1))}
          aria-disabled={value >= max}
          className="w-7 h-7 rounded-full border border-slate-300 flex items-center justify-center aria-disabled:opacity-40 hover:border-blue-500"
        >
          <Plus size={14} />
        </button>
      </div>
    </div>
  );
}

function summary({ adults, childAges, rooms }: Party): string {
  const parts = [adults === 1 ? '1 odrasli' : `${adults} odraslih`];
  const children = childAges.length;
  if (children > 0) parts.push(`${children} ${plural(children, 'dete', 'deteta', 'dece')}`);
  if (rooms !== null) parts.push(`${rooms} ${plural(rooms, 'soba', 'sobe', 'soba')}`);
  return parts.join(', ');
}

export default function PaxSelector({ id, value, onChange, missingAge = 0 }: PaxSelectorProps) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const { adults, childAges, rooms } = value;

  useEffect(() => {
    if (missingAge > 0) setOpen(true);
  }, [missingAge]);

  useEffect(() => {
    if (open && missingAge > 0) {
      ref.current?.querySelector<HTMLSelectElement>('select[aria-invalid=true]')?.focus();
    }
  }, [open, missingAge]);

  useEffect(() => {
    function onClick(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener('mousedown', onClick);
    return () => document.removeEventListener('mousedown', onClick);
  }, []);

  /** Fokus se vraća na dugme, inače bi sa zatvorenim delom nestao i on. */
  function close() {
    setOpen(false);
    button.current?.focus();
  }

  // Svaka soba traži odraslog, pa soba ne može biti više od odraslih.
  const setAdults = (n: number) =>
    onChange({ ...value, adults: n, rooms: rooms === null ? null : Math.min(rooms, n) });
  const setChildren = (n: number) =>
    onChange({ ...value, childAges: [...childAges, null, null, null, null].slice(0, n) });
  const setAge = (i: number, age: number | null) =>
    onChange({ ...value, childAges: childAges.map((a, j) => (j === i ? age : a)) });

  const label = summary(value);

  return (
    <div
      ref={ref}
      className="relative"
      onKeyDown={(e) => {
        if (e.key === 'Escape' && open) close();
      }}
      onBlur={(e) => {
        // Tab izvan ovog dela ga zatvara, da ne prekriva polja ispod.
        if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) setOpen(false);
      }}
    >
      <button
        ref={button}
        id={id}
        aria-labelledby={`${id}-label ${id}-value`}
        aria-expanded={open}
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="w-full flex items-center gap-2 px-3 py-2.5 border border-slate-300 rounded-lg text-sm bg-white hover:border-blue-500 focus:outline-none focus:border-blue-500"
      >
        <Users size={16} className="text-slate-400 shrink-0" />
        <span id={`${id}-value`} className="flex-1 text-left text-slate-700">{label}</span>
      </button>

      {open && (
        <div className="absolute top-full mt-1 left-0 z-50 bg-white border border-slate-200 rounded-xl shadow-lg p-4 w-72">
          <Counter
            label="Odrasli"
            less="Manje odraslih"
            more="Više odraslih"
            value={adults} min={1} max={MAX_ADULTS} onChange={setAdults} />
          <Counter
            label="Deca"
            less="Manje dece"
            more="Više dece"
            value={childAges.length} min={0} max={MAX_CHILDREN} onChange={setChildren} />

          {childAges.length > 0 && (
            <fieldset className="py-2 space-y-2">
              <legend className="text-xs text-slate-500">Uzrast na dan polaska</legend>
              {childAges.map((age, i) => (
                <div key={i} className="flex items-center justify-between gap-3">
                  <label htmlFor={`${id}-age-${i}`} className="text-sm text-slate-700">
                    {`Uzrast deteta ${i + 1}`}
                  </label>
                  <select
                    id={`${id}-age-${i}`}
                    value={age ?? ''}
                    required
                    aria-invalid={missingAge > 0 && age === null}
                    onChange={(e) => setAge(i, e.target.value === '' ? null : Number(e.target.value))}
                    className="px-2 py-1.5 border border-slate-300 rounded-lg text-sm bg-white aria-[invalid=true]:border-red-500"
                  >
                    <option value="">Izaberite</option>
                    {AGES.map((a) => (
                      <option key={a} value={a}>
                        {a === 0 ? 'manje od 1' : a}
                      </option>
                    ))}
                  </select>
                </div>
              ))}
            </fieldset>
          )}

          <div className="flex items-center justify-between gap-3 py-2">
            <label htmlFor={`${id}-rooms`} className="text-sm text-slate-700">
              Broj soba
            </label>
            <select
              id={`${id}-rooms`}
              value={rooms ?? ''}
              onChange={(e) =>
                onChange({ ...value, rooms: e.target.value === '' ? null : Number(e.target.value) })
              }
              className="px-2 py-1.5 border border-slate-300 rounded-lg text-sm bg-white"
            >
              <option value="">Nije bitno</option>
              {Array.from({ length: Math.min(MAX_ROOMS, adults) }, (_, i) => i + 1).map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </div>

          <button
            type="button"
            onClick={close}
            className="mt-4 w-full text-center text-sm text-blue-600 font-medium py-1"
          >
            Potvrdi
          </button>
        </div>
      )}
    </div>
  );
}

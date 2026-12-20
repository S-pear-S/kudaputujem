'use client';

import { Minus, Plus, Users } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';

// Deca i broj soba dolaze u M2: API v1 ih ne prima, jer indeks cena ne nosi decu.
interface PaxSelectorProps {
  /** Za natpis izvan komponente. */
  id: string;
  value: number;
  onChange: (adults: number) => void;
}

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

export default function PaxSelector({ id, value, onChange }: PaxSelectorProps) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);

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

  const label = value === 1 ? '1 odrasli' : `${value} odraslih`;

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
            value={value} min={1} max={8} onChange={onChange} />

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

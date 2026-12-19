'use client';

import { Minus, Plus, Users } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';

// Deca i broj soba dolaze u M2: API v1 ih ne prima, jer indeks cena ne nosi decu.
interface PaxSelectorProps {
  value: number;
  onChange: (adults: number) => void;
}

function Counter({
  label,
  value,
  min,
  max,
  onChange,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  onChange: (v: number) => void;
}) {
  return (
    <div className="flex items-center justify-between py-2">
      <span className="text-sm text-slate-700">{label}</span>
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={() => onChange(Math.max(min, value - 1))}
          disabled={value <= min}
          className="w-7 h-7 rounded-full border border-slate-300 flex items-center justify-center disabled:opacity-40 hover:border-blue-500"
        >
          <Minus size={14} />
        </button>
        <span className="w-4 text-center text-sm font-medium">{value}</span>
        <button
          type="button"
          onClick={() => onChange(Math.min(max, value + 1))}
          disabled={value >= max}
          className="w-7 h-7 rounded-full border border-slate-300 flex items-center justify-center disabled:opacity-40 hover:border-blue-500"
        >
          <Plus size={14} />
        </button>
      </div>
    </div>
  );
}

export default function PaxSelector({ value, onChange }: PaxSelectorProps) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function onClick(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener('mousedown', onClick);
    return () => document.removeEventListener('mousedown', onClick);
  }, []);

  const label = value === 1 ? '1 odrasli' : `${value} odraslih`;

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="w-full flex items-center gap-2 px-3 py-2.5 border border-slate-300 rounded-lg text-sm bg-white hover:border-blue-500 focus:outline-none focus:border-blue-500"
      >
        <Users size={16} className="text-slate-400 shrink-0" />
        <span className="flex-1 text-left text-slate-700">{label}</span>
      </button>

      {open && (
        <div className="absolute top-full mt-1 left-0 z-50 bg-white border border-slate-200 rounded-xl shadow-lg p-4 w-72">
          <Counter label="Odrasli" value={value} min={1} max={8} onChange={onChange} />

          <button
            type="button"
            onClick={() => setOpen(false)}
            className="mt-4 w-full text-center text-sm text-blue-600 font-medium py-1"
          >
            Potvrdi
          </button>
        </div>
      )}
    </div>
  );
}

'use client';

import { useSearchParams } from 'next/navigation';
import { useState } from 'react';
import { MAX_COMPARED, select, selectedIn } from '@/lib/compare';

/** Dodaje jednu ponudu u poređenje i uklanja je. `name` razlikuje dugmad za čitač ekrana. */
export default function CompareToggle({ id, name }: { id: string; name: string }) {
  const selected = selectedIn(new URLSearchParams(useSearchParams()));
  const [refused, setRefused] = useState(false);
  const isSelected = selected.includes(id);
  const isFull = selected.length >= MAX_COMPARED;
  const label = isSelected ? 'Ukloni iz poređenja' : 'Uporedi';

  function handleClick() {
    // Iz adrese, ne iz poslednjeg prikaza: dva brza klika ne smeju da ponište jedan drugi.
    const now = selectedIn(new URLSearchParams(window.location.search));
    if (now.includes(id)) {
      select(now.filter((other) => other !== id));
    } else if (now.length < MAX_COMPARED) {
      select([...now, id]);
    }
    setRefused(!now.includes(id) && now.length >= MAX_COMPARED);
  }

  return (
    <div className="relative z-10">
      <button
        type="button"
        onClick={handleClick}
        aria-label={`${label}: ${name}`}
        className="py-1 text-sm text-blue-600 hover:text-blue-700 font-medium"
      >
        {label}
      </button>
      {refused && isFull && !isSelected && (
        <p role="alert" className="text-xs text-red-600">
          Porede se najviše {MAX_COMPARED} ponude. Uklonite jednu, pa dodajte ovu.
        </p>
      )}
    </div>
  );
}

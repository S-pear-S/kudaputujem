'use client';

import { useSearchParams } from 'next/navigation';
import CompareLink from '@/components/CompareLink';
import { MAX_COMPARED, select, selectedIn } from '@/lib/compare';

/** Izbor za poređenje, na dnu ekrana dok ima bar jedne ponude. */
export default function CompareBar() {
  const count = selectedIn(new URLSearchParams(useSearchParams())).length;
  if (count === 0) return null;
  return (
    <section
      aria-label="Poređenje"
      data-sticky-bottom
      className="sticky bottom-0 z-20 mt-6 bg-white border border-slate-200 rounded-xl p-4 flex flex-wrap items-center justify-between gap-x-4 gap-y-2 text-sm text-slate-600"
    >
      <p role="status">
        Za poređenje: {count} od {MAX_COMPARED}
        {count === 1 && '. Izaberite još jednu ponudu.'}
      </p>
      <div className="flex items-center gap-4">
        <button type="button" onClick={() => select([])} className="py-1 text-blue-600 font-medium">
          Poništi izbor
        </button>
        {count > 1 && (
          <CompareLink
            href="/poredi"
            className="bg-blue-600 hover:bg-blue-700 text-white font-semibold px-4 py-2.5 rounded-lg transition-colors"
          >
            Uporedi izabrane
          </CompareLink>
        )}
      </div>
    </section>
  );
}

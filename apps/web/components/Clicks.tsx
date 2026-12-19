import { plural } from '@/lib/utils';

/** Odlasci na sajt agencije. Nula se ne prikazuje. */
export default function Clicks({ count }: { count: number }) {
  if (count === 0) return null;
  return (
    <p className="mt-1 text-xs text-slate-500">
      {count} {plural(count, 'klik', 'klika', 'klikova')} u poslednjih 30 dana
    </p>
  );
}

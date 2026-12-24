import { Star } from 'lucide-react';
import { plural } from '@/lib/utils';

/** "3 zvezdice", a za polovinu "3,5 zvezdice". */
const spoken = (count: number) =>
  Number.isInteger(count)
    ? `${count} ${plural(count, 'zvezdica', 'zvezdice', 'zvezdica')}`
    : `${String(count).replace('.', ',')} zvezdice`;

/** Broj zvezdica, u istom redu sa krajem imena, pa ide uz njega i kad se ime prelomi. */
export default function Stars({ count }: { count: number | null | undefined }) {
  if (count == null) return null;
  return (
    <span className="ml-2 inline-flex items-center gap-0.5 align-middle text-amber-400">
      <Star size={13} fill="currentColor" aria-hidden="true" />
      <span aria-hidden="true" className="text-xs font-medium text-slate-600">{count}</span>
      <span className="sr-only">{spoken(count)}</span>
    </span>
  );
}

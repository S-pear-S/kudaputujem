import { Star } from 'lucide-react';

/** Broj zvezdica, u istom redu sa krajem imena, pa ide uz njega i kad se ime prelomi. */
export default function Stars({ count }: { count: number | null | undefined }) {
  if (count == null) return null;
  return (
    <span className="ml-2 inline-flex items-center gap-0.5 align-middle text-amber-400">
      <Star size={13} fill="currentColor" />
      <span className="text-xs font-medium text-slate-600">{count}</span>
    </span>
  );
}

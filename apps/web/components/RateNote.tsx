import { rateNote } from '@/lib/currency';
import type { ExchangeRate } from '@/lib/types';

/** Uz cene: po kom kursu su preračunate. */
export default function RateNote({ rate }: { rate: ExchangeRate }) {
  return <p className="text-xs text-slate-500">{rateNote(rate)}</p>;
}

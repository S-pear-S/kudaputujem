import { ExternalLink } from 'lucide-react';
import { API_BASE_URL } from '@/lib/config';
import type { DepartureState } from '@/lib/types';
import { safeUrl } from '@/lib/utils';

interface Props {
  /** Adresa na sajtu agencije. Ovde samo odlučuje da li link postoji. */
  url: string;
  departureId: number;
  /** Izostavlja se gde API daje samo aktivne termine. */
  state?: DepartureState;
  label: string;
  primary?: boolean;
}

/** Link na sajt agencije, preko API-ja koji broji klik i preusmerava na adresu iz baze.
 * Ne postoji za istekao termin, ni kad adresa nije http(s). Samo za serverske komponente, zbog adrese API-ja. */
export default function SiteLink({ url, departureId, state, label, primary }: Props) {
  if (state === 'EXPIRED' || safeUrl(url) === null) return null;
  return (
    <a
      href={`${API_BASE_URL}/go/${departureId}`}
      target="_blank"
      rel="noopener noreferrer nofollow"
      aria-label={label}
      className={
        primary
          ? 'relative z-10 inline-flex items-center gap-1.5 bg-blue-600 hover:bg-blue-700 text-white text-sm font-semibold px-4 py-2.5 rounded-lg transition-colors whitespace-nowrap'
          : 'relative z-10 inline-flex items-center gap-1 py-1 text-blue-600 hover:text-blue-700 font-medium whitespace-nowrap'
      }
    >
      Na sajt
      <ExternalLink size={14} />
    </a>
  );
}

import { ExternalLink } from 'lucide-react';
import { safeUrl } from '@/lib/utils';

interface Props {
  url: string;
  label: string;
  primary?: boolean;
}

/** Link na sajt agencije. Ne postoji kad adresa nije http(s). */
export default function SiteLink({ url, label, primary }: Props) {
  const href = safeUrl(url);
  if (href === null) return null;
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={label}
      className={
        primary
          ? 'relative z-10 inline-flex items-center gap-1.5 bg-blue-600 hover:bg-blue-700 text-white text-sm font-semibold px-4 py-2.5 rounded-lg transition-colors whitespace-nowrap'
          : 'relative z-10 inline-flex items-center gap-1 text-blue-600 hover:text-blue-700 font-medium whitespace-nowrap'
      }
    >
      Na sajt
      <ExternalLink size={14} />
    </a>
  );
}

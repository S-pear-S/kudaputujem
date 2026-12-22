import type { SearchFailure } from '@/lib/api';

/** Poruka za korisnika. Telo odgovora API-ja se ne prikazuje. */
export default function SearchError({ failure }: { failure: SearchFailure }) {
  const [title, text] = describe(failure);
  return (
    <div
      role="alert"
      className="bg-red-50 border border-red-200 text-red-700 rounded-xl p-6 text-sm"
    >
      <p className="font-semibold mb-1">{title}</p>
      {text && <p>{text}</p>}
    </div>
  );
}

function describe({ status, retryAfter, code }: SearchFailure): [string, string] {
  // Tekst je odluka 5 u `docs/design/search-v2.md`: bez približnih cena.
  if (status === 422 && code === 'search_too_broad') return ['Izaberite odredište ili datum', ''];
  switch (status) {
    case 404:
      return ['Nepoznato mesto ili smeštaj', 'Izaberite mesto ili smeštaj sa liste predloga.'];
    case 422:
      return [
        'Pretraga nije ispravno zadata',
        'Proverite datume i sastav putnika, pa pretražite ponovo.',
      ];
    case 429:
      return [
        'Previše pretraga za kratko vreme',
        retryAfter ? `Pokušajte ponovo za ${retryAfter} s.` : 'Pokušajte ponovo za minut.',
      ];
    case 503:
      return [
        'Pretraga je predugo trajala',
        'Izaberite mesto ili kraći period, ili pokušajte ponovo za koji minut.',
      ];
    default:
      return ['Pretraga trenutno nije dostupna', 'Pokušajte ponovo za nekoliko minuta.'];
  }
}

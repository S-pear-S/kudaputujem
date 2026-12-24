import type { Metadata } from 'next';
import SearchForm from '@/components/SearchForm';
import { API_BASE_URL } from '@/lib/config';
import { canonical } from '@/lib/seo';

// Naslov i opis su opšti, iz `layout.tsx`.
export const metadata: Metadata = { alternates: canonical('/') };

export default function HomePage() {
  return (
    <>
      {/* Hero */}
      <section className="bg-gradient-to-br from-blue-600 to-blue-800 text-white py-16 px-4">
        <div className="max-w-2xl mx-auto text-center mb-10">
          <h1 className="text-4xl sm:text-5xl font-bold mb-4">Kuda putujem?</h1>
          <p className="text-lg">
            Poredite ponude srpskih agencija na jednom mestu.
          </p>
        </div>
        <div className="max-w-2xl mx-auto">
          <SearchForm apiBaseUrl={API_BASE_URL} />
        </div>
      </section>

      {/* Vrednosti */}
      <section className="max-w-4xl mx-auto px-4 py-16">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-8 text-center">
          <div>
            <p aria-hidden="true" className="text-3xl mb-3">🔍</p>
            <h2 className="font-semibold text-slate-900 mb-1">Tražimo ponude umesto vas</h2>
            <p className="text-sm text-slate-500">
              Vi izaberite mesto i datum, a mi vam pokažemo šta agencije nude.
            </p>
          </div>
          <div>
            <p aria-hidden="true" className="text-3xl mb-3">💰</p>
            <h2 className="font-semibold text-slate-900 mb-1">Poređenje cena</h2>
            <p className="text-sm text-slate-500">
              Vidite ko ima najjeftiniju ponudu za vaš termin i grupu.
            </p>
          </div>
          <div>
            <p aria-hidden="true" className="text-3xl mb-3">🔗</p>
            <h2 className="font-semibold text-slate-900 mb-1">Kupovina kod agencije</h2>
            <p className="text-sm text-slate-500">
              Link vas vodi na sajt agencije. Rezervacija i plaćanje su kod nje, ne kod nas.
            </p>
          </div>
        </div>
      </section>
    </>
  );
}

import CurrencyLink from '@/components/CurrencyLink';
import CurrencySelector from '@/components/CurrencySelector';
import { ABOUT_PATH } from '@/lib/about';

// Zaglavlje i podnožje svake strane. Meni u zaglavlju je na telefonu sakriven, pa je "O sajtu" i u
// podnožju. Linkovi čuvaju izabranu valutu.

export function SiteHeader() {
  return (
    <header className="border-b border-slate-200 bg-white sticky top-0 z-40">
      <div className="max-w-6xl mx-auto px-4 h-14 flex items-center justify-between">
        <CurrencyLink href="/" className="text-blue-600 font-bold text-lg tracking-tight">
          Kuda putujem
        </CurrencyLink>
        <nav aria-label="Glavni meni" className="text-sm text-slate-500 hidden sm:flex gap-6">
          <CurrencyLink href="/pretraga" className="inline-block py-1 hover:text-slate-900">
            Pretraga
          </CurrencyLink>
          <CurrencyLink href={ABOUT_PATH} className="inline-block py-1 hover:text-slate-900">
            O sajtu
          </CurrencyLink>
        </nav>
      </div>
    </header>
  );
}

export function SiteFooter() {
  return (
    <footer className="border-t border-slate-200 mt-16 px-4 py-8 text-center text-sm text-slate-500">
      <p>© {new Date().getFullYear()} Kuda putujem — metapretraživač srpskih turističkih agencija</p>
      <p className="mt-1">Cene su informativnog karaktera. Konačnu cenu potvrđuje agencija.</p>
      <p className="mt-3">
        <CurrencyLink
          href={ABOUT_PATH}
          className="inline-block py-1 text-slate-500 hover:text-slate-900"
        >
          O sajtu
        </CurrencyLink>
      </p>
      <div className="mt-3">
        <CurrencySelector />
      </div>
    </footer>
  );
}

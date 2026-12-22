import type { Metadata } from 'next';
import { Geist } from 'next/font/google';
import CurrencyLink from '@/components/CurrencyLink';
import CurrencySelector from '@/components/CurrencySelector';
import './globals.css';

const geist = Geist({ subsets: ['latin'], variable: '--font-geist-sans' });

// Strana napravljena pri build-u ne može da nosi `nonce`, pa bi joj pregledač odbio skripte
// (`middleware.ts`).
export const dynamic = 'force-dynamic';

export const metadata: Metadata = {
  title: {
    default: 'Kuda putujem — pretraga aranžmana srpskih agencija',
    template: '%s | Kuda putujem',
  },
  description:
    'Poredite ponude svih srpskih turističkih agencija na jednom mestu. Letovanje, zimovanje, aranžmani.',
  openGraph: {
    type: 'website',
    locale: 'sr_RS',
    siteName: 'Kuda putujem',
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="sr-Latn">
      <body className={`${geist.variable} min-h-screen flex flex-col bg-white`}>
        <header className="border-b border-slate-200 bg-white sticky top-0 z-40">
          <div className="max-w-6xl mx-auto px-4 h-14 flex items-center justify-between">
            <CurrencyLink href="/" className="text-blue-600 font-bold text-lg tracking-tight">
              Kuda putujem
            </CurrencyLink>
            <nav className="text-sm text-slate-500 hidden sm:flex gap-6">
              <CurrencyLink href="/pretraga" className="hover:text-slate-900">
                Pretraga
              </CurrencyLink>
            </nav>
          </div>
        </header>

        <main className="flex-1">{children}</main>

        <footer className="border-t border-slate-200 mt-16 py-8 text-center text-sm text-slate-400">
          <p>© 2026 Kuda putujem — metapretraživač srpskih turističkih agencija</p>
          <p className="mt-1">
            Cene su informativnog karaktera. Konačnu cenu potvrđuje agencija.
          </p>
          <div className="mt-3">
            <CurrencySelector />
          </div>
        </footer>
      </body>
    </html>
  );
}

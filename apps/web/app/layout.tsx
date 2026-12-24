import type { Metadata } from 'next';
import { Geist } from 'next/font/google';
import { SiteFooter, SiteHeader } from '@/components/SiteChrome';
import './globals.css';

// `latin-ext` nosi č, ć, đ, š i ž. Bez njega se učitava tek kad pregledač naiđe na prvo takvo slovo.
const geist = Geist({ subsets: ['latin', 'latin-ext'], variable: '--font-geist-sans' });

// Strana napravljena pri build-u ne može da nosi `nonce`, pa bi joj pregledač odbio skripte
// (`middleware.ts`).
export const dynamic = 'force-dynamic';

export const metadata: Metadata = {
  title: {
    default: 'Kuda putujem — pretraga aranžmana srpskih agencija',
    template: '%s | Kuda putujem',
  },
  description:
    'Poredite ponude srpskih turističkih agencija na jednom mestu. Letovanje, zimovanje, aranžmani.',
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
        <a
          href="#sadrzaj"
          className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:px-3 focus:py-2 focus:rounded focus:bg-white focus:text-blue-600 focus:text-sm focus:font-medium"
        >
          Preskoči na sadržaj
        </a>
        <SiteHeader />

        <main id="sadrzaj" tabIndex={-1} className="flex-1 outline-none">{children}</main>

        <SiteFooter />
      </body>
    </html>
  );
}

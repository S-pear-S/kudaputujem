'use client';

import PageError from '@/components/PageError';
import './globals.css';

/** Kad padne i `layout.tsx`, pa nema ni zaglavlja ni podnožja. */
export default function GlobalError({ reset }: { reset: () => void }) {
  return (
    <html lang="sr-Latn">
      <head>
        <title>Greška | Kuda putujem</title>
      </head>
      <body className="bg-white">
        <main>
          <PageError retry={reset} />
        </main>
      </body>
    </html>
  );
}

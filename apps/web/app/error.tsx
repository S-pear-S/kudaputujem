'use client';

import PageError from '@/components/PageError';

export default function ErrorPage({ reset }: { reset: () => void }) {
  return (
    <>
      <title>Greška | Kuda putujem</title>
      <PageError retry={reset} />
    </>
  );
}

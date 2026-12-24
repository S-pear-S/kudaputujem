import { Suspense, use } from 'react';
import CompareLink from '@/components/CompareLink';
import type { SuggestionsOutcome } from '@/lib/api';
import { suggestionHref, suggestionText } from '@/lib/suggestions';
import type { SearchParams } from '@/lib/types';

/** Predlozi uz prazan rezultat (ADR 0006 tačka 35) stižu posle ostatka strane (ZADATAK 130):
 * forma, filteri i "Nema ponuda za ovu pretragu." se ne zadržavaju dok API traži slične ponude.
 * Oblast je `aria-live`, pa čitač ekrana pročita predloge kad stignu. */
export default function Suggestions({
  outcome,
  params,
}: {
  outcome: Promise<SuggestionsOutcome>;
  params: SearchParams;
}) {
  return (
    <div aria-live="polite" className="mt-2">
      <Suspense fallback={<Pending />}>
        <SuggestionList outcome={outcome} params={params} />
      </Suspense>
    </div>
  );
}

/** Visine jednog predloga, da strana ne poskoči kad stigne jedan. Bez JavaScript-a deo koji
 * stiže kasnije ostaje skriven, pa se tekst o traženju krije, a `noscript` kaže isto što i strana bez
 * predloga. */
function Pending() {
  return (
    <>
      <p className="py-1 text-slate-500 noscript:hidden">Tražimo slične ponude…</p>
      <noscript>
        <p>Probajte drugo mesto ili druge datume.</p>
      </noscript>
    </>
  );
}

function SuggestionList({
  outcome,
  params,
}: {
  outcome: Promise<SuggestionsOutcome>;
  params: SearchParams;
}) {
  const result = use(outcome);
  if (result.ok && result.suggestions.length > 0) {
    return (
      <ul aria-label="Predlozi" className="space-y-2">
        {result.suggestions.map((s) => (
          <li key={s.kind}>
            <CompareLink
              exact
              href={suggestionHref(params, s)}
              className="inline-block py-1 text-blue-600 font-medium hover:underline"
            >
              {suggestionText(params, s)}
            </CompareLink>
          </li>
        ))}
      </ul>
    );
  }
  return (
    <>
      {!result.ok && result.late && <p>Slične ponude nisu stigle na vreme.</p>}
      <p>Probajte drugo mesto ili druge datume.</p>
    </>
  );
}

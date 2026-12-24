import type { Metadata } from 'next';
import { AGENCIES_ID, ABOUT_PATH, BOT_NAME, contactEmail } from '@/lib/about';
import { NO_INDEX, canonical } from '@/lib/seo';

// Tekst je odobrio vlasnik (PORUKA 111, ZADATAK 129) i ne menja se bez njega.

export async function generateMetadata(): Promise<Metadata> {
  return {
    title: 'O sajtu',
    description: 'Kuda putujem okuplja ponude srpskih turističkih agencija na jednom mestu.',
    // Bez kontakt adrese strana nije gotova, pa ne ide u pretraživač.
    ...(contactEmail() ? { alternates: canonical(ABOUT_PATH) } : { robots: NO_INDEX }),
  };
}

export default function OSajtuPage() {
  const email = contactEmail();
  return (
    <div className="max-w-3xl mx-auto px-4 py-10 text-slate-700 leading-relaxed">
      <h1 className="text-2xl font-bold text-slate-900 mb-4">O sajtu Kuda putujem</h1>
      <p>
        Kuda putujem okuplja ponude srpskih turističkih agencija na jednom mestu, da lakše uporedite
        cene i termine. Ne prodajemo putovanja i ne naplaćujemo ništa. Rezervacija i plaćanje idu
        direktno kod agencije, a ona potvrđuje konačnu cenu.
      </p>

      <h2 id={AGENCIES_ID} className="text-xl font-semibold text-slate-900 mt-8 mb-3 scroll-mt-20">
        Za agencije i vlasnike sajtova
      </h2>
      <p>
        Prikazujemo samo ponude koje agencije javno objavljuju, uz link ka njihovom sajtu. Naš
        program se predstavlja kao {BOT_NAME}. Poštuje pravila iz fajla robots.txt i ne opterećuje
        sajt.
      </p>
      <p className="mt-3">
        Ako ne želite da ponude vaše agencije budu kod nas, pišite nam sa zvanične mejl adrese
        agencije. Kad potvrdimo da je zahtev zaista od agencije, uklonićemo ih. Možete i sami da
        zabranite pristup programu {BOT_NAME} u fajlu robots.txt.
      </p>

      <h2 className="text-xl font-semibold text-slate-900 mt-8 mb-3">Kontakt</h2>
      {email ? (
        <p>
          <a href={`mailto:${email}`} className="inline-block text-blue-600 font-medium hover:underline">
            {email}
          </a>
        </p>
      ) : (
        <p>Kontakt adresa još nije objavljena.</p>
      )}
    </div>
  );
}

# Kuda putujem: web

## Adresa API-ja

`API_BASE_URL` (npr. u `apps/web/.env.local`), podrazumevano `http://localhost:8080`. To je jedino ime
koje web čita; `NEXT_PUBLIC_API_BASE_URL` ne postoji u kodu. Server ga prosleđuje formi, koja predloge
destinacija traži direktno od API-ja. Zato adresa mora da bude dostupna i iz pregledača, a adresa
weba upisana u `cors_allowed_origins` u API-ju. Za početnu stranicu vrednost se čita pri `npm run build`.

## Adresa posetioca

API ograničava broj zahteva po posetiocu. Web mu zato uz svaki zahtev prosleđuje `X-Forwarded-For` koji je sam dobio.
Da to radi i da ne može da se lažira, u produkciji treba:

* ispred weba stoji proxy koji pravu adresu posetioca dopisuje na kraj zaglavlja. Next sam to ne radi: kad je otvoren
  pravo prema internetu, zadržava ono što posetilac pošalje;
* API se pokreće sa `FORWARDED_ALLOW_IPS`, spiskom adresa kojima uvicorn veruje: web server i svaki proxy ispred weba i
  API-ja. Podrazumevano je samo `127.0.0.1`, što je dovoljno na jednom računaru. Nikad `*`. Zaglavlje sa bilo koje druge adrese
  se ne čita.

Ako je spisak nepotpun, svi posetioci dele jedno ograničenje.

## Praćenje grešaka

`SENTRY_DSN` (Sentry ili GlitchTip) uključuje slanje grešaka; bez nje se ništa ne šalje. Šalje samo server weba: greške pri
pravljenju strane i kad API ne odgovara. Događaj nema adresu strane sa upitom, zaglavlja, kolačiće ni IP adresu
(`lib/errorReporting.ts`).

Greške u pregledaču posetioca se ne šalju. Kad bi pregledač slao pravo tom servisu, servis bi video IP adresu posetioca.

## Tipovi iz API-ja

`lib/api-types.ts` je generisan, ne menja se ručno. Posle izmene odgovora ili parametara API-ja:

```bash
cd apps/api && uvicorn travelapi.app:app --port 8080   # u drugom terminalu
cd apps/web && npm run types
```

Šema se čita iz pokrenutog API-ja, a ne iz fajla u repou: FastAPI je već objavljuje na
`/openapi.json`, pa nema skripte za izvoz ni druge kopije koja može da zastari. Generisani tipovi su
u repou, zato `npm run build` ne traži pokrenut API.

Da tipovi nisu zastareli proverava `pytest` (`apps/api/tests/test_web_types.py`), bez pokretanja
servera. Traži `npm install` u ovom folderu; bez njega se taj test preskače.

## Testovi

```bash
npm test
```

Vitest i Testing Library, u `tests/`. Ne traže pokrenut API ni bazu: odgovori API-ja su u samom testu. Proverava se
ponašanje (šta piše, kuda vodi link), ne izgled.

## Next.js

This is a [Next.js](https://nextjs.org) project bootstrapped with [`create-next-app`](https://nextjs.org/docs/app/api-reference/cli/create-next-app).

## Getting Started

First, run the development server:

```bash
npm run dev
# or
yarn dev
# or
pnpm dev
# or
bun dev
```

Open [http://localhost:3000](http://localhost:3000) with your browser to see the result.

You can start editing the page by modifying `app/page.tsx`. The page auto-updates as you edit the file.

This project uses [`next/font`](https://nextjs.org/docs/app/building-your-application/optimizing/fonts) to automatically optimize and load [Geist](https://vercel.com/font), a new font family for Vercel.

## Learn More

To learn more about Next.js, take a look at the following resources:

- [Next.js Documentation](https://nextjs.org/docs) - learn about Next.js features and API.
- [Learn Next.js](https://nextjs.org/learn) - an interactive Next.js tutorial.

You can check out [the Next.js GitHub repository](https://github.com/vercel/next.js) - your feedback and contributions are welcome!

## Deploy on Vercel

The easiest way to deploy your Next.js app is to use the [Vercel Platform](https://vercel.com/new?utm_medium=default-template&filter=next.js&utm_source=create-next-app&utm_campaign=create-next-app-readme) from the creators of Next.js.

Check out our [Next.js deployment documentation](https://nextjs.org/docs/app/building-your-application/deploying) for more details.

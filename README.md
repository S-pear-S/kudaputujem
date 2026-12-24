# Kuda putujem

Metapretraživač ponuda srpskih turističkih agencija: aranžmani, samo prevoz i samo smeštaj. Pretraga i poređenje su kod nas, a
kupovina je kod agencije, preko linka na njenu ponudu. Mogu da se kombinuju agencije, npr. smeštaj od jedne i prevoz od
druge. Nema naloga ni plaćanja, a ni ličnih podataka osim kolačića analitike uz pristanak
([odluka 0004](docs/decisions/0004-proizvod-prikaz-i-link-ka-agenciji.md)).

**Stanje:** u izradi, nije objavljeno. Pravi sajtovi agencija se još ne obilaze; razvoj radi nad sačuvanim stranicama.

## Od čega se sastoji

| Deo | Šta radi | Tehnologija |
|---|---|---|
| `apps/scrapers` | čita sajtove agencija i šalje ponude API-ju | Python 3.12, httpx, selectolax, Typer |
| `apps/api` | prima ponude, računa cene, odgovara na pretragu | Python 3.12, FastAPI, psycopg 3, alembic |
| `packages/travelcore` | zajednički modeli i svođenje tekstova na isti oblik | Python 3.12, pydantic |
| `apps/web` | sajt | Next.js 15, TypeScript, Tailwind |
| baza | ponude i indeks cena | PostgreSQL 16, u Dockeru |

## Pokretanje

Potrebni su Python 3.12, Node i Docker Desktop. Komande su za PowerShell, iz korena repozitorijuma.

Prvi put:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.lock
.venv\Scripts\python.exe -m pip install --no-deps -e packages\travelcore -e apps\scrapers -e apps\api
```

Dalje korak po korak u **[docs/PREGLED.md](docs/PREGLED.md)**: ceo sajt na ovom računaru, sa probnim ponudama i bez dodira sa
razvojnom bazom.

## Testovi

```powershell
.venv\Scripts\activate
docker compose --profile test up -d --wait postgres-test
pytest
```

Testovi sami biraju test bazu (port 5433). Pregled sajta ima svoju bazu (port 5435). Ostale provere
(`ruff`, `mypy`, `lint-imports`) su u [docs/ISTORIJA.md](docs/ISTORIJA.md), odeljak 7.

## Uslov za objavu

`API_BASE_URL` mora da bude zadat pri `npm run start`: to je javna adresa API-ja, dostupna iz pregledača posetioca.

```powershell
$env:API_BASE_URL = "https://api.primer.rs"
npm run build
npm run start
```

Bez nje bi predlozi mesta i smeštaja išli na `http://localhost:8080` i posetiocu ne bi radili, bez greške pri pokretanju. Adresa
sajta mora da bude u `CORS_ALLOWED_ORIGINS` kod API-ja. Čim je tamo prava adresa, API se ne pokreće bez dva različita ključa od
bar 32 znaka (`INGEST_API_KEY`, `ADMIN_API_KEY`; `openssl rand -hex 32`).

`SITE_URL` je javna adresa samog sajta (npr. `https://primer.rs`), takođe zadata pri `npm run start`. Od nje se prave kanonski
linkovi i `sitemap.xml`. Bez nje `robots.txt` odbija sve pretraživače, pa probna instalacija ne može greškom da se indeksira.

`CONTACT_EMAIL` je kontakt adresa na stranici "O sajtu" (`/o-sajtu`), takođe zadata pri `npm run start`, bez podrazumevane vrednosti.
Dok nije zadata, tamo piše "Kontakt adresa još nije objavljena.", a stranica je `noindex` i nije u mapi sajta. Adresa iz User-Agent-a
skrepera (`/bot`) trajno vodi na deo te stranice za agencije. Postupak kad agencija traži uklanjanje: `docs/UKLANJANJE-AGENCIJE.md`.

API na javnom sajtu radi pod dva korisnika baze, od kojih nijedan ne može da menja šemu: javni deo pod `kudaputujem_api`, koji
ponude samo čita, a rute `/internal` (upis ponuda, krugova i stanja izvora) pod `kudaputujem_ingest`. Kurs upisuje samo vlasnik baze (`pricing/nbs.py`). Pod vlasnikom baze, ili sa istim
korisnikom za oba dela, odbija da se pokrene. Korisnike prave migracije, bez lozinke. Lozinke se zadaju jednom, posle
`alembic upgrade head`, kao vlasnik baze:

```
psql "<adresa vlasnika>" -c "ALTER ROLE kudaputujem_api LOGIN" -c "\password kudaputujem_api"
psql "<adresa vlasnika>" -c "ALTER ROLE kudaputujem_ingest LOGIN" -c "\password kudaputujem_ingest"
```

`DATABASE_URL` API-ja je zatim adresa prvog, `INGEST_DATABASE_URL` adresa drugog, a za migracije i skripte ostaje adresa
vlasnika. Na ovom računaru, pod vlasnikom baze, `INGEST_DATABASE_URL` može da ostane prazan. Ako hosting ne dozvoljava
migraciji da napravi korisnika, napraviti ga ranije u njegovoj konzoli, pod istim imenom.

## Dokumentacija

* [docs/SERVER.md](docs/SERVER.md): paket za server, prvo pokretanje i nova verzija
* [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): kako delovi rade zajedno
* [docs/PLAN.md](docs/PLAN.md): šta je sledeće i koje su odluke otvorene
* [docs/ISTORIJA.md](docs/ISTORIJA.md): šta je urađeno, poznati problemi, komande
* [docs/decisions/](docs/decisions/): donete odluke
* [docs/design/](docs/design/): pretraga, funkcije sajta, osvežavanje
* [docs/SOURCES.md](docs/SOURCES.md) i [docs/STRATEGIJA-IZVORA.md](docs/STRATEGIJA-IZVORA.md): agencije i kako se do ponuda dolazi

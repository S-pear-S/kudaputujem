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

Kotlin u `apps/api/src/main` je stara verzija API-ja. Ne pokreće se i ne razvija, a briše se na kraju M2 (`docs/PLAN.md`).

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

Testovi sami biraju test bazu (port 5433). Brišu probne ponude iz pregleda, pa ih posle treba ponovo upisati. Ostale provere
(`ruff`, `mypy`, `lint-imports`) su u [docs/ISTORIJA.md](docs/ISTORIJA.md), odeljak 7.

## Dokumentacija

* [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): kako delovi rade zajedno
* [docs/PLAN.md](docs/PLAN.md): šta je sledeće i koje su odluke otvorene
* [docs/ISTORIJA.md](docs/ISTORIJA.md): šta je urađeno, poznati problemi, komande
* [docs/decisions/](docs/decisions/): donete odluke
* [docs/design/](docs/design/): pretraga, funkcije sajta, osvežavanje
* [docs/SOURCES.md](docs/SOURCES.md) i [docs/STRATEGIJA-IZVORA.md](docs/STRATEGIJA-IZVORA.md): agencije i kako se do ponuda dolazi

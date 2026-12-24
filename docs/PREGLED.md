# Lokalni pregled sajta

Pokreće ceo sajt na ovom računaru, nad posebnom bazom za pregled (`postgres-preview`, port 5435).
Razvojna baza (port 5432) i test baza (port 5433) se ne diraju, i ništa se ne preuzima sa sajtova agencija.

Ponude su iz sačuvanih stranica Sole Azura i Oktopoda. Prevoz agencije **PRIMER (izmišljena
agencija)** ne postoji; tu je samo da se vidi red "Prevoz drugih agencija".

Termini u tim stranicama su iz leta 2026 i kasnije, pa API ovde radi kao da je 16.08.2026
(`PREVIEW_TODAY`).

Treba da rade Docker Desktop, `.venv` u korenu i Node. Sve komande su za PowerShell i kreću iz
korena: `cd D:\Kiki\kudaputujem`.

## Jednom komandom

```powershell
powershell -ExecutionPolicy Bypass -File scripts\pregled.ps1
```

Pokreće korake 1 do 3 i otvara sajt u Chrome-u, a u podrazumevanom pregledaču samo ako Chrome-a nema. Sa `-BezPregledaca` ne otvara
ništa, samo ispiše adresu. Ako Docker ne radi ili je neki port zauzet, kaže koji program ga drži i ne pokreće ništa.
Gašenje svega što je pokrenula:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\pregled.ps1 -Ugasi
```

API i sajt rade bez prozora, pa se gase ovom komandom, a ne sa `Ctrl+C`. Dnevnici su u `podaci\dnevnici\pregled` ([PODACI.md](PODACI.md)).
Koraci ispod su isto to, ručno.

## 1. Baza i ponude (prvi prozor)

```powershell
docker compose --profile preview up -d --wait postgres-preview
$env:DATABASE_URL = "postgresql://kudaputujem_preview:kudaputujem_preview@localhost:5435/kudaputujem_preview"
Push-Location apps\api
..\..\.venv\Scripts\python.exe -m alembic upgrade head
Pop-Location
.venv\Scripts\python.exe apps\api\scripts\preview_seed.py
```

Na kraju treba da pišu tri reda, svaki sa "neuspelih 0". Poruka "Nema kursa za EUR u bazi" je
očekivana: koristi se rezervni kurs. Očekivane su i dve poruke
"UZBUNA ... krug nije pouzdan": u sačuvanim stranama ima manje ponuda nego na pravom sajtu. Nalog u adresi je javan nalog baze za pregled
iz `docker-compose.yml`, nije tajna.

## 2. API (isti prozor)

Prvo proveriti da li je port 8080 slobodan. Ova komanda ispisuje program koji ga drži; ako ne
ispiše ništa, port je slobodan:

```powershell
Get-NetTCPConnection -LocalPort 8080 -State Listen -ErrorAction SilentlyContinue |
  ForEach-Object { Get-CimInstance Win32_Process -Filter "ProcessId=$($_.OwningProcess)" } |
  Select-Object ProcessId, Name, CommandLine | Format-List
```

Ako je zauzet, ugasiti taj program (`Ctrl+C` u njegovom prozoru, ili `Stop-Process -Id <ProcessId>`
kad je sigurno da je to stara kopija API-ja). Dok je port zauzet, sajt radi, ali mu odgovara taj drugi
program, možda nad drugim podacima.

```powershell
$env:DATABASE_URL = "postgresql://kudaputujem_api:kudaputujem_api@localhost:5435/kudaputujem_preview"
$env:INGEST_DATABASE_URL = "postgresql://kudaputujem_ingest:kudaputujem_ingest@localhost:5435/kudaputujem_preview"
$env:PREVIEW_TODAY = "2026-08-16"
.venv\Scripts\python.exe -m uvicorn travelapi.app:app --port 8080
```

API ovde radi pod svojim korisnicima baze, kao na javnom sajtu: javni deo samo čita (i beleži klikove), rute `/internal`
upisuju ponude pod `kudaputujem_ingest`, a nijedan ne može da menja šemu.

**Ako se vidi `10048`, stati.** API se nije pokrenuo, jer je port zauzet. Sajt bi ipak radio, ali bi pričao sa
nekim drugim API-jem. Osloboditi port, pa ponoviti komandu. Uspešan start ispisuje `Uvicorn running on http://127.0.0.1:8080`.

Prozor ostaje otvoren. `PREVIEW_TODAY` uz bilo koju drugu bazu ne radi: API tada odbija da se
pokrene.

## 3. Sajt (drugi prozor)

```powershell
cd D:\Kiki\kudaputujem\apps\web
npm install
$env:API_BASE_URL = "http://localhost:8080"
npm run dev
```

`npm install` treba samo prvi put.

## 4. Šta otvoriti

Početna strana: <http://localhost:3000>

* Kefalonija, smeštaj i prevoz druge agencije:
  http://localhost:3000/pretraga?destinationSlug=kefalonija&adults=2
* Hanioti, Vila Penny sa prevozom agencije:
  http://localhost:3000/pretraga?destinationSlug=hanioti&adults=2
* Neos Marmaras, četvoro, samostalan prevoz:
  http://localhost:3000/pretraga?destinationSlug=neos-marmaras&adults=4&transportMode=OWN

Klik na ponudu u rezultatima otvara njenu stranicu. Broj u adresi se menja pri svakom upisu probnih
ponuda, pa do nje treba doći klikom, a ne sačuvanim linkom. Dobar primer je Vila Penny iz Haniotija:

* termin na koji je kliknuto nosi oznaku "Izabrani termin"; strana počinje od vrha;
* svi termini su na jednoj strani, svaki sa svojim datumima, brojem noćenja i prevozom;
* uz termin stoji procena za dvoje (za 28.08. do 07.09.2026: 660 €, odnosno 330 € po osobi), a ispod nje
  cene po tipu sobe, onako kako ih je objavila agencija;
* dugme "Na sajt" vodi na stranicu agencije. To je prava stranica, pa tamo termin i cena mogu biti drugačiji.

Za jednog odraslog nema rezultata: u ovim stranicama nema cene za jednu osobu.

## 5. Gašenje

Posle skripte: `-Ugasi`, kao gore. Posle ručnog pokretanja, u oba prozora `Ctrl+C`, pa u prvom:

```powershell
docker compose --profile preview rm -sf postgres-preview
Remove-Item Env:DATABASE_URL, Env:INGEST_DATABASE_URL, Env:PREVIEW_TODAY
```

Prva komanda gasi samo bazu za pregled; njeni podaci su u memoriji i nestaju sa kontejnerom. Ne koristiti
`docker compose down`: to gasi i razvojnu bazu.

## Ako nešto ne radi

* **Nema rezultata posle nekoliko dana:** ponude starije od 96 sati se ne prikazuju. Skriptu ugasiti i ponovo pokrenuti, ili ponovo
  pokrenuti `preview_seed.py`, sa adresom baze iz koraka 1.
* **`pytest` u toku pregleda:** pokrenuti ga u novom prozoru. U prvom prozoru `DATABASE_URL` pokazuje na bazu
  za pregled, pa bi testovi radili nad njom i obrisali ove ponude.
* **`WinError 10048` pri pokretanju API-ja:** port 8080 je zauzet, vidi korak 2.

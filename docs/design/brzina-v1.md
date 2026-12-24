# Brzina i troškovi

Status: izmereno 19.12.2026, predlog čeka pregled. **[TEH]** je tehničko, **[VLASNIK]** traži odluku.
Prioritet vlasnika ([0006](../decisions/0006-odluke-prikaz-i-osvezavanje.md), tačka 18): pretraga bez kašnjenja, koja podnosi rast, uz male troškove.

## 1. Kratko

* **Pretraga mesta i datuma je brza i sa 300 izvora** (p95 206 ms za jednog korisnika). Stranica ponude i predlozi mesta ne zavise od broja izvora.
* **Posle uzanog upita i keša** (odeljak 3.1): na 100 izvora Grčka traje 0,3 s umesto 0,8 s, a pretraga bez mesta 2 s umesto 6 s. Ponovljena pretraga
  stiže iz memorije za nekoliko desetina milisekundi.
* **Na 300 izvora pretraga bez mesta i dalje ne staje u rok od 5 s** (traje 8 do 10 s), pa daje grešku. Toliko izvora se ne očekuje (odeljak 9, korak 7).
* **Jedna greška je nađena i ispravljena:** pretraga Grčke na 22 izvora trajala je 39 s, a sada 0,6 s (odeljak 4).
* **Nijedan indeks ne nedostaje.** Dobitak su doneli drugačiji upit i keš. Redis ne treba.
* **Rešeno posle merenja:** ograničenje zahteva važi po posetiocu, a spora pretraga ima rok i ne zauzima sve veze (odeljak 5).
* **Trošak:** oko 20 € mesečno za 22 izvora, 37 € za 100 i 71 € za 300, bez PDV-a.

## 2. Kako je mereno

| Šta | Vrednost |
|---|---|
| Alat | k6 2.4.0, `apps/api/scripts/load_test.js` |
| Podaci | `apps/api/scripts/load_seed.py`, izmišljeni, samo u bazi `postgres-load` (port 5436) |
| Baza | PostgreSQL 16, 4 GB memorije, `shared_buffers` 1 GB |
| API i web | jedan uvicorn radnik, pool od 10 veza; `next start`, produkcijski build |
| Računar | Intel sa 4 jezgra i 8 niti, Windows 10, Docker Desktop |

Skup prati `osvezavanje-v1.md`: 350 ponuda po izvoru, 12 termina po ponudi, 3 cene po terminu, cena za 1 do 8 odraslih. Grčka nosi najviše ponuda.
Deset posto ponuda je ugašeno, a deo termina je prošao, popunjen ili nestao.

| | 22 izvora | 100 izvora | 300 izvora |
|---|---|---|---|
| Ponuda | 7.700 | 35.000 | 105.000 |
| Termina | 92.400 | 420.000 | 1.260.000 |
| Redova indeksa cena | 739.200 | 3.360.000 | 10.080.000 |
| Baza na disku | 298 MB | 1,3 GB | 3,7 GB |

**Ograničenja merenja.** Baza, API, web i k6 rade na istom računaru i otimaju se o procesor, pa su brojevi za 16 korisnika lošiji nego na odvojenom serveru.
Server iz odeljka 8 ima drugačiji procesor, pa se posle postavljanja meri ponovo. Broj ponuda po izvoru je pretpostavka. Kod stavki dužih od sekunde ima
malo zahteva (ponekad jedan), pa su p95 i p99 tu samo red veličine. Kolona za 16 korisnika znači 16 zahteva bez prestanka, što je mnogo više od 16 posetilaca.

Ponavljanje merenja:

```powershell
docker compose --profile load up -d --wait postgres-load
$env:DATABASE_URL = "postgresql://kudaputujem_load:kudaputujem_load@localhost:5436/kudaputujem_load"
Push-Location apps\api; ..\..\.venv\Scripts\python.exe -m alembic upgrade head; Pop-Location
.venv\Scripts\python.exe apps\api\scripts\load_seed.py 100
$env:API_RATE_LIMIT_PER_MINUTE = "100000000"
.venv\Scripts\python.exe -m uvicorn travelapi.app:app --port 8099 --no-access-log
# drugi prozor
k6 run -e ONLY=search_typical -e VUS=1 apps/api/scripts/load_test.js
# na kraju
docker compose --profile load rm -sf postgres-load
```

Za brzinu samog upita treba i `RESPONSE_CACHE_SECONDS=0`, a za stavke sporije od 5 s i `PUBLIC_QUERY_TIMEOUT_SECONDS=60`. API se pokreće ponovo pre svake od njih, jer napušteni upiti rade do isteka roka. Punjenje za 300 izvora traje oko 23 minuta.

## 3. Rezultati, posle ispravke

Milisekunde, **p50 / p95 / p99**. Jedan korisnik, bez pauze:

| Stavka | 22 | 100 | 300 |
|---|---|---|---|
| Mesto i mesec dana | 25 / 46 / 53 | 60 / 123 / 167 | 124 / 206 / 284 |
| Cela Grčka, sa filterima | 140 / 173 / 187 | 166 / 2.047 / 2.135 | 380 / 521 / 11.982 |
| Cela Grčka | 147 / 190 / 253 | 889 / 1.020 / 1.099 | 2.530 / 2.786 / 2.820 |
| Bez mesta | 879 / 952 / 957 | 6.300 / 6.612 / 6.639 | 24.781, jedan zahtev |
| Bez mesta, 20. strana po 100 | 899 / 1.008 / 1.071 | 5.760 / 6.094 / 6.124 | 45.511, jedan zahtev |
| `/api/offers/{id}` | 8 / 12 / 15 | 19 / 1.587 / 5.241 (*) | 9 / 15 / 26 |
| `/api/destinations` | 13 / 18 / 23 | 14 / 21 / 27 | 13 / 19 / 23 |
| Strana `/pretraga` (mesto i mesec) | 47 / 90 / 107 | 86 / 167 / 291 | 166 / 295 / 770 |
| Strana `/ponuda` | 26 / 38 / 48 | 29 / 58 / 143 | 32 / 56 / 72 |

(*) Samo 19 zahteva, odmah posle stavke koja je zagušila bazu. Nije svojstvo stranice: pri 16 korisnika isti skup daje p95 169 ms, a na 300 izvora 15 ms.

Šesnaest korisnika odjednom, **zahteva u sekundi (p95)**:

| Stavka | 22 | 100 | 300 |
|---|---|---|---|
| Mesto i mesec dana | 130 (181 ms) | 34 (738 ms) | 30 (889 ms) |
| Cela Grčka, sa filterima | 27 (797 ms) | 12 (9.107 ms) | 7 (3.619 ms) |
| Cela Grčka | 21 (988 ms) | 4 (7.924 ms) | 1,6 (30.724 ms) |
| Bez mesta | 4,6 (5.231 ms) | **svi pali posle 60 s** | **svi pali posle 60 s** |
| `/api/offers/{id}` | 203 (105 ms) | 160 (169 ms) | 185 (149 ms) |
| `/api/destinations` | 297 (74 ms) | 210 (126 ms) | 292 (74 ms) |
| Strana `/pretraga` | 33 (719 ms) | 21 (1.175 ms) | 13 (2.469 ms) |
| Strana `/ponuda` | 47 (483 ms) | 44 (530 ms) | 40 (572 ms) |

**Broj API radnika** (100 izvora, 16 korisnika, zahteva u sekundi):

| Radnika | Mesto i mesec dana | `/api/offers/{id}` | `/api/destinations` |
|---|---|---|---|
| 1 | 52 | 191 | 248 |
| 2 | 50 | 256 | 279 |
| 4 | 53 | 299 | 248 |

Pretragu koči baza, pa više radnika ne pomaže. Ista stavka je u prethodnoj tabeli dala 34, pa razlike do oko 50% ne treba tumačiti.

## 3.1 Posle uzanog upita i keša

Milisekunde, **p50 / p95**, jedan korisnik, **bez keša** (`RESPONSE_CACHE_SECONDS=0`), rok za upit podignut na 60 s da se vidi celo trajanje.
"Pre" je iz odeljka 3. Izuzetak su stavke pretrage na 100 izvora, koje su ponovo izmerene istog dana nad istom bazom, neposredno pre izmene.

| Stavka | 22: pre → posle | 100: pre → posle | 300: pre → posle |
|---|---|---|---|
| Mesto i mesec dana | 25 / 46 → 24 / 39 | 52 / 104 → 39 / 66 | 124 / 206 → 73 / 150 |
| Cela Grčka, sa filterima | 140 / 173 → 73 / 91 | 155 / 1.634 → 99 / 507 | 380 / 521 → 228 / 4.103 |
| Cela Grčka | 147 / 190 → 75 / 96 | 773 / 875 → 292 / 382 | 2.530 / 2.786 → 1.273 / 1.608 |
| Bez mesta | 879 / 952 → 427 / 464 | 5.964 / 5.998 → 1.994 / 2.074 | 24.781 → 9.609 / 9.899 |
| Bez mesta, 20. strana po 100 | 899 / 1.008 → 455 / 643 | 5.921 / 5.933 → 2.001 / 2.031 | 45.511 → 7.786 / 8.415 |
| `/api/offers/{id}` | 8 / 12 → 10 / 16 | 19 / 1.587 → 11 / 18 | 9 / 15 → 12 / 20 |
| `/api/destinations` | 13 / 18 → 15 / 21 | 14 / 21 → 15 / 22 | 13 / 19 → 15 / 20 |
| Strana `/pretraga` | 47 / 90 → 48 / 84 | 93 / 177 → 72 / 119 | 166 / 295 → 121 / 282 |
| Strana `/ponuda` | 26 / 38 → 29 / 38 | 29 / 58 → 31 / 44 | 32 / 56 → 32 / 133 |

Šesnaest korisnika, **zahteva u sekundi (p95)**, i dalje bez keša. Pretraga sada zauzima najviše 6 veza umesto 10, pa ih više čeka red:

| Stavka | 22: pre → posle | 100: pre → posle | 300: pre → posle |
|---|---|---|---|
| Mesto i mesec dana | 130 (181) → 109 (226) | 45 (502) → 65 (337) | 30 (889) → 31 (730) |
| Cela Grčka, sa filterima | 27 (797) → 45 (477) | 8 (7.738) → 12 (2.741) | 7 (3.619) → 7 (9.236) |
| Cela Grčka | 21 (988) → 33 (657) | 4,5 (5.538) → 9 (2.401) | 1,6 (30.724) → 3,5 (8.925) |
| Bez mesta | 4,6 (5.231) → 7,6 (2.923) | svi pali → 2,5 (13.203) | svi pali → 63% palo |
| `/api/offers/{id}` | 203 (105) → 174 (129) | 160 (169) → 174 (125) | 185 (149) → 169 (137) |
| `/api/destinations` | 297 (74) → 232 (97) | 210 (126) → 233 (99) | 292 (74) → 226 (100) |
| Strana `/pretraga` | 33 (719) → 36 (649) | 22 (984) → 25 (840) | 13 (2.469) → 19 (1.286) |
| Strana `/ponuda` | 47 (483) → 46 (499) | 44 (530) → 44 (475) | 40 (572) → 43 (539) |

Razlike do oko 50% ne treba tumačiti (odeljak 3), pa su ponuda, predlozi i strana ponude praktično isti.

**Sa kešom**, 100 izvora, 16 korisnika, zahteva u sekundi (p95):

| Stavka | Bez keša | Sa kešom |
|---|---|---|
| Cela Grčka | 9 (2.401) | 416 (44) |
| Cela Grčka, sa filterima | 12 (2.741) | 598 (45) |
| Bez mesta, uz rok od 5 s | 2,5 (13.203), rok 60 s | 353 (39) |
| `/api/offers/{id}` | 174 (125) | 435 (88) |
| `/api/destinations` | 233 (99) | 841 (32) |
| Mesto i mesec dana | 65 (337) | 67 (372): skripta bira nasumične datume, pa se upit retko ponovi |
| Strane `/pretraga` i `/ponuda` | 25 (840) i 44 (475) | 22 (1.100) i 44 (510): tu vreme troši Next |

**Teške pretrage uz običnog posetioca**, 100 izvora, rok 5 s, `HEAVY=16` kao u odeljku 5:

| Stavka, p95 (neuspelih) | Posle roka i 6 veza | Uz uzak upit | Uz uzak upit i keš |
|---|---|---|---|
| Pretraga mesta i meseca | 5.015 (60%) | 4.851 (20%) | 125 (0%) |
| `/api/offers/{id}`, najduže | 8.327 do 21.557 | 166 | 100 |
| Strana `/ponuda` | 116 do 198 | 105 | 85 |

Redak zastoj zbog privremenih fajlova se više nije pojavio.

**300 izvora, sa kešom i rokom od 5 s:** Grčka daje 476 zahteva u sekundi (35 ms), ali pretraga bez mesta **uvek** daje 503: traje duže od roka, pa nikad ne stigne u
keš. Ostatak sajta uz to radi (mesto i mesec p95 381 ms, strana ponude 168 ms, bez grešaka). Više memorije to ne rešava:

| 300 izvora, bez mesta, samo upit | Vreme |
|---|---|
| Osnova | 8,0 s |
| `work_mem` 64 MB | 6,9 do 7,1 s |
| `work_mem` 256 MB | 6,2 do 6,5 s |
| Isključen JIT | 7,6 do 7,8 s |

## 3.2 Posle rezervacije veza i zagrevanja keša

20.12.2026, 300 izvora, jedan API proces, javni rok 5 s, 1 do 4 odrasla. **p50 / p95 u ms (neuspelih):**

| Stavka | Samo keš, posle brisanja | Uz zagrevanje |
|---|---|---|
| Bez mesta, 1 korisnik | svi 503 | 2 / 3 (0%) |
| Bez mesta, 16 korisnika | svi 503 | 24 / 39 (0%), 630 u sekundi |
| Cela Grčka, 1 korisnik | 2 zahteva, jedan 503, drugi 19 s | 2 / 3 (0%) |
| Cela Grčka, 16 korisnika | 23 / 47 (0%), keš već pun | 24 / 41 (0%), 611 u sekundi |

Jedno zagrevanje je 64 pretrage i trajalo je 54 s bez drugih zahteva.

**Uske pretrage dok 16 korisnika bez prestanka traži ponude bez mesta**, bez keša, p50 / p95 u ms:

| Stavka | Bez mesta sme svih 6 veza | Bez mesta najviše 3 |
|---|---|---|
| Mesto i mesec dana, 1 korisnik | 1.247 / 2.586 | 134 / 325 |
| `/api/offers/{id}`, 1 korisnik | 36 / 151 | 22 / 95 |

## 3.3 Pretraga sa decom

22.12.2026, 100 izvora (`load_seed.py 100`, sada i soba 1/2+2 sa cenom za odraslog, dve dečje cene po uzrastu i bebinom; 2,94 miliona cena,
baza 1,6 GB), dvoje odraslih i dvoje dece (5 i 9 godina), jedan korisnik, bez keša. Meri `apps/api/scripts/party_bench.py`, aplikacija u istom
procesu, bez mreže. **p50 / p95 / najviše, u ms:**

| Stavka | Sa decom | Odgovor |
|---|---|---|
| Mesto i mesec dana | 185 / 2.063 / 2.226 | 200 |
| Cela Grčka | 51 / 71 / 188 | 422 `search_too_broad` (preko 5.000 kandidata) |
| Bez mesta | 43 / 49 / 179 | 422 `search_too_broad` |
| `/api/offers/{id}` | 56 / 97 / 107 | 200 |

Isto mesto, mesec dana, dvoje odraslih bez dece pa sa decom: Hanioti (1.085 ponuda) 166 i 2.067 ms, Pefkohori (498) 67 i 918 ms,
Budva (347) 66 i 636 ms, Krf (46) 48 i 115 ms.

* **Vreme nosi solver, ne baza.** Za Haniote 1.487 termina; solver oko 1,8 s, čitanje i slaganje cena 0,34 s, svi upiti zajedno oko 0,12 s
  (profil kroz `cProfile`). `EXPLAIN ANALYZE` svih upita te pretrage: najduži su izbor termina (23 ms) i cene termina (25 ms, `idx_price_option_departure`).
  **Indeks ne nedostaje.**
* **Solver po terminu košta oko 1,1 ms, ne 0,1 ms** kako je procenjeno u `search-v2.md`, 3.2. Zato mesto sa više od oko 1.500 termina u mesecu
  udara u `search_party_max_solver_seconds` (2 s) i dobija 422, a na 100 izvora je Hanioti tik ispod.
* **Keš rešenja po zahtevu (ZADATAK 104).** Isti ulaz solvera (sve cene termina redom, sastav, noćenja) računa se jednom u zahtevu;
  solver i redosled pretrage se ne menjaju. Na Haniotima je oko 40 % termina istih cena (oko 1.550 različitih ulaza od 2.565 do 2.703 kandidata).
  `apps/api/tests/test_occupancy_same.py` čuva rešenja 600 slučajnih ulaza zapisana pre ubrzanja (cena i raspored soba).

  | Stavka (p50 / p95 / najviše, ms) | Pre | Posle |
  |---|---|---|
  | Mesto i mesec dana | 245 / 2.274 / 2.302 (jedan 422) | 216 / 1.387 / 1.391 |
  | Hanioti, mesec, 3 zahteva | 1.944, 1.754, 1.967 | 1.338, 1.289, 1.524 |

  Faza solvera posle keša oko 800 ms, čitanje cena oko 200 ms. Ispod 1 s se ne ide za sada (odluka (d), PORUKA 082): mesta te veličine na
  100 izvora ima dva, odgovor ima keš 25 min i CDN do 90 min, a rad u više procesa ili preuređenje solvera dodaju složenost i memoriju malom
  serveru. Ponovo se meri u M3 sa pravim izvorima.
* Granica za ponovno merenje je u `apps/api/scripts/party_bench_limits.json`: p95 iz ovog merenja + 50 % (odluka planera).
  Izuzetak je `cela_grcka`: 150 ms, jer odgovara 422 pre solvera, pa p95 zavisi samo od šuma (izmereno 64 do 123 ms uz granicu 106). Skripta pada iznad nje,
  i kad je neki odgovor 500. Pokreće se ručno pre objave, uz isto punjenje:

```powershell
docker compose --profile load up -d --wait postgres-load
$env:DATABASE_URL = "postgresql://kudaputujem_load:kudaputujem_load@localhost:5436/kudaputujem_load"
Push-Location apps\api; ..\..\.venv\Scripts\python.exe -m alembic upgrade head; Pop-Location
.venv\Scripts\python.exe apps\api\scripts\load_seed.py 100      # oko 11 minuta
.venv\Scripts\python.exe apps\api\scripts\party_bench.py         # izlaz 1 iznad granice
docker compose --profile load rm -sf postgres-load
```

## 4. Najsporiji upiti

**Ispravljeno (commit "perf(api): sklanjanje smestaja uz prevoz jednim spajanjem").** Pravilo koje sklanja smeštaj kad ista agencija nudi i prevoz bilo je
`c.transport_included OR NOT EXISTS (...)`. Zbog `OR` Postgres nije mogao da spoji dva skupa, nego je za svaki red ponovo čitao sve: 2.354 puta po 8 ms, uz
630.000 čitanja privremenih strana sa diska. Vreme je raslo sa kvadratom broja termina. Uslov je sada unutar `NOT EXISTS`, što je logički isto.

| Pretraga Grčke, 22 izvora | Pre | Posle |
|---|---|---|
| Upiti jednog zahteva, mereno uzastopno | 38,7 s | 0,6 s |
| k6, jedan korisnik | 13,0 s (jedan zahtev) | p50 147 ms |

Stari i novi upit su dali istovetan odgovor na 41 pretrazi. Test proverava plan upita i pada na starom kodu.

**Šta je bilo ostalo.** Upit bez mesta je prolazio kroz sve vidljive termine, po dva puta: jednom za ukupan broj, jednom za stranu. Pri tome je nosio sve kolone (naslov, adresu, sobe),
pa je deo posla išao na disk. Za svaki termin se čita i red iz indeksa cena: na 100 izvora 1,3 miliona čitanja iz memorije.

**Podešavanja i indeksi ne rešavaju to** (100 izvora, bez mesta):

| Promena | Vreme |
|---|---|
| Osnova | 6,0 do 6,7 s |
| Isključen JIT | 5,4 do 6,1 s |
| Još i `work_mem` 64 MB | 4,9 do 5,0 s |
| Još i pokrivajući indeks nad cenama | 5,0 do 5,1 s |

**Uzak upit u jednom prolazu, urađeno.** Test poredi stari i novi upit nad istim slučajnim skupom, na 144 pretrage. Merenje je u
odeljku 3.1; ispod je prvobitna proba van repoa. Prvo se nose samo kolone za filter i sortiranje, a zbir i strana izlaze iz istog prolaza. Ostale kolone se čitaju
samo za 20 prikazanih redova; to čitanje nije u ovom vremenu, ali je za 20 redova malo. Ponude i ukupan broj su bili isti kao danas.

| | 22: danas → proba | 100: danas → proba | 300: danas → proba |
|---|---|---|---|
| Cela Grčka | 194 → 52 ms | 841 → 241 ms | 3,0 → 0,7 s |
| Bez mesta | 885 → 327 ms | 6,0 → 1,5 s | 33,8 → 4,5 s |

## 5. Nalazi koji nisu brzina jednog upita

| # | Nalaz | Posledica | Predlog |
|---|---|---|---|
| N1 | Ograničenje je 120 zahteva u minutu po adresi, a sve strane stižu API-ju sa adrese web servera. `/pretraga` troši dva zahteva | **ceo sajt staje na oko 60 pretraga u minutu**, za sve posetioce zajedno | **rešeno**, vidi ispod |
| N2 | Upit nema rok. Kad posetilac odustane, baza nastavlja da radi | 16 teških pretraga zauzme svih 10 veza, pa staju i stranice ponuda | **rešeno**, vidi ispod |
| N3 | `/pretraga` i `/ponuda` šalju `no-store` | Cloudflare ne sme da ih čuva | zaglavlje iz odeljka 7 |
| N4 | API ne sažima odgovor: 19,6 KB, a sa gzip-om 1,9 KB | malo, jer web i API rade na istom serveru; predlozi mesta su mali | sažimanje na Cloudflare-u ili serveru ispred API-ja, ne u Python-u |
| N5 | Prošli termini ostaju u bazi zauvek | skup za pretragu raste i kad broj izvora ne raste | za godinu dana proveriti udeo prošlih termina; tada arhiva ili delimičan indeks |

**N1, rešenje.** Web prosleđuje API-ju zaglavlje `X-Forwarded-For` svog posetioca, a uvicorn ga čita samo sa adresa iz `FORWARDED_ALLOW_IPS`.
Izabrano umesto zajedničke tajne jer uvicorn to već ume, nema ključa koji može da procuri, a isto pravilo važi i za proxy ispred API-ja i za brojanje
klikova. Jedna pretraga je sada jedan zahtev, jer ime mesta stiže u njenom odgovoru. Uslovi za produkciju su u `apps/web/README.md`.

**N2, rešenje.** Na javnim rutama upit ima rok od 5 s, a toliko se najduže čeka i slobodna veza. Posle toga ide 503. Sam rok nije bio dovoljan: pretrage su i dalje
držale svih 10 veza. Zato pretraga sme da zauzme najviše 6. Mereno na 100 izvora: 16 korisnika bez prestanka traži ponude bez mesta, a
jedan posetilac otvara ostalo (`HEAVY=16`, `VUS=1`, po 20 s). Vrednosti su **zahtevi sa statusom 200 (p95)**:

| Stavka | Bez roka | Samo rok | Rok i 6 veza, tri merenja |
|---|---|---|---|
| Strana `/ponuda` (*) | 0 (60 s) | 5 (5,7 s) | 203 (172 ms), 40 (198 ms), 254 (116 ms) |
| `/api/offers/{id}` | 0 (60 s) | 1 (5,0 s) | 52 (1,2 s), 517 (39 ms), 222 (45 ms) |
| `/api/destinations` | 0 (60 s) | 2 (5,0 s) | 718 (44 ms), 939 (36 ms), 795 (55 ms) |
| Pretraga mesta i meseca | 0 (60 s) | 1 (5,0 s) | 2, 2 i 1 (5 s) |

(*) Kad API vrati 503, strana i dalje ima status 200, sa porukom o grešci, pa k6 to ne broji kao grešku. Pet strana u koloni "Samo rok" stiglo je posle
5 s, dakle najverovatnije sa tom porukom.

Šta ostaje:

* **Dva od šest mesta su samo za pretragu mesta ili smeštaja** (urađeno posle ovog merenja). Pretrage cele zemlje i one bez mesta zajedno zauzmu najviše
  četiri, a one bez mesta najviše tri, pa teške pretrage ne mogu da ostave uske bez veze.
* **Redak zastoj.** U svakom od tri merenja po jedan `/api/offers/{id}` nije uspeo, a najduže se čekalo 21 s. Teška pretraga piše privremene fajlove, pa zaguši
  disk, a Postgres ne može da prekine upit usred upisa: neki su trajali i 27 s umesto 5. Uzak upit piše mnogo manje i zastoj se
  posle njega nije ponovio.
* Rok važi za jedan upit, a pretraga ih ima dva, pa zajedno sa čekanjem može da traje do oko 15 s.

Strana `/pretraga` ima 176 KB, a sažeta 36 KB. Next je već sažima. Slika nema.

## 6. Predlog budžeta [TEH]

Meri se na serveru, bez keša, za jednog korisnika:

| Stavka | p95 | Na 100 izvora, posle izmena |
|---|---|---|
| Pretraga mesta, ponuda, predlozi | 200 ms | ispunjeno |
| Pretraga zemlje ili bez mesta | 500 ms | zemlja da (0,4 s); bez mesta prvi put 2 s, iz keša ispunjeno |
| Strana `/pretraga` i `/ponuda`, do prvog bajta | 500 ms | ispunjeno, osim prve pretrage bez mesta |
| Cela strana kod posetioca | 1 s | nije mereno; zavisi od mreže |
| Najduži dozvoljen upit | 5 s, pa prekid | ispunjeno |

Provera pre objavljivanja i posle svake veće promene pretrage: ista k6 skripta nad 100 izvora. Ne ide u redovne testove, jer zavisi od računara.

## 7. Slojevi keša [TEH]

Cene se menjaju jednom dnevno, pa isti odgovor važi satima. Redosled je po dobiti i jednostavnosti:

| Sloj | Šta čuva | Rok | Kad se prazni | Stanje |
|---|---|---|---|---|
| 1. Uzak upit (odeljak 4) | ništa, samo ubrzava | | | urađeno |
| 2. Memorija API procesa | odgovore pretrage, ponude i predloga, najviše 32 MB | 25 min | kraj uspešnog kruga, nov kurs, isključen izvor | urađeno |
| 3. CDN, `/api/*` | iste odgovore | 5 min, pa do 1 h star odgovor dok se nov ne pripremi | sam od sebe | zaglavlje postoji |
| 4. CDN, strane | `/pretraga` i `/ponuda` | isto | sam od sebe | čeka hosting |

* **Zbir rokova je 90 minuta**, koliko je vlasnik dozvolio. Čuva ga test.
* **Pražnjenje sloja 2:** kraj kruga i promena kursa menjaju broj u tabeli `data_version`, a svaki proces ga proverava na 5 sekundi. Dan je deo ključa, jer od njega
  zavisi šta je isteklo. Krug koji nije uspešan ne briše keš.
* **Zagrevanje** (`warmup.py`): kad podaci posle kraja kruga ili novog kursa miruju 30 sekundi, i posle toga na svakih 20 minuta, jer odgovor u kešu važi 25. Računa
  pretragu bez mesta i 10 država za 1 do 4 odrasla, i 20 mesta sa najviše ponuda za dvoje, jednu po jednu i sa rokom od 60 s. Spisak je iz broja ponuda; o
  posetiocima se ništa ne beleži. Svaki API proces zagreva svoj keš.
* **Šta zagrevanje ne pokriva:** pretragu bez mesta sa datumima ili filterima, i vreme od brisanja keša do kraja zagrevanja. Na 300 izvora je to i dalje 503.
* **Isti upit u isto vreme računa samo jedan zahtev**, a ostali čekaju njegov odgovor. Bez toga posle brisanja svi pokrenu istu tešku pretragu i nijedna ne stigne pre roka.
* **Zaglavlje je `CDN-Cache-Control`**, odvojeno od onog za pregledač (60 s). Na Cloudflare-u `s-maxage` isključuje `stale-while-revalidate`, a ovde oba rade.
  Cloudflare sam po sebi ne čuva JSON, pa treba i pravilo koje poštuje zaglavlje. Ponašanje je iz dokumentacije; na pravom Cloudflare-u nije probano.
* **Strane još ne nose zaglavlje.** Kad API vrati 503, strana i dalje ima status 200 sa porukom o grešci, a Next zaglavlje postavlja po adresi, ne po ishodu. CDN bi tako
  grešku čuvao i do sat vremena. Prvo greška mora da dobije svoj status, ili da je proxy razlikuje.
* **Broj klikova uz ponudu** kasni najviše isto toliko. Klik preko `/go/...` se ne čuva.
* **Uklanjanje agencije:** iz API-ja nestaje za 5 sekundi. Kad postoji CDN, njegov keš se tada briše ručno.

**Redis: ne sada.** Jedan server i nekoliko procesa nemaju šta da dele što ne može Postgres ili memorija procesa. Uvodi se kad bude više API servera, ili
kad ograničenje po adresi mora da važi za sve procese zajedno.

**Radnici i veze:** 2 uvicorn radnika, po 10 veza, i najviše 2 do 3 teška upita po jezgru baze. Više radnika pomaže samo stranici ponude.

## 8. Trošak hostinga

Sve na jednom serveru: Postgres, API, web, skreper i tajmer. Cene su sa zvaničnih stranica 19.12.2026, bez PDV-a i bez domena.

| | 22 izvora | 100 izvora | 300 izvora |
|---|---|---|---|
| Hetzner Cloud | CPX22: 2 vCPU, 4 GB, 80 GB | CPX32: 4 vCPU, 8 GB, 160 GB | CPX42: 8 vCPU, 16 GB, 320 GB |
| Server | 16,99 € | 30,49 € | 59,49 € |
| Dnevna kopija servera, 7 dana (20% cene servera) | 3,40 € | 6,10 € | 11,90 € |
| Cloudflare Free | 0 | 0 | 0 |
| Sentry Developer: 5.000 grešaka, 1 provera dostupnosti, 1 provera zakazanog posla | 0 | 0 | 0 |
| **Mesečno** | **oko 20 €** | **oko 37 €** | **oko 71 €** |

* **Zašto te veličine:** indeks cena treba da stane u memoriju (0,2, 0,9 i 2,6 GB), uz web, API i skreper. Sačuvani HTML (1, 4 i 13 GB) staje na disk.
* **Jeftinija serija CX** ima iste veličine za 5,99, 8,99 i 16,49 €, ali je 19.12.2026. pisalo da nije dostupna. Ako se vrati, trošak je upola manji ili još niži.
* **Odnos 20% za kopiju** je izračunat iz najmanje cene na stranici (1,098 € uz server od 5,49 €). Proveriti pre kupovine.
* Kopija je na istom nalogu kao server. Zato jednom dnevno i izvoz baze na drugo mesto; cena tog prostora nije uračunata.
* **Uptime Kuma** je besplatna, ali mora da radi na drugom serveru (najmanji je 5,49 €), jer pokvaren server ne može sam da javi da ne radi. Za početak je dovoljna provera
  dostupnosti iz Sentry-ja.
* Saobraćaj: 20 TB mesečno je uključeno. Uz 36 KB po strani to je više od 500 miliona strana.

**Ponovljen pregled cena, 24.12.2026.** Cene je prikupio planer, bez PDV-a, mesečno, za 4 vCPU i 8 GB. Pre kupovine ih treba ponovo proveriti.

| Ponuda | Cena | Napomena |
|---|---|---|
| Hetzner CPX32 | 35,49 € | poskupeo sa 30,49 € od pregleda iznad; disk 160 GB |
| Hetzner CX33 | 8,49 € | ne može da se poruči |
| OVHcloud VPS-2 | 8,49 € | disk 75 GB |
| netcup VPS 1000 G12.5 | oko 14 € | disk 128 GB |
| Contabo Cloud VPS 4 | oko 6,40 € | disk 100 GB, sporiji SSD |

Proba sa 100 izmišljenih izvora ([sirenje-v1](sirenje-v1.md)) pokazuje da su za početak dovoljna i 2 vCPU i 4 GB, i da za 12 meseci treba oko 27 GB diska. Svaka ponuda iz
tabele to pokriva.

**Koliko posetilaca to nosi.** Saobraćaj još ne postoji, pa ga ne pogađamo. Na razvojnom računaru je 100 izvora dalo 21 stranu pretrage u sekundi, bez keša i sa k6 na istom
procesoru. Server CPX32 ima upola manje niti. I četvrtina toga (5 u sekundi) je oko 18.000 strana na sat. To važi za pretragu mesta.

Izvori: [Hetzner CPX](https://www.hetzner.com/cloud/regular-performance/), [Hetzner CX](https://www.hetzner.com/cloud/cost-optimized/),
[Cloudflare planovi](https://www.cloudflare.com/plans/), [šta Cloudflare čuva](https://developers.cloudflare.com/cache/concepts/default-cache-behavior/),
[broj pravila](https://developers.cloudflare.com/cache/how-to/cache-rules/), [najkraći rok](https://developers.cloudflare.com/cache/how-to/edge-browser-cache-ttl/),
[stale-while-revalidate](https://developers.cloudflare.com/cache/concepts/revalidation/),
[CDN-Cache-Control](https://developers.cloudflare.com/cache/concepts/cdn-cache-control/), [Sentry](https://sentry.io/pricing/).

## 9. Redosled izrade

| Korak | Sadržaj | Veličina | Kada |
|---|---|---|---|
| 1 | N1 i N2: ograničenje po pravom posetiocu, rok za upit | mala | urađeno |
| 2 | Uzak upit u jednom prolazu, uz poređenje sa starim na istom skupu | srednja | urađeno |
| 3 | Keš u API-ju sa brojem verzije | srednja | urađeno |
| 4 | Zaglavlja i pravilo na Cloudflare-u | mala | uz hosting i domen |
| 5 | Ponovno merenje na pravom serveru | mala | posle postavljanja |
| 6 | Zagrevanje keša posle kruga, sa dužim rokom; ograničen broj veza za teške pretrage | srednja | urađeno |
| 7 | Pretraga bez mesta sa filterima: zbir po ponudi unapred | srednja | samo ako merenje na 100 izvora pokaže potrebu |

Korak 7 je predlog. Na 100 izvora pretraga bez mesta traje 2 s i staje u rok, a na 300 traje 8 do 10 s i uvek daje 503. Zagrevanje rešava početnu pretragu, ali ne i
svaku kombinaciju filtera; zbir po ponudi rešava oba.

Vlasnik je 20.12.2026. odredio oko 100 agencija kao gornju granicu ([0006](../decisions/0006-odluke-prikaz-i-osvezavanje.md), tačka 24). Zato se zbog 300 izvora ništa ne pravi, a ti brojevi ostaju kao rezerva.

## 10. Odluke

Odgovori vlasnika, 19.12.2026 ([0006](../decisions/0006-odluke-prikaz-i-osvezavanje.md), tačke 19 do 21):

| # | Pitanje | Odluka |
|---|---|---|
| 1 | Da li posetilac sme da vidi odgovor star do oko sat i po | da; posle svakog uspešnog kruga keš se briše |
| 2 | Pretraga bez mesta: ostaje, ili forma traži mesto | ostaje, uz ubrzanje |
| 3 | Hosting | odlučuje se kasnije; predlog je Hetzner i Cloudflare Free |

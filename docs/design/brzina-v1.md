# Brzina i troškovi

Status: izmereno 19.12.2026, predlog čeka pregled. **[TEH]** je tehničko, **[VLASNIK]** traži odluku.
Prioritet vlasnika ([0006](../decisions/0006-odluke-prikaz-i-osvezavanje.md), tačka 18): pretraga bez kašnjenja, koja podnosi rast, uz male troškove.

## 1. Kratko

* **Pretraga mesta i datuma je brza i sa 300 izvora** (p95 206 ms za jednog korisnika). Stranica ponude i predlozi mesta ne zavise od broja izvora.
* **Pretraga cele zemlje ili bez mesta je spora**: sa 100 izvora 1 s i 6 s, sa 300 izvora 2,5 s i 25 s. Do nje vodi i prazna forma na početnoj.
* **Jedna greška je nađena i ispravljena:** pretraga Grčke na 22 izvora trajala je 39 s, a sada 0,6 s (odeljak 4).
* **Nijedan indeks ne nedostaje.** Sledeći dobitak je drugačiji upit (oko 3 do 7 puta brže, probano), pa keš. Redis ne treba.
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

Za stavke sporije od 5 s treba i `PUBLIC_QUERY_TIMEOUT_SECONDS=60`. API se pokreće ponovo pre svake od njih, jer napušteni upiti rade do isteka roka. Punjenje za 300 izvora traje oko 23 minuta.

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

## 4. Najsporiji upiti

**Ispravljeno (commit "perf(api): sklanjanje smestaja uz prevoz jednim spajanjem").** Pravilo koje sklanja smeštaj kad ista agencija nudi i prevoz bilo je
`c.transport_included OR NOT EXISTS (...)`. Zbog `OR` Postgres nije mogao da spoji dva skupa, nego je za svaki red ponovo čitao sve: 2.354 puta po 8 ms, uz
630.000 čitanja privremenih strana sa diska. Vreme je raslo sa kvadratom broja termina. Uslov je sada unutar `NOT EXISTS`, što je logički isto.

| Pretraga Grčke, 22 izvora | Pre | Posle |
|---|---|---|
| Upiti jednog zahteva, mereno uzastopno | 38,7 s | 0,6 s |
| k6, jedan korisnik | 13,0 s (jedan zahtev) | p50 147 ms |

Stari i novi upit su dali istovetan odgovor na 41 pretrazi. Test proverava plan upita i pada na starom kodu.

**Šta je ostalo.** Upit bez mesta prolazi kroz sve vidljive termine, po dva puta: jednom za ukupan broj, jednom za stranu. Pri tome nosi sve kolone (naslov, adresu, sobe),
pa deo posla ide na disk. Za svaki termin se čita i red iz indeksa cena: na 100 izvora 1,3 miliona čitanja iz memorije.

**Podešavanja i indeksi ne rešavaju to** (100 izvora, bez mesta):

| Promena | Vreme |
|---|---|
| Osnova | 6,0 do 6,7 s |
| Isključen JIT | 5,4 do 6,1 s |
| Još i `work_mem` 64 MB | 4,9 do 5,0 s |
| Još i pokrivajući indeks nad cenama | 5,0 do 5,1 s |

**Uzak upit u jednom prolazu, probano van repoa.** Prvo se nose samo kolone za filter i sortiranje, a zbir i strana izlaze iz istog prolaza. Ostale kolone se čitaju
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

* **Pretrage i dalje čekaju jedna drugu.** Teške zauzmu svih 6 mesta, pa i pretraga jednog mesta uglavnom dobije 503. To rešavaju koraci 2 i 3 iz odeljka 9.
* **Redak zastoj.** U svakom od tri merenja po jedan `/api/offers/{id}` nije uspeo, a najduže se čekalo 21 s. Teška pretraga piše privremene fajlove, pa zaguši
  disk, a Postgres ne može da prekine upit usred upisa: neki su trajali i 27 s umesto 5. Uzak upit piše mnogo manje.
* Rok važi za jedan upit, a pretraga ih ima dva, pa zajedno sa čekanjem može da traje do oko 15 s.

Strana `/pretraga` ima 176 KB, a sažeta 36 KB. Next je već sažima. Slika nema.

## 6. Predlog budžeta [TEH]

Meri se na serveru, bez keša, za jednog korisnika:

| Stavka | p95 | Danas na 100 izvora |
|---|---|---|
| Pretraga mesta, ponuda, predlozi | 200 ms | ispunjeno |
| Pretraga zemlje ili bez mesta | 500 ms | ne: 1 s i 6,6 s |
| Strana `/pretraga` i `/ponuda`, do prvog bajta | 500 ms | ispunjeno za mesto, ne za zemlju |
| Cela strana kod posetioca | 1 s | nije mereno; zavisi od mreže |
| Najduži dozvoljen upit | 5 s, pa prekid | ispunjeno, osim kad je disk zagušen |

Provera pre objavljivanja i posle svake veće promene pretrage: ista k6 skripta nad 100 izvora. Ne ide u redovne testove, jer zavisi od računara.

## 7. Slojevi keša [TEH]

Cene se menjaju jednom dnevno, pa isti odgovor važi satima. Redosled je po dobiti i jednostavnosti:

| Sloj | Šta čuva | Rok | Kad se prazni |
|---|---|---|---|
| 1. Uzak upit (odeljak 4) | ništa, samo ubrzava | | |
| 2. Memorija API procesa | odgovor pretrage po parametrima, najviše oko 500 odgovora (oko 10 MB) | 10 min | posle upisa kruga |
| 3. Cloudflare, besplatan plan | strane `/pretraga`, `/ponuda` i `/api/destinations` | 5 min, pa do 1 h star odgovor dok se nov ne pripremi | sam od sebe |

* **Pražnjenje sloja 2:** upis kruga menja broj verzije u bazi, a proces ga proverava na nekoliko sekundi. Radi i sa više radnika. Dan je deo ključa, jer od njega
  zavisi šta je isteklo.
* **Zagrevanje:** posle kruga se unapred traže početna pretraga i 20 najčešćih mesta, pa prvi posetilac ne čeka.
* **Cloudflare sam po sebi ne čuva HTML ni JSON.** Treba pravilo (besplatan plan ima 10) koje poštuje naše zaglavlje
  `public, max-age=300, stale-while-revalidate=3600`. Dva ograničenja iz dokumentacije: `s-maxage` isključuje `stale-while-revalidate`, a rok zadat u samom pravilu je na
  besplatnom planu najmanje 2 sata. Zato rok zadajemo mi, u zaglavlju.
* **Nije provereno:** da li Next 15 dozvoljava to zaglavlje na stranama koje pravi na zahtev. Ako ne, dodaje ga server ispred njega.
* **Posledica za cenu:** posetilac može da vidi cenu staru najviše oko sat i po duže nego danas. Uz ponudu već piše kad je ažurirana. Kad se uvede pristanak na kolačiće, odgovor sa
  `Set-Cookie` se ne čuva, pa kolačić mora da postavlja pregledač.
* **Broj klikova uz ponudu** (zadatak 063) kasni isto toliko. To je prihvatljivo. Sam klik ide preko `/go/...` i ne sme da se čuva.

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

**Koliko posetilaca to nosi.** Saobraćaj još ne postoji, pa ga ne pogađamo. Na razvojnom računaru je 100 izvora dalo 21 stranu pretrage u sekundi, bez keša i sa k6 na istom
procesoru. Server CPX32 ima upola manje niti. I četvrtina toga (5 u sekundi) je oko 18.000 strana na sat. To važi za pretragu mesta.

Izvori: [Hetzner CPX](https://www.hetzner.com/cloud/regular-performance/), [Hetzner CX](https://www.hetzner.com/cloud/cost-optimized/),
[Cloudflare planovi](https://www.cloudflare.com/plans/), [šta Cloudflare čuva](https://developers.cloudflare.com/cache/concepts/default-cache-behavior/),
[broj pravila](https://developers.cloudflare.com/cache/how-to/cache-rules/), [najkraći rok](https://developers.cloudflare.com/cache/how-to/edge-browser-cache-ttl/),
[stale-while-revalidate](https://developers.cloudflare.com/cache/concepts/revalidation/), [Sentry](https://sentry.io/pricing/).

## 9. Redosled izrade

| Korak | Sadržaj | Veličina | Kada |
|---|---|---|---|
| 1 | N1 i N2: ograničenje po pravom posetiocu, rok za upit | mala | urađeno |
| 2 | Uzak upit u jednom prolazu, uz poređenje sa današnjim na istom skupu | srednja | pre objavljivanja |
| 3 | Keš u API-ju sa brojem verzije i zagrevanje | srednja | pre objavljivanja |
| 4 | Zaglavlja i pravilo na Cloudflare-u | mala | uz hosting i domen |
| 5 | Ponovno merenje na pravom serveru | mala | posle postavljanja |
| 6 | Zbir po ponudi unapred, ili arhiva prošlih termina | srednja | kad merenje pokaže, oko 300 izvora |

Na 300 izvora pretraga bez mesta i posle koraka 2 traje oko 4,5 s. Do koraka 6 je drže korak 3 i zagrevanje: sporo je samo prvo otvaranje posle kruga.

## 10. Odluke

| # | Pitanje | Predlog |
|---|---|---|
| 1 | **[VLASNIK]** Da li posetilac sme da vidi odgovor star do oko sat i po više nego danas, da bi strana bila brza | da, jer se cene osvežavaju jednom dnevno |
| 2 | **[VLASNIK]** Pretraga bez mesta: ostaje, ili forma traži mesto | ostaje, uz korake 2 i 3 |
| 3 | **[VLASNIK]** Hosting | Hetzner i Cloudflare Free; veličina po broju izvora, kupuje se na kraju |

# Funkcije sajta: spisak, veličina i redosled

Status: predlog, čeka pregled. Nastavak `docs/PLAN.md` (M2 do M5). Izgled nije ovde: radi se poslednji, u M6.

**[VLASNIK]** menja šta korisnik vidi, a odluka još nije doneta. **[0006]** je odlučeno: [0006](../decisions/0006-odluke-prikaz-i-osvezavanje.md). **[TEH]** je tehničko.
**Veličina** je broj zadataka od oko 30 minuta, gruba procena. **Talas** je redosled (odeljak 6).

## 1. Stranica detalja ponude

**A1, A2 i A3 su urađeni** (`apps/api/src/travelapi/offer/`, `apps/web/app/ponuda/`). Klik na red vodi na ovu stranicu, a dugme
"Na sajt" ostaje u redu. **A5** je urađen i u rezultatima i na detaljima (zadatak 054). **A4** je urađen (zadatak 087):
svaki termin na detaljima nosi `transportOptions`, po istom pravilu i istim upitom kao u pretrazi. Puni se samo uz aktivan
termin bez prevoza; popunjen, istekao i termin sa prevozom ga imaju praznog. Poređenje ga ne nosi.

| # | Funkcija | Zavisi od | Veličina | Talas | |
|---|---|---|---|---|---|
| A1 | `GET /api/offers/{id}`: ponuda, svi termini, cene, doplate, prevoz; urađeno (`apps/api/src/travelapi/offer/`, `tests/test_offer_detail.py`) | ništa | 3 | 1 | [TEH] |
| A2 | Stranica `/ponuda/{id}-{slug}` sa sadržajem ispod; urađeno (`apps/web/app/ponuda/[idSlug]/`, `tests/ponuda.test.tsx`) | A1 | 3 | 1 | [0006] |
| A3 | Ponuda koje više nema, ili čiji je izvor isključen; urađeno (isto mesto kao A2) | A2 | 1 | 1 | [0006] |
| A4 | Prevoz drugih agencija po terminu (pravilo iz `search-v1.md`, odeljak 8); urađeno (zadatak 087) | A2 | 1 | 2 | [TEH] |
| A5 | Istekle i popunjene ponude: oznaka 7 i 30 dana, u rezultatima i na detaljima (odeljak 1.1); urađeno (zadatak 054) | A3 | 4 | 2 | [0006] |

**Šta prikazuje:**

* **Termini:** svi budući, sa datumima, noćenjima, mestom polaska, prevozom i uslugom.
* **Cene:** po sobi i po slotu (odrasli, dete sa uzrastom, beba, pomoćni ležaj, cela jedinica), uz osnovu: po
  osobi ili po jedinici, za boravak ili po noći. Stara cena i popust samo kad ih agencija ističe.
* **Doplate:** obavezne odvojeno od opcionih; iznos, jedinica i gde se plaća. Doplata bez iznosa piše se bez iznosa.
* **Uključeno i nije uključeno**, opis i pogodnosti.
* **Procena za sastav** iz pretrage, sa istim tekstom kao u rezultatima.
* **Link ka agenciji**, ime agencije i "Ažurirano pre X".

**Šta podaci danas nose:** adapteri ne popunjavaju zvezdice, opis, slike ni spisak uključenog. Prazan odeljak se ne
prikazuje, a praznina se nikad ne tumači kao "nije uključeno".

**Odluke:**
* Slike: verdikt za oba uključena izvora (V7) kaže da se njihove slike ne preuzimaju i ne prikazuju. Stranica je zato danas bez slika.
* Uz novi izgled dolaze slike mesta, a slike smeštaja kad postoji dozvola ili licenca. Mapa je kasnija funkcija ([0006], tačka 38). Predlog: [slike-v1](slike-v1.md).
* A3: dok traje rok iz 1.1, strana se prikazuje sa oznakom "Isteklo" ili "Popunjena". Posle roka piše "Ova ponuda više nije na sajtu agencije".
  Uz oznaku stoji i poslednja cena, jasno označena; posle roka cene nema. Popunjena, i svaka kojoj je rok prošao, imaju link na pretragu istog odredišta. Istekla nema link ni ka agenciji ni ka novoj pretrazi (odluka vlasnika 24.12.2026).
* Ponuda koju nismo videli duže od 96 sati, a ne znamo da je nestala: piše da su podaci zastareli, bez cene. Isključen izvor ili agencija: 404.

### 1.1 Istekle i popunjene ponude

| Stanje | Kad nastaje | Prikazuje se | Računa se od |
|---|---|---|---|
| Istekla, termin prošao | `start_date` je pre današnjeg dana | 7 dana | `start_date` |
| Istekla, nestala | uspešan krug je pročitao sajt, a termina ili ponude nema | 7 dana | `gone_at` |
| Popunjena | agencija piše da je rasprodato ili popunjeno | 30 dana | `sold_out_at` |

**Predlog modela [TEH].** Stanje se vodi **po terminu**, jer jedan termin može da bude popunjen dok se drugi prodaje. Na `departure` idu dve kolone:

| Kolona | Upisuje se | Briše se |
|---|---|---|
| `gone_at TIMESTAMPTZ NULL` | kad uspešan krug ne vidi termin, ili celu njegovu ponudu | kad se termin ponovo pojavi |
| `sold_out_at TIMESTAMPTZ NULL` | kad agencija prvi put napiše da je popunjen | kad ponovo ima mesta |

* **Nema kolone za status.** Iz dva datuma i `start_date` stanje je uvek jednoznačno, a zapisan status bi svakog dana mogao da zastari.
  Postojeće `is_available` znači isto što i prazan `sold_out_at`, pa se uklanja kad ga pretraga više ne čita. **Urađeno (zadatak 103):** pretraga, predlozi i mapa sajta čitaju samo `sold_out_at`, kolona je obrisana migracijom 0028, a ugovor sa adapterom (`DepartureIn.is_available`) ostaje i upisuje se u `sold_out_at`.
* **Ako važi više stanja:** prošao termin je uvek istekla. Inače popunjena ima prednost nad nestalom, jer agencije popunjen termin često posle sklone.
* **Termin se ne briše pri izmeni ponude** (urađeno 19.12.2026, migracija V14). Termini se uparuju po datumima i mestu polaska
  (`apps/api/src/travelapi/ingest/writer.py`), a nestao ostaje u bazi sa poslednjom cenom.
* **Ponuda** je nestala kad su svi njeni termini nestali; `offer.is_active` ostaje kao i do sada.
* **U rezultatima** takvi redovi idu posle aktivnih, sa poslednjom cenom koja je jasno označena (npr. "poslednja cena pre isteka"), bez uticaja na broj pronađenih ponuda. Ne ulaze u poređenje ni u kombinacije.
  Jedan red je i dalje jedna ponuda: dok ima aktivan termin koji odgovara filterima, red je aktivan, a ostali termini su na stranici detalja.
* **Šta nije "nestala":** ponuda koju nismo videli jer je krug pao ili je SUSPECT. Ona ostaje aktivna do 96 sati, pa se sklanja bez oznake. Ponude agencije koja
  je tražila uklanjanje, ili je izvor isključen, nestaju odmah.
* **Popunjena** danas ne može da se pojavi, jer nijedan adapter ne čita taj podatak. Prvo treba utvrditi kako ga koja agencija piše.

## 2. Poređenje

| # | Funkcija | Zavisi od | Veličina | Talas | |
|---|---|---|---|---|---|
| B1 | Pouzdano prepoznavanje istog smeštaja: popravka približnog poklapanja i pregled parova koji čekaju potvrdu | više izvora (M3) | 4 | 3 | [TEH] |
| B2 | Stranica smeštaja: ponude svih agencija za isti objekat, po terminu; odbijeno kao posebna stranica, ADR 0006 tačka 33 (isti smeštaj je odeljak na detaljima, zadatak 059) | B1, A1 | 3 | 3 | [VLASNIK] |
| B3 | U redu rezultata "još N agencija za ovaj smeštaj" | B2 | 1 | 3 | [VLASNIK] |
| B4 | Izbor do 4 ponude i prikaz jedne pored druge; urađeno | A1 | 3 | 2 | [0006] |

* **B1 je uslov, ne dodatak.** Pogrešno spojen hotel je gori od duplikata. Približno poklapanje danas retko radi, jer
  poredi skraćeno ime sa punim (`docs/ISTORIJA.md`, odeljak 6). Ispod praga se ne spaja; par čeka ručnu potvrdu.
* **Urađeno na stranici detalja** (zadatak 059): odeljak "Isti smeštaj kod drugih agencija" zamenjuje posebnu stranicu iz B2. Iz svake ponude
  druge agencije uzima se termin najbliži izabranom terminu ove, a bez izabranog prvom aktivnom. Razlika u ceni piše samo u istoj valuti, a sve što se razlikuje je navedeno.
* Sole Azur i Oktopod u sačuvanim stranicama nemaju nijedan zajednički smeštaj, pa se B2 i B3 ne mogu ni probati
  dok ne stigne više izvora.
* **Poređenje je pošteno samo na istoj osnovi:** isti sastav, broj noći, usluga i prevoz. Kad se nešto razlikuje,
  razlika mora da piše, naročito doplate koje nisu u ceni.
* Značenje kapacitetnih kolona (odluka 4 u `docs/PLAN.md`) mora da bude rešeno pre B2, inače dva izvora za isti hotel mogu
  dati različite cene iako su iste.
* **B4, urađeno:** izabrane ponude stoje u adresi, svaka sa svojim terminom (`/poredi?ids=12-345,45-678`). Link može da se pošalje, a
  ništa se ne čuva u pregledaču. Dugme "nazad" zato vraća i raniji izbor, pa detalji imaju link "Na rezultate pretrage" koji čuva nov.
* Dva termina iste ponude su dva mesta od četiri. Termin koga više nema ne zamenjuje se drugim, nego to piše u koloni.

## 3. Pretraga

| # | Funkcija | Zavisi od | Veličina | Talas | |
|---|---|---|---|---|---|
| C1 | Strana imena u predlozima, preko tabele aliasa; urađeno (`geo/suggest.py`) | ništa | 1 | 1 | [TEH] |
| C2 | Tolerancija na greške u kucanju (`pg_trgm`); urađeno (`geo/suggest.py`) | C1 | 1 | 1 | [TEH] |
| C3 | "Da li ste mislili: Halkidiki?" kad nema tačnog pogotka; urađeno (`geo/suggest.py`) | C2 | 1 | 1 | [VLASNIK] |
| C4 | Broj ponuda uz predlog, i oznaka mesta bez ponuda; urađeno (`activeOffers` iz `geo/suggest.py`, oznaka u `components/DestinationInput.tsx`; `tests/test_destinations.py`, `SearchForm.test.tsx`) | C1 | 1 | 2 | [0006] |
| C5 | Prazan rezultat predlaže širi upit | ništa | 2 | 2 | [VLASNIK] |
| C6 | Filteri usluga i tip prevoza (API ih već prima); urađeno, na stranici rezultata | ništa | 1 | 1 | [0006] |
| C7 | Filter cene, od i do; urađeno, i za sastav sa decom i sobama (ukupna cena sastava, u izabranoj valuti; zadatak 091) | M2, za sastave sa decom | 2 | 2 | [0006] |
| C8 | Filter zvezdica | adapteri koji čitaju zvezdice | 1 + po adapteru | 3 | [0006] |
| C9 | Filter broja noći; urađeno (polja "Noćenja od/do" u filterima, `nightsMin`/`nightsMax` u API-ju) | ništa | 1 | 2 | [0006] |
| C10 | Deca i broj soba; urađeno u API-ju, formi, detaljima i poređenju (zadatak 089, `search-v2.md`); otvoren je korak 4, pravilo za decu za svaki uključen izvor | `search-v2.md` | po tom dokumentu | M2 | [0006] |
| C11 | Pretraga po imenu smeštaja; urađeno | B1 | 2 | 3 | [0006] |

**C1, C2 i C3 su urađeni** (`apps/api/src/travelapi/geo/suggest.py`). Gledaju se samo aliasi koji važe za sve izvore.

**C1 i C2, provereno na test bazi (19.12.2026):**

* Strana imena su **već u bazi**: "Chalkidiki", "Kefalonia", "Corfu", "Thassos" i "Egypt" postoje kao potvrđeni aliasi.
  Predlozi ih ne nalaze samo zato što gledaju jedino naše ime.
* Greške u kucanju: za "halkidki", "hanoti", "krff", "antalja", "sitnija" i "zlatbor" prvi po sličnosti je uvek tačno
  mesto, sa 0,50 do 0,63, a drugi najviše 0,36. Za besmislen unos najveća sličnost je 0,07.
* Predlog praga je 0,45. "Pariz na moru" daje Pariz 0,43 i Petrovac 0,41, i takav unos ne treba ništa da predloži.
* Ispravka se **nikad ne primenjuje sama**: korisnik bira predlog. Tiho zamenjeno mesto daje tačnu cenu za pogrešan put.

**C11:** predlozi imaju dva odvojena spiska, mesta i smeštaje. Pravilo i prag su isti, a poredi se skraćeno ime, bez "hotel", "vila" i
zvezdica. Kod smeštaja je dovoljno da bude slična jedna reč imena: "zaharla" nalazi "Vila Zaharula, Lassi". Nudi se samo smeštaj sa potvrđenim imenom i bar jednom aktivnom ponudom. Broj pored njega su aktivne ponude svih agencija i ne
obećava cenu; rezultati kažu koliko njih nema cenu za izabran broj odraslih.

**C5, kojim redom se širi:** datumi (nekoliko dana pre i posle), nadređeno odredište (Hanioti, pa Halkidiki), drugi način
prevoza, pa skidanje filtera. Svaki predlog nosi broj ponuda koje bi dao; predlog sa nulom se ne prikazuje.

**C7:** filtrira se ona cena koja se i prikazuje. U staroj Kotlin verziji to nije bilo tako (nalaz C4 u `docs/ISTORIJA.md`).
Granica se zadaje u evrima i poredi preko RSD, kao i sortiranje.

**C8:** nijedan adapter danas ne čita zvezdice. Filter bi sakrio sve ponude, pa ne sme da izađe pre podataka. Kad izađe,
smeštaj bez podatka se prikazuje posebno, ne nestaje.

**Sortiranje** po ceni, datumu, broju noći i svežini postoji. Novo se ne predlaže: ocena korisnika nemamo, a "preporučeno" bi
tražilo objašnjenje po čemu.

## 4. Standardno za svaki sajt

### 4.1 Greške i pouzdanost

| # | Funkcija | Zavisi od | Veličina | Talas | |
|---|---|---|---|---|---|
| D1 | Stranice 404 i 500 na srpskom, sa povratkom na pretragu; urađeno | ništa | 1 | 1 | [VLASNIK] |
| D2 | Alat za testove weba i prvi testovi (forma, red rezultata, greške); urađeno (Vitest, `apps/web/vitest.config.mts`, `apps/web/tests/`) | ništa | 2 | 1 | [TEH] |
| D3 | Praćenje grešaka: web i API, bez ličnih podataka u zapisu | hosting | 2 | 4 | [TEH] |
| D4 | Ograničenje zahteva po posetiocu. Danas SSR deli jednu adresu za ceo sajt | hosting | 1 | 4 | [TEH] |
| D5 | Provera da sajt i API rade, sa uzbunom | hosting, kanal uzbune | 1 | 4 | [TEH] |

### 4.2 SEO

| # | Funkcija | Zavisi od | Veličina | Talas | |
|---|---|---|---|---|---|
| E1 | Naslov i opis po stranici; urađeno | A2 | 1 | 2 | [VLASNIK] |
| E2 | Stranice odredišta (`/destinacija/{slug}`) sa ponudama; odbijeno, ADR 0006 tačka 33 (mapa sajta i linkovi vode na `/pretraga?destinationSlug=...`) | ništa | 3 | 2 | [VLASNIK] |
| E3 | `robots.txt` i `sitemap.xml` (odredišta i aktivne ponude); urađeno, uključuje se sa `SITE_URL` | E2, domen | 1 | 4 | [TEH] |
| E4 | Kanonski linkovi; `noindex` za praznu pretragu i za nestale ponude; urađeno | E2, domen | 1 | 4 | [TEH] |
| E5 | Strukturirani podaci: putanja i organizacija; cena samo ako je ista kao na strani; urađeno (`lib/structuredData.ts`, JSON-LD na ponudi i pretrazi samo uz `SITE_URL`; raspon cena iz važećih termina, isti iznosi i valuta kao na strani, `dateModified` je poslednje viđenje kod agencije) | A2, E2 | 1 | 4 | [TEH] |
| E6 | Jezik strane `sr-Latn`; urađeno | ništa | uz D1 | 1 | [TEH] |

**E4:** pretraga sa filterima, datumima ili sortiranjem ne nosi `noindex`, nego kanonski link na pretragu istog mesta. Ta dva znaka
zajedno protivreče jedan drugom, a kanonski čuva vrednost linka.

Dok E2 ne postoji, adresa odredišta u mapi sajta je `/pretraga?destinationSlug=...`.

E2: odredište bez ijedne ponude ne ide u mapu sajta. Prazne strane štete i korisniku i poziciji u pretraživaču.

### 4.3 Pristupačnost i mobilni prikaz

| # | Funkcija | Zavisi od | Veličina | Talas | |
|---|---|---|---|---|---|
| F1 | Natpisi vezani za polja; urađeno | ništa | 1 | 1 | [TEH] |
| F2 | Cela pretraga tastaturom, vidljiv fokus, pravilan redosled; urađeno | F1 | 1 | 2 | [TEH] |
| F3 | Automatska provera pristupačnosti u testovima; urađeno (`tests/axe.test.tsx`, axe-core, WCAG 2.0 i 2.1 A i AA, bez kontrasta koji ide uz F4) | D2 | 1 | 2 | [TEH] |
| F4 | Kontrast: najsvetliji sivi tekst ima 2,56:1, a WCAG AA traži 4,5:1; urađeno (ZADATAK 139, `tests/contrast.test.tsx`) | M6 | uz M6 | M6 | [VLASNIK] |
| F5 | Upotrebljivo na telefonu: bez vodoravnog pomeranja, dovoljno velika dugmad; urađeno (`tests/mobile.test.tsx`) | ništa | 1 | 2 | [TEH] |
| F6 | Izgled na telefonu; uz to tekstualne mete ispod 24px (F5): "Uporedi: ...", "Na sajt: ...", "Na rezultate pretrage", "Nazad na rezultate", "Druga agencija", ime ponude u poređenju, "Ukloni" (16px); mete urađene (ZADATAK 139), izgled ostaje | M6 | uz M6 | M6 | [VLASNIK] |

### 4.4 Performanse

| # | Funkcija | Zavisi od | Veličina | Talas | |
|---|---|---|---|---|---|
| G1 | Merenje pretrage nad bazom stvarne veličine (`EXPLAIN ANALYZE`), pa indeksi | M3 | 2 | 3 | [TEH] |
| G2 | Keš pretrage u API-ju, sa rokom koji API objavljuje | G1 pokaže potrebu | 1 | 4 | [TEH] |
| G3 | Granica za veličinu i brzinu strane, proverava se u testovima; veličina urađena (`npm run budget` posle `next build`, JS po strani sa gzip, granice u `page-budget.json`, `tests/page-budget.test.ts`), brzina nije merena | D2 | 1 | 4 | [TEH] |

### 4.5 Tekstualne stranice i pravna pitanja

Tekstovi ovde **nisu napisani** i ne smeju da se izmisle. Navedeno je samo šta treba da pokriju i šta je o sajtu tačno.

| # | Stranica | Zavisi od | Veličina | Talas | |
|---|---|---|---|---|---|
| H1 | O nama | tekst vlasnika | 1 | 4 | [0006] |
| H2 | Kako radimo: odakle su ponude, koliko su sveže, šta znači procena, da se kupuje kod agencije; odbijeno, ADR 0006 tačka 33 | ništa | 1 | 2 | [VLASNIK] |
| H3 | Politika privatnosti | pravnik, D3, I1, hosting | 1 | 4 | [0006] |
| H4 | Uslovi korišćenja | pravnik | 1 | 4 | [0006] |
| H5 | Za agencije: kako se traži uklanjanje | domen i mejl (odluka 2 u `docs/PLAN.md`) | 1 | 4 | [0006] |
| H6 | Postupak uklanjanja: isključivanje izvora i trajan zapis da se ne uključi ponovo (urađeno: `python -m travelapi.removal <izvor>`) | ništa | 1 | 2 | [TEH] |

**H3, činjenice za pravnika:** nema naloga, lead forme ni plaćanja. Sajt danas ne postavlja kolačiće, a analitika će ih postavljati posle pristanka. U logu API-ja ostaje adresa
stranice, bez IP adrese, a u njoj i parametri pretrage, kasnije i uzrast dece. Tabela `search_log` postoji, ali se
ne puni. U `offer_click` se za odlazak na sajt agencije upisuju samo vreme, ponuda i termin. Da se isti posetilac ne broji dvaput, u
memoriji API-ja do kraja dana stoji heš njegove adrese sa slučajnom solju; ne upisuje se nigde. Proxy ispred sajta, hosting i alat za praćenje grešaka, kad budu izabrani, takođe obrađuju podatke.

**H5 i H6:** agencija piše na objavljeni mejl, a mi ne pišemo prvi. Kad se izvor isključi (`source.is_enabled`), njegove ponude
odmah nestaju iz pretrage. Da se greškom ne vrati, verdikt uslova postaje `DENY` sa datumom, pa baza odbija uključivanje.
Uklanja se istog dana.

### 4.6 Analitika i kolačići

| # | Funkcija | Zavisi od | Veličina | Talas | |
|---|---|---|---|---|---|
| I1 | Analitika sa kolačićima, tek posle pristanka | I4, pravnik | 2 | 4 | [0006] |
| I2 | Broj odlazaka na sajt agencije po ponudi, bez oznake posetioca (urađeno: `/go/{departure_id}` u API-ju) | A2 | 1 | 4 | [0006] |
| I3 | Broj pretraga bez rezultata, po odredištu (urađeno: tabela `search_miss`, zbir po danu i odredištu, broji i odgovor iz keša) | ništa | 1 | 2 | [TEH] |
| I4 | Baner za pristanak: prihvatanje, odbijanje i kasnija promena izbora | pravnik | 2 | 4 | [0006] |

**Pre pristanka nema praćenja:** skripta analitike se ne učitava i ne postavlja kolačić. Odbijanje je jednako lako kao prihvatanje, a sajt bez pristanka
radi isto. Da se ništa ne šalje pre pristanka proverava test. Alat još nije izabran. I3 ne zavisi od pristanka, jer broji pretrage bez oznake posetioca, i govori koje agencije i
odredišta treba dodati sledeće.

## 5. Odluke vlasnika

Donete 19.12.2026, [0006](../decisions/0006-odluke-prikaz-i-osvezavanje.md).

| # | Pitanje | Odluka |
|---|---|---|
| 1 | Klik na red rezultata | stranica detalja; dugme "Na sajt" ostaje u redu |
| 2 | Ponuda koje više nema | oznaka "Isteklo" 7 dana ili "Popunjena" 30 dana, uz označenu poslednju cenu; zatim poruka i pretraga istog odredišta, bez cene |
| 3 | Koliko ponuda se poredi | do 4 |
| 4 | Uvek vidljivi filteri | prevoz, usluga, cena; ostali pod "Još filtera" |
| 5 | Mesto bez ponuda u predlozima | prikazuje se sa "nema ponuda" |
| 6 | Analitika | sa kolačićima i pristankom |
| 7 | Pravni tekstovi i H1 | pravnik i vlasnik, pre objave |
| 8 | Uklanjanje agencije koja to traži | istog dana |
| 9 | Objava | posle M6 |

Stavke koje i dalje nose [VLASNIK] odlučuju se kad dođu na red.

## 6. Redosled

| Talas | Kada | Stavke | Zadataka |
|---|---|---|---|
| 1 | odmah, ne zavisi od drugih izvora | A1, A2, A3, C1, C2, C3, C6, D1 (uz E6), D2, F1 | 15 |
| 2 | posle talasa 1, uporedo sa M2 | A4, A5, B4, C4, C5, C7, C9, E1, E2, F2, F3, F5, H2, H6, I3 | 24 |
| 3 | kad ima više izvora (M3) | B1, B2, B3, C8, C11, G1 | 13, uz zvezdice po adapteru |
| 4 | pre objave, u M5 | D3, D4, D5, E3, E4, E5, G2, G3, H1, H3, H4, H5, I1, I2, I4 | 18 |
| M6 | poslednje, pa objava | izgled svih strana, F4, F6 | nije procenjeno |

Prvi zadatak treba da bude D2: web danas nema nijedan test, a svaki sledeći zadatak ga menja. Zatim C1 i C2, jer su mali i
odmah vidljivi, pa A1 do A3.

**Do M6 važi:** nove strane koriste postojeće komponente i stil. Ne menjaju se boje, raspored, slova ni animacije. Radi se samo ono
bez čega funkcija ne može da se koristi.

## 7. Namerno nije na spisku

* Nalozi, sačuvane pretrage, obaveštenja o ceni: traže lične podatke (odluka 0004).
* Lead forma, rezervacija, plaćanje (odluka 0004).
* Ocene i komentari korisnika: nema naloga, a tuđe ocene se ne prenose.
* "Još 2 sobe" i slični pritisci: broj slobodnih mesta ne znamo.

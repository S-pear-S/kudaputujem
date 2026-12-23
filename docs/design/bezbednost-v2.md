# Bezbednost, drugi prolaz: nalazi

Pregled koda posle prvog prolaza ([bezbednost-v1.md](bezbednost-v1.md), 20.12.2026). Od tada je oko 107 commit-ova: pretraga i detalji sa decom i
sobama, keš rešenja, rok solvera na detaljima, poređenje sa sastavom, `/go` sa brojanjem posetioca, mapa sajta. Merilo je OWASP Top 10 (2025) i
OWASP API Security Top 10 (2023).

**Ovde su samo nalazi.** Kod se ne menja dok ih planer ne pregleda (PORUKA 085 i 087). Za svaki nalaz su navedeni mesto u kodu, težina, opis i predlog.
Težina: **visoka** je rupa koja se danas može iskoristiti spolja; **srednja** traži napor ili samo usporava sajt; **niska** je slabost bez
neposredne štete; **beleška** je zapis, bez potrebe za izmenom.

## 1. Javni API (ZADATAK 108)

Pregledano: `search/`, `offer/` (detalji, poređenje, mapa sajta), `click/`, `geo/`, `accommodation/suggest.py` i zajednički deo: `app.py`,
`errors.py`, `http_security.py`, `rate_limit.py`, `visitor.py`, `response_cache.py`, `log_privacy.py`, `common/offer_link.py`, `db.py`
(`public_transaction`). Putanje su u odnosu na `apps/api/src/travelapi/`.

### Nalazi

| # | Težina | OWASP | Mesto | Nalaz |
|---|---|---|---|---|
| A1 | srednja, **ispravljeno** | API4 (neograničena potrošnja) | `offer/service.py:136` i `:204` (`_snapshot`), `db.py:53` | Detalji i poređenje sa decom drže vezu ka bazi dok solver radi, do 2 s. Pretraga je ograničena na 6 od 10 veza, a detalji i poređenje nemaju takvo ograničenje |
| A2 | srednja, **ispravljeno** | API4 | `search/service.py:384-395`, `rate_limit.py`, `config.py:144` | Pretraga sa decom košta i do 100 puta više od obične, a ograničenje je isto: 120 zahteva u minuti po adresi. Odgovor 422 posle roka solvera ne ide u keš, pa isti upit svaki put troši pune 2 s |
| A3 | srednja, **ispravljeno** | (ispravnost, ne napad) | `offer/service.py:193` i `:218`, `response_cache.py:174-190` | Odgovor detalja ili poređenja sa `estimatesIncomplete: true` ide u keš kao i potpun: 25 minuta u API-ju i do 90 na CDN-u |
| A4 | niska, **ispravljeno** | API4 | `click/seen.py:42`, `visitor.py:21` | Skup klikova koji pamti „već brojano danas“ raste do kraja dana bez granice. Adresa koja menja IPv6 mrežu `/64` je svaki put nov posetilac |
| A5 | niska, **ispravljeno** | API6 (osetljivi tokovi) | `search/router.py:30`, `search/misses.py` | Brojač pretraga bez rezultata upisuje u bazu pri svakom zahtevu, i kad odgovor dođe iz keša. Može da se naduva za bilo koje postojeće mesto |

**A1. Veza ka bazi zauzeta tokom rada solvera.**
*Ispravljeno (ZADATAK 111), commit 3c7f433:* detalji i poređenje pročitaju termine, cene i kurs, vrate vezu u pool, pa tek onda računaju. Rok solvera i dalje obuhvata i čitanje.
`get_offer` i `compare` otvaraju jednu transakciju (`_snapshot`, REPEATABLE READ) i u njoj računaju cene. Solver radi do `offer_party_max_solver_seconds`
(2 s), a veza je za to vreme zauzeta. Pool ima 10 veza (`db.py:53`), a FastAPI sinhrone rute izvršava u niti iz bazena od 40. Dvadesetak istovremenih
zahteva za detalje sa decom, za razne ponude jer keš deli samo isti ključ, zauzme sve veze. Pretraga, predlozi mesta i `/go` onda dobijaju 503
posle 5 s čekanja. Pretraga ima semafor (najviše 6 veza, `search/service.py:53`) baš zato da bi stranica ponude i `/go` radili i pod opterećenjem.
Detalji sa decom su sada skupi kao pretraga.
Predlog: (a) cene termina pročitati u transakciji, a solver pustiti posle nje, van veze; snimak je isti, jer solver ne čita bazu. Kurs se danas
čita usput (`party_price` zove `current_rate` za novu valutu), pa bi se čitao unapred za sve valute termina; ili (b) semafor kao u pretrazi, npr. najviše 3 istovremena računanja sa decom na detaljima i u poređenju. (a) rešava i A2 za
detalje. Test: N istovremenih detalja sa decom ne zauzima više od zadatog broja veza.

**A2. Isto ograničenje za jeftine i skupe zahteve.**
*Ispravljeno (ZADATAK 111):* rok solvera u pretrazi počinje pre čitanja cena (commit 5982057); pretraga, detalji i poređenje sa decom ili sobama imaju i posebno ograničenje, 30 u minuti po adresi, `api_party_rate_limit_per_minute` (commit 21baad4); 422 `search_too_broad` se pamti u kešu API-ja po istom ključu 10 minuta, `response_cache_error_seconds` (commit 7e8a457). Dopuna (ZADATAK 117): keš više ne čuva sam izuzetak, jer njegov trag drži lokalne promenljive funkcije (u pretrazi sve pročitane cene), nego samo klasu, poruku, `code` i status; svaki pogodak diže nov izuzetak. Svaki unos se u granici veličine računa i sa stalnim dodatkom od 512 bajtova, pa mnogo malih unosa ne prolazi ispod nje. Dopuna (ZADATAK 120): posle ZADATKA 112 forma šalje broj dece (`children`) umesto uzrasta, pa takvi zahtevi više nisu ulazili u posebno ograničenje, nego samo u opšte. Sada `_is_party` broji i `children`, osim kad je prazan ili nula (čita se kao u `PartyParams`, pa su i „00“ i „ 0“ nula); neispravna vrednost se broji. Test `test_ogranicenje_sastava_zna_sva_polja_koja_ukljucuju_solver` pada kad `PartyParams` dobije polje koje `_is_party` nije razvrstao. Dopuna (ZADATAK 128, PORUKA 112): `GET /api/search/suggestions` pokreće i do sedam pretraga u jednom zahtevu, pa uvek ulazi u posebno ograničenje (`_ALWAYS_PARTY_PATHS`), i bez dece i soba; sve njegove pretrage dele jedan rok solvera i jedan rok upita.
Pretraga sa decom čita do 5.000 termina sa cenama (`search/service.py:384`, do 200.000 redova uz granicu od 40 cena po terminu) i do 2 s radi solver.
Tek posle toga, ako rok istekne, vraća 422 (`:395`). Jedna adresa sme 120 takvih zahteva u minuti, kao i za predloge mesta. Uz to: (1) čitanje
cena je pre roka i nije pod njim; (2) 422 se ne čuva (`response_cache.py:175`, greška se nigde ne čuva), pa ponovljen isti upit svaki put troši
pun rok. Dve adrese sa po dva zahteva u sekundi drže proces stalno zauzetim, jer solver drži GIL.
Predlog: (a) zapamtiti „preširoko“ za isti ključ, kratko (npr. do sledeće verzije podataka), kao odgovor; (b) posebno, manje ograničenje za
zahteve sa decom ili brojem soba, npr. 20 u minuti po adresi; (c) rok solvera da obuhvati i čitanje cena. Odluka planera: koje od toga i koje
vrednosti.

**A3. Nepotpuna procena u kešu.**
*Ispravljeno (ZADATAK 111), commit dd24596:* odgovor sa `estimatesIncomplete: true` se ne čuva u API-ju i nosi `Cache-Control: no-store` i `CDN-Cache-Control: no-store`.
Kad je server zauzet, solver ne stigne sve termine i odgovor nosi `estimatesIncomplete: true` (ZADATAK 107). Taj odgovor se čuva kao i svaki drugi,
pa ga dobijaju i posetioci koji dođu kad server nije zauzet. Nije napad, ali napadač može namerno da napravi gužvu i tako ostavi nepotpune
cene na popularnim ponudama.
Predlog: odgovor sa `estimatesIncomplete: true` ne čuvati u kešu API-ja i slati ga sa `Cache-Control: no-store`. Mala izmena u
`response_cache.get_or_make` ili u ruti; test sa rokom 0.

**A4. Memorija za brojanje klikova.**
*Ispravljeno (ZADATAK 111), commit 4d7e77a:* skup ima granicu od 100 000 ključeva (`seen_max_keys`); posle nje se nov klik ne broji, a upozorenje ide u log jednom dnevno. Ključ posetioca je već mreža `/64`.
`SeenToday` čuva 16-bajtni heš za svaki par adresa i ponuda do kraja dana (`click/seen.py:42`). Uz Python strukturu to je oko 100 bajtova po paru.
Ograničenje zahteva važi po adresi, pa onaj ko ima mnogo adresa puni skup bez granice. Primer: IPv6 opseg `/48` daje 65.536 posetilaca
(`visitor.py:21` deli na `/64`), a svaki sme 120 zahteva u minuti. Ista podela važi i za ograničenje zahteva (`rate_limit.py`), pa ga takav
napadač zaobilazi. Za brojanje to je već prihvaćeno (`analitika-v1.md` 3.5: „broj može da se naduva“), ali memorija nije.
Predlog: gornja granica skupa (npr. 1.000.000 heševa); preko nje se klik ne broji, uz zapis u log jednom dnevno. Podela na `/64` ostaje, uz
napomenu u `bezbednost-v1.md` odeljak 5.

**A5. Brojač pretraga bez rezultata se može naduvati.**
*Ispravljeno (ZADATAK 111), commit 45ec731:* posetilac (ista adresa, od IPv6 mreža `/64`) se broji jednom po mestu i danu, istim mehanizmom kao klikovi (`SeenToday`).
`misses.record` za svaki zahtev bez rezultata za postojeće mesto radi `INSERT ... ON CONFLICT DO UPDATE` (jedan red po danu i mestu, pa tabela ne raste).
Broj služi da se odluči koje agencije i mesta dodati (I3), pa naduvan broj vodi na pogrešnu odluku. Upis u bazu pri svakom javnom GET-u je i
mali teret, pod ograničenjem zahteva.
Predlog: brojati jednom po adresi, mestu i danu, istim heširanjem kao klik (`click/seen.py`), i to napisati uz I3. Ako to nije vredno, ostaviti
kao belešku.

### Provereno i u redu

* **SQL injekcija:** svi upiti u pregledanim modulima idu sa vezanim parametrima. U f-stringove ulaze samo konstante modula i SQL iz enuma
  (`SortBy.sql`, `SortDirection.sql`). `LIKE` u predlozima dobija tekst posle `normalize`, bez `%` i `_` (`geo/suggest.py:119`).
* **Granice parametara:** brojevi do `2**63-1`, strana do 1.000.000, veličina strane ograničena, `q` od 1 do 100 znakova, `ids` u poređenju po obrascu
  i proveri bigint-a. Za predugačak broj u `ids` Python diže `ValueError` (granica od 4.300 cifara), pa odgovor ostaje 422.
* **Otvoreno preusmeravanje u `/go`:** adresa je uvek iz baze i proverava se i pri upisu i pri kliku (`common/offer_link.py`). Strogi obrazac odbija
  `user@host`, port, kosu crtu unazad pre putanje i kontrolne znakove; domen mora da bude domen izvora ili sa spiska `link_domains`.
* **Greške:** neočekivana greška vraća opštu poruku bez teksta izuzetka (`errors.py:147-159`). Opis greške validacije ne vraća unetu vrednost.
* **Zaglavlja:** `nosniff`, HSTS, CSP `default-src 'none'; frame-ancestors 'none'`; CORS samo za GET i zadate izvore. Šema i `/docs` ne postoje
  na javnom sajtu (`app.py:85`).
* **Ključevi:** poređenje u konstantnom vremenu i kao bajtovi (`app.py:60`). Putanja se proverava posle dekodiranja, pa `/%69nternal` ne prolazi
  bez ključa.
* **Lični podaci:** adresa posetioca se ne piše u log uvicorn-a (`log_privacy.py`). Za klikove se čuva samo heš sa dnevnom solju koja se ne upisuje.
* **Rok upita:** svaka javna transakcija ima `statement_timeout` (`db.py:105`), a čekanje na vezu je ograničeno.
* **Keš:** ključ sadrži sve parametre i dan. Greške se ne čuvaju, a veličina je ograničena (32 MiB, najdavnije tražen ispada).

### Beleške

* HSTS je bez `includeSubDomains`; odlučuje se uz domen i hosting.
* Robot se prepoznaje samo po `User-Agent`-u (`click/router.py:27`). Lažan pregledač prolazi, kao i do sada.
* Telo zahteva sme do 20 MiB (`config.py:105`); važi i za javne GET rute, gde tela nema. Ne smeta, jer ga ništa ne čita.

## 2. Upis i interni deo (ZADATAK 109)

Pregledano: `ingest/` (ruta, provera veličine, upis, istorija cena), `crawl/` (početak i kraj kruga, gašenje ponuda, pauza, zdravlje izvora),
`removal.py`, `review.py`, `pricing/nbs.py`, `db.require_limited_user`, dozvole uloge `kudaputujem_api` (`migrations/sql/V21` do `V26`) i ulazni
modeli u `packages/travelcore/src/travelcore/models.py`. Putanje su u odnosu na `apps/api/src/travelapi/`, osim gde piše drugačije.

Sve rute ovog dela traže `X-Api-Key` (`app.py:39-60`). Nalazi zato opisuju štetu od procurelog ključa skrepera ili od greške u javnom delu, ne napad
spolja.

### Nalazi

| # | Težina | OWASP | Mesto | Nalaz |
|---|---|---|---|---|
| B1 | niska, **ispravljeno** | A01 (kontrola pristupa) | `migrations/sql/V21__api_role.sql:26-32`, `V23:30` | Javni i interni deo rade pod istom ulogom. Rupa u javnom delu bi imala pravo da menja ponude, termine, cene i kurs |
| B2 | niska, **ispravljeno** | API5 (funkcije bez provere ovlašćenja) | `crawl/models.py:76`, `crawl/service.py:192-210` i `:285` | Ključ skrepera važi za sve izvore. `start` pa `finish` sa `force: true`, bez ijedne serije, gasi sve aktivne ponude izvora |
| B3 | niska, **ispravljeno** | API4 (neograničena potrošnja) | `models.py` u travelcore (`OfferIn`, `AccommodationIn`, `DepartureIn`), `crawl/models.py:70-74` | Tekstualna polja i liste nemaju gornju granicu dužine. Jedna ponuda može da nosi opis od više MiB koji ide u bazu i u javni odgovor detalja |
| B4 | niska, **ispravljeno** | (ispravnost cene) | `models.py:98` u travelcore | Cena nema gornju granicu. Pogrešno pročitana ćelija, na primer spojene cifre dve cene, ulazi u solver i u pretragu kao najskuplja ili kao realna cena |
| B5 | beleška, **ispravljeno** | — | `crawl/service.py:220` | `stats || %(stats)s` na kraju kruga može da prepiše ključ `batches` koji pamti upisane serije |
| B6 | beleška | — | `ingest/writer.py:215`, `models.py:224` i `:266` u travelcore | Adrese slika se ne proveravaju (šema, domen). Sajt ih danas ne prikazuje |

**B1. Jedna uloga za javni i interni deo.**
`require_limited_user` (`db.py:69`) proverava samo da API ne može da menja šemu. Uloga `kudaputujem_api` ipak ima `INSERT/UPDATE` nad `offer`,
`departure`, `exchange_rate` i `crawl_run`, i `DELETE` nad `price_option` i `departure_price_index`, jer isti proces prima i upis skrepera. SQL se svuda
piše sa vezanim parametrima i nisam našao mesto gde javni ulaz menja upit, pa je ovo odbrana u dubini, ne rupa.
*Predlog:* posle pokretanja na serveru, `/internal` preseliti u poseban proces sa ulogom `kudaputujem_ingest`. Javnoj ulozi ostaje `SELECT` i
`INSERT` nad `offer_click` i `search_miss`. Isto važi za `exchange_rate`: piše ga samo `pricing/nbs.py`, koji pokreće vlasnik.
*Ispravljeno (ZADATAK 116), commit d9817ec:* migracija V29 pravi ulogu `kudaputujem_ingest` i prenosi joj prava upisa. Javnoj ulozi ostaje `SELECT`
i `INSERT/UPDATE` nad `offer_click` i `search_miss`. Proces je i dalje jedan, sa dva pool-a: rute `/internal` (posle provere ključa) rade pod
`INGEST_DATABASE_URL`, sve ostalo pod `DATABASE_URL`. Javni API ne kreće bez posebnog korisnika upisa, sa istim korisnikom za oba dela, ni
pod vlasnikom baze. Bez `INGEST_DATABASE_URL` `/internal` dobija grešku, osim na ovom računaru pod vlasnikom (60e5428). Korisnik upisa nema
pravo upisa kursa: `exchange_rate` piše samo vlasnik (28f6986). `test_db_roles.py` čita iz baze sva prava oba korisnika, pa nova tabela mora
svesno da se dozvoli.
*Dopuna (ZADATAK 119):* migracija V30 oduzima korisniku upisa `UPDATE` nad `destination_alias`, `accommodation_alias`, `accommodation_proposal`
i `departure_price_index`. Te tabele menjaju samo skripte vlasnika: review (geo i accommodation) i `apply_latest_rates`. `/internal` u njih
samo upisuje: alias i predlog sa `ON CONFLICT DO NOTHING` (dovoljan je `INSERT`), a indeks cena brisanjem i novim upisom redova ponude
(`rebuild_offer`). Svako preostalo pravo ima mesto u kodu `/internal`:
`crawl_run` INSERT/UPDATE (`crawl/service.py` start, finish i `SELECT ... FOR UPDATE`; `crawl/check.py`; `ingest/service.py`);
`source` UPDATE po kolonama (`crawl/service.py` start i stanje, `crawl/pause.py` `after_run`, `alerts.py` sa `FOR UPDATE`);
`data_version` UPDATE (`data_changed` na kraju kruga); `offer` INSERT/UPDATE (`ingest/writer.py` sa `ON CONFLICT DO UPDATE`, gašenje u
`crawl/service.py`); `departure` INSERT/UPDATE (`ingest/writer.py`, `crawl/service.py`); `accommodation` INSERT/UPDATE (`_create` i
`fill_unknown` u `accommodation/resolver.py`, koje zove upis); `accommodation_alias`, `accommodation_proposal` i `destination_alias` INSERT
(resolveri); `price_option`, `surcharge` i `transport_leg` INSERT/DELETE (`ingest/writer.py`); `departure_price_index` INSERT/DELETE
(`rebuild_offer`); `price_history` INSERT i UPDATE `valid_to` (`ingest/price_history.py`, `crawl/service.py`). Test
`test_korisnik_upisa_ne_menja_ono_sto_menja_samo_vlasnik` proverava odbijanje i za `UPDATE` i za `SELECT ... FOR UPDATE`.

**B2. Ključ skrepera može da ugasi sve ponude jednog izvora.**
`finish` sa `force: true` preskače proveru SUSPECT (`_is_suspiciously_low`, `_too_many_failed_pages`). Krug koji nije poslao nijednu seriju ima
`items_seen = 0`, pa `_expire_unseen` gasi svaku aktivnu ponudu izvora čiji je `last_seen_at` stariji od početka kruga. Podaci se ne brišu i sledeći
krug ih vraća, ali do tada izvor nestaje iz pretrage. Ključ je jedan za sve izvore, pa jedan procureli ključ to može za svaki izvor.
*Predlog:* `force` dozvoliti samo uz `ADMIN_API_KEY`, ili uz `force` i dalje odbiti gašenje više od zadatog udela ponuda (na primer 50 %) bez potvrde
vlasnika.
*Ispravljeno (ZADATAK 115), commit 8f09e6f:* `finish` sa `force: true` traži i zaglavlje `X-Admin-Key` sa `ADMIN_API_KEY`, inače 403 `force_requires_admin`, a krug
ostaje otvoren. Skreper šalje to zaglavlje samo uz `run --force` (`SCRAPER_ADMIN_API_KEY`, ne u `scraper.env` dnevnog kruga), a bez ključa `--force` staje pre obilaska.

**B3. Polja bez granice dužine.**
Ograničeni su broj ponuda u seriji (500), termina po ponudi (100), cena po terminu (40) i telo zahteva (20 MiB). Pojedinačna polja nisu: `title`,
`description`, `highlights`, `included`, `images`, `raw_attributes`, `failed_pages`, `stats`, `error_message`. Skreper čita tuđ HTML, pa pokvarena ili
zlonamerna stranica agencije daje ogroman opis bez napada na sam API. Ide u bazu i u odgovor `/api/offers/{id}`.
*Predlog:* `max_length` na tekstovima (naslov 300, opis 20 000 znakova), granica broja stavki u listama (`images` 50, `highlights` 50) i veličine
`raw_attributes`. Prekoračenje šalje ponudu u `failed` sa razlogom, kao kod termina u ZADATKU 107.
*Ispravljeno (ZADATAK 115), commit 592b92a:* granice su u `travelcore/limits.py` (kratki tekst 500, adresa 2048, opis i napomena 5000 znakova, liste 50 stavki,
doplate 50, delovi puta 20, `raw_attributes` 10 000 bajtova), 10 puta najviše viđeno u fixture-ima ili razuman minimum. Nisu `max_length` u modelu, jer bi
greška oborila celu seriju; API ponudu preko granice šalje u `failed` sa razlogom. `failed_pages`, `stats` i `error_message` iz `finish` nisu menjani
(odluka iz PORUKE 090 obuhvata modele u travelcore); ograničava ih telo zahteva od 20 MiB.

**B4. Cena bez gornje granice.**
`PriceIn._non_negative` odbija samo negativnu cenu. Cena od 3 490 000 EUR za sedam noćenja prolazi. Pravilo 5 kaže da je pogrešna cena najgori kvar.
*Predlog:* gornja granica po osnovici (na primer 20 000 EUR po osobi za boravak), a iznad nje upozorenje i ponuda u `failed`. Granicu određuje vlasnik.
*Ispravljeno (ZADATAK 115), commit c7ba112:* granica 50 000 EUR po stavci cene (`max_price_eur`), i za punu cenu pre popusta; za drugu valutu po kursu koji
važi u indeksu. Preko nje ponuda ide u `failed` sa razlogom. Valuta bez kursa nema granicu (njene cene ne ulaze u indeks).

**B5. Statistika kraja kruga može da prepiše trag serija.**
Skreper šalje `stats` po svom izboru. Ključ `batches` iz zahteva zamenjuje zapis upisanih serija. Krug je posle toga zatvoren i nova serija se odbija
(`require_running`), pa ponovo poslata serija ne može da se upiše dvaput. Gubi se samo trag u istoriji kruga.
*Predlog:* ključeve iz zahteva upisati pod `stats -> 'scraper'`, ili odbiti ključ `batches`.
*Ispravljeno (ZADATAK 123):* `FinishRunRequest.stats` ne sme da nosi ključ koji API sam piše u `crawl_run.stats` (`API_STATS_KEYS` u `crawl/models.py`): `batches` (ishod serija, `ingest/service.py`), `metrics` (zbir kruga koji `crawl/check.py` uzima kao poređenje za sledeći krug, pa je lažan `metrics` gori od izgubljenog traga) i `failed_pages` (upisuje ga `crawl/service.py` iz polja zahteva). Takav zahtev se odbija kao svaki neispravan zahtev na `/internal` (400 `validation_failed`), pre bilo kakvog upisa, pa krug ostaje otvoren. Skreper `stats` ne šalje (`RunSummary` ga nema), pa ispravan krug ne pada. Test pušta pun krug (provera, serija sa ključem, kraj) i poredi ključeve koje API upiše sa spiskom, pa nov ključ ne može da ostane nezaštićen.

*Beleška (PORUKA 106):* predlog da se `UPDATE` korisnika upisa suzi na kolone (`accommodation`, `offer`, `departure`, kao kod `source`) ne radimo sada. `/internal` i dalje mora da menja ponude, pa je dobit mala, a svaka nova kolona bi tražila izmenu prava. Kad se `/internal` preseli u poseban proces ili se pojavi nova tabela upisa, vredi se vratiti na to.

**B6. Adrese slika.**
`images` se upisuju kakve stignu. Pregledač ih danas ne prikazuje (`grep images` u `apps/web` nalazi samo `lib/api-types.ts`). Kad počne, adresa mora
da prođe istu proveru kao link ka agenciji (`common/offer_link.py`: samo `https`, domen izvora).

### Provereno i u redu

* **Pristup:** `/internal` i `/admin` traže ključ, poređenje je u konstantnom vremenu (`app.py:60`). Ključevi u produkciji ne smeju da budu razvojni ni
  isti (`config.py:178-185`).
* **Uloga baze:** API ne radi pod vlasnikom baze, inače odbija da se pokrene (`db.py:69`, `app.py:74`). Uloga ne može da menja `is_enabled`,
  `robots_allowed` ni uslove izvora, samo vreme kruga, zdravlje, upozorenje i pauzu (`V21:24`, `V24:4`, `V25:9`). Dozvolu izvora menja samo vlasnik
  (`removal.py`, potvrda sa „DA“).
* **Krug:** `start` odbija isključen izvor, zabranu iz `robots.txt` i pauzu (`crawl/service.py:97-102`). Serija se veže za krug i izvor
  (`_previous_result`, `FOR UPDATE`), zatvoren krug ne prima upis (`require_running`), a ponovljena serija vraća prethodni ishod i ne piše dvaput.
* **Gašenje bez `force`:** krug sa manje ponuda od `expected_min_items` ili ispod udela proseka postaje SUSPECT i ništa ne gasi. Ponude sa adresa koje
  nisu odgovorile se ne gase (`failed_pages`).
* **Veličina:** granice serije, termina i cena (ZADATAK 107) i tela zahteva (`http_security.py:54`). Neispravna ponuda ide u `failed` sa razlogom, ostale
  iz serije se upisuju.
* **Tuđ tekst u alatima vlasnika:** `review.py` uklanja kontrolne znakove pre ispisa u terminal (`review.py:224`).
* **NBS:** odgovor do 1 MiB, lista iz budućnosti i skok kursa veći od 10 % se odbijaju (`pricing/nbs.py:37`, `:47`). Isključeno dok vlasnik ne potvrdi
  uslove.
* **SQL:** svi upiti u ovom delu imaju vezane parametre. Jedino umetanje u tekst upita je konstanta `_ITEMS_SEEN` (`crawl/service.py:34`).

## 3. Web i skreperi (ZADATAK 110)

Pregledano: `apps/web` (`middleware.ts`, `lib/csp.ts`, `next.config.ts`, `components/JsonLd.tsx`, `components/SiteLink.tsx`, `lib/api.ts`,
`lib/compare.ts`, `lib/currency.ts`, `lib/utils.ts`, `lib/structuredData.ts`, `lib/errorReporting.ts`, ispis u `components/`) i `apps/scrapers`
(`core/fetch.py`, `core/settings.py`, `core/ingest.py`, parsiranje u `adapters/`). Putanje skrepera su u odnosu na `apps/scrapers/src/travelscrape/`.

### Nalazi

| # | Težina | OWASP | Mesto | Nalaz |
|---|---|---|---|---|
| C1 | srednja, **ispravljeno** | (pravilo 2, ne napad) | `core/fetch.py:19` i `:276` | `urllib.robotparser` ne poštuje RFC 9309: ne zna `*` ni `$` u putanji i uzima prvo pravilo umesto najdužeg. Zabrane `/*.asmx`, `*?s=` i `Disallow` posle `Allow: /` ne važe |
| C2 | niska, **ispravljeno** | (pravilo 2) | `core/fetch.py:451`, `:548-555` | Posle preusmeravanja proverava se samo domen, ne `robots.txt` za novu putanju |
| C3 | niska, **ispravljeno** | API4 | `core/fetch.py:452`, `core/settings.py:27` | Rok od 30 s važi za svako čitanje, ne za ceo odgovor. Sajt koji šalje bajt po bajt drži zahtev dugo, do granice od 10 MiB |
| C4 | beleška, **ispravljeno** | A02 (kriptografija) | `core/settings.py:15`, `core/ingest.py:40` | Adresa API-ja sme da bude `http://`, a uz nju ide ključ skrepera |
| C5 | beleška, **ispravljeno** | — | `apps/web/components/OfferDetails.tsx:96` | `destination.slug` ide u adresu bez `encodeURIComponent`. Slug pravimo mi, pa danas nema štete |

**C1. Čitač `robots.txt` je blaži od pravila sajta.**
Provereno nad pravilima iz `docs/recon` (izlaz ispod). Sve četiri adrese sajt zabranjuje, a naš fetcher bi ih dohvatio:

```
'User-agent: * | Allow:* | Disallow: /*.asmx | Disallow: /*.ashx | ' https://www.odeontravel.rs/Services/Search.asmx/Find -> DOZVOLJENO
'User-agent: * | Disallow: /*.asmx | ' https://www.bigblue.rs/Services/Search.asmx/Find -> DOZVOLJENO
'User-agent: * | Disallow: *?s= | ' https://aquatravel.rs/?s=grcka -> DOZVOLJENO
'User-agent: * | Allow: / | Disallow: /privatno/ | ' https://a.rs/privatno/1 -> DOZVOLJENO
```

Prva dva su obrazac odeontravel, kontiki i bigblue (`docs/recon/kontiki.md:113`): baš XHR adrese koje bi adapter zvao. Isti čitač odlučuje i o dozvoli
u bazi (`cli.py:240`, `core/pipeline.py:88`), pa bi i verdikt V5 bio pogrešan. Obrnuto, `Disallow: /ponude` pa `Allow: /ponude/leto` kod nas zabranjuje i
dozvoljenu putanju; to je strože od sajta i ne krši pravilo 2. Danas nema štete, jer živo skrepovanje nije uključeno.
*Predlog:* pre živog skrepovanja zameniti čitač onim koji prati RFC 9309 (najduže pravilo, `*`, `$`, `Allow` pobeđuje pri istoj dužini). Može
`protego` (biblioteka Scrapy-ja, nova zavisnost uz `scripts/security.sh`) ili sopstven čitač od oko 60 linija sa testovima iz RFC-a. Odluku o zavisnosti
donosi vlasnik.
*Ispravljeno (ZADATAK 114), commit 10d0e02:* čitač je `protego` (BSD-3, zavisnost `travelscrape`), po RFC 9309. Sve četiri probe iznad i najduže pravilo, `*` i `$` imaju test u `tests/test_robots.py`.

**C2. Preusmeravanje zaobilazi `robots.txt`.**
`get` proverava `robots.txt` za traženu adresu, a httpx zatim sam prati preusmeravanje. Hook `_on_request` proverava samo da je domen dozvoljen. Ako
`/ponude/leto` preusmeri na zabranjenu `/pretraga?...`, ona se dohvata. Preusmerava sam sajt, pa je to manji prekršaj od C1, ali pravilo 2 ne pravi
razliku.
*Predlog:* u `_on_request` za svaki zahtev posle prvog (`request.extensions` ili brojač u `get`) proveriti i `robots.txt`; zabranjeno preusmeravanje
tretirati kao `RobotsDisallowedError`.
*Ispravljeno (ZADATAK 114), commit ba7f4c6:* `get` prati preusmeravanje sam, korak po korak (`follow_redirects=False` po zahtevu), i svaka nova adresa prolazi istu proveru `robots.txt`-a kao prva, i za novi host. Zato se posle preusmeravanja na `www` čita i njegov `robots.txt`.

**C3. Rok važi po čitanju.**
`httpx.Timeout(30)` je rok za vezu, za svako čitanje i za upis, ne za ceo zahtev. Granica od 10 MiB ograničava memoriju, ali ne i vreme. Posle
`max_consecutive_failed_pages` krug ionako staje, pa je šteta samo sporiji krug.
*Predlog:* ukupan rok po stranici u `_SafeTransport._read` (na primer 60 s), posle njega `ResponseTooLargeError` ili nova `SiteDownError`.
*Ispravljeno (ZADATAK 114), commit 34c3344:* `_SafeTransport` ima rok za ceo odgovor, od slanja do poslednjeg bajta, jednak `request_timeout_s` (30 s); posle njega `httpx.ReadTimeout`, pa stranica ide u `failed_pages` kao i drugi istek roka.

**C4. Ključ preko `http://`.**
Podrazumevana adresa je `http://localhost:8080`, što je u redu na jednom računaru. Ništa ne sprečava `http://` adresu drugog računara.
*Predlog:* odbiti `http://` osim za `localhost` i `127.0.0.1`, kao što API odbija razvojne ključeve u produkciji.
*Ispravljeno (ZADATAK 122):* `Settings.api_url` prima samo `https://`, a `http://` samo kad je host tačno `localhost`, `127.0.0.1` ili `::1`. Adresa se čita parserom httpx-a, istim kojim je koristi klijent, pa `http://localhost.primer.rs` i `http://127.0.0.1@primer.rs` (korisnik `127.0.0.1`, host `primer.rs`) padaju; adresa sa korisnikom ili lozinkom pada uvek. Greška ne ispisuje unete vrednosti (`hide_input_in_errors`), pa ni ključeve. `IngestClient` izričito ne prati preusmeravanje (`follow_redirects=False`): httpx pri prelasku na drugi host skida samo `Authorization`, a `X-API-Key` i `X-Admin-Key` bi poslao dalje, i na `http://`. Odgovor 3xx je greška.

**C5. Slug bez kodiranja.**
Slugovi mesta su iz migracija (`V2__seed_geo.sql` i kasnije), a uloga API-ja nad `destination` ima samo `SELECT`. Ostale adrese na webu idu kroz `URLSearchParams`.
*Predlog:* i ovde `URLSearchParams`, da pravilo bude isto svuda.
*Ispravljeno (ZADATAK 114), commit 4a07a7b:* slug ide kroz `encodeURIComponent`, po odluci iz PORUKE 090.

**Dopuna posle ispravki C1 i C2 (pregled planera, ZADATAK 118).** Tri nalaza u `core/fetch.py`, sva ispravljena pre živog skrepovanja:

| # | Ozbiljnost | Šta | Ispravka |
|---|---|---|---|
| D1 | srednja, **ispravljeno** | `robots.txt` sačuvan kao UTF-8 sa BOM-om: znak ostaje u `resp.text`, čitač ne prepozna prvi `User-agent` i sve dozvoli | BOM se skida pre čitanja, commit 98af8e1 |
| D2 | niska, **ispravljeno** | `get(url, params=...)` je proveravao adresu bez parametara, a slao sa njima, pa `Disallow: *?s=` nije važio. Nijedan adapter danas ne šalje parametre | parametri se spoje u adresu pre provere i šalje se baš ta adresa, commit f7039c6 |
| D3 | niska, **ispravljeno** | Posle C2 je jedna stranica koja preusmeri na zabranjenu adresu prekidala ceo krug | `RedirectDisallowedError`: `get_page` takvu stranicu broji u `failed_pages` i ide dalje, zabranjena adresa se ne traži (ni domen van spiska). Zabrana same tražene adrese, 403, 429 i `Retry-After` i dalje prekidaju krug. Commit 9b4707c |

### Provereno i u redu

* **CSP:** `nonce` po zahtevu, `strict-dynamic`, bez `unsafe-eval` u produkciji, `object-src 'none'`, `base-uri 'none'`, `frame-ancestors 'none'`,
  `img-src 'self' data:`, pa tuđe slike ne mogu da se učitaju ni greškom (`lib/csp.ts`). Ostala zaglavlja su u `next.config.ts`: `nosniff`, `DENY`,
  `strict-origin-when-cross-origin`, `Permissions-Policy`, HSTS; `poweredByHeader: false`.
* **Tuđ tekst:** sav tekst ide kroz React, bez `innerHTML`. Jedini `dangerouslySetInnerHTML` je JSON-LD, gde se `<` piše kao `\u003c`, pa naslov
  agencije ne može da zatvori `<script>` (`components/JsonLd.tsx`).
* **Linkovi napolje:** samo preko `/go/{departureId}` u API-ju, uz `noopener noreferrer nofollow`. Adresa koja nije `http(s)` nema link
  (`components/SiteLink.tsx`, `lib/utils.ts:128`). Odredište bira API iz baze, ne adresa stranice.
* **Parametri adrese:** pretraga šalje API-ju samo poznate ključeve (`QUERY_KEYS`), kroz `URLSearchParams`. `ids` prolaze kroz strogi izraz
  (`lib/compare.ts:7`), broj ponude iz putanje kroz `^\d+` (`app/ponuda/[idSlug]/page.tsx:33`). Posetiocu se prikazuje samo šifra greške, ne tekst
  iz API-ja (`lib/api.ts`).
* **Adresa posetioca:** web prosleđuje `X-Forwarded-For` kakav je dobio. Šta se veruje odlučuje uvicorn (`FORWARDED_ALLOW_IPS`), a za objavu treba
  proxy ispred weba (`apps/web/README.md:10-21`, stavka 7 u bezbednost-v1).
* **Prijava grešaka:** događaj se sastavlja iznova od dozvoljenih polja; adrese, mejlovi, upit iz URL-a i lozinke iz adresa se brišu
  (`lib/errorReporting.ts`).
* **Fetcher:** svaki zahtev, i preusmeravanje i `robots.txt`, prolazi proveru domena, razmak po domenu i prepoznavanje odbijanja (`_on_request`,
  `_on_response`). Veza ide baš na proverenu javnu adresu, uz IPv4 u IPv6 oblicima i NAT64 (`_PublicNetwork`, `_is_forbidden_ip`). Telo se meri posle
  raspakivanja, a dvostruko pakovanje se odbija (`_SafeTransport._read`). Proxy iz okruženja se ne koristi. Bez kontakta za User-Agent fetcher ne
  radi (`require_contact`).
* **`robots.txt`:** nedostupan, 5xx, 401 i 403 znače zabranu; samo 404 je dozvola, bez parsiranja tela stranice greške (`core/fetch.py:247-278`).
  `Crawl-delay` podiže naš razmak.
* **Parsiranje:** adapteri koriste `selectolax` (HTML, bez XML entiteta i mreže). Cena ide kroz `travelcore.normalize.money`.

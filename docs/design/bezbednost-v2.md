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
| A1 | srednja | API4 (neograničena potrošnja) | `offer/service.py:136` i `:204` (`_snapshot`), `db.py:53` | Detalji i poređenje sa decom drže vezu ka bazi dok solver radi, do 2 s. Pretraga je ograničena na 6 od 10 veza, a detalji i poređenje nemaju takvo ograničenje |
| A2 | srednja | API4 | `search/service.py:384-395`, `rate_limit.py`, `config.py:144` | Pretraga sa decom košta i do 100 puta više od obične, a ograničenje je isto: 120 zahteva u minuti po adresi. Odgovor 422 posle roka solvera ne ide u keš, pa isti upit svaki put troši pune 2 s |
| A3 | srednja | (ispravnost, ne napad) | `offer/service.py:193` i `:218`, `response_cache.py:174-190` | Odgovor detalja ili poređenja sa `estimatesIncomplete: true` ide u keš kao i potpun: 25 minuta u API-ju i do 90 na CDN-u |
| A4 | niska | API4 | `click/seen.py:42`, `visitor.py:21` | Skup klikova koji pamti „već brojano danas“ raste do kraja dana bez granice. Adresa koja menja IPv6 mrežu `/64` je svaki put nov posetilac |
| A5 | niska | API6 (osetljivi tokovi) | `search/router.py:30`, `search/misses.py` | Brojač pretraga bez rezultata upisuje u bazu pri svakom zahtevu, i kad odgovor dođe iz keša. Može da se naduva za bilo koje postojeće mesto |

**A1. Veza ka bazi zauzeta tokom rada solvera.**
`get_offer` i `compare` otvaraju jednu transakciju (`_snapshot`, REPEATABLE READ) i u njoj računaju cene. Solver radi do `offer_party_max_solver_seconds`
(2 s), a veza je za to vreme zauzeta. Pool ima 10 veza (`db.py:53`), a FastAPI sinhrone rute izvršava u niti iz bazena od 40. Dvadesetak istovremenih
zahteva za detalje sa decom, za razne ponude jer keš deli samo isti ključ, zauzme sve veze. Pretraga, predlozi mesta i `/go` onda dobijaju 503
posle 5 s čekanja. Pretraga ima semafor (najviše 6 veza, `search/service.py:53`) baš zato da bi stranica ponude i `/go` radili i pod opterećenjem.
Detalji sa decom su sada skupi kao pretraga.
Predlog: (a) cene termina pročitati u transakciji, a solver pustiti posle nje, van veze; snimak je isti, jer solver ne čita bazu. Kurs se danas
čita usput (`party_price` zove `current_rate` za novu valutu), pa bi se čitao unapred za sve valute termina; ili (b) semafor kao u pretrazi, npr. najviše 3 istovremena računanja sa decom na detaljima i u poređenju. (a) rešava i A2 za
detalje. Test: N istovremenih detalja sa decom ne zauzima više od zadatog broja veza.

**A2. Isto ograničenje za jeftine i skupe zahteve.**
Pretraga sa decom čita do 5.000 termina sa cenama (`search/service.py:384`, do 200.000 redova uz granicu od 40 cena po terminu) i do 2 s radi solver.
Tek posle toga, ako rok istekne, vraća 422 (`:395`). Jedna adresa sme 120 takvih zahteva u minuti, kao i za predloge mesta. Uz to: (1) čitanje
cena je pre roka i nije pod njim; (2) 422 se ne čuva (`response_cache.py:175`, greška se nigde ne čuva), pa ponovljen isti upit svaki put troši
pun rok. Dve adrese sa po dva zahteva u sekundi drže proces stalno zauzetim, jer solver drži GIL.
Predlog: (a) zapamtiti „preširoko“ za isti ključ, kratko (npr. do sledeće verzije podataka), kao odgovor; (b) posebno, manje ograničenje za
zahteve sa decom ili brojem soba, npr. 20 u minuti po adresi; (c) rok solvera da obuhvati i čitanje cena. Odluka planera: koje od toga i koje
vrednosti.

**A3. Nepotpuna procena u kešu.**
Kad je server zauzet, solver ne stigne sve termine i odgovor nosi `estimatesIncomplete: true` (ZADATAK 107). Taj odgovor se čuva kao i svaki drugi,
pa ga dobijaju i posetioci koji dođu kad server nije zauzet. Nije napad, ali napadač može namerno da napravi gužvu i tako ostavi nepotpune
cene na popularnim ponudama.
Predlog: odgovor sa `estimatesIncomplete: true` ne čuvati u kešu API-ja i slati ga sa `Cache-Control: no-store`. Mala izmena u
`response_cache.get_or_make` ili u ruti; test sa rokom 0.

**A4. Memorija za brojanje klikova.**
`SeenToday` čuva 16-bajtni heš za svaki par adresa i ponuda do kraja dana (`click/seen.py:42`). Uz Python strukturu to je oko 100 bajtova po paru.
Ograničenje zahteva važi po adresi, pa onaj ko ima mnogo adresa puni skup bez granice. Primer: IPv6 opseg `/48` daje 65.536 posetilaca
(`visitor.py:21` deli na `/64`), a svaki sme 120 zahteva u minuti. Ista podela važi i za ograničenje zahteva (`rate_limit.py`), pa ga takav
napadač zaobilazi. Za brojanje to je već prihvaćeno (`analitika-v1.md` 3.5: „broj može da se naduva“), ali memorija nije.
Predlog: gornja granica skupa (npr. 1.000.000 heševa); preko nje se klik ne broji, uz zapis u log jednom dnevno. Podela na `/64` ostaje, uz
napomenu u `bezbednost-v1.md` odeljak 5.

**A5. Brojač pretraga bez rezultata se može naduvati.**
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
| B1 | niska | A01 (kontrola pristupa) | `migrations/sql/V21__api_role.sql:26-32`, `V23:30` | Javni i interni deo rade pod istom ulogom. Rupa u javnom delu bi imala pravo da menja ponude, termine, cene i kurs |
| B2 | niska | API5 (funkcije bez provere ovlašćenja) | `crawl/models.py:76`, `crawl/service.py:192-210` i `:285` | Ključ skrepera važi za sve izvore. `start` pa `finish` sa `force: true`, bez ijedne serije, gasi sve aktivne ponude izvora |
| B3 | niska | API4 (neograničena potrošnja) | `models.py` u travelcore (`OfferIn`, `AccommodationIn`, `DepartureIn`), `crawl/models.py:70-74` | Tekstualna polja i liste nemaju gornju granicu dužine. Jedna ponuda može da nosi opis od više MiB koji ide u bazu i u javni odgovor detalja |
| B4 | niska | (ispravnost cene) | `models.py:98` u travelcore | Cena nema gornju granicu. Pogrešno pročitana ćelija, na primer spojene cifre dve cene, ulazi u solver i u pretragu kao najskuplja ili kao realna cena |
| B5 | beleška | — | `crawl/service.py:220` | `stats || %(stats)s` na kraju kruga može da prepiše ključ `batches` koji pamti upisane serije |
| B6 | beleška | — | `ingest/writer.py:215`, `models.py:224` i `:266` u travelcore | Adrese slika se ne proveravaju (šema, domen). Sajt ih danas ne prikazuje |

**B1. Jedna uloga za javni i interni deo.**
`require_limited_user` (`db.py:69`) proverava samo da API ne može da menja šemu. Uloga `kudaputujem_api` ipak ima `INSERT/UPDATE` nad `offer`,
`departure`, `exchange_rate` i `crawl_run`, i `DELETE` nad `price_option` i `departure_price_index`, jer isti proces prima i upis skrepera. SQL se svuda
piše sa vezanim parametrima i nisam našao mesto gde javni ulaz menja upit, pa je ovo odbrana u dubini, ne rupa.
*Predlog:* posle pokretanja na serveru, `/internal` preseliti u poseban proces sa ulogom `kudaputujem_ingest`. Javnoj ulozi ostaje `SELECT` i
`INSERT` nad `offer_click` i `search_miss`. Isto važi za `exchange_rate`: piše ga samo `pricing/nbs.py`, koji pokreće vlasnik.

**B2. Ključ skrepera može da ugasi sve ponude jednog izvora.**
`finish` sa `force: true` preskače proveru SUSPECT (`_is_suspiciously_low`, `_too_many_failed_pages`). Krug koji nije poslao nijednu seriju ima
`items_seen = 0`, pa `_expire_unseen` gasi svaku aktivnu ponudu izvora čiji je `last_seen_at` stariji od početka kruga. Podaci se ne brišu i sledeći
krug ih vraća, ali do tada izvor nestaje iz pretrage. Ključ je jedan za sve izvore, pa jedan procureli ključ to može za svaki izvor.
*Predlog:* `force` dozvoliti samo uz `ADMIN_API_KEY`, ili uz `force` i dalje odbiti gašenje više od zadatog udela ponuda (na primer 50 %) bez potvrde
vlasnika.

**B3. Polja bez granice dužine.**
Ograničeni su broj ponuda u seriji (500), termina po ponudi (100), cena po terminu (40) i telo zahteva (20 MiB). Pojedinačna polja nisu: `title`,
`description`, `highlights`, `included`, `images`, `raw_attributes`, `failed_pages`, `stats`, `error_message`. Skreper čita tuđ HTML, pa pokvarena ili
zlonamerna stranica agencije daje ogroman opis bez napada na sam API. Ide u bazu i u odgovor `/api/offers/{id}`.
*Predlog:* `max_length` na tekstovima (naslov 300, opis 20 000 znakova), granica broja stavki u listama (`images` 50, `highlights` 50) i veličine
`raw_attributes`. Prekoračenje šalje ponudu u `failed` sa razlogom, kao kod termina u ZADATKU 107.

**B4. Cena bez gornje granice.**
`PriceIn._non_negative` odbija samo negativnu cenu. Cena od 3 490 000 EUR za sedam noćenja prolazi. Pravilo 5 kaže da je pogrešna cena najgori kvar.
*Predlog:* gornja granica po osnovici (na primer 20 000 EUR po osobi za boravak), a iznad nje upozorenje i ponuda u `failed`. Granicu određuje vlasnik.

**B5. Statistika kraja kruga može da prepiše trag serija.**
Skreper šalje `stats` po svom izboru. Ključ `batches` iz zahteva zamenjuje zapis upisanih serija. Krug je posle toga zatvoren i nova serija se odbija
(`require_running`), pa ponovo poslata serija ne može da se upiše dvaput. Gubi se samo trag u istoriji kruga.
*Predlog:* ključeve iz zahteva upisati pod `stats -> 'scraper'`, ili odbiti ključ `batches`.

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

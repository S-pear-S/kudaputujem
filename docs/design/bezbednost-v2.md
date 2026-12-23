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

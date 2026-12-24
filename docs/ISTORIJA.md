# Istorija i stanje projekta kudaputujem

Jedan izvor istine i istorije, citan po potrebi (ne ucitava se u svaku sesiju). Pravila koja vaze u
svakoj sesiji su u `CLAUDE.md`, `apps/scrapers/CLAUDE.md` i `apps/api/CLAUDE.md`. Plan je u
`docs/PLAN.md`. Sazeto 18.12.2026 iz starog CLAUDE.md (stari tekst je u git istoriji tog fajla) i iz
spoljnih izvora koji vise nisu u repou: NALOG-kudaputujem.md, StanjeProjekta.md, noveodluke 1 i 2,
poruke 1 do 14. Originalni nalog cuva vlasnik van repoa. Merene vrednosti se ne pisu ovde, citaju
se iz komande.

## 1. Sta gradimo

Metapretrazivac ponuda srpskih turistickih agencija. Korisnik kod nas pretrazuje po destinaciji,
datumima, sastavu putnika i rasporedu po sobama, uporedjuje ponude svih agencija i moze da
kombinuje agencije (aranzman jedne, prevoz druge). Kupovina, placanje i licni podaci su kod
agencije: saljemo ga dubinskim linkom na tacnu ponudu. Tri tipa proizvoda: PACKAGE, TRANSPORT,
ACCOMMODATION. Trziste Srbija; model ima `market`, `currency`, `locale` za kasnije.

* **Cilj obima** (18.12.2026): sto vise agencija, bez kontakta i saradnje sa njima, iskljucivo
  legalno. `docs/STRATEGIJA-IZVORA.md`.
* **Poslovni model** (18.12.2026, `docs/decisions/0004-proizvod-prikaz-i-link-ka-agenciji.md`):
  samo prikaz i metapretraga. Nema lead forme do daljeg, nema placanja, nema rezervacije, ne prikupljaju se licni podaci.
* Konkurencija (travelist.rs, putujsigurno.rs) su direktorijumi agencija, ne pretraga ponuda.

## 2. Kako se radi sa vlasnikom

Vlasnik: kruska (GitHub `S-pear-S`), student RAF-a, Beograd.

* Na pocetku svakog odgovora vlasniku: `Jevrem brat`.
* Malo teksta, jasno, konkretno. Bez metafora, bez ukrasnih crtica. Pitati za sve sto nije jasno.
* Kod (identifikatori) na engleskom, komentari i dokumentacija na srpskom.
* Kvalitet ispred brzine. Popularne, proverene tehnologije, jednostavna resenja, tudja iskustva.
* "Stani i javi" znaci stani. Nastavak tek na izricito "kreni".
* Jedan commit radi jednu stvar. Ispravka ponasanja se ne krije u commit "ciscenje"; usputne
  izmene alata (npr. `ruff --fix`) se vracaju i rade posebno.
* Specifikacija pre implementacije: testovi se mogu commitovati crveni. Ocekivani brojevi u
  prevedenim testovima su specifikacija.
* Ispravka buga nosi test koji **pada na starom kodu**, provereno vracanjem. Test koji ne pada je
  karakterizacioni, ne regresioni, i tako se i zove.
* Prvo meri, pa menjaj. Izmena bez izmerenog efekta se vraca. Pretpostavka se ne brani kad je
  merenje opovrgne.
* Izvestaj nije dokaz: uz svaku tvrdnju komanda i izlaz. Navesti preskocene testove i zasto.
* Rad ide kroz petlju: planer pise zadatke u `.agent-posta/RAD.md` (ignorisan), izvrsilac ih
  izvrsava, commit-uje na granu `agent/rad`, **nikad push**. Spajanje radi vlasnik.

## 3. Arhitektura

* **Pre-crawl indeks, ne live fan-out.** Skreperi periodicno pune indeks; pretraga cita samo
  indeks. Uz ponudu "azurirano pre X"; ponude se ne brisu nego `is_active=false`.
* **Granica skreper/API je HTTP ugovor** `/internal/*` (snake_case); javni `/api/*` je camelCase
  (ADR 0002). Ugovor je `travelcore.models` (RawOffer -> OfferIn -> baza).
* **Izvori se grupisu po platformi**, ne po agenciji (Onesystem, cloudhosting multi-tenant,
  WordPress tabele, sopstveni CMS). Nacini pribavljanja: FEED, HTML, BROWSER, SUBMITTED.
* **Dvostepena cena:** predracunat indeks za filtriranje, solver za tacnu cenu stranice
  (indeks danas ne nosi decu ni broj soba, vidi odeljak 6).
* **Paketi:** `packages/travelcore` (enumi, modeli, normalizacija), `apps/scrapers`
  (`travelscrape`: fetch, pipeline, adapteri, CLI `run/snapshot/recon/sources`), `apps/api`
  (`travelapi` FastAPI: errors, db pool, crawl, geo i accommodation resolveri, ingest, pricing
  solver i indeks cena, pretraga `GET /api/search` od zadatka 015), `apps/web` (Next.js 15, SSR).
* **Stack:** Python 3.12, FastAPI, psycopg 3 + psycopg_pool i sirov SQL (SQLAlchemy samo kao pogon
  alembica), alembic nad `.sql` fajlovima, PostgreSQL 16 (pg_trgm, unaccent, btree_gist),
  Next.js 15 + TypeScript + Tailwind, ruff, mypy --strict, import-linter, Docker Compose. Hosting nije izabran.
* **Baza:** 19 tabela (V1), geo seed iz `apps/api/data/geo.yaml` (V2),
  seed za agency i source (V3), accommodation_alias svestan destinacije (V4, ADR 0003), dozvola
  izvora (V5), mesta na Sitoniji (V6), verdikti za soleazur i oktopod (V7), Kefalonija (V8).
  Migracije su u `apps/api/migrations/sql/`.

## 4. Stanje (sta postoji, bez brojeva), 24.12.2026

Tehnicki deo je gotov za pocetak, a nijedna prava agencija jos nije citana uzivo: ceka se domen, kontakt mejl i pravnik.

* **Izvori:** adapteri soleazur i oktopod, provereni nad sacuvanim stranama. Dnevni krug obilazi sve ukljucene izvore redom, zagreva
  kes i salje uzbune (`docs/RASPORED.md`), ali ga jos nista ne pokrece samo.
* **Prijem:** sto ne staje u nas oblik se prima i oznacava (`docs/design/prijem-v1.md`). Sumnjiv krug se ne upisuje dok ga vlasnik ne potvrdi.
* **Cena:** solver po sobama i uzrastu dece, sa obaveznim doplatama; istorija cena i doplata od prvog upisa.
* **Pretraga:** predlozi mesta, priblizni datumi, nacin prevoza, uporedjivanje, detalji ponude, prevoz drugih agencija.
* **Sajt:** funkcije rade; izgled je privremen dok ne stigne novi.
* **Server:** paket za Docker i uputstvo postoje (`docs/SERVER.md`), server nije kupljen. Kopija baze se pravi rucno (`docs/KOPIJA-BAZE.md`).
* **Pregled na ovom racunaru:** `scripts/pregled.ps1` (`docs/PREGLED.md`). Podaci van baze: `docs/PODACI.md`.
* **Git:** rad je na `agent/rad` i nije spojen u `main` (`git log --oneline main..agent/rad`). Lokalno postoje `backup-pre-rewrite` i
  `refs/original` sa starom istorijom: nikad `git push --all`.

## 5. Odluke (hronologija, sazeto)

| Datum | Odluka |
|---|---|
| 15.08.2026 | Pre-crawl indeks; Next.js zbog SEO; Postgres; tri tipa proizvoda; grupisanje po platformi |
| 16.08.2026 | Devet izvora trajno van; recon 33 sajta (TourVisio i Fibula zatvoreni); soleazur cena po osobi |
| 17.08.2026 | ADR 0001: ceo backend u Python, Kotlin se brise poslednji; travelcore; import-linter |
| 18.08.2026 | ADR 0002 format na zici; pun obim (kasnije izmenjen odlukom 0004) |
| 19.08.2026 | alembic jedina staza do baze; jedan .venv u korenu; CHECK ogranicenja odlozena (sada u planu M2); from_db rezerva sa upozorenjem |
| 20.08.2026 | `.gitattributes` eol=lf |
| 31.08.2026 | Solver ~90 ms prihvacen, promena redosleda pretrage odbijena; korak 4 = jedna prava runda |
| 01.09.2026 | ADR 0003: alias hotela svestan destinacije; ingest/OfferWriter gotov |
| okt-nov 2026 | NALOG: robots 404 = ALLOW_NO_ROBOTS; nula traga alata; istorija prepisana i pushovana |
| 18.12.2026 | Cilj: sto vise agencija bez kontakta; ADR 0004: prikaz kod nas, kupovina kod agencije, kombinovanje, bez lead forme; petlja planera i izvrsioca; test baza; V5 |
| 24.12.2026 | Prijem agencija i obim: pravilo za uzrast nije uslov, podaci drugacijeg oblika se primaju, cilj je oko 50 agencija, jedno mesto za podatke (ADR 0006, tacke 39 do 42) |
| 19.12.2026 | Verdikti dozvole za soleazur i oktopod (V7); ADR 0005: lista ponuda, nacin prevoza (od agencije ili samostalno), prevoz drugih agencija uz ponudu samo sa smestajem; CLAUDE.md podeljen na koren i poddirektorijume po budzetu iz jezgra |

## 6. Poznati problemi i otvoreno

* **Brzina:** pretraga bez mesta i pretraga sa decom na velikom skupu su spore (`docs/design/brzina-v1.md`, `docs/design/sirenje-v1.md`,
  odeljak 5). Prvi posao posle pauze.
* **Dva kruga u isto vreme:** ako dva izvora upisuju isti nov hotel u istom trenutku (npr. rucni `travelscrape run` za vreme dnevnog
  kruga), druga ponuda moze da padne na jedinstvenom `accommodation.slug`, pa joj cena fali do sledeceg kruga, ili hotel ostane upisan dva
  puta. U dnevnom krugu izvori idu jedan za drugim, pa se to ne desava. Ispravka: zakljucavanje pre trazenja hotela u
  `accommodation/resolver.py`. Do tada se rucni krug ne pokrece dok traje dnevni.
* **Prvi krug nove agencije** sa mnogo ponuda bez cene se odbija ceo (`docs/design/prijem-v1.md`, odluka 1).
* Kolona `departure.min_price` ne uzima u obzir osnovu obracuna i nigde se ne prikazuje; cena na sajtu dolazi iz indeksa cena.
* Kolona `source.schedule_cron` se jos ne cita: svi izvori idu istim krugom.
* `_expire_unseen` u deljenoj bazi deaktivira test ponude iz ranijih krugova (ispravno ponasanje).
* Kursna lista ima hardkodovanu rezervu. Preuzimanje sa NBS postoji (zadatak 071), ali je iskljuceno dok
  vlasnik ne potvrdi uslove koriscenja (`docs/design/search-v2.md`, odeljak 6).
* psycopg 3: bukvalni `%` u SQL-u kroz SQLAlchemy puca (koristi sirov kursor); `%(x)s IS NULL`
  sa None trazi eksplicitan cast.

## 7. Komande (okruzenje) (Windows, `D:\Kiki\kudaputujem`)

```
docker compose up -d postgres                        # razvojna baza (ne dirati volumen)
docker compose --profile test up -d postgres-test    # test baza na 5433, podaci u memoriji
.venv\Scripts\activate                               # jedan venv za sva tri paketa
pytest                                               # broj iz izlaza; conftest bira test bazu
(cd apps/scrapers && ruff check .)
(cd apps/api && ruff check migrations src/travelapi)
python -m mypy --strict --no-incremental packages/travelcore/src/travelcore apps/scrapers/src/travelscrape apps/api/migrations apps/api/src/travelapi apps/api/tests
lint-imports                                         # ocekivano: 3 kept, 0 broken
cd apps/api && alembic upgrade head                  # jedina staza do baze
cd apps/api && uvicorn travelapi.app:app --reload --port 8080   # na javnom sajtu pod kudaputujem_api (README)
cd apps/api && python -m travelapi.review              # potvrda nejasnih mesta i smestaja; --list samo ispisuje
cd apps/api && python -m travelapi.removal <izvor>   # agencija trazi uklanjanje: iskljucen izvor, uslovi DENY sa datumom
cd apps/api && python -m travelapi.coverage            # pokrivenost: ponude, zajednicki smestaji, klikovi, promasaji; samo cita (docs/POKRIVENOST.md)
cd apps/api && python -m travelapi.pricing.nbs           # kurs NBS, jednom dnevno; iskljuceno bez NBS_RATES_ENABLED
cd apps/web && npm run dev
(cd apps/web && npm test && npm run lint && npx tsc --noEmit)
sh scripts/security.sh                               # tajne, ranjivosti, nesiguran kod, licence; trazi Docker, oko 40 s
sh scripts/check.sh                                  # sve gore pred spajanje, plus next build i budzet; OK/PAO po koraku, oko 8 min
sh scripts/check.sh ruff_api tsc                     # samo navedeni koraci (imena u STEPS u skripti)
```

## 8. Gde je sta

* `docs/PLAN.md`: plan po prekretnicama M0 do M6, sta je sledece, otvorene odluke vlasnika, rizici.
* `docs/decisions/`: ADR 0001 do 0006 (`0001pythononly.md`, `0002-format-na-zici.md`,
  `0003-accommodation-resolver-destinacija.md`, `0004-proizvod-prikaz-i-link-ka-agenciji.md`,
  `0005-prikaz-rezultata-i-prevoz.md`, `0006-odluke-prikaz-i-osvezavanje.md`). `docs/STRATEGIJA-IZVORA.md`: kako do cena i agencija.
* `docs/SOURCES.md`, `docs/recon/`: katalog izvora i recon izvestaji ("low" pouzdanost znaci
  neprovereno, ne netacno).
* `instrukcije/` (lokalno, nije u repou): sadrzi samo `START-OVDE.md` i `PORUKA-ZA-NOVU-SESIJU.md`.
  Ostali fajlovi su obrisani 19.12.2026; sadrzaj je sazet u odeljku 9 i u istoriji baze van repoa.

## 9. Pouke i detalji iz istorije (poruke 1 do 14, NALOG, noveodluke, StanjeProjekta)

Ovo je sve sto i dalje vazi iz fajlova koji su 19.12.2026 obrisani iz `instrukcije/`, a nije vec
gore.

**Postupak**
* Kad se Kotlin prevodi, njegove greske se prenose doslovno, prijave se posebno i ispravljaju u
  zasebnom commitu. Ako parity slucaj (`normalize` naspram `norm_text`) padne, ne ispravlja se ni
  Python ni SQL dok vlasnik ne pregleda, jer se ne zna koja strana gresi.
* Novi ADR dopunjuje stari, stari se ne prepravlja.
* Provera migracije gleda i semu i podatke: `pg_dump --schema-only` diff plus md5 po tabeli bez
  kolona sa `DEFAULT now()`. Sirov kursor u alembic reviziji deli njenu transakciju
  (`op.get_bind().connection.cursor()`), dokazano namernim padom.
* Nema re-eksport shimova sa telom: dupliranje u jednom jeziku je gore od dupliranja u dva.
* Enum koji nosi podatke ih cuva na samom enumu (npr. `PricingBasis.per_night`); u `frozen`
  dataclass-u nema `list`, koristi se `tuple`; `from_db` (citanje enuma iz baze) daje podrazumevanu
  vrednost uz upozorenje, `None` ostaje `None`, i ne koristi se za telo zahteva (nalaz R4).
* Pre izvestaja o testovima proveri verziju Pythona; navedi koji su testovi preskoceni i zasto.
* robots.txt koji vraca 4xx znaci dozvoljeno po RFC 9309 (zato ALLOW_NO_ROBOTS).
* Ime ClaudeBot u `docs/recon/` je dozvoljeno: to je podatak iz tudjeg robots.txt, ne trag alata.
* Projekat koristi CLAUDE.md, ne AGENTS.md.
* Folder montiran sa druge masine prikazuje laznu izmenu moda na oko 190 fajlova;
  na Windows-u je zato `git config core.fileMode false`, inace i hookovi sa modom 100755 stoje
  kao izmenjeni. Izvrsni bit se menja sa `git update-index --chmod=+x`.
* Merena vrednost (broj testova, linija) ne ide u kontekstne fajlove, nego komanda koja je daje.

**Izvori i adapteri**
* soleazur: cena je PO OSOBI, usluga RO; puna cena ume da bude niza od akcijske, pa se akcija ne
  izvodi iz zagrade; kolone nemaju isti broj prevoza ni isto trajanje; jedan offer po prevozu zbog
  UNIQUE (offer, start, end, mesto polaska). Stranica objekta: `soleazur.rs/hoteli/<slug>`, slug se
  ne izvodi iz imena. `robots.txt`: `User-agent: *` i prazan `Disallow:` (19.12.2026).
* oktopod: dve tabele su dve duzine boravka, ne dva prevoza; "-" znaci nula; "*" iza cene je
  fusnota; datumi bez crtice; cene u EUR bez konverzije; klima 6 EUR dnevno je doplata ON_SITE,
  PER_UNIT_PER_NIGHT; `discover()` preko `sitemap.xml`, broj na kraju URL-a je ID, ne strana;
  `robots.txt` ne postoji (4xx).
* Recon 33 sajta: cenovnik u HTML-u potvrdjen za pet (soleazur, planatravel, onlinetravel, polazak,
  flixbus); jedanaest trazi browser; `robots.txt` je stvarno dohvacen u 3 od 33 izvestaja, pa je
  "dozvoljava" u `docs/SOURCES.md` vecinom pretpostavka (nalaz S2). maestral i aquatravel ne
  objavljuju cene. Sledeci kandidati za adapter: grandtours, euroturs, belvi, planatravel; svaki
  tek uz fixture iz pravog DOM-a.
* Avio takse (oko 52 EUR po osobi, blizu 10 odsto aranzmana) nisu u istaknutoj ceni
  (`docs/recon/1atravel.md`), pa poredjenje avio i autobuske ponude bez njih nije tacno. Izlog
  obecava samo ono sto podaci nose.

**Solver (prenet iz Kotlina, testovi su specifikacija)**
* Nemoguce resenje je sentinela 999999999 sa `>=`, ne None. Zaokruzuje se po sobi i ukupno
  odvojeno, pa zbir po sobama ne mora biti jednak ukupnom. Decja cena je minimum po opsezima,
  opseg bez granica je 0 do 11. `required_rooms` nije u memo kljucu, sto vazi samo dok je
  konstantan u jednom pozivu. Mesane valute u terminu daju None. Najvise 6 jedinica po resenju.
* Performanse: tipican slucaj oko 0.14 ms, najgori oko 90 ms; promena redosleda pretrage svesno
  odbijena (rizik tihe promene koje resenje je najjeftinije).

## 10. Otvoreno iz naloga (jos nije uradjeno)

* Kapije: gitleaks radi sam pri svakom commitu (`.githooks/pre-commit`); trazi `git config core.hooksPath .githooks`. Ranjivosti,
  nesiguran kod i licence proverava `scripts/security.sh`, rucno. Kapija za atribuciju pri slanju i kapija koja pada kad se u lock fajlu
  pojavi paket za rotaciju proxy-ja nisu napisane; poruke commita proverava `.githooks/commit-msg`.
* `raw_document`: rok cuvanja je odluka vlasnika i pitanje za pravnika (inzenjerski predlog 30 do
  90 dana); `replay` i `diff-raw` vracaju neutralizovan sadrzaj po podrazumevanom.
* Faza B enumi: `crawl_run.trigger_kind` i `transport_leg.direction` postoje samo kao SQL komentar;
  `DestinationKind` i `LeadStatus` nedostaju u `travelcore`; SQL komentari za `surcharge.code` i
  `surcharge.unit` zaostaju za enumom (CHECK ide po enumu). `BoardType` u Kotlinu nosi `labelSr` i
  `rank`; da li trebaju, nije odluceno.
* Tri pitanja za pravnika pre javne objave: trajno cuvanje ponuda, sui generis pravo baze u odnosu
  na Srbiju, i (ako se ikad uvede) lead forma.
* Ograda u API-ju iz 018: SSR deli jednu adresu za ogranicenje zahteva; iza proxy-ja treba
  `--forwarded-allow-ips`. Resava se pred objavu.
* Novo mesto ide u `geo.yaml`, pa `gen_geo_seed.py V<broj>__ime.sql` pise razliku u novu migraciju.
  Postojecu ne prepisuje. Bez argumenta samo proverava da su fajl i baza uskladjeni.

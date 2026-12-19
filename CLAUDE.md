# CLAUDE.md: kudaputujem, jedan izvor istine i istorije

Sazeto 18. decembra 2026 iz starog CLAUDE.md (oko 22 hiljade reci), NALOG-kudaputujem.md,
noveodluke 1 i 2, poruka 1 do 14, StanjeProjekta.md i odluka vlasnika. Stari tekst nije izgubljen:
stoji u git istoriji ovog fajla pre commita koji uvodi ovu verziju. Plan unapred je u
`docs/PLAN.md`, odluke sa obrazlozenjem u `docs/decisions/`. **Merene vrednosti (broj testova,
linija, izvora) se ovde ne pisu**, citaju se iz izlaza komande.

## 1. Sta gradimo

Metapretrazivac ponuda srpskih turistickih agencija. Korisnik kod nas pretrazuje po destinaciji,
datumima, sastavu putnika i rasporedu po sobama, uporedjuje ponude svih agencija i moze da
kombinuje agencije (aranzman jedne, prevoz druge). Kupovina, placanje i licni podaci su kod
agencije: saljemo ga dubinskim linkom na tacnu ponudu. Tri tipa proizvoda: PACKAGE, TRANSPORT,
ACCOMMODATION. Trziste Srbija; model ima `market`, `currency`, `locale` za kasnije.

* **Cilj obima** (18.12.2026): sto vise agencija, bez kontakta i saradnje sa njima, iskljucivo
  legalno. `docs/STRATEGIJA-IZVORA.md`.
* **Poslovni model** (18.12.2026, `docs/decisions/0004-...`): samo prikaz i metapretraga. Nema
  lead forme do daljeg, nema placanja, nema rezervacije, ne prikupljaju se licni podaci.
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
* Rad ide kroz petlju: Cowork pise zadatke u `.agent-posta/RAD.md` (ignorisan), Claude Code ih
  izvrsava, commit-uje na granu `agent/rad`, **nikad push**. Spajanje radi vlasnik.

## 3. Tvrda pravila (ne menjati bez vlasnika)

1. **Nula traga alata u gitu i na GitHub-u.** Bez `Co-Authored-By`, "Generated with", linkova na
   sesiju. `.githooks/commit-msg` (aktivan preko lokalnog `core.hooksPath=.githooks`) odbija svaku
   pojavu imena alata u poruci osim tacnog niza `CLAUDE.md`. `.claude/` se ne commit-uje; linije
   ignorisanja idu u `.git/info/exclude`, ne u `.gitignore`. `ClaudeBot` u `docs/recon/*` i
   `docs/SOURCES.md` je dozvoljen kao podatak (citat tudjeg robots.txt).
2. **Pristojnost skrepovanja:** `robots.txt` i uslovi koriscenja se postuju; najmanje 2000 ms po
   domenu (ili `Crawl-delay` ako je veci), najvise 2 paralelna zahteva; User-Agent
   `KudaPutujemBot/0.1 (+https://kudaputujem.rs/bot; kontakt@kudaputujem.rs)` (domen jos nije
   kupljen, pa nema zivog skrepovanja dok ga nema); nikad captcha, WAF, login, rotacija proxy-ja,
   laziran otisak browsera; svaka ponuda vidljivo nosi ime agencije i link na original.
3. **Devet izvora trajno van opsega**, i njihove ponude preko preprodavaca: bigblue.rs, fibula.rs,
   filiptravel.rs, odeontravel.rs, deustravel.rs, feniks-tours.rs, vivatravel.rs,
   balkanviator.com, lasta.rs. Bez adaptera, bez kontakta, bez zaobilaznih puteva.
4. **Izvor se ne ukljucuje bez dozvole kao podatka** (V5): `is_enabled` moze biti TRUE samo uz
   `tos_verdict` ALLOW ili ALLOW_WITH_CONDITIONS sa datumom, i (FEED ili `robots_verdict`
   ALLOW_EXPLICIT/ALLOW_NO_ROBOTS sa datumom). robots 404 = ALLOW_NO_ROBOTS (RFC 9309); 5xx,
   timeout, mrezna greska = DENY. Pravilo koje imenuje drugog bota ne govori nista o nama.
5. **Agencije se ne kontaktiraju** ni za dozvolu, ni za feed, ni za prijavu.
6. **Novac je uvek `Decimal`**, nikad float, i ide samo kroz `travelcore.normalize.money`.
   U testovima se novac poredi preko `str()` (skala je deo ugovora).
7. **`travelcore` je cist domenski sloj:** zavisi samo od pydantic; nikad httpx, selectolax,
   typer, structlog, tenacity, playwright, rich, ni `travelscrape`. Provera: `lint-imports`
   (tri kontrakta: travelcore cist, smer zavisnosti, travelapi ne uvozi travelscrape).
8. **`normalize()` u Pythonu i `norm_text()` u SQL-u daju identican rezultat** (slovo d sa crtom postaje dj, cirilica
   u latinicu). Cuva ga `test_sql_parity.py`.
9. **Migracije su jednosmerne:** primenjena se ne menja, pise se nova; `downgrade()` dize
   `NotImplementedError`; nema rucnog `ALTER TABLE`.
10. **Enum vrednost se menja na dva mesta odjednom:** `travelcore/enums.py` i CHECK u novoj
    migraciji (po stvarnom enumu, ne po SQL komentaru).
11. **Obrasci parsiranja domena idu u `travelcore/normalize/`**, pravila jednog sajta u adapter.
12. **Skrepovan sadrzaj je neprijateljski ulaz:** sanitizacija pre prikaza, SSRF zastita u
    fetcheru, nikad u sistemski prompt modela. Alat koji ponovo iznosi dohvacen sadrzaj
    (`replay`, `diff-raw`) vraca neutralizovan sadrzaj po podrazumevanom.
13. **Deduplikacija ne spaja ispod praga:** destinacija alias -> tacno ime -> trigram >= 0.82;
    hotel kanonsko ime + ista destinacija + >= 0.90 + kompatibilna kategorija; ispod praga
    PENDING. Pogresno spojen hotel je najgori bug.
14. **SUSPECT zastita:** runda ispod 50 odsto proseka prethodnih 5 ne deaktivira nista.
15. **Solver je namerno konzervativan:** dete u osnovnom lezaju placa kao odrasli; rezultat je
    procena za poredjenje, ne rezervacija; pretpostavlja neogranicen broj jedinica.
16. **Tajne nikad u repo;** `INGEST_API_KEY` i `ADMIN_API_KEY` su odvojeni. Agent ne cita `.env`.
17. Tip strane biblioteke `Optional` se obradjuje granom, ne `assert` ni `type: ignore`.
18. `ORDER BY` i imena kolona samo preko enuma koji nosi SQL izraz, nikad iz unosa.
19. `.gitattributes` `eol=lf`, `core.autocrlf=false`: fixture-i bajt po bajt isti svuda.
20. `selectolax` `css("a, b")` ne vraca redosled dokumenta (koristi `traverse`); tabele sa
    `rowspan` se ne citaju po fiksnom indeksu; zaglavlje i telo tabele se poravnavaju po poziciji.
21. Merena vrednost se ne prepisuje u kontekstni fajl. Gde treba broj, stoji komanda.

## 4. Arhitektura

* **Pre-crawl indeks, ne live fan-out.** Skreperi periodicno pune indeks; pretraga cita samo
  indeks. Uz ponudu "azurirano pre X"; ponude se ne brisu nego `is_active=false`.
* **Granica skreper/API je HTTP ugovor** `/internal/*` (snake_case); javni `/api/*` je camelCase
  (ADR 0002). Ugovor je `travelcore.models` (RawOffer -> OfferIn -> baza).
* **Izvori se grupisu po platformi**, ne po agenciji (Onesystem, cloudhosting multi-tenant,
  WordPress tabele, sopstveni CMS). Nacini pribavljanja: FEED, HTML, BROWSER, SUBMITTED.
* **Dvostepena cena:** predracunat indeks za filtriranje, solver za tacnu cenu stranice
  (indeks danas ne nosi decu ni broj soba, vidi 7).
* **Paketi:** `packages/travelcore` (enumi, modeli, normalizacija), `apps/scrapers`
  (`travelscrape`: fetch, pipeline, adapteri, CLI `run/snapshot/recon/sources`), `apps/api`
  (`travelapi` FastAPI: errors, db pool, crawl, geo i accommodation resolveri, ingest, pricing
  solver; Kotlin pored njega jos postoji i jos jedini servira `/api/search`), `apps/web`
  (Next.js 15, SSR).
* **Stack:** Python 3.12, FastAPI, psycopg 3 + psycopg_pool i sirov SQL (SQLAlchemy samo kao pogon
  alembica), alembic nad `.sql` fajlovima, PostgreSQL 16 (pg_trgm, unaccent, btree_gist), Redis 7
  (kasnije), Next.js 15 + TypeScript + Tailwind, ruff, mypy --strict, import-linter, Docker
  Compose. Hosting nije izabran.
* **Baza:** 19 tabela (V1), geo seed iz `geo.yaml` (V2), agency/source seed (V3),
  accommodation_alias svestan destinacije (V4, ADR 0003), dozvola izvora (V5).

## 5. Stanje (sta postoji, bez brojeva)

* Adapteri: soleazur i oktopod, verifikovani nad pravim fixture-ima. Oba izvora su
  ukljucena verdiktima iz V7 (19.12.2026), a zivo skrepovanje i dalje ceka domen (odeljak 3, pravilo 2).
* Python API: ingest kraj do kraja (ugovorni test kroz pravi HTTP, transakcija po ponudi), crawl
  runde, resolveri, solver (oko 90 ms najgori, oko 0.14 ms tipican; prihvaceno).
* Testovi: pun `pytest` radi nad test bazom (`docker compose --profile test up -d postgres-test`).
* Git: `main` je pushovan i cist od atribucije; rad ide na `agent/rad`. Lokalno postoje
  `backup-pre-rewrite` i `refs/original` sa starom istorijom (8 commitova sa atribucijom):
  nikad `git push --all`.

## 6. Odluke (hronologija, sazeto)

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
| 18.12.2026 | Cilj: sto vise agencija bez kontakta; ADR 0004: prikaz kod nas, kupovina kod agencije, kombinovanje, bez lead forme; petlja Cowork i Claude Code; test baza; V5 |
| 19.12.2026 | ADR 0005: rezultati su lista ponuda; korisnik bira prevoz od agencije ili samostalan; uz ponudu samo sa smestajem stoji prevoz drugih agencija |

## 7. Poznati problemi i otvoreno

* **C2** `departure.min_price` ignorise osnovu obracuna (apartman po noci). **C3** solver nema
  pozivaoca u produkciji. **C4** indeks cena ne nosi decu ni broj soba; `priceMax` filtrira po
  jednoj ceni a prikazuje drugu. **C5** CHECK ogranicenja na cenama i terminima ne postoje
  (spisak kolona: git istorija starog CLAUDE.md, odeljak 7 "Faza B").
* **R1** ugovor adaptera nije zapisan; `register` ne proverava `allowed_domains`. **R4** status
  rune kao slobodan string kroz `from_db` moze da ugasi katalog izvora. **R5** API kljucevi imaju
  podrazumevane vrednosti u `config.py`. **R6** `docs/ARCHITECTURE.md` i `README.md` zastareli.
* Bug u rangiranju dece u solveru (bira po child_price, naplacuje po extra_bed_price), namerno
  prenet iz Kotlina, ceka zaseban commit.
* Tri kapacitetne kolone bez jednog znacenja; `aux_beds` kod oktopoda se gubi (odluka vlasnika).
* `fuzzyHit` poredi kanonsko ime sa sirovim, pa fuzzy grana za hotele retko radi.
* `_expire_unseen` u deljenoj bazi deaktivira test ponude iz ranijih krugova (ispravno ponasanje).
* Kotlin radi samo sa JDK 21 (`JAVA_HOME` je 25); ne popravljati, brise se.
* Kursna lista ima hardkodovanu rezervu; NBS sinhronizacija ne postoji.
* psycopg 3: bukvalni `%` u SQL-u kroz SQLAlchemy puca (koristi sirov kursor); `%(x)s IS NULL`
  sa None trazi eksplicitan cast.

## 8. Okruzenje i komande (Windows, `D:\Kiki\kudaputujem`)

```
docker compose up -d postgres redis                  # razvojna baza (ne dirati volumen)
docker compose --profile test up -d postgres-test    # test baza na 5433, podaci u memoriji
.venv\Scripts\activate                               # jedan venv za sva tri paketa
pytest                                               # broj iz izlaza; conftest bira test bazu
(cd apps/scrapers && ruff check .)
(cd apps/api && ruff check migrations src/travelapi)
python -m mypy --strict packages/travelcore/src/travelcore apps/scrapers/src/travelscrape apps/api/migrations apps/api/src/travelapi apps/api/tests
lint-imports                                         # ocekivano: 3 kept, 0 broken
cd apps/api && alembic upgrade head                  # jedina staza do baze
cd apps/api && uvicorn travelapi.app:app --reload --port 8080
cd apps/web && npm run dev
```

## 9. Gde je sta

* `docs/PLAN.md`: plan po prekretnicama M0 do M5, otvorene odluke vlasnika, rizici.
* `docs/decisions/0001` do `0004`: ADR-ovi. `docs/STRATEGIJA-IZVORA.md`: kako do cena i agencija.
* `docs/SOURCES.md`, `docs/recon/`: katalog izvora i recon izvestaji ("low" pouzdanost znaci
  neprovereno, ne netacno).
* `instrukcije/` (lokalno, nije u repou): istorija poruka vlasnika i nalog. Ne brise se; sve sto
  iz nje vazi je u ovom fajlu.

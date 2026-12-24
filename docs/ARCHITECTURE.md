# Arhitektura

Kako sistem radi danas. Plan je u `PLAN.md`, a istorija i poznati problemi u `ISTORIJA.md`.

## 1. Osnovna odluka

**Skreperi povremeno pune našu bazu, a pretraga čita samo nju.** Agencije nemaju javne API-je. Obilazak 20 sajtova pri svakoj
pretrazi bio bi spor i brzo bi doveo do zabrane pristupa.

Posledice:
* Cena može da zastari. Uz ponudu piše "Ažurirano pre X", a ponuda koja nije viđena 96 sati se ne prikazuje.
  Istekle i popunjene se još neko vreme vide iza aktivnih, označene i sa poslednjom cenom (odluka 0006).
* Ponuda može da nestane sa sajta. Uspešan krug na kraju gasi sve što nije video.
* Krug obilazi ceo katalog jednog izvora, ne ono što je korisnik tražio.

## 2. Tok podataka

```
sajt agencije
    |  HttpFetcher: robots.txt, razmak po domenu, zaštita od unutrašnjih adresa
    v
apps/scrapers: adapter -> OfferIn (travelcore: modeli i normalizacija)
    |  HTTP: POST /internal/runs, /internal/ingest/offers, /internal/runs/{id}/finish
    v
apps/api: provera, prepoznavanje odredišta i smeštaja, upis
    |  ista transakcija: ponuda, termini, cene i indeks cena
    v
PostgreSQL 16
    |  GET /api/search, GET /api/offers/{id}, GET /api/destinations
    v
apps/web (Next.js, iscrtava na serveru) -> link na ponudu kod agencije
```

* Skreper ne zna za bazu, a API ne zna za HTML. Dele samo `travelcore`; smer zavisnosti čuva `lint-imports`.
* `/internal/*` traži ključ i koristi snake_case, a `/api/*` camelCase (`decisions/0002-format-na-zici.md`).
* Krugove danas niko ne pokreće automatski. Predlog je u `design/osvezavanje-v1.md`.
* Tabela `raw_document` (sačuvan HTML) postoji, ali se još ne puni.

## 3. Izvor

Jedna agencija može imati više izvora, svaki sa svojim adapterom i stanjem. Izvor se uključuje tek kad u bazi postoje
verdikt uslova korišćenja i `robots.txt` sa datumom; to baza sama proverava.

Krug koji donese manje od očekivanog minimuma, ili najviše polovinu proseka poslednjih pet uspešnih, dobija stanje `SUSPECT` i tada se
ništa ne gasi. Poznati nedostaci ove provere su u `design/osvezavanje-v1.md`, odeljak 2.

## 4. Cena

Agencije objavljuju cenu po rasporedu sobe (`1/2`, `1/3`, `1/2+1`) i posebne cene za decu. Solver (`pricing/occupancy.py`) za zadat broj
putnika traži najjeftiniji raspored po sobama.

* Pri upisu ponude solver računa cenu svakog termina za 1 do 8 odraslih i upisuje je u `departure_price_index`.
* Pretraga po tom broju filtrira, sortira i prikazuje. Sastav koji ne može da se smesti nema cenu i ne prikazuje se.
* Iznos je procena za poređenje. Kad podatak nije jasan, solver uzima skuplju varijantu.
* Deca u pretrazi su isplanirana, nisu urađena (`design/search-v2.md`).
* Novac je `Decimal`, čuva se u valuti agencije, a u RSD se preračunava samo radi poređenja.

## 5. Ista stvar pod različitim imenom

Imena se prvo svode na isti oblik (latinica, bez kvačica, mala slova), isto u Pythonu i u bazi. Zatim se traže u tabelama
drugih imena, pa po sličnosti: prag je 0,82 za odredišta i 0,90 za smeštaj, uz isto odredište.

Ispod praga se ne spaja: nepoznato odredište čeka potvrdu (`PENDING`), a smeštaj postaje nov zapis. Pogrešno spojen hotel je gori od
duplikata, jer bi korisnik video cenu jednog, a kupio drugi (`decisions/0003-accommodation-resolver-destinacija.md`).

## 6. Baza i keš

* Šemu menja samo alembic (`apps/api/migrations`), jednosmerno. Primenjena migracija se ne menja.
* Nema posebnog keša. API dozvoljava pregledaču da odgovor čuva 60 sekundi, a web ne čuva rezultate pretrage.

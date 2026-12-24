# Plan razvoja projekta kudaputujem

Sastavljen 18. decembra 2026 iz: CLAUDE.md, NALOG-kudaputujem.md, noveodluke 1 i 2, poruka 1 do 14,
StanjeProjekta.md, docs/decisions 0001 do 0004, docs/STRATEGIJA-IZVORA.md i odluka vlasnika iz
razgovora. Brojevi (testovi, commitovi, linije) se ovde ne pisu, citaju se iz izlaza komande.
Plan je ziv dokument: menja se na kraju svake prekretnice, ne usred nje.

## 1. Velika slika u pet recenica

1. Gradimo metapretrazivac: korisnik kod nas pretrazi i uporedi ponude **svih** agencija koje
   mozemo legalno da procitamo, a kupuje kod agencije preko dubinskog linka.
2. Vrednost proizvoda je u tri stvari koje niko u Srbiji ne radi zajedno: **sirina** (sto vise
   agencija), **tacna cena za tacan sastav putnika** i **kombinovanje** (aranzman jedne, prevoz
   druge agencije).
3. Nikoga ne kontaktiramo i ne prikupljamo licne podatke, osim kolacica analitike uz pristanak: nema lead
   forme, nema placanja, nema naloga korisnika (docs/decisions/0004 i 0006).
4. Pravna granica je deo modela podataka, ne recenica: izvor se ne ukljucuje bez zapisanog
   verdikta za `robots.txt` i uslove koriscenja (V5).
5. Tehnicka osnova ostaje: Python na celom backendu, Postgres, skreperi pune indeks unapred,
   pretraga cita samo nas indeks (ADR 0001, CLAUDE.md 4.1).

## 2. Kako se do toga dolazi: prekretnice kao vertikalni preseci

Dosadasnji plan (Faze 0 do 7 u NALOG-u) je po slojevima: prvo baza, pa adapteri, pa pretraga,
pa proizvod. Rizik takvog reda je da se prvi put sve spoji tek na kraju. Zato se faze
pregrupisuju u **prekretnice**, od kojih svaka zavrsava necim sto radi od kraja do kraja
(obrazac "hodajuci kostur", walking skeleton, i "vertikalni presek": najtanji put kroz sve
slojeve, pa se tek onda siri). Najrizicniji spoj ide prvi. Sadrzaj NALOG faza se ne gubi, samo
se rasporedjuje u prekretnice.

### M0. Temelj (gotovo)
Kapije za git (commit-msg), petlja planera i izvrsioca, odvojena test baza, dozvola kao podatak
(V5), tacnost cene u adapterima (C1, R2). **Izlaz:** pun pytest prolazi na test bazi, nijedna
cena sa separatorom hiljada nije pogresna.

### M1. Hodajuci kostur: jedna agencija od izvora do ekrana (gotovo)
Najtanji ceo put: soleazur (ili oktopod) **iz fixture-a** -> ingest -> baza -> **Python**
`/api/search` (destinacija, datumi, broj odraslih, sortiranje, stranica) -> web strana sa
listom ponuda i dubinskim linkom ka agenciji. Kotlin se ne koristi na ovom putu.
Ukljucuje: polje za destinaciju u formi (P1), ispravan API_URL (P4), CORS, bela lista ORDER BY,
generisani TypeScript tipovi iz OpenAPI (blok 6.9).
**Izlaz:** u browseru se pretrazi "Sitonija, jul, 2 odrasla" i dobije lista sa linkovima, a
podaci su prosli ceo put. Ovo je najrizicniji spoj, zato je prvi.

### M2. Tacna cena za tacan sastav putnika (gotovo)
Solver se povezuje sa upisom i pretragom (C3), `min_price` po osnovi obracuna (C2), model indeksa
koji odgovara na upit sa decom i brojem soba (C4), CHECK ogranicenja nad cenama i terminima (C5),
jedno znacenje kapacitetnih kolona (odluka vlasnika 4). Karakterizaciono poredjenje sa Kotlinom
polje po polje, pa **brisanje Kotlina** (NALOG Faza 4, ADR 0001 korak 6; obrisan u zadatku 053).
**Izlaz:** za 2 odrasla i dete od 5 godina cena na ekranu je jednaka ceni iz solvera i
testovima pokrivena; Kotlin ne postoji u repou.

### M3. Sirina: od dve do mnogo agencija (ceka domen i pravnika)
Ugovor adaptera kao test usaglasenosti nad svakim adapterom (NALOG Faza 2). Otkrivanje agencija
iz javnog Registra turizma (APR) i adresara kao spiska imena, automatski recon i klasifikacija
po nacinu pribavljanja (docs/STRATEGIJA-IZVORA.md). Adapteri po **platformi** (jedan adapter,
vise agencija), pa JSON iza stranice, pa Playwright, pa PDF cenovnici. LLM samo za izvodjenje
selektora, pa zamrznut kod.
**Izlaz:** broj ukljucenih izvora raste svake nedelje, i svaki ima verdikte sa datumom. Cena
novog adaptera se meri na prvom, pa se procenjuje tempo.

### M4. Proizvod: poredjenje i kombinovanje (funkcije rade)
Prikaz po odluci vlasnika (opcije se donose pre M4): rezultati, filteri (cena, zvezdice, usluga,
prevoz), stranica detalja sa svim terminima i agencijama, **kombinovanje** smestaja i prevoza
razlicitih agencija, "azurirano pre X", SEO stranice destinacija (Next.js SSR). Rate limit i
kes uz svaku javnu rutu (Z51).
**Izlaz:** korisnik moze da sklopi putovanje od dve agencije i dobije oba linka.

### M5. Rad bez nadzora (kod spreman, ceka server)
Runa koja prezivi pad, idempotency kljuc i outbox (NALOG Faza 6, odluka vlasnika 3), raspored
krugova, pracenje zdravlja izvora (SUSPECT, DEGRADED), rok cuvanja `raw_document` (odluka 2),
domen i kontakt mejl u User-Agentu, hosting (odluka na kraju, posle merenja obima).
**Izlaz:** sajt radi na serveru i sam se osvezava svaki dan, ali jos nije javan.

### M6. Izgled i UI (poslednja prekretnica)
Pocinje tek kad su M0 do M5 tehnicki zavrsene. Izvore i skillove za izgled daje vlasnik. Obuhvata
izgled svih strana, i na telefonu, i kontrast teksta.
**Do tada se UI radi samo funkcionalno:** postojece komponente i stil, bez rada na bojama, rasporedu,
slovima i animacijama. Uz novi izgled dolaze i slike mesta, a slike smestaja kad za njih postoji
dozvola ili licenca (`docs/design/slike-v1.md`). Spisak funkcija, velicina i redosled: `docs/design/funkcije-v1.md`.
Posle toga sledi **objava** (odluka vlasnika, `docs/decisions/0006-odluke-prikaz-i-osvezavanje.md`).
**Izlaz:** vlasnik je pregledao i prihvatio izgled svake strane, i sajt je javan.

### Kroz sve prekretnice
* **Bezbednost je stalni prioritet** (ADR 0006, tacka 23). Pregled, sta je ispravljeno i sta mora pre
  objave: `docs/design/bezbednost-v1.md`. Provera: `sh scripts/security.sh`.
* **Cilj je oko 50 agencija** (ADR 0006, tacka 41). Brzina odziva ide pre obima; merenja na 100 izvora su gornja granica.

### Kasnije, ne sada
Avio ponude (kad postoji izvor), provera cene uzivo za otvorenu ponudu, lead forma (samo ako
projekat postane velik), drugi trzisni regioni, mapa (`docs/design/slike-v1.md`, odeljak 7).

## 3. Kako radimo

* **Uloge.** Vlasnik: proizvodne i pravne odluke, spajanje grane. Planer: plan, zadaci, pregled
  svakog rezultata sa dokazom. Izvrsilac: izvrsavanje u petlji preko `.agent-posta/RAD.md`.
* **Velicina zadatka.** Jedan zadatak je jedan proverljiv korak, oko pola sata ljudskog rada,
  jedan commit (ili mali niz commitova sa jasnom granicom). Plan, pa jedan korak, pa test, pa
  pregled (blok 33.11).
* **Dokaz, ne izvestaj.** Svaki zadatak nosi komandu za proveru, a planer je sam ponavlja nad
  gitom (Z59). Kapija i test se dokazuju tako sto se pokaze da padaju kad treba (Z63).
* **Plan se proverava, ne samo pise.** Istrazivanja o agentima pokazuju da agenti cesto ne prate
  zadati plan i da su dugi zadaci i dalje slaba tacka, pa se plan razbija na kratke zadatke sa
  proverom, a pregled je posle svakog zadatka.
* **Merena vrednost se ne prepisuje u tekst**, cita se iz komande.
* **Prekretnica se zatvara pregledom plana**: sta je izlaz pokazao, sta se menja u sledecoj.

## 4. Odluke koje su na vlasniku (otvorene)

| # | Odluka | Potrebna pre |
|---|---|---|
| 1 | Verdikt uslova koriscenja za soleazur i oktopod (planer cita uslove i predlaze) | zivog skrepovanja |
| 2 | Domen i kontakt mejl za User-Agent | zivog skrepovanja, M5 |
| 3 | Nacin prikaza rezultata i kombinovanja | M4 (deo vec u M1) |
| 4 | ZATVORENO 19.12.2026: znacenje kapacitetnih kolona, uz `min_paying` (`docs/design/kapacitet-v1.md`) | - |
| 5 | Rok cuvanja `raw_document` (pitanje i za pravnika) | M5 |
| 6 | Oblik trajnog izvrsavanja rune | M5 |
| 7 | Hosting | M5, posle merenja obima |
| 8 | ZATVORENO 19.12.2026: objava je posle M6 (`docs/decisions/0006-odluke-prikaz-i-osvezavanje.md`) | - |

## 5. Glavni rizici

* **Vecina agencija ne objavljuje cenu u HTML-u.** Odgovor: M3 ide redom od najjeftinijeg nacina
  pribavljanja i meri pokrivenost, ne obecava je.
* **Pogresna cena je gora od nikakve.** Odgovor: M0 i M2, test usaglasenosti, CHECK u bazi.
* **Pravni polozaj skrepovanja.** Odgovor: verdikti u bazi, nikad zaobilazenje zastite, devet
  izvora i njihovi preprodavci trajno van, pitanja za pravnika pre javne objave.
* **Tihi kvar adaptera kad sajt promeni HTML.** Odgovor: SUSPECT zastita, zdravlje izvora (M5).
* **Agent udaljen od plana.** Odgovor: kratki zadaci, pregled posle svakog, plan u repou.

## 6. Sledece posle pauze (stanje 24.12.2026)

Tacno stanje i poznati problemi: `docs/ISTORIJA.md`, odeljci 4 i 6.

1. **Brzina pretrage.** Na velikom skupu pretraga bez mesta traje oko 2,5 s, a sa detetom oko 1 s (`docs/design/brzina-v1.md`).
2. **Novi izgled** (M6), po uzoru koji daje vlasnik. Do tada se boje i raspored ne diraju.
3. **Prva prava agencija**, kad stignu domen, kontakt mejl i misljenje pravnika: jedan izvor, jedan krug, pa pregled cena uz sajt agencije.
   Put: `docs/NOVA-AGENCIJA.md`. Tek posle toga se sirimo ka oko 50.

Na vlasniku: domen i kontakt mejl, pravnik, spajanje grane `agent/rad`, migracije na razvojnoj bazi, i dve odluke iz
`docs/design/prijem-v1.md` (prvi krug nove agencije; ponude bez smestaja ili bez termina).

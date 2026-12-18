# Strategija izvora: sto vise agencija, bez kontakta, legalno

Odluka vlasnika, 18. decembra 2026. Zamenjuje svaki raniji tekst koji kao korak postupka navodi
pisanje agencijama (nalaz S3 u NALOG-kudaputujem.md).

## Cilj

Prikazati ponude **sto veceg broja agencija**, **bez kontakta i saradnje sa njima**, i **samo
legalno**. Agencije se ne kontaktiraju: ni za dozvolu, ni za feed, ni za prijavu. Izvor podataka
je ono sto agencija sama javno prikazuje svakom posetiocu svog sajta.

## Granica koja se ne prelazi

* `robots.txt` i uslovi koriscenja svakog sajta (blok jezgra `R06-8.11`). Zabrana znaci da izvor
  ne ulazi.
* Nikad: captcha, prijava (login), B2B portal, rotacija proxy-ja, laziran otisak browsera,
  laziran user agent.
* Devet trajno iskljucenih izvora (CLAUDE.md pravilo 13) i **njihove ponude preko tudjih sajtova**
  (preprodavci). Subagent koji objavljuje aranzman iskljucenog organizatora ne otvara taj
  aranzman.

## Kako se do cene dolazi, od najjeftinijeg (blok jezgra `R04-3`)

1. **Podaci iza stranice (JSON/XHR).** Sajt koji cenu iscrtava JavaScriptom gotovo uvek je
   dobija iz internog poziva koji vraca JSON. Poziva se ista adresa koju poziva i stranica, uz
   ista pravila pristojnosti. Najjeftinije i najstabilnije. Rezervacione platforme (Onesystem,
   NeoLab MARS, Lemax i slicne) imaju isti oblik poziva kod svih svojih agencija, pa **jedan
   adapter po platformi pokriva vise agencija**.
2. **Browser bez ekrana (Playwright).** Kad JSON nije citljiv ili se cena dobija tek posle
   izbora u formi (sastav putnika, datum). Sporije, ali radi za ono sto posetilac vidi.
   Parametrizovana pretraga (npr. 1A Travel) trazi N upita po ponudi, ograniceno na tipicne
   sastave (CLAUDE.md 4.4b).
3. **PDF i Excel cenovnici.** Deo agencija cene objavljuje kao fajl. Cita se konverterom u tekst
   pa parserom.
4. **LLM ekstrakcija, ali kao alat za pravljenje adaptera, ne u svakom krugu** (blok `R04-3.2`).
   Model jednom izvede selektore ili semu za nov sajt, rezultat se zamrzne u deterministicki kod.
   Model u petlji samo za dugi rep malih sajtova, uz validaciju seme i proracun troska unapred.
5. **Strukturisani podaci i mape sajta.** `sitemap.xml`, JSON-LD, RSS: jeftino otkrivanje svih
   stranica ponuda.
6. **Dnevni krug sa detekcijom promene.** `content_hash` vec postoji; ponovni upis samo kad se
   ponuda promenila.

## Otkrivanje agencija

* Na trzistu posluje oko 500 agencija (YUTA, procena), a registrovanih putnickih agencija je
  2024. bilo 964 (ukljucuje posrednike). Recon je do sada pokrio 33.
* Izvori spiska imena: javni Registar turizma kod APR (organizatori putovanja sa licencom),
  javni adresari. Adresar se koristi **samo kao spisak imena**, podaci se uzimaju sa sajta same
  agencije.
* Za svaki kandidat: `travelscrape recon` (platforma, robots, sitemap, JS), pa klasifikacija u
  jedan od nacina 1 do 5.

## Napomena o trzistu

Vecina malih agencija su posrednici koji prodaju aranzmane velikih organizatora. Vise agencija
zato ne znaci srazmerno vise razlicitih ponuda; ista ponuda se moze pojaviti kod vise agencija.
To utice na prikaz (vidi otvorenu odluku o prikazu cena).

## Otvoreno

* Nacin prikaza cena (samo aranzman, aranzman i prevoz odvojeno, prevoz na stranici detalja):
  odluka vlasnika, u toku.
* Kontakt mejl za User-Agent: nije odlucen.

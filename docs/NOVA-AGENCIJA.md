# Nova agencija, korak po korak

Ceo put od sajta do pretrage, za izvor koji cita postojeci ili nov adapter. Prodjen je na `soleazur-grcka` kao da je nov
(ZADATAK 140): izvor obrisan iz probne baze, pa upisan ponovo. Pravila za adapter su u `apps/scrapers/CLAUDE.md`, izbor
izvora u [STRATEGIJA-IZVORA.md](STRATEGIJA-IZVORA.md), a ovde je samo redosled i sta svaki korak cuva.

**Koraci 1 i 7 obilaze sajt agencije.** Zabranjeni su dok vlasnik ne potvrdi domen i kontakt; komande same stanu.

| # | Korak | Ko | Sta moze da se zaboravi | Sta to hvata |
|---|---|---|---|---|
| 1 | `travelscrape recon <slug> <adresa>`, pa `travelscrape snapshot <strana> -o <fajl>` u `tests/fixtures/<slug>/` | izvrsilac | pravilo uzrasta deteta u izvestaju | odeljak u sablonu; da li je popunjen ne proverava nista |
| 2 | Uslovi koriscenja i `robots.txt` procitani, verdikt sa datumom | vlasnik | verdikt ili datum | CHECK `ck_source_enabled_requires_permission` |
| 3 | Adapter u `adapters/`, uvoz u `adapters/__init__.py`; `travelscrape check` (dole) dok nema problema | izvrsilac | uvoz | krug stane: "nije registrovan" |
| | | | brojanje celija (`core/cells.py`) | `test_izgubljena_cena_se_broji` i `check` |
| | | | tabela, kolona ili doplata koju adapter ne vidi | `check`, deo "Za pogled"; cita covek |
| 4 | Slucaj u `test_adapter_conformance.py`: strane i jedna pokvarena celija | izvrsilac | slucaj | `test_svaki_adapter_ima_slucaj` |
| 5 | Nova mesta u `apps/api/data/geo.yaml`, pa `gen_geo_seed.py` za migraciju | izvrsilac | mesto | `check`; posle upisa upozorenje u dnevnom krugu |
| 6 | Migracija sa redovima `agency` i `source` (kao V3 i V7) | izvrsilac, pokrece vlasnik | ceo red, ili `slug` nije isti kao u adapteru | krug stane: `source_not_found` |
| | | | pogresan `base_url`, ili `link_domains` | sve ponude odbijene, krug SUSPECT, uzbuna |
| | | | `expected_min_items`: oko polovine ponuda sa probnog kruga | nista; prazno znaci da je dovoljna jedna ponuda |
| | | | pravilo za uzrast: `child_age_verdict` i `child_age_checked_at`, uz `STATED` i `child_age_upper`, `child_age_on` | podsetnik u stanju izvora i u `review`; izvor radi i bez toga. Kad sajt ne navodi, upisuje se `NOT_STATED` |
| | | | `max_run_minutes`: ostaje 180, veci samo ako se prvi krug ocekuje duzi od oko 2 sata | krug stane sa porukom i uzbunom, nista se ne upisuje |
| 7 | Prvi krug: `travelscrape run <slug> --dry-run`, pa bez `--dry-run` | vlasnik | da se procitaju upozorenja | broj i prva dva stoje u ispisu; svako jutro ponovo |
| 8 | `python -m travelapi.review`: mesta, pa parovi smestaja | vlasnik | pregled | mesta: upozorenje svaki dan; parovi: broj u `python -m travelapi.crawl.health` i u `review` |
| 9 | [`python -m travelapi.coverage`](POKRIVENOST.md) i pretraga na sajtu | vlasnik | ponude bez cene | red u izvestaju |

Prvi krug nema sa cim da se poredi. Zato su koraci 3 i 9 jedino mesto gde se vidi da je pola cenovnika izostalo.

## Kad agencija nije kao ostale

Izvor se ne odbacuje zbog oblika podataka (ADR 0006, tacka 40). Redom:

1. **Nacin citanja je po agenciji.** HTML, feed, PDF, Excel ili API koji njen sajt javno koristi, ako `robots.txt` i uslovi to dozvoljavaju. Adapter
   vraca `OfferIn`, a kako je do njega dosao nije vazno. Sav promet i dalje ide kroz fetcher.
2. **Raspored je po agenciji.** Kolona `source.schedule_cron` postoji, ali se jos ne cita: danas svi idu jednom dnevno. Kad prva agencija zatrazi
   drugaciji raspored, to se dodaje.
3. **Podatak koji nema mesto u modelu** ide u `raw_attributes`. Kad ga imaju bar dve agencije, ili kad utice na cenu, dobija polje u modelu i migraciju.
4. **Sto se ne procita, broji se i prijavljuje**, a ostatak se upisuje. Nesigurna cena se izostavlja, ne pogadja.

Sta se danas odbacuje i zasto: [prijem-v1](design/prijem-v1.md).

## Provera adaptera bez mreze i bez baze

```powershell
cd D:\Kiki\kudaputujem\apps\scrapers
..\..\.venv\Scripts\travelscrape.exe check soleazur-grcka `
  https://soleazur.rs/lm/display_prices.php=tests/fixtures/soleazur/display_prices.html
```

Svaka strana se zadaje kao `ADRESA=FAJL`. Adapter se pokrece ceo, pa treba i strana sa spiskom (npr. mapa sajta); strane sa
spiska koje nisu zadate se samo prebroje.

| Deo ispisa | Sta znaci |
|---|---|
| Ponuda, termina, cena; polasci; iznosi | da li red velicine odgovara strani; termin bez godine se cita prema danasnjem danu |
| Mesta, sobe, doplate | kako je sta procitano: oznaka sobe, broj osnovnih i pomocnih lezaja, broj plativih osoba |
| Za pogled | broj iz tabele koji nije ni u jednoj ceni, i pomen doplate kad nijedna nije procitana. Ne zavisi od adaptera, pa vidi i ono sto je on preskocio bez traga. Moze da bude i bezazleno |
| Problemi | nije procitano ili je pogresno: celija, kolona, nepoznato mesto, dve cene iste sobe, dve iste ponude, los link. Izlaz je tada 1 |

Mesta se porede sa `geo.yaml`; ono sto je vlasnik potvrdio samo u bazi ovde i dalje pise kao nepoznato.

## Sta je zatvoreno, a sta ostaje

Zatvoreno u zadatku 140:

* **Adapter koji ne broji celije.** Cena bi nestala, a krug ostao OK. Test usaglasenosti sada svakom adapteru pokvari jednu
  celiju i trazi da se to vidi.
* **Isto dva puta.** Druga ponuda sa istim `external_id` je brisala termine prve, i to svaki dan. Sada ostaje prva, a razlika
  je upozorenje. Isto vazi za termin koji je kod Oktopoda u dve tabele: cene iz druge se broje kao neprocitane.
* **Nepoznato mesto.** Ponuda je bila u bazi, ali ne i u pretrazi po mestu, i to je pisalo samo u logu. Sada je upozorenje u
  dnevnom krugu dok vlasnik ne odluci.

Zatvoreno u zadatku 153: broj parova smestaja na cekanju stoji u ispisu stanja izvora. Uslov da izvor mora da ima upisano pravilo
za uzrast i najmanji broj ponuda je ukinut u zadatku 158 (V37): sada je to podsetnik.

Ostaje: `expected_min_items` je procena dok ne prodje prvi pravi krug, pa ga tada treba ispraviti.

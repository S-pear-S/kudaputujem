# Bezbednost, prvi prolaz

20. decembra 2026. Pregledan je kod, ne živi server, jer sajt još nije objavljen. Nivo koji tražimo: OWASP Top 10 pokriven, merljivo i sa testovima (ADR 0006, tačka 23).

## 1. Ukratko

* **Otvorena SQL injekcija i XSS nisu nađeni.** Nađeno je i ispravljeno deset drugih rupa (odeljak 4).
* **Provera je jedna komanda:** `sh scripts/security.sh`, oko 40 sekundi. Pada kad nađe tajnu, ranjivu zavisnost, nesiguran kod ili zabranjenu licencu.
* **Šta ostaje pre objave** piše u odeljku 5, u redovima „pre objave“. Najvažnije: da kopija baze svaki dan ide van servera.
* **Odluke vlasnika** su donete 20.12.2026 (odeljak 8).

## 2. Model pretnji

**Šta štitimo:** tačnost cena i linkova, rad sajta, ključeve i bazu, i ugled (sajt ne sme da odvede posetioca na prevaru). Naloga, plaćanja i ličnih podataka nema, pa krađa podataka o korisnicima nije glavna pretnja.

| Ulaz | Ko napada | Šta može | Šta ga zaustavlja |
|---|---|---|---|
| Javni web | Bilo ko, automatski alati | XSS, ugrađivanje strane u tuđu, lažne adrese | React ispis, CSP sa `nonce`, `frame-ancestors 'none'` |
| Javni API | Bilo ko, masovni zahtevi | Zagušenje skupom pretragom, kopiranje baze ponuda | Broj zahteva po adresi, najviše 4 veze za pretragu, rok upita, keš |
| `/internal/*` | Ko sazna ili pogodi ključ | Upis lažnih ponuda i cena | Ključ od bar 32 znaka, poređenje u konstantnom vremenu, odvojen admin ključ |
| Tuđ HTML | Agencija, ili neko ko joj provali u sajt | Skripta u nazivu, link ka prevari, prelom reda u logu, ogroman odgovor | Ispis i CSP, čišćenje loga. **Link i veličina odgovora još nisu pokriveni** (odeljak 5) |
| Fetcher | Sajt koji nas preusmeri | Čitanje naše unutrašnje mreže (SSRF) | Spisak domena po izvoru, zabrana privatnih adresa i posle svakog preusmerenja, veza baš na proverenu adresu |
| Baza | Ko je na istoj mreži | Čitanje i izmena svega | Sluša samo na ovom računaru |
| Zavisnosti | Autor ili otimač paketa | Izvršavanje koda kod nas | Zaključane verzije sa heševima, OSV-Scanner |
| Budući admin i review | Ko dođe do strane | Pogrešno spajanje hotela, brisanje agencija | Danas je to komanda na računaru, bez javne adrese |
| Budući AI za popravku adaptera | Uputstvo sakriveno u tuđem HTML-u | Navede model da oda tajnu ili napiše štetan kod | Pravila ispod |

**Napadi uz pomoć AI-ja** ne donose nove vrste rupa, ali ih nalaze brže i jeftinije. Zato se oslanjamo na provere koje rade svaki put, a ne na to da rupu niko neće primetiti. Isto važi za naš kod: po merenju kompanije Veracode (2025) 45% koda koji pišu modeli ima bar jednu ranjivost iz OWASP Top 10, a XSS i log injection su najslabija mesta. Za oba postoje posebni testovi.

**AI i tuđ HTML.** Opasan je spoj tri stvari: nepouzdan sadržaj, pristup tajnama i put napolje („lethal trifecta“). Zato proces koji čita tuđ HTML nema ključeve, bazu ni mrežu. Njegov izlaz je predlog koji prolazi test nad fixture-om i ljudski pregled (ADR 0006, tačka 11). To se danas ne koristi.

## 3. Pregled po OWASP-u

Stanje: **OK** pokriveno i testirano, **DELOM** radi ali nešto ostaje, **NE** nije urađeno. Brojevi u zagradi vode na odeljak 5.

### OWASP Top 10, 2025

| Stavka | Stanje | Kod nas | Ostaje |
|---|---|---|---|
| A01 Kontrola pristupa | OK | Svaka `/internal/*` i `/admin/*` putanja traži ključ: `apps/api/src/travelapi/app.py`. CORS pušta samo naše adrese i samo GET. SSRF: `apps/scrapers/src/travelscrape/core/fetch.py`. `/go` prima samo broj termina, ne adresu. Link ponude vodi samo na domen agencije, pri upisu i u `/go`: `apps/api/src/travelapi/common/offer_link.py`. Skreper se povezuje baš na IP adresu koju je proverio | |
| A02 Pogrešna podešavanja | DELOM | Zaglavlja: `apps/web/middleware.ts`, `apps/web/next.config.ts`, `apps/api/src/travelapi/http_security.py`. Javni API nema `/docs` ni `/openapi.json`. Baze slušaju samo lokalno: `docker-compose.yml`. API radi pod korisnikom baze koji ne može da menja šemu, a javni se pod vlasnikom ne pokreće: migracija V21 | Podešavanja servera, uz hosting (7) |
| A03 Lanac nabavke | OK | `requirements.lock` i `package-lock.json`, `scripts/security.sh` | Pokretanje je ručno, nema CI-ja |
| A04 Kriptografija | DELOM | HSTS, ključevi samo iz okruženja, TLS provera u fetcheru uključena | HTTPS se podešava na hostingu (7) |
| A05 Injekcija | OK | SQL samo kroz parametre, `ORDER BY` iz enuma: `apps/api/src/travelapi/search/service.py`. `dangerouslySetInnerHTML` se ne koristi. Log: `packages/travelcore/src/travelcore/safe_logging.py` | |
| A06 Nesiguran dizajn | OK | Rok upita, ograničenje veza i zahteva, izvor radi samo uz dozvolu u bazi (V5) | |
| A07 Prijava | DELOM | Naloga nema. Dva ključa, proveravaju se pri pokretanju: `apps/api/src/travelapi/config.py` | Zamena ključa traži kratak prekid (6) |
| A08 Integritet | DELOM | Heševi paketa, sumnjiva cena se označava, migracije su jednosmerne | Kopija baze još ne ide sama ni van servera (3) |
| A09 Log i uzbune | DELOM | Odbijen ključ i greške se loguju, bez IP adrese: `apps/api/src/travelapi/log_privacy.py` | Niko ne dobija uzbunu (4) |
| A10 Rad u grešci | OK | Posetilac dobija kratku poruku, detalji samo u logu: `apps/api/src/travelapi/errors.py`. Fetcher staje kad `robots.txt` ne može da se pročita | |

### OWASP API Security Top 10, 2023

| Stavka | Stanje | Kod nas |
|---|---|---|
| API1 Pristup tuđem objektu | OK | Svi javni podaci su isti za sve. Agencija bez dozvole se ne vidi ni po broju ponude |
| API2 Prijava | DELOM | Kao A07 |
| API3 Pristup svojstvima | OK | Odgovor ima zadat model, pa se nova kolona ne pojavi sama |
| API4 Potrošnja resursa | DELOM | 120 zahteva u minuti po adresi (IPv6 po mreži /64), telo do 20 MB, rok upita 5 s, do 100 redova. Brojač je u memoriji jednog procesa (8) |
| API5 Pristup funkcijama | OK | Ključ se traži po početku putanje, pa nova unutrašnja putanja ne može da ga zaboravi |
| API6 Osetljivi tokovi | DELOM | Broj klikova može da se naduva sa mnogo adresa. Jedan posetilac se po ponudi broji jednom dnevno. Broj ne utiče na redosled |
| API7 SSRF | OK | Kao A01. Javni API ne preuzima nikakvu adresu |
| API8 Podešavanja | DELOM | Kao A02 |
| API9 Popis putanja | OK | Jedna verzija; na javnom sajtu nema šeme koja nabraja `/internal/*` |
| API10 Tuđi podaci | OK | Skrepovan tekst i cena se proveravaju pri upisu. Link ponude vodi samo na domen agencije. Odgovor sajta je ograničen na 10 MB |

## 4. Šta je ispravljeno

Svaka ispravka u kodu ima test koji pada na starom kodu.

| Rupa | Posledica | Ispravka |
|---|---|---|
| `requirements.lock` sa starim paketima | Nova instalacija bi dobila 8 poznatih ranjivosti, jednu kritičnu (`certifi`) | Nove verzije `certifi`, `mako` i `pip` |
| Baze slušale na svim mrežnim adresama, a lozinke su u repou | Svako na istoj mreži je mogao da ih čita i menja | Samo `127.0.0.1` i `::1` |
| Razvojni ključevi su radili i na javnom sajtu | Svako ko vidi kod upisuje ponude | Javni API se ne pokreće bez dva različita ključa od bar 32 znaka |
| Ključ sa slovom van ASCII | Odgovor 500 umesto 401 | Poređenje bajtova |
| IPv6 adresa brojana cela | Jedan priključak ima bezbroj adresa, pa ograničenje nije važilo | Broji se mreža /64 |
| Telo zahteva bez granice | Jedan zahtev puni memoriju | 413 preko 20 MB, i kad dužina nije prijavljena |
| SSRF zaštita je propuštala `100.64.0.0/10` i IPv4 adrese upakovane u IPv6 | Put ka unutrašnjoj mreži hostinga | Dozvoljene su samo javne adrese |
| Prelom reda i kontrolni znakovi iz tuđeg teksta u logu | Lažan red u logu | Čisti se svaki zapis, i iz tuđih biblioteka |
| Web bez bezbednosnih zaglavlja | Nema druge odbrane ako XSS promakne | CSP sa `nonce` po zahtevu i ostala zaglavlja |
| Javna šema API-ja | Napadač dobija spisak unutrašnjih putanja | Nema je na javnom sajtu |

**XSS** je proveren tako što su `<script>`, `onerror` i `javascript:` upisani u svako tekstualno polje agencije koje web prikazuje: rezultati, detalji, poređenje i predlozi (`apps/web/tests/security.test.tsx`). U pravom pregledaču je i ručno ubačen `onerror` zaustavljen.

**Korisnik baze za API** (`kudaputujem_api`) nema `CREATE`, `ALTER`, `DROP` ni `TRUNCATE`, ne može da obriše ponudu ni da uključi izvor. Može da čita i upisuje ponude, jer kroz API ide i ingest. Testovi API-ja rade pod istim korisnikom, pa pravo koje zafali obara test.

**Link ponude:** dozvoljen je domen iz `source.base_url`, sa `www.` ili bez, i domeni koje vlasnik upiše u `source.link_domains`. Drugi poddomeni nisu dozvoljeni, jer napušten poddomen može neko da preuzme. Ponuda sa tuđim linkom se ne upisuje, a upozorenje stoji u logu i u odgovoru skreperu.

**Fetcher:** granica od 10 MB (`max_response_bytes`) važi za raspakovan odgovor, i za `robots.txt` i za tela preusmeravanja. Prevelika stranica se preskače i broji kao pala, pa se njene ponude ne gase. Ime se razrešava jednom i veza ide na tu adresu; sertifikat se i dalje proverava za ime. `HTTP_PROXY` iz okruženja se ne koristi, jer bi ime tada razrešavao proxy.

**Cena CSP-a:** `nonce` se menja po zahtevu, pa se i početna strana pravi pri svakom zahtevu. Ako zatreba da CDN čuva cele strane, CSP mora da pređe na heševe.

## 5. Šta ostaje

Veličina: mala je do pola dana, srednja jedan do dva dana.

| # | Stavka | Zašto | Veličina | Kada |
|---|---|---|---|---|
| 1 | Poseban korisnik baze za API, bez prava da menja šemu; migracije rade pod drugim | Rupa u API-ju tada ne može da obriše tabele | mala | **urađeno 20.12.2026** (V21) |
| 2 | Link ponude mora da bude na domenu agencije, pri upisu i u `/go` | Danas prolazi svaki `http(s)` link iz tuđeg HTML-a, pa naš sajt može da odvede na prevaru | mala do srednja | **urađeno 20.12.2026** (V22) |
| 3 | Dnevna kopija baze van servera, i **probano vraćanje** | Kopija koja nije vraćana nije kopija. Istorija cena (`price_history`, V23) ne može ponovo da se skrepuje: bez kopije je izgubljena zauvek | srednja | skripta i probano vraćanje **urađeni 20.12.2026** ([uputstvo](../KOPIJA-BAZE.md)); **pre objave** ostaju raspored i mesto van servera, uz hosting |
| 4 | Praćenje grešaka i uzbuna mejlom (Sentry ili slično), bez IP adresa | Bez toga se kvar vidi samo u logu | mala | kod je **urađen 20.12.2026** (odeljak 9); **pre objave** ostaju nalog i `SENTRY_DSN` |
| 5 | Fetcher: najveća veličina odgovora i veza baš ka proverenoj IP adresi | Ogroman odgovor puni memoriju; DNS može da se promeni između provere i veze | srednja | **urađeno 20.12.2026** |
| 6 | Dva važeća ključa u isto vreme | Zamena ključa bez prekida | mala | posle objave |
| 7 | HTTPS i tačna adresa posetioca iza proxy-ja (`FORWARDED_ALLOW_IPS` samo za naš web i proxy), `--no-server-header` | Bez toga ograničenje broji proxy kao jednog posetioca, ili veruje lažnom zaglavlju | mala | pre objave, uz hosting |
| 8 | Zajednički brojač zahteva | Tek ako API radi u više procesa | srednja | po potrebi |
| 9 | Provera Docker slika (Trivy) | Slike postoje ([SERVER.md](../SERVER.md)); prvi pregled 24.12.2026: nijedan nalaz HIGH ili CRITICAL koji ima ispravku. U `security.sh` još nije, jer traži gradnju slika | mala | pre objave |
| 10 | Prijava za admin i review, uz zapis ko je šta uradio | Danas je to komanda na računaru, bez javne adrese | srednja | pre prve admin strane |

## 6. Lista pred objavu

| Stavka | Stanje |
|---|---|
| `robots.txt` i `sitemap.xml` | DA; pre objave zadati `SITE_URL`, bez nje su svi pretraživači odbijeni |
| Naslov, opis i Open Graph | DA, po strani; slike za deljenje nema |
| Analitika tek uz pristanak | Analitike još nema; predlog je zadatak 064 |
| Praćenje grešaka | DELOM: radi kad se zada `SENTRY_DSN`; nalog još ne postoji (odeljak 9) |
| 404 i 500 bez tehničkih detalja | DA, na srpskom (`apps/web/app/not-found.tsx`, `error.tsx`, `global-error.tsx`) |
| Kopija baze sa probanim vraćanjem | DELOM: skripta radi i vraćanje je probano; ostaju raspored i mesto van servera (stavka 3) |
| Način da posetilac prijavi grešku | NE; link u podnožju kad bude kontakt mejl (odeljak 8) |
| Pristupačnost WCAG 2.1 AA | NIJE PROVERENO u celini. Pregled ide uz M6, jer se tada menjaju boje i raspored |

## 7. Alati i licence

| Provera | Alat | Dokaz da pada |
|---|---|---|
| Tajne u celoj git istoriji | Gitleaks 8.30.1 | Token koji je dodat pa obrisan je nađen |
| Ranjive zavisnosti | OSV-Scanner 2.7.0 | Stari `requirements.lock`: 8 ranjivosti |
| Python kod | Bandit 1.8.6 | Podmetnut SQL sastavljen od teksta je nađen |
| Sav kod | Semgrep kroz Docker, slika zaključana hešom | Podmetnut `shell=True` je nađen |
| Licence | `scripts/licenses.py` | Prepoznaje GPL, AGPL, SSPL i BUSL |

* Danas nijedna provera nema nalaz. Pet mesta gde Bandit sumnja na SQL je pregledano: u upit ulaze samo konstante i enum. Obeležena su sa `# nosec B608` i razlogom.
* `osv-scanner -r .` ćutke preskače `requirements.lock`, pa skripta fajl navodi izričito.
* Skriptu ništa ne pokreće samo. Pokreće se posle svake promene zavisnosti i pre objave. Verzije Gitleaks-a i OSV-Scanner-a su one koje su instalirane na računaru; skripta ih ne zaključava.
* Gitleaks se slabo održava. Rezerva je TruffleHog.
* **Licence:** nema GPL ni AGPL. Uz uslove koje ispunjavamo koriste se LGPL (`psycopg`, `libvips`), MPL (`certifi`, `pathspec`) i CC-BY (`caniuse-lite`).

## 8. Odluke vlasnika

| # | Pitanje | Odluka (ADR 0006, tačke 25 do 27) |
|---|---|---|
| 1 | Cloudflare ispred sajta, zbog masovnih zahteva? | Da, besplatan plan. Bez captcha provere za posetioce; samo kad napad traje. Plaćeni WAF tek ako se pokaže potreba. Podešava se uz hosting |
| 2 | Kako posetilac prijavljuje grešku? | Mali link „Javi grešku“ u podnožju, koji otvara mejl. Nije glavna funkcija i ništa se ne čuva u bazi. Čeka kontakt mejl |

## 9. Praćenje grešaka

API i web šalju greške u Sentry ili GlitchTip **samo kad je zadat `SENTRY_DSN`**, svaki svoj. Bez njega se ništa ne šalje. Neispravan DSN obara pokretanje, da se ne bi mislilo da slanje radi.

| | API (`error_reporting.py`) | Web (`lib/errorReporting.ts`) |
|---|---|---|
| Šta se šalje | sve što ide u log kao ERROR, pa i uzbune o izvorima | greška pri pravljenju strane, i kad API ne odgovara |
| Biblioteka | `sentry-sdk` | `@sentry/core`, bez dodataka za pregledač |

* **Događaj se sastavlja iznova od dozvoljenih polja:** vrsta i tekst greške, mesto u kodu, vreme, okruženje. Zahtev, zaglavlja, kolačići, telo i vrednosti promenljivih ne ulaze.
* **Iz teksta greške** se sklanjaju IP adrese, mejlovi i upit iz adrese, a u API-ju i naši ključevi i lozinka baze. Drugi lični podatak u tekstu greške filter ne bi prepoznao, zato poruke izuzetaka ne smeju da sadrže ono što je posetilac poslao.
* **Testovi čitaju ono što je zaista poslato** (`test_error_reporting.py`, `errorReporting.test.tsx`).
* **Greške u pregledaču posetioca se ne šalju.** Pregledač bi slao pravo tom servisu, pa bi servis video IP adresu posetioca.
* Kad se otvori nalog: u podešavanjima projekta uključiti zabranu čuvanja IP adresa, i servis upisati u politiku privatnosti.

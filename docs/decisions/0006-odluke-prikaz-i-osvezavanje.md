# Odluke vlasnika o prikazu i osvezavanju, 19. decembra 2026

Dopunjuje 0004 i 0005. Odgovori na pitanja iz `docs/design/search-v2.md`, `funkcije-v1.md` i `osvezavanje-v1.md`.

## Cena i deca

1. **Decja cena se cita od agencije.** Ponude se zbog dece ne sakrivaju i ne skracuju. Za svaku agenciju se utvrdi kako racuna i prikazuje
   decu (do 12 godina, besplatno na pomocnom lezaju, ne navodi...), a adapter to pravilo cita sa njene stranice. Prikaz uz napomenu da je
   dete racunato kao odrasli je poslednja mogucnost, samo kad agencija stvarno ne navodi nista.
2. **Cena se prikazuje i ukupno i po osobi**, i kad ima dece.
3. **Uzrast deteta vazi na dan polaska**, uz natpis koji to kaze.

## Prikaz

4. **Klik na red vodi na nasu stranicu detalja.** Dugme "Na sajt" ostaje u redu.
5. **Istekle i popunjene ponude se ne sklanjaju odmah**, nego se prikazuju oznacene. U bazi i posle toga ostaju, kao neaktivne.

   | Stanje | Kad nastaje | Koliko se prikazuje |
   |---|---|---|
   | Istekla | termin je prosao, ili je ponuda nestala sa sajta agencije | 7 dana |
   | Popunjena | agencija pise da je rasprodato ili popunjeno | 30 dana |

   Ispravka, 19.12.2026: prikazuju se **sa poslednjom cenom**, jasno oznacenom (npr. "poslednja cena pre isteka"), i stoje iza aktivnih.

6. **Poredjenje** je za najvise 4 ponude.
7. **Analitika koristi kolacice, uz pristanak.** Pre pristanka nema pracenja; potreban je baner.
8. **Sajt se objavljuje posle izgleda (M6).**

## Osvezavanje

9. **Jednom dnevno za sve izvore**, bez posebnog rasporeda za last minute. Kasnije se ucestalost racuna iz izmerene stope promene. Razlog: agencije
   uglavnom nemaju moderne sisteme, pa je jednom dnevno dovoljno.
10. **Uzbune stizu mejlom.**
11. **AI sme da vidi sacuvan HTML kad predlaze popravku adaptera**, uz sve ove ograde:
    * radi izolovano, bez pristupa bazi, tajnama i mrezi;
    * sadrzaj stranice je podatak, nikad uputstvo;
    * predlog uvek prolazi test nad fixture-om i pregled pre upotrebe.

    Time se dopunjuje pravilo 7 u `apps/scrapers/CLAUDE.md`. Izuzetak vazi samo za popravku adaptera.

## Dopuna posle lokalnog pregleda, 19.12.2026

12. **Sortiranje i filteri su na stranici rezultata**, kao dve kartice. Forma za pretragu nema izbor sortiranja, ni na pocetnoj ni iznad rezultata.
13. **Stranica detalja pocinje od vrha.** Ranije je klik na red vodio na izabrani termin, pa je strana pocinjala od sredine ili dna.
14. **Svaka ponuda ima link ka originalnom sajtu agencije**: u redu rezultata, na detaljima kod svakog termina i u poredjenju.
15. **Poredjenje cena sa drugim agencijama za isti smestaj** je deo stranice detalja. Poredi se
    izabrani termin; bez izabranog, prvi aktivan.
16. **Analitika je poseban meni u gornjoj traci**: klikovi, promene cena, cene kroz vreme i slicno. Nije na glavnom putu.
17. **Na glavnom putu od analitike ostaje samo broj klikova na ponudu**, prikazan uz ponudu.
18. **Prioritet je brzina**: pretraga bez kasnjenja, koja podnosi rast, uz male troskove novca i softvera.

## Dopuna o brzini i pretrazi, 19.12.2026

Odgovori na pitanja iz `docs/design/brzina-v1.md`, odeljak 10.

19. **Posetilac sme da vidi odgovor star do oko sat i po.** Posle svakog uspesnog kruga skrepovanja kes se brise.
20. **Pretraga bez mesta ostaje**, uz ubrzanje (uzak upit i kes). Forma ne trazi mesto.
21. **Hosting se bira kasnije.**
22. **Pretraga radi i po mestima i po nazivima hotela i smestaja.**

## Dopuna o bezbednosti i obimu, 20.12.2026

23. **Bezbednost je stalni prioritet.** Nivo je onaj koji prilici velikom javnom sajtu u Srbiji, bez nepotrebne slozenosti: OWASP Top 10 je
    pokriven, merljivo i sa testovima. Razlog: danasnji AI alati lako nalaze rupe. Stanje i plan: `docs/design/bezbednost-v1.md`.
24. **Gornja granica obima je oko 100 agencija** (od 24.12.2026. cilj je oko 50, tacka 41). Merenja i dizajn ciljaju 100. Scenario od 300 izvora ostaje samo kao rezerva i nista se ne
    pravi samo zbog njega.
25. **Ispred sajta stoji Cloudflare Free**, bez captcha provere za posetioce. Podesava se uz hosting.
26. **Mali link "Javi gresku" (mailto) u podnozju**, kad bude kontakt mejl. Nije glavna funkcija.
27. **Razvojnu bazu ponovo pravi sam vlasnik** (`docker compose up -d postgres`), da bi slusala samo na ovom racunaru.

## Dopuna o analitici i kursu, 20.12.2026

28. **Meni u gornjoj traci se zove "Cene i trendovi"** (tacka 16). Prva verzija se pravi kad bude bar 5 zivih agencija i ima:
    * cenu po odredistu i mesecu (medijana);
    * broj agencija i ponuda po odredistu, i nove ponude;
    * najklikanije ponude, tek od 10 klikova u 30 dana.

    Najjeftiniji termini ne ulaze. Oznaka "niska, uobicajena, visoka" dolazi kasnije.
29. **Grafikon cene nije na strani ponude.** Analitika je samo u meniju.
30. **Kurs je rezervni** dok pravnik ne potvrdi uslove NBS; `NBS_RATES_ENABLED` ostaje iskljuceno.

## Dopuna o valuti prikaza, 22.12.2026

31. **Cene se podrazumevano prikazuju u EUR; u podnozju svake strane bira se EUR ili RSD.** API prima `currency` (EUR ili RSD) i iznos racuna
    iz indeksa i kursa koji je u indeksu, pa se prikaz, sortiranje i filter cene slazu. Cena agencije u njenoj valuti ostaje uz preracunatu
    (`agencyTotalAmount`, `agencyCurrency`) i vidi se na detaljima. Uz cene stoji napomena o kursu: dok je NBS iskljucen (tacka 30)
    "po okvirnom kursu ... (nije dnevni kurs NBS)", bez datuma jer je to broj unet rucno, a sa NBS "po srednjem kursu Narodne banke Srbije na dan <datum>".
    Izbor se pamti u adresi (`currency=RSD`), bez kolacica i bez localStorage: strane pravi server, koji localStorage ne vidi, pa bi
    prvo stigle cene u evrima; link poslat drugome nosi i valutu. Evro se u adresi ne pise.

## Dopuna o uzrastu deteta, 22.12.2026

32. **"do N" i "2-N" znace najvise N-1**: dete koje je navrsilo N nije dete. "N-1,99" je doslovno N-1. Izuzetak je pravilo izvora u bazi, ne u
    adapteru: `source.child_age_upper` (EXCLUSIVE podrazumevano, INCLUSIVE kad izvor izricito pise da je N jos dete) i `source.child_age_on`
    (DEPARTURE podrazumevano, RETURN kad izvor racuna uzrast na dan povratka). Adapter salje napisanu granicu (`child_age_to_written`), a najveci
    uzrast racuna upis u API-ju. Uzrast iz pretrage vazi na dan polaska (tacka 3); kod RETURN izvora dete se racuna kao godinu starije, pa dete
    na granici placa kao odrasli, uz napomenu da moze napuniti godine tokom boravka. Bez novog polja u formi i bez datuma rodjenja.
    Istrazivanje cenovnika: `docs/recon/uzrast-deteta.md`.

## Odbijeno kao glavna funkcija, 21.12.2026

33. **Vlasnik je odbio kao glavne funkcije:** stranicu hotela; istoriju cena za posetioca; prijavu greske u ceni (umesto nje mali mailto
    "Javi gresku" u podnozju, kad bude kontakt mejla); stranicu "kako radimo"; posebne SEO stranice odredista; feed od agencija.
    Odluka je doneta u razgovoru sa planerom i ovde je upisana 22.12.2026 (PORUKA 076).
    Izmena 23.12.2026 (PORUKA 111): umesto stranice "kako radimo" odobrena je kratka stranica "O sajtu", bez opisa kako radimo
    (tacka 36).

## Dopuna o deci u formi, 23.12.2026

34. **Deca u formi samo brojem, bez uzrasta**, kao na sajtovima vecine agencija: brojac "Deca (do 12 godina)" i tekst da se dete od 12
    i starije unosi kao odrasli. Svako dete se racuna kao najstarije dete u opsegu, 11 godina na dan polaska, po pravilu izvora iz
    tacke 32 (kod "2-10" je to cena odraslog), bez pomeranja za dan povratka, jer uzrast nije poznat. Uz cenu stoji "Cena za decu
    racunata kao za dete od 11 godina". Nema posebnog brojaca, polja ni teksta za bebe. API zadrzava `childAges` (detalji, testovi),
    a web salje samo broj dece (`children`). Menja tacku 3 i deo tacke 32 o uzrastu iz pretrage. PORUKE 089 i 093, ZADATAK 112.

## Predlozi uz prazan rezultat, 23.12.2026

35. **Ispod "Nema ponuda za ovu pretragu." stoje predlozi sa tacnim brojem ponuda**, svaki kao link na tu pretragu (PORUKA 110,
    ZADATAK 128, nastavak 113). Svaki predlog menja samo jednu stvar i zadrzava sastav, valutu i izbor za poredjenje:
    1. Datumi, najvise jedan predlog: +/- 1 dan, a ako tu nema ponuda +/- 3 dana; uz vec ukljuceno "+/- 1 dan" odmah +/- 3. U linku
       idu obicni `dateFrom` i `dateTo`, bez `flexibleDates`. Polazak pre danas se ne nudi. Bez zadatog datuma ovog predloga nema.
    2. Najblize nadredjeno mesto u kom ima ponuda (Hanioti, pa Halkidiki, pa Grcka). Pretraga po smestaju nema ovaj predlog.
    3. Drugi prevoz, samo kad (1) i (2) nemaju nijednu ponudu: zadata vrsta prevoza daje "Bilo koji prevoz", a bez nje prevoz
       agencije daje "Samostalan prevoz" i obrnuto. Prevoz agencije vec obuhvata ponude bez prevoza, pa "Samostalan prevoz" u
       praksi ima nulu i ne prikazuje se.
    4. "Bez filtera" (cena, nocenja, usluga, vrsta prevoza odjednom), samo kad ni (3) nema nista.
    (1) i (2) se prikazuju zajedno, tim redom. Broj je `total` pretrage na koju link vodi, pa je jednak broju na toj stranici; predlog
    sa nulom se ne prikazuje. Bez ijednog predloga stoji "Probajte drugo mesto ili druge datume.".
    Tehnicki (PORUKA 103): posebna ruta `GET /api/search/suggestions`, koju web zove samo za praznu prvu stranu. Sve pretrage jednog
    zahteva dele jedan rok solvera i jedan rok upita, kao jedna pretraga. Predlog koji ne stigne ili je presirok se izostavlja, nikad
    sa pribliznim brojem, i tada se ne prelazi na (3) i (4); takav odgovor (`complete: false`) se ne kesira. Ruta je uvek u strozem
    ogranicenju (30 u minuti, kao pretraga sa decom), i bez dece i soba (PORUKA 112), i ne upisuje `search_miss`. Greska ove rute ne obara stranicu rezultata: tada stoji isti kratki tekst.

## Stranica "O sajtu", 23.12.2026

36. **Kratka stranica "O sajtu" na `/o-sajtu`, sa tekstom koji je odobrio vlasnik** (PORUKA 111, ZADATAK 129). Tekst se ne menja bez
    vlasnika. Link "O sajtu" je u meniju u zaglavlju pored "Pretraga" i u podnozju, jer je meni na telefonu sakriven; cuva izabranu
    valutu. Adresa iz User-Agent-a (`/bot`) trajno preusmerava na `/o-sajtu#agencije`; ime programa i putanja u webu i u
    `build_user_agent` su isti, sto proverava test. Kontakt adresa dolazi iz jednog podesavanja (`CONTACT_EMAIL`), bez podrazumevane
    vrednosti; dok nije zadata, stoji "Kontakt adresa još nije objavljena." i stranica je `noindex` i van mape sajta.
    Ponude agencije uklanjamo na njen zahtev, ali samo kad je potvrdjeno da pise bas ta agencija, ne na osnovu bilo cije poruke.
    Postupak za vlasnika: `docs/UKLANJANJE-AGENCIJE.md`.

## Pocetna, recenica uz rezultate i cena, 24.12.2026

37. **Odluke vlasnika od 24.12.2026** (PORUKE 122 i 123, ZADACI 137 i 138):
    * Prva kartica na pocetnoj: "Tražimo ponude umesto vas", a ispod "Vi izaberite mesto i datum, a mi vam pokažemo šta agencije nude.".
      Nigde na sajtu ne pise da su tu sve agencije, jer nisu; to proverava test.
    * Iznad rezultata, uz broj ponuda: "Prikazujemo ponude 8 agencija, od najniže cene.". Drugi deo prati izabran redosled. Broje se
      razlicite agencije cije su ponude u spisku, na svim stranama, i one sa isteklim i popunjenim ponudama na kraju spiska.
      Ne broje se agencije cije ponude nemaju cenu za trazeni sastav, jer nisu u spisku, ni agencije koje se vide samo kao prevoz uz tudju
      ponudu. Bez ijedne ponude u spisku recenice nema.
    * **Istaknuta cena sadrzi i obavezne doplate.** Menja pravilo "Doplate nisu uracunate" (search-v1, odeljak 3). Dizajn:
      `docs/design/cena-sa-doplatama-v1.md`; razlaganje i cena po nocenju su samo u detaljima, a u listi je sto manje teksta.

## Slike i mapa, 24.12.2026

38. **Slike dolaze uz novi izgled, mapa kasnije** (ZADATAK 155; ranija formulacija iz zadatka 149 je i slike ostavljala za kasnije):
    * uz novi izgled (M6) prvo idu slike mesta;
    * slike smestaja samo kad za njih postoji dozvola ili licenca; slika mesta nikad ne stoji umesto slike hotela;
    * mapa je kasnija funkcija.

    Slike sa sajtova agencija se i dalje ne preuzimaju i ne prikazuju. Predlog odakle slike smeju da dodju, kako se pregledaju i uklanjaju, i koja polja mapa trazi: `docs/design/slike-v1.md`. Pojedinosti
    tog predloga (izvori, pregled, potpis, velicine) vlasnik jos nije prihvatio.

## Prijem agencija i obim, 24.12.2026

Odluke vlasnika od 24.12.2026 (PORUKA 138, ZADACI 158 do 160):

39. **Agencija se ne iskljucuje i ne ceka zato sto ne pise pravilo za uzrast deteta.** Jos jedan izvor je vazniji od svakog detalja. Bez pravila vazi
    tacka 32, uz podsetnik u stanju izvora.
40. **Podaci drugacijeg oblika se primaju, a normalizuju kasnije.** Pre se menja baza ili pravi poseban nacin citanja za tu agenciju nego sto se ona
    odbija. Popis: `docs/design/prijem-v1.md`. Ne menja se: zabrana u `robots.txt` i uslovima, captcha, login, devet iskljucenih sajtova, i to da se
    pogresna cena ne prikazuje kao tacna.
41. **Cilj je oko 50 agencija, ne 100.** Prednost ima brzina odziva i rada sa podacima, a ne obim. Zato se pet sajtova u isto vreme ne pravi
    (ZADATAK 157 je otkazan). Merenja na 100 izvora ostaju kao gornja granica.
42. **Podaci, sacuvane strane i kasnije slike imaju jedno odredjeno mesto.** Slike se jos ne skidaju.

## Prihvaceno po predlogu

Ostali predlozi iz tabela odluka u ta tri dokumenta, medju njima:
* uvek vidljivi filteri su prevoz, usluga i cena; ostali su pod "Jos filtera";
* mesto bez ponuda se vidi u predlozima, sa oznakom "nema ponuda";
* preterano siroka pretraga trazi da se izabere odrediste ili datum, bez pribliznih cena (zamenjeno tackom 20);
* agencija koja to trazi uklanja se istog dana;
* pravne tekstove pisu pravnik i vlasnik, pre objave.

## Posledice

* Tacka 1: dok se domen i kontakt mejl ne potvrde, nove stranice se ne preuzimaju, pa pravila o deci za Sole Azur i Oktopod ne mogu da se utvrde iz
  postojecih fixture-a. U njima se deca ne pominju.
* Tacka 7: analitika sa kolacicima je prva obrada podataka o posetiocima. Zato svuda pise "bez licnih podataka osim kolacica
  analitike uz pristanak", a to je konacno kad pravnik potvrdi. On treba da
  pregleda i baner i politiku privatnosti. Alat jos nije izabran.
* Uklanjanje agencije na njen zahtev nije "nestala ponuda": sve njeno nestaje odmah, bez 7 ili 30 dana.
  Kes API-ja to postuje. Ako ispred stoji CDN, pri uklanjanju se i njegov kes rucno brise.

# Meni „Cene i trendovi“: cene, klikovi i ponude kroz vreme

Status: vlasnik je odlučio 20. decembra 2026. (odeljak 6; ADR 0006, tačke 28 i 29). Koda još nema, osim beleženja istorije cena.

Ovo je javna strana sa podacima o ponudama, u gornjoj traci i van glavnog puta ([0006](../decisions/0006-odluke-prikaz-i-osvezavanje.md), tačke 16 i 17). Nije analitika posetilaca sa kolačićima (I1 u [funkcije-v1.md](funkcije-v1.md)) i od nje ne zavisi.

**[VLASNIK]** traži odluku, **[TEH]** je tehničko. **Veličina** je broj zadataka od oko 30 minuta, gruba procena.

## 1. Ukratko

* **Pet od osam stavki može iz podataka koje već čuvamo.** Grafikon cene, oznaka „niska ili visoka“ i spisak pojeftinjenja traže istoriju cena, koja se beleži tek od 20.12.2026.
* **Istorija mora da se beleži od prvog živog kruga** (S0). To je jedini deo koji ne može da čeka, jer se propušteni dani ne mogu nadoknaditi.
* **Prva verzija, kad bude bar pet živih agencija:** cena po odredištu i mesecu, broj agencija i ponuda, nove ponude, i najklikanije ponude tek od 10 klikova. Grafikoni dolaze kad se skupi bar 30 dana, i to u meniju.
* **Ništa se ne predviđa.** Strana kaže šta je bilo, ne šta će biti i ne savetuje kada kupiti.
* **Danas bi strana bila skoro prazna:** postoje samo dva izvora i sačuvane stranice. Ima smisla tek sa živim krugovima i više agencija.

## 2. Sadržaj

| # | Stavka | Odakle podaci | Imamo li ih | Veličina | Ulazi li (odluka vlasnika) |
|---|---|---|---|---|---|
| S1 | Najjeftiniji termini po odredištu | `departure_price_index`, `departure` | da | 2 | **ne** |
| S2 | Uobičajena cena po odredištu i mesecu polaska | isto | da, trenutno stanje | 3 | da, prva verzija |
| S3 | Broj agencija i ponuda po odredištu | `offer`, `destination` | da | 1 | da, prva verzija |
| S4 | Nove ponude | `offer.first_seen_at` | da, uz pravilo iz 3.4 | 1 | da, prva verzija |
| S5 | Najklikanije ponude i odredišta, 30 dana | `offer_click` | da, kad bude poseta | 2 | prva verzija, samo ponude; prikazuje se tek od 10 klikova u 30 dana (3.5) |
| S6 | Cena termina kroz vreme, grafikon | istorija cena | **ne** | 3 | kasnije, posle 30 dana beleženja; samo u meniju, **ne na strani ponude** |
| S7 | Da li je cena niska, uobičajena ili visoka | istorija cena, ili S2 | **ne** za istoriju | 2 | kasnije, posle S6 |
| S8 | Najveća pojeftinjenja u poslednjih 7 dana | istorija cena | **ne** | 2 | kasnije, posle S6 |
| S0 | Beleženje istorije cena, bez prikaza [TEH] | upis ponude | **da** | 3 | urađeno ([istorija-cena-v1.md](istorija-cena-v1.md)) |

Uz prvu verziju ide i 2 zadatka za samu stranu, meni i keš. Ukupno za S2 do S5: oko 9 zadataka.

## 3. Pravila po stavkama

### 3.1 Koja se cena poredi

Cena aranžmana za 3 noći autobusom i za 10 noći avionom nisu isti proizvod. Zato svuda važi:

* **za 2 odrasla, po osobi i po noći**, jer se tako mogu porediti boravci različite dužine;
* **odvojeno sa prevozom i bez prevoza**. Ponude se ne mešaju u isti broj;
* prikaz u evrima, isti kurs kao u pretrazi. Promena kursa ne sme da izgleda kao promena cene;
* samo aktivne ponude uključenih izvora. Ponuda bez izračunate cene se ne računa, a broj takvih piše;
* uz svaki broj piše iz koliko je ponuda i agencija. Cena sadrži obavezne doplate koje agencija navodi, pa i to piše.

### 3.2 Uobičajena cena, a ne prosek (S2)

Zadatak traži prosečnu cenu. Predlog je **srednja vrednost po redu (medijana)**: pola ponuda je jeftinije, pola skuplje. Jedan luksuzni hotel bi prosek podigao i kad se ništa drugo nije promenilo. Uz nju stoji i raspon od najjeftinije do najskuplje ponude.

* Svaka ponuda se u mesecu broji jednom, sa najjeftinijim terminom. Inače bi hotel sa 20 termina vredeo kao 20 hotela.
* Ispod 5 ponuda od bar 2 agencije broj se ne prikazuje, nego piše „premalo ponuda“.
* Odredište obuhvata i mesta ispod sebe, kao u pretrazi: Sitonija uključuje Sarti.

### 3.3 Najjeftiniji termini (S1): ne ulazi

Odluka vlasnika; pravila ostaju samo kao zapis.

* Jedan red po ponudi, sa ukupnom cenom i linkom na stranicu ponude. Redosled je po ceni po osobi i noći.
* Bez odredišta bi spisak bio pun najkraćih i najbližih putovanja, pa se odredište prvo bira.

### 3.4 Nove ponude (S4)

* „Nova“ je ponuda prvi put viđena u poslednjih 7 dana.
* Kad se uključi nov izvor, sve njegove ponude su tog dana „nove“. Zato se prvi uspešan krug izvora ne računa.
* Ponuda koja nestane pa se vrati nije nova.

### 3.5 Najklikanije (S5)

* Broji se odlazak na sajt agencije. Isti posetilac se po ponudi broji jednom dnevno, a robot koji se predstavi se ne broji.
* Ispod 10 klikova u 30 dana stavka se ne prikazuje. Spisak napravljen od tri klika ne govori ništa.
* Broj može da se naduva. Zato klikovi ne utiču na redosled u pretrazi.
* Najklikanije agencije se ne objavljuju, jer bi to ličilo na preporuku.

### 3.6 Istorija cena (S0, S6, S8)

* **Kako je danas:** kad se cena promeni, stari redovi u `price_option` se brišu. Izračunata cena se briše pri svakoj izmeni ponude.
* **Šta se beleži:** cene termina kako ih je agencija objavila, u njenoj valuti, i vreme. Nov zapis nastaje samo kad se promene. Iz njih cena za bilo koji broj putnika može naknadno da se izračuna; iz same cene za dvoje ne može.
* **Trajanje jedne cene:** pamti se od kada do kada je važila. Dan kada krug nije uspeo ostaje praznina na grafikonu, a ne ravna linija.
* **Ispravka adaptera:** zapis nosi oznaku da se promenio naš način čitanja, a ne cena. Takva promena se ne crta kao pojeftinjenje.
* **Grafikon (S6):** stepenasta linija za poslednjih 60 dana, samo za izabrani termin. Pored njega ista tabela u tekstu, za čitače ekrana.
* **Gde stoji:** samo u meniju, ne na stranici ponude (odluka vlasnika).
* **Po smeštaju:** tek kad postoji stranica hotela (U3 u [uzori-v1.md](uzori-v1.md)), po agenciji i za isti termin.
* **Pojeftinjenja (S8):** samo kad je isti termin, ista soba i ista usluga. Popust koji agencija sama ističe nije dokaz da je cena pala.

### 3.7 Niska, uobičajena ili visoka (S7)

Dva načina, oba bez predviđanja:

| Način | Poredi se sa | Od kada može |
|---|---|---|
| a | sopstvenom cenom istog termina u poslednjih 60 dana | 30 dana posle početka beleženja |
| b | drugim aktivnim ponudama za isto odredište, mesec i prevoz | čim ima dovoljno ponuda |

Predlog je **a**. Način b bi svaki dobar hotel označio kao skup, jer kvalitet ne poredimo: zvezdice danas ne čita nijedan adapter. Tekst kaže samo činjenicu, na primer „Niža nego u 80% poslednjih 60 dana“.

## 4. Šta preuzimamo od uzora

| Uzor | Šta radi | Uzimamo | Ne uzimamo |
|---|---|---|---|
| Google Flights | istorija cene; niska, uobičajena ili visoka | S6 i S7a | |
| Kayak | trend i savet da se kupi ili sačeka | trend kroz S6 | savet, jer je to predviđanje |
| Bing | grafikon za 60 dana | dužinu od 60 dana | |

Opis uzora je iz zadatka; njihove strane ovde nisu ponovo proveravane. Jedna razlika je važna: avionska karta je ista kod svih prodavaca, a aranžman nije. Zato poredimo termin sa samim sobom.

## 5. Tehnički [TEH]

* **Strane:** `/analitika`, a izbor odredišta stoji u adresi, kao u pretrazi. Sve radi i bez JavaScript-a.
* **Brzina:** brojevi se menjaju samo posle kruga, pa se računaju jednom i čuvaju u postojećem kešu. Strana ne sme da uspori pretragu.
* **Grafikon** se crta na serveru kao SVG, bez nove biblioteke. CSP to dozvoljava.
* **Telefon:** gornja traka danas krije linkove na uskom ekranu, pa se „Cene i trendovi“ tamo ne bi videlo. Rešava se uz M6; do tada link stoji i u podnožju.
* **Lični podaci:** nema ih. Klikovi nemaju oznaku posetioca, pa baner za pristanak za ovu stranu nije potreban.
* **Rast baze:** zavisi od toga koliko se često cene menjaju, a to još nije izmereno. Meri se u prvih nekoliko nedelja, pa se odlučuje da li se stari zapisi proređuju.

## 6. Odluke i redosled

| # | Pitanje | Odluka vlasnika, 20.12.2026 |
|---|---|---|
| 1 | Koje stavke ulaze u prvu verziju? | S2, S3, S4 i S5; S1 ne ulazi |
| 2 | Kada se prikazuju klikovi (S5)? | Tek od 10 klikova u 30 dana |
| 3 | Grafikon cene na strani ponude, a ne u meniju? | **Ne**, samo u meniju |
| 4 | Oznaka „niska, uobičajena, visoka“ (S7)? | Kasnije |
| 5 | Ime menija? | „Cene i trendovi“ |

**Redosled:** S0 pre prvog živog kruga; S2 do S5 kad bude bar pet živih agencija; S6 posle 30 dana beleženja; S7 i S8 posle S6.

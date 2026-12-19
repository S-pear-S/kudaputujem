# Odluka vlasnika o prikazu rezultata, 19. decembra 2026

Dopunjuje docs/decisions/0004 (prikaz kod nas, kupovina kod agencije, kombinovanje agencija).

## Raspored

Rezultati su **lista ponuda** (opcija A): jedan red je jedna ponuda jedne agencije sa terminom,
cenom i dubinskim linkom "Na sajt". Isti hotel moze imati vise redova (po agenciji i terminu).

## Prevoz menja sta se prikazuje

U pretrazi korisnik bira nacin prevoza:

* **Prevoz od agencije.** Prikazuju se ponude u kojima agencija nudi prevoz (aranzman sa busom,
  avionom i slicno). Ako agencija nudi **samo smestaj** za trazenu destinaciju i termin, red se
  ipak prikazuje, ali uz njega stoji prevoz koji nude **druge agencije** za isti pravac i datume
  (kombinacija: smestaj jedne, prevoz druge, svaki sa svojim linkom), ili napomena da je prevoz
  samostalan ako takvog prevoza nema.
* **Samostalan prevoz.** Prikazuju se ponude bez prevoza (samo smestaj, ili aranzman sa opcijom
  sopstvenog prevoza), sa cenom bez prevoza.

## Posledice za model i pretragu

* Pretraga dobija parametar nacina prevoza (od agencije / samostalno) umesto slobodnog filtera po
  tipu prevoza; tip prevoza (bus, avion) ostaje kao dodatni filter.
* Red rezultata nosi da li je prevoz ukljucen, i za ponudu samo sa smestajem listu ponuda prevoza
  drugih agencija koje se poklapaju po pravcu (mesto polaska do destinacije) i datumima.
* Ponude koje prodaju samo prevoz (TRANSPORT) danas ne postoje ni u jednom adapteru. Dok ih nema,
  lista prevoza drugih agencija je prazna i prikazuje se napomena o samostalnom prevozu.
* Zbir kombinacije (smestaj plus prevoz) je procena za poredjenje; svaki deo se kupuje kod svoje
  agencije.

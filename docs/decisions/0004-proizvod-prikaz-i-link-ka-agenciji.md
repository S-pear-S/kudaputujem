# Odluka vlasnika o proizvodu, 18. decembra 2026

Zamenjuje "Poslovni model" iz CLAUDE.md odeljka 1 (lead forma) za sve faze do daljeg.

## Sta sajt radi

* **Pun prikaz i pretraga kod nas.** Sve ponude svih ukljucenih agencija, pretraga po
  destinaciji, datumima i sastavu putnika, poredjenje i sve funkcionalnosti pregleda su na nasem
  sajtu.
* **Zavrsetak kupovine je kod agencije.** Rezervacija, placanje i davanje licnih podataka se
  ne rade kod nas. Korisnik ide linkom na sajt agencije, na tacno onaj aranzman ili termin koji je
  izabrao (dubinski link, ne naslovna strana agencije).
* **Kombinovanje agencija.** Korisnik moze da sklopi putovanje od vise agencija, na primer
  smestaj ili aranzman od jedne, a prevoz od druge. Sve informacije i svi linkovi su kod nas;
  kod svake agencije korisnik zavrsava samo njen deo.
* **Nema lead forme do daljeg.** Lead forma se mozda uvodi tek ako projekat postane velik.
  Do tada: samo prikaz i metapretrazivac. Posledica: ne prikupljamo licne podatke korisnika (dopuna 19.12.2026:
  osim kolacica analitike uz pristanak, odluka 0006; konacno kad pravnik potvrdi) i
  ne saljemo nista agencijama (u skladu sa ciljem iz docs/STRATEGIJA-IZVORA.md).
* **User-Agent bota nosi kontakt mejl** na domenu projekta (kad domen bude registrovan). Mejl
  sluzi samo da nas agencija moze kontaktirati; mi ne pisemo agencijama.

## Posledice za plan

* `apps/web/app/api/lead/route.ts` i tabele `lead`/`lead_event` se ne razvijaju; ne brisu se.
* Dopuna: lead ruta u webu je obrisana 19.12.2026 (ZADATAK 033); tabele `lead`/`lead_event` ostaju do odluke vlasnika.
* Faza 5 iz NALOG-kudaputujem.md: lead ruta ispada, ostaje polje za destinaciju, generisani
  tipovi i ispravka API_URL.
* Model podataka mora da nosi stabilan dubinski link po ponudi i po terminu (`offer.url` i
  po potrebi link termina), jer je to jedini put do kupovine.
* Kombinovanje trazi da se PACKAGE, ACCOMMODATION i TRANSPORT ponude mogu pretrazivati i
  prikazivati odvojeno i zajedno. Tacan prikaz (rezultati, detalj, korpa kombinacije) je
  sledeca proizvodna odluka i ide vlasniku sa opcijama.

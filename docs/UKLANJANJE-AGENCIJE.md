# Uklanjanje agencije na njen zahtev

Postupak za vlasnika (ADR 0006, tacke 36 i "Posledice"). Stranica "O sajtu" kaze agencijama da pisu sa zvanicne mejl adrese
agencije, i da cemo ponude ukloniti kad potvrdimo da je zahtev zaista od agencije.

1. **Zahtev vazi samo sa adrese agencije**: sa adrese na domenu agencije (npr. `nesto@agencija.rs` za `agencija.rs`) ili sa
   adrese koja je objavljena na njenom sajtu (kontakt strana, podnozje). Zahtev sa druge adrese (npr. besplatan mejl bez
   pomena na sajtu agencije) se ne izvrsava; odgovara se da pisu sa zvanicne adrese.
2. **Posiljalac u mejlu moze da se lazira.** Zato se pre uklanjanja ne odgovara na "Odgovori", nego se pise nova poruka na tu
   zvanicnu adresu (prekucanu sa sajta agencije), sa pitanjem da li traze uklanjanje i za koje ponude ili sajt. Ceka se potvrda
   sa te adrese.
3. **Tek posle potvrde** se iskljucuje izvor te agencije:

   ```
   cd apps/api && python -m travelapi.removal <izvor>
   ```

   `<izvor>` je slug izvora iz baze (npr. `soleazur-grcka`). Program pita za potvrdu, iskljucuje izvor i upisuje verdikt uslova
   `DENY` sa danasnjim datumom. Ponude odmah nestaju iz pretrage, detalja i poredjenja, a izvor ne moze ponovo da se ukljuci bez
   novog, svesnog verdikta. Pokrece vlasnik baze.
4. Ako ispred sajta stoji CDN, njegov kes se posle toga rucno brise (ADR 0006, "Posledice").
5. Agenciji se odgovara da su ponude uklonjene. Mejl i datum potvrde cuva vlasnik, van repoa (bez licnih podataka u repou).

Agencija moze i sama da zabrani pristup programu KudaPutujemBot u fajlu `robots.txt`; skreper to postuje i bez mejla.

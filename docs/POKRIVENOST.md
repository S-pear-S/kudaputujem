# Izvestaj o pokrivenosti

Jedna komanda pokazuje sta posetilac danas moze da nadje kod nas, i sta trazi a ne nalazi. Samo cita bazu: transakcija je
`READ ONLY`, pa komanda ne moze nista da upise. Zivi sajtovi se ne diraju.

```powershell
cd D:\Kiki\kudaputujem\apps\api
..\..\.venv\Scripts\python.exe -m travelapi.coverage          # ispis za coveka
..\..\.venv\Scripts\python.exe -m travelapi.coverage --json   # isti podaci za program
```

Baza je ona iz `DATABASE_URL`; njeno ime i adresa pisu u prvom redu ispisa. Dovoljan je i korisnik `kudaputujem_api`.

| Deo | Sta znaci |
|---|---|
| Vazece ponude | ponude koje pretraga danas prikazuje kao aktivne: isti uslov u kodu (`VISIBLE` u `search/service.py`). Sam prevoz se ne broji, kao ni u pretrazi |
| Po agenciji, mestu i mesecu | ponuda sa polascima u dva meseca broji se u oba, pa zbir redova moze da bude veci od ukupnog broja |
| Smestaji kod dve ili vise agencija | samo smestaji koje je sistem spojio ili ste ih vi potvrdili (`python -m travelapi.review`) |
| Bez ijedne cene | nijedan vazeci polazak nema cenu ni za jedan broj odraslih; takva ponuda ne izlazi u rezultatima |
| Klikovi | svi klikovi na "Na sajt", po mesecu u nasem vremenu, i za ponude koje vise ne vaze |
| Pretrage bez rezultata | prvih 20 mesta po ukupnom broju; jedan posetilac se broji jednom po mestu i danu |

Pretraga moze da pokaze manje ponuda nego ovaj izvestaj, iz dva razloga: za dvoje ne prikazuje ponude bez cene za dvoje, a
smestaj bez prevoza sklanja kad ista agencija za isti termin nudi i verziju sa prevozom.

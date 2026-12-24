"""Ugovor `GET /api/search`: camelCase na žici (ADR 0002), novac kao string.

Novac je `Decimal`, koji pydantic u JSON upisuje kao string. Broj bi u pregledaču postao
float.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel
from travelcore.enums import (
    BoardType,
    ChildAgeOn,
    FxSource,
    Payable,
    SurchargeUnit,
    TransportType,
)
from travelcore.surcharges import UnknownReason

from ..config import settings
from ..pricing.display import DisplayCurrency
from ..pricing.occupancy import MAX_ADULTS, MAX_CHILDREN, MAX_ROOMS, ChildPricing


class SortBy(StrEnum):
    """Bela lista za `ORDER BY`: u SQL ide samo izraz odavde, nikad tekst iz zahteva."""

    sql: str

    PRICE = "PRICE", "total_rsd"
    DATE = "DATE", "start_date"
    NIGHTS = "NIGHTS", "nights"
    UPDATED = "UPDATED", "last_seen_at"

    def __new__(cls, value: str, sql: str) -> Self:
        member = str.__new__(cls, value)
        member._value_ = value
        member.sql = sql
        return member


class SortDirection(StrEnum):
    sql: str

    ASC = "ASC", "ASC"
    DESC = "DESC", "DESC"

    def __new__(cls, value: str, sql: str) -> Self:
        member = str.__new__(cls, value)
        member._value_ = value
        member.sql = sql
        return member


class TransportMode(StrEnum):
    """Ko organizuje prevoz (docs/decisions/0005)."""

    AGENCY = "AGENCY"  # prevoz od agencije, ili smeštaj uz prevoz druge agencije
    OWN = "OWN"  # samostalan prevoz, cena bez prevoza


#: Uzrast svakog deteta zadatog samo brojem: najstarije dete u opsegu "do 12 godina" iz forme
#: (ADR 0006 tačka 34).
ASSUMED_CHILD_AGE = 11


class PartyParams(BaseModel):
    """Sastav putnika, isti u pretrazi, na detaljima i u poređenju.

    Sa decom ili zadatim brojem soba cena se računa solverom za svaki termin
    (docs/design/search-v2.md, odeljak 4), a bez njih čita se indeks.
    """

    model_config = ConfigDict(alias_generator=to_camel, extra="forbid", frozen=True)

    adults: int = Field(default=2, ge=1, le=MAX_ADULTS)
    #: Uzrast svakog deteta na dan polaska. Torka, jer parametri čine ključ keša.
    child_ages: tuple[int, ...] = Field(default=(), max_length=MAX_CHILDREN)
    #: Broj dece bez uzrasta, kako ih zadaje forma na sajtu: svako se računa kao dete od
    #: `ASSUMED_CHILD_AGE` na dan polaska, bez pomeranja za dan povratka (ADR 0006 tačka 34).
    children: int = Field(default=0, ge=0, le=MAX_CHILDREN)
    #: Tačno toliko soba; `None` je "nije bitno".
    rooms: int | None = Field(default=None, ge=1, le=MAX_ROOMS)

    @model_validator(mode="after")
    def _possible_party(self) -> Self:
        if not all(0 <= age <= 17 for age in self.child_ages):
            raise ValueError("uzrast deteta je od 0 do 17")
        if self.children and self.child_ages:
            raise ValueError("deca se zadaju brojem (children) ili uzrastom (childAges), ne oba")
        if self.rooms is not None and self.rooms > self.adults:
            raise ValueError("svaka soba traži odraslog, pa soba ne može biti više od odraslih")
        return self

    @property
    def has_party(self) -> bool:
        """Sastav za koji indeks nema cenu: sa decom ili sa zadatim brojem soba."""
        return bool(self.ages) or self.rooms is not None

    @property
    def ages(self) -> tuple[int, ...]:
        """Uzrast svakog deteta: zadat, ili pretpostavljen kad je zadat samo broj dece."""
        return self.child_ages or (ASSUMED_CHILD_AGE,) * self.children

    @property
    def assumed_child_age(self) -> int | None:
        """Uzrast kojim je računato svako dete kad uzrast nije zadat; inače `None`."""
        return ASSUMED_CHILD_AGE if self.children else None

    @property
    def party_size(self) -> int:
        return self.adults + len(self.ages)


class SearchParams(PartyParams):
    """Nepoznat parametar je greška: cena bi bila za pogrešan sastav putnika."""

    destination_id: int | None = Field(default=None, ge=1, le=2**63 - 1)
    destination_slug: str | None = Field(default=None, pattern=r"^[a-z0-9-]+$", max_length=200)
    accommodation_id: int | None = Field(default=None, ge=1, le=2**63 - 1)
    date_from: date | None = None
    date_to: date | None = None
    #: "+/- 1 dan": polazak i dan pre `date_from` ili dan posle `date_to` (ZADATAK 113).
    flexible_dates: bool = False
    #: Valuta u kojoj su cene, granice filtera cene i napomena o kursu.
    currency: DisplayCurrency = DisplayCurrency.EUR
    transport_mode: TransportMode = TransportMode.AGENCY
    transport_type: TransportType | None = None
    board_type: BoardType | None = None
    #: Ukupna cena za sve putnike, u izabranoj valuti.
    price_min: Decimal | None = Field(default=None, ge=0, le=1_000_000, decimal_places=2)
    price_max: Decimal | None = Field(default=None, ge=0, le=1_000_000, decimal_places=2)
    nights_min: int | None = Field(default=None, ge=1, le=365)
    nights_max: int | None = Field(default=None, ge=1, le=365)
    sort_by: SortBy = SortBy.PRICE
    sort_dir: SortDirection = SortDirection.ASC
    # Gornja granica strane čuva OFFSET od prekoračenja bigint-a.
    page: int = Field(default=1, ge=1, le=1_000_000)
    page_size: int = Field(
        default=settings.search_default_page_size, ge=1, le=settings.search_max_page_size
    )

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.destination_id is not None and self.destination_slug is not None:
            raise ValueError("zadaje se destinationId ili destinationSlug, ne oba")
        if self.accommodation_id is not None and (self.destination_id or self.destination_slug):
            raise ValueError("uz accommodationId se ne zadaje mesto")
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("dateFrom je posle dateTo")
        if self.flexible_dates and self.date_from is None and self.date_to is None:
            raise ValueError("flexibleDates traži dateFrom ili dateTo")
        if _is_reversed(self.price_min, self.price_max):
            raise ValueError("priceMin je veće od priceMax")
        if _is_reversed(self.nights_min, self.nights_max):
            raise ValueError("nightsMin je veće od nightsMax")
        return self

    @property
    def departure_window(self) -> tuple[date | None, date | None]:
        """Opseg dana polaska, sa danom pre i posle kad je izabrano "+/- 1 dan". Na najmanjem i
        najvećem datumu opseg staje, jer dan pre ili posle ne postoji (ZADATAK 121)."""
        if not self.flexible_dates:
            return self.date_from, self.date_to
        day = timedelta(days=1)
        date_from, date_to = self.date_from, self.date_to
        if date_from is not None and date_from > date.min:
            date_from -= day
        if date_to is not None and date_to < date.max:
            date_to += day
        return date_from, date_to

    @property
    def has_destination(self) -> bool:
        return self.destination_id is not None or self.destination_slug is not None


def _is_reversed(low: Decimal | int | None, high: Decimal | int | None) -> bool:
    return low is not None and high is not None and low > high


class ApiOut(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class AgencyOut(ApiOut):
    name: str
    slug: str


class AccommodationOut(ApiOut):
    name: str
    stars: float | None


class DestinationOut(ApiOut):
    id: int
    name_sr: str
    slug: str
    country_code: str


class DepartureState(StrEnum):
    ACTIVE = "ACTIVE"
    SOLD_OUT = "SOLD_OUT"
    EXPIRED = "EXPIRED"  # prošao, ili ga više nema na sajtu agencije


class DepartureOut(ApiOut):
    departure_id: int
    start_date: date
    end_date: date
    nights: int
    transport_type: TransportType
    board_type: BoardType
    departure_place_raw: str | None


class RoomOut(ApiOut):
    room_code: str
    room_name: str | None = None
    count: int


class ExchangeRateOut(ApiOut):
    """Kurs evra po kom su cene preračunate, za napomenu uz cene."""

    #: Koliko dinara vredi jedan evro.
    eur_rsd: Decimal
    #: `NBS` je srednji kurs sa kursne liste, `FALLBACK` okvirni kurs iz podešavanja.
    source: FxSource
    #: Datum kursne liste; za okvirni kurs dan kad je upisan.
    published: date


class SurchargeItemOut(ApiOut):
    """Jedna obavezna doplata, za sve putnike i ceo boravak."""

    name: str
    unit: SurchargeUnit
    payable: Payable
    #: U izabranoj valuti.
    amount: Decimal
    agency_amount: Decimal
    agency_currency: str


class UnknownSurchargeOut(ApiOut):
    name: str
    reason: UnknownReason
    #: Poznat samo kad nedostaje kurs, za sve putnike i ceo boravak.
    agency_amount: Decimal | None
    agency_currency: str | None


class BasePriceOut(ApiOut):
    """Procena za poređenje, u izabranoj valuti, sa obaveznim doplatama koje agencija navodi."""

    #: Osnovna cena i poznate obavezne doplate, za sve putnike i ceo boravak. Po ovom iznosu se
    #: ređa i filtrira.
    total_amount: Decimal
    per_person_amount: Decimal
    #: Izabrana valuta.
    currency: str
    #: Ista procena, dakle sa doplatama, u valuti agencije.
    agency_total_amount: Decimal
    agency_currency: str
    adults: int
    #: Prazno kad putuju samo odrasli. Prosek po osobi deli i sa decom.
    child_ages: list[int] = []
    #: `AS_ADULT` kad je bar jedno dete računato po ceni za odraslog; `None` bez dece.
    child_pricing: ChildPricing | None = None
    #: Dan na koji agencija računa uzrast; `None` bez dece. Kod `RETURN` dete može napuniti godine
    #: tokom boravka, pa je računato kao godinu starije (ADR 0006 tačka 32).
    child_age_on: ChildAgeOn | None = None
    #: Uzrast kojim je računato svako dete kad je zadat samo broj dece (`children`), pa uzrast i
    #: dan uzrasta nisu poznati (`child_age_on` je tada `None`). `None` kad su uzrasti zadati.
    assumed_child_age: int | None = None
    #: Cena agencije bez doplata.
    base_amount: Decimal
    #: Doplate koje su u `total_amount`.
    surcharge_items: list[SurchargeItemOut]
    #: Obavezne doplate koje nisu u `total_amount`, ili nisu sigurno tačne.
    unknown_surcharges: list[UnknownSurchargeOut]
    #: Gde se šta plaća; tri iznosa uvek daju `total_amount`.
    in_advance_amount: Decimal
    on_site_amount: Decimal
    #: Agencija ne kaže gde se plaća.
    not_stated_amount: Decimal


class PriceOut(BasePriceOut):
    rooms: list[RoomOut]


class TransportOptionOut(ApiOut):
    """Prevoz druge agencije uz ponudu samo sa smeštajem. Kupuje se kod te agencije."""

    offer_id: int
    title: str
    url: str
    last_seen_at: datetime
    agency: AgencyOut
    departure: DepartureOut
    #: `None` kad nema cene za traženi broj odraslih.
    price: BasePriceOut | None


class OfferCard(ApiOut):
    offer_id: int
    title: str
    #: Za adresu stranice detalja; ponudu određuje `offer_id`.
    slug: str
    url: str
    last_seen_at: datetime
    #: Stanje prikazanog termina. Kad nije `ACTIVE`, cena je poslednja poznata.
    state: DepartureState
    agency: AgencyOut
    accommodation: AccommodationOut | None
    destination: DestinationOut | None
    departure: DepartureOut
    matching_departures: int
    price: PriceOut
    #: Odlasci na sajt agencije u poslednjih 30 dana.
    clicks: int
    #: `False` znači da cena ne sadrži prevoz.
    transport_included: bool
    #: Puni se samo u načinu AGENCY, za ponude bez uključenog prevoza.
    transport_options: list[TransportOptionOut]


class RequestedAccommodationOut(ApiOut):
    id: int
    name: str


class SearchResponse(ApiOut):
    exchange_rate: ExchangeRateOut
    #: Da li neka ponuda na sajtu ima obaveznu doplatu. Dok je `False`, cene su bez doplata.
    surcharges_in_prices: bool
    #: Traženo mesto, da forma dobije ime bez još jednog zahteva. `None` bez mesta.
    destination: DestinationOut | None
    #: Traženi smeštaj, iz istog razloga.
    accommodation: RequestedAccommodationOut | None
    #: Prvo aktivne ponude, pa istekle i popunjene.
    data: list[OfferCard]
    #: Samo aktivne ponude.
    total: int
    page: int
    page_size: int
    #: Strane broje i istekle i popunjene.
    total_pages: int
    has_next: bool
    #: Ponude koje odgovaraju filterima, ali nemaju cenu za traženi sastav putnika.
    unpriced_offers: int
    #: Istekle i popunjene ponude iza aktivnih. Ponuda sa aktivnim terminom nije među njima.
    unavailable_offers: int
    #: Različite agencije iz celog spiska, sa svih strana: i aktivne i istekle i popunjene ponude,
    #: bez ponuda koje nemaju cenu za traženi sastav (ADR 0006 tačka 37).
    agency_count: int


class SuggestionKind(StrEnum):
    """Predlog uz prazan rezultat menja tačno jednu stvar u traženoj pretrazi (ADR 0006)."""

    DATES = "DATES"  # polazak +/- 1 ili +/- 3 dana, kao obični dateFrom i dateTo
    AREA = "AREA"  # najbliže nadređeno mesto u kom ima ponuda
    TRANSPORT = "TRANSPORT"  # bilo koja vrsta prevoza, ili drugi način prevoza
    NO_FILTERS = "NO_FILTERS"  # bez filtera cene, noćenja, usluge i vrste prevoza


class SuggestionOut(ApiOut):
    kind: SuggestionKind
    #: Isto što i `total` pretrage na koju predlog vodi.
    offers: int
    #: `DATES`: novi opseg polaska; `None` kad ta granica nije bila zadata. Bez `flexibleDates`.
    date_from: date | None = None
    date_to: date | None = None
    #: `AREA`: mesto umesto traženog.
    destination: DestinationOut | None = None
    #: `TRANSPORT`: način i vrsta prevoza u predlogu; `None` vrsta je "bilo koji prevoz".
    transport_mode: TransportMode | None = None
    transport_type: TransportType | None = None


class SuggestionsResponse(ApiOut):
    #: Datumi pa mesto, a drugi prevoz i "bez filtera" samo kad pre njih nema ničeg.
    suggestions: list[SuggestionOut]
    #: `False` kad neki predlog nije stigao u rok ili je preširok, pa je izostavljen. Takav
    #: odgovor se ne čuva u kešu.
    complete: bool

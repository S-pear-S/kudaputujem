"""Ugovor `GET /api/offers/{id}` i `GET /api/compare`.

Cene po sobi i slotu su onakve kako ih piše agencija. Procena je u izabranoj valuti, uz iznos
agencije.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import Field, field_validator
from travelcore.enums import (
    BoardType,
    Payable,
    PriceSlot,
    PricingBasis,
    SurchargeKind,
    SurchargeUnit,
)

from ..pricing.display import DisplayCurrency
from ..search.models import (
    AccommodationOut,
    AgencyOut,
    ApiOut,
    BasePriceOut,
    DepartureOut,
    DepartureState,
    DestinationOut,
    ExchangeRateOut,
    PartyParams,
    PriceOut,
    TransportOptionOut,
)

_MAX_ID = 2**63 - 1

#: Koliko ponuda staje jedna pored druge (funkcije-v1, B4). Isti broj je u `lib/compare.ts`.
MAX_COMPARED = 4
_ID = "[1-9][0-9]*"
_ITEM = f"{_ID}(-{_ID})?"


class OfferParams(PartyParams):
    """Nepoznat parametar je greška, iz istog razloga kao u pretrazi. Sastav je isti kao u njoj."""

    currency: DisplayCurrency = DisplayCurrency.EUR
    #: Termin prema kome se porede druge agencije. Ako ga ponuda nema, poredi se prvi aktivan.
    departure_id: int | None = Field(default=None, ge=1, le=_MAX_ID)


class CompareParams(PartyParams):
    #: `ponuda-termin` odvojeno zarezom: `12-345,45-678`. Bez termina se uzima prvi aktivan.
    ids: str = Field(pattern=f"^{_ITEM}(,{_ITEM}){{0,{MAX_COMPARED - 1}}}$")
    currency: DisplayCurrency = DisplayCurrency.EUR

    @field_validator("ids")
    @classmethod
    def _fits_bigint(cls, value: str) -> str:
        if any(int(number) > _MAX_ID for number in value.replace("-", ",").split(",")):
            raise ValueError("broj ponude ili termina je prevelik")
        return value

    def items(self) -> list[tuple[int, int | None]]:
        pairs = (item.partition("-") for item in self.ids.split(","))
        return [(int(offer), int(term) if term else None) for offer, _, term in pairs]


class OfferState(StrEnum):
    """Termine sa cenom nose `ACTIVE`, `SOLD_OUT` i `EXPIRED`. Ostala dva nemaju ni jedan."""

    ACTIVE = "ACTIVE"
    SOLD_OUT = "SOLD_OUT"
    EXPIRED = "EXPIRED"
    GONE = "GONE"  # rok za prikaz je istekao
    STALE = "STALE"  # nismo je skoro videli, a ne znamo da je nestala


class RoomPriceOut(ApiOut):
    room_code: str
    room_name: str | None
    capacity_adults: int
    capacity_extra: int
    slot: PriceSlot
    pricing_basis: PricingBasis
    #: `None` kad važi usluga termina.
    board_type: BoardType | None
    child_age_from: int | None
    child_age_to: int | None
    amount: Decimal
    currency: str
    #: Cena pre popusta, samo kad je agencija ističe.
    original_amount: Decimal | None
    discount_label: str | None
    min_stay_nights: int | None
    #: Koliko osoba se najmanje naplaćuje kad soba nije puna.
    min_paying: int | None
    notes: str | None


class SurchargeOut(ApiOut):
    name: str
    kind: SurchargeKind
    unit: SurchargeUnit
    #: `None` kad agencija ne navodi iznos. Nije isto što i nula.
    amount: Decimal | None
    currency: str | None
    payable: Payable


class ComparedDepartureOut(DepartureOut):
    state: DepartureState
    transport_included: bool
    #: Ista cena kao u pretrazi. `None` kad se za traženi broj odraslih ne može izračunati.
    estimate: PriceOut | None
    surcharges: list[SurchargeOut]


class OfferDepartureOut(ComparedDepartureOut):
    prices: list[RoomPriceOut]
    #: `estimate.total_amount` podeljen brojem noćenja, na dve decimale. `None` bez cene ili kad
    #: broj noćenja nije veći od nule.
    per_night_amount: Decimal | None
    #: Prevoz drugih agencija uz aktivan termin bez prevoza, po pravilu iz pretrage
    #: (search-v1, odeljak 8). Inače prazno.
    transport_options: list[TransportOptionOut]


class OtherOfferOut(ApiOut):
    """Ponuda druge agencije za isti smeštaj, sa terminom najbližim poređenom."""

    offer_id: int
    title: str
    slug: str
    url: str
    last_seen_at: datetime
    agency: AgencyOut
    departure: DepartureOut
    transport_included: bool
    #: `None` kad nema cene za traženi broj odraslih.
    price: BasePriceOut | None
    #: Koliko je skuplja (ili jeftinija, sa minusom) od poređenog termina, u izabranoj valuti.
    #: `None` kad nema šta da se poredi: nema cene, agencije pišu u različitim valutama, ili
    #: poređeni termin više ne važi.
    price_difference: Decimal | None


class SameAccommodationOut(ApiOut):
    #: Termin ove ponude sa kojim se poredi: prvi aktivan, ili prvi prikazan.
    departure_id: int
    #: Prvo isti termin, pa sve dalji; uz isti razmak jeftinija je prva. Bez cene su na kraju.
    offers: list[OtherOfferOut]


class OfferSummaryOut(ApiOut):
    """Zajedničko za detalje i poređenje."""

    offer_id: int
    title: str
    slug: str
    url: str
    last_seen_at: datetime
    state: OfferState
    agency: AgencyOut
    accommodation: AccommodationOut | None
    destination: DestinationOut | None
    #: Doplate koje važe za sve termine.
    surcharges: list[SurchargeOut]


class OfferDetail(OfferSummaryOut):
    exchange_rate: ExchangeRateOut
    #: Kao u pretrazi (`SearchResponse`).
    surcharges_in_prices: bool
    #: Odlasci na sajt agencije u poslednjih 30 dana.
    clicks: int
    description: str | None
    highlights: list[str]
    #: Prazno znači da agencija ne navodi, ne da nešto nije uključeno.
    included: list[str]
    not_included: list[str]
    #: Aktivni termini su prvi. Termin kome je istekao rok za prikaz ne izlazi.
    departures: list[OfferDepartureOut]
    #: `None` kad ponuda nema smeštaj ili nijedan prikazan termin.
    same_accommodation: SameAccommodationOut | None
    #: Solver nije stigao sve termine u roku (sa decom ili brojem soba): neki termini, i ponude
    #: drugih agencija, nemaju procenu iako bi je možda imali (ZADATAK 107).
    estimates_incomplete: bool


class ComparedOfferOut(OfferSummaryOut):
    #: `None` kad traženog termina više nema. Ne zamenjuje se drugim, jer bi to bila druga cena.
    departure: ComparedDepartureOut | None


class ComparedItemOut(ApiOut):
    """`offer_id` i `departure_id` su oni iz zahteva."""

    offer_id: int
    departure_id: int | None
    #: `None` kad ponude nema, ili je izvor isključen.
    offer: ComparedOfferOut | None


class CompareResponse(ApiOut):
    exchange_rate: ExchangeRateOut
    surcharges_in_prices: bool
    #: Istim redom kao u zahtevu.
    data: list[ComparedItemOut]
    #: Kao `OfferDetail.estimates_incomplete`.
    estimates_incomplete: bool

"""Kanonske šifre. Jedini izvor istine (ADR 0001) — i API i skreperi zavise od ovog paketa.

Ako se ovde nešto doda, dodaje se i u CHECK ograničenja SQL migracije. Zato su
vrednosti stringovi, ne brojevi.
"""

from __future__ import annotations

import sys

if sys.version_info >= (3, 11):
    from enum import StrEnum
else:
    from enum import Enum

    class StrEnum(str, Enum):  # type: ignore[no-redef]
        pass


class ProductKind(StrEnum):
    PACKAGE = "PACKAGE"            # aranžman: smeštaj + prevoz (ili smeštaj sa opcijom sopstvenog)
    TRANSPORT = "TRANSPORT"        # samo prevoz
    ACCOMMODATION = "ACCOMMODATION"  # samo smeštaj


class TransportType(StrEnum):
    BUS = "BUS"
    PLANE = "PLANE"
    TRAIN = "TRAIN"
    FERRY = "FERRY"
    MINIVAN = "MINIVAN"
    OWN = "OWN"                    # sopstveni prevoz
    NONE = "NONE"


class BoardType(StrEnum):
    RO = "RO"      # najam / bez ishrane / samo smeštaj
    BB = "BB"      # noćenje sa doručkom
    HB = "HB"      # polupansion
    FB = "FB"      # pun pansion
    AI = "AI"      # all inclusive
    UAI = "UAI"    # ultra all inclusive
    NONE = "NONE"


class PricingBasis(StrEnum):
    PER_PERSON_PER_STAY = "PER_PERSON_PER_STAY"
    PER_PERSON_PER_NIGHT = "PER_PERSON_PER_NIGHT"
    PER_UNIT_PER_STAY = "PER_UNIT_PER_STAY"
    PER_UNIT_PER_NIGHT = "PER_UNIT_PER_NIGHT"

    @property
    def per_night(self) -> bool:
        """Cena važi za jednu noć, ne za ceo boravak."""
        return self in (PricingBasis.PER_PERSON_PER_NIGHT, PricingBasis.PER_UNIT_PER_NIGHT)

    @property
    def per_unit(self) -> bool:
        """Cena važi za celu jedinicu, ne po osobi."""
        return self in (PricingBasis.PER_UNIT_PER_STAY, PricingBasis.PER_UNIT_PER_NIGHT)


class PriceSlot(StrEnum):
    ADULT = "ADULT"
    CHILD = "CHILD"
    INFANT = "INFANT"
    EXTRA_BED = "EXTRA_BED"
    UNIT = "UNIT"                        # cela jedinica (apartman, studio)
    SINGLE_SUPPLEMENT = "SINGLE_SUPPLEMENT"


class ChildAgeUpper(StrEnum):
    """Kako izvor čita napisanu gornju granicu uzrasta "do N" i "2-N" (`source.child_age_upper`,
    CHECK u V27; ADR 0006 tačka 32)."""

    EXCLUSIVE = "EXCLUSIVE"  # dete koje je navršilo N nije dete: najviše N-1; podrazumevano
    INCLUSIVE = "INCLUSIVE"  # izvor izričito piše da je N još dete


class ChildAgeOn(StrEnum):
    """Na koji dan izvor računa uzrast deteta (`source.child_age_on`, CHECK u V27)."""

    DEPARTURE = "DEPARTURE"  # dan polaska; podrazumevano
    RETURN = "RETURN"        # dan povratka: dete može napuniti godine tokom boravka


class ChildAgeVerdict(StrEnum):
    """Da li izvor navodi pravilo za uzrast deteta (`source.child_age_verdict`, CHECK u V35)."""

    UNKNOWN = "UNKNOWN"        # nije gledano; podrazumevano, izvor ne može da se uključi
    STATED = "STATED"          # prepisano u `child_age_upper` i `child_age_on`
    NOT_STATED = "NOT_STATED"  # sajt ne navodi: ostaju podrazumevane vrednosti


class SurchargeCode(StrEnum):
    TOURIST_TAX = "TOURIST_TAX"          # boravišna taksa
    INSURANCE = "INSURANCE"              # putno osiguranje
    TRANSPORT = "TRANSPORT"              # doplata za prevoz
    FUEL = "FUEL"
    LOCAL_FEE = "LOCAL_FEE"              # taksa koja se plaća na licu mesta
    RESERVATION_FEE = "RESERVATION_FEE"
    OTHER = "OTHER"


class SurchargeKind(StrEnum):
    MANDATORY = "MANDATORY"
    OPTIONAL = "OPTIONAL"


class SurchargeUnit(StrEnum):
    PER_PERSON = "PER_PERSON"
    PER_PERSON_PER_NIGHT = "PER_PERSON_PER_NIGHT"
    PER_UNIT = "PER_UNIT"
    PER_UNIT_PER_NIGHT = "PER_UNIT_PER_NIGHT"
    PER_BOOKING = "PER_BOOKING"


class Payable(StrEnum):
    IN_ADVANCE = "IN_ADVANCE"
    ON_SITE = "ON_SITE"
    #: Izvor ne kaže gde se plaća. Adapter ne sme da pogađa.
    NOT_STATED = "NOT_STATED"


class FxSource(StrEnum):
    """Odakle je kurs u `departure_price_index.fx_source` (CHECK u V17)."""

    NBS = "NBS"            # kursna lista iz tabele `exchange_rate`
    FALLBACK = "FALLBACK"  # rezervni kurs iz podešavanja
    NONE = "NONE"          # cena je već u dinarima

class AccommodationKind(StrEnum):
    HOTEL = "HOTEL"
    APARTMENT = "APARTMENT"
    VILLA = "VILLA"
    HOSTEL = "HOSTEL"
    RESORT = "RESORT"
    ROOM = "ROOM"
    CAMP = "CAMP"
    OTHER = "OTHER"


class CrawlStatus(StrEnum):
    RUNNING = "RUNNING"
    OK = "OK"
    SUSPECT = "SUSPECT"      # sumnjivo malo rezultata; ingest se odbija
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class SourceHealth(StrEnum):
    OK = "OK"
    DEGRADED = "DEGRADED"
    FAILING = "FAILING"
    DISABLED = "DISABLED"
    UNKNOWN = "UNKNOWN"


class AliasStatus(StrEnum):
    CONFIRMED = "CONFIRMED"
    PENDING = "PENDING"
    REJECTED = "REJECTED"


class RobotsVerdict(StrEnum):
    """Ishod provere `robots.txt` za jedan izvor.

    Dve dozvole su namerno razdvojene, jer su **dva različita dokazna položaja**:
    sajt koji nas izričito pušta nije isto što i sajt koji nije rekao ništa. Ako se
    ikad donese odluka „uzimamo samo izvore koji izričito dozvoljavaju", sa ovom
    razlikom je to jedan upit, a bez nje je ponovno dohvatanje svih izvora.

    Dozvola po `robots.txt`-u **nije** uključenje izvora — uslovi korišćenja su
    druga, pravno teža provera (`tos_verdict`), i obe moraju biti razrešene pre
    nego što izvor počne da radi.

    Kolona je `source.robots_verdict`, sa CHECK ograničenjem iz migracije V5 (§8
    pravilo 1: enum i CHECK se menjaju zajedno).
    """

    # nije proveravano; podrazumevano
    UNKNOWN = "UNKNOWN"
    # robots.txt postoji i pušta NAŠ user agent na tu putanju
    ALLOW_EXPLICIT = "ALLOW_EXPLICIT"
    # robots.txt ne postoji (404) — dozvoljeno po RFC 9309, bez izražene želje
    ALLOW_NO_ROBOTS = "ALLOW_NO_ROBOTS"
    # zabranjuje, ili 5xx / timeout / mrežna greška
    DENY = "DENY"

    @property
    def allows_fetch(self) -> bool:
        """Da li se sa ovim ishodom sme poslati zahtev.

        `UNKNOWN` ne dozvoljava: odsustvo provere nije dokaz da smemo.
        """
        return self in (RobotsVerdict.ALLOW_EXPLICIT, RobotsVerdict.ALLOW_NO_ROBOTS)


class TosVerdict(StrEnum):
    """Ishod čitanja uslova korišćenja sajta (`source.tos_verdict`, CHECK u V5)."""

    UNKNOWN = "UNKNOWN"                              # nije čitano; podrazumevano
    ALLOW = "ALLOW"
    ALLOW_WITH_CONDITIONS = "ALLOW_WITH_CONDITIONS"  # uslovi su u `source.tos_rights`
    DENY = "DENY"


class AcquisitionMode(StrEnum):
    """Način pribavljanja ponuda (`source.acquisition_mode`, CHECK u V5)."""

    FEED = "FEED"            # agencija sama objavljuje fajl ili API; robots verdikt se ne traži
    HTML = "HTML"
    BROWSER = "BROWSER"
    SUBMITTED = "SUBMITTED"  # agencija sama unosi ponude

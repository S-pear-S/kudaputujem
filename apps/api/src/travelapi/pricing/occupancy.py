"""Raspoređuje putnike po sobama tako da ukupna cena bude najmanja.

Ponašanje je utvrđeno testovima (`tests/test_occupancy.py`), uključujući poznate zamke —
vidi napomenu uz `key` u `_best` niže.
Ne "popravljaj" ništa ovde bez razgovora (CLAUDE.md pravilo 9).

Ovo je centralni algoritam domena. Agencija ne objavljuje "cenu za 4 osobe" nego
cenu po rasporedu (`1/2`, `1/2+1`, `1/4`, `A2/4`), pa se ukupna cena za konkretnu
grupu putnika mora izračunati.

## Pravila koja primenjujemo (i zašto)

1. **Soba mora imati bar jednu odraslu osobu.** Deca ne mogu sama u sobi.
2. **Hotelska cena po osobi važi kad je soba popunjena do osnovnog kapaciteta.**
   `1/2` po 349 EUR znači "349 po osobi kad su dvoje u sobi". Jedan gost u dvokrevetnoj
   je moguć samo ako agencija objavi doplatu za jednokrevetnu (`SINGLE_SUPPLEMENT`).
3. **Dečja cena važi za POMOĆNI ležaj.** Srpski cenovnici pišu "1/2+1 dete 2-11: 199",
   što se odnosi na treći ležaj. Dete u osnovnom ležaju plaća kao odrasla osoba.
   Ovo je namerno konzervativno: radije precenimo nego da prikažemo nižu cenu od stvarne.
4. **Na pomoćne ležaje prvo idu deca, i to ona koja tamo plaćaju najmanje.** Dete bez svoje cene
   plaća pomoćni ležaj po njegovoj ceni.
5. **Apartmani (`UNIT`) se plaćaju celi**, bez obzira na broj gostiju, do kapaciteta.
6. **Kad agencija navodi najmanji broj plativih osoba (`min_paying`)**, a u sobi je manje
   gostiju, razlika se doplaćuje po ceni odraslog.
7. **Beba sa objavljenom cenom (`INFANT`) ne zauzima ležaj**, ni plativo mesto. Najviše jedna
   po sobi, jer agencije retko kažu za više; sledeća beba se računa kao dete.

8. **Doplata po sobi menja izbor soba** (`room_surcharge`, docs/design/cena-sa-doplatama-v1.md):
   dve jeftinije sobe sa dve takse mogu biti skuplje od jednog apartmana. Bira se po zbiru, a
   `Solution.total` je i dalje cena agencije, bez doplate.

`Solution.child_pricing` kaže da li je cena za svu decu od agencije ili je neko dete računato kao
odrasli (`docs/design/search-v2.md`, 5.2).

## Šta NE znamo

Ne znamo koliko jedinica svakog tipa je slobodno. Pretpostavljamo da ih ima dovoljno.
Zato je rezultat **procena za poređenje**, a ne rezervacija — agencija potvrđuje cenu.
Frontend to mora jasno da kaže.

## Složenost

Stanje je (preostali odrasli, preostala deca po uzrasnim klasama, iskorišćene sobe).
Uz gornje granice (8 odraslih, 4 deteta, 6 soba) prostor stanja je mali i memoizacija
ga rešava u mikrosekundama. Zato se ovo sme zvati za stranicu rezultata, ali NE za
filtriranje miliona redova — za to postoji `departure_price_index`.
"""

from __future__ import annotations

import functools
import itertools
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from travelcore.enums import PriceSlot, PricingBasis

MAX_ADULTS = 8
MAX_CHILDREN = 4
MAX_ROOMS = 6

# Sentinela, NE None/math.inf. Poredi se sa >= i sabira sa drugim troškovima
# (vidi _best) — inf bi se ponašao isto u poređenju, ali None bi pukao, a
# proizvoljno velik Decimal drži istu aritmetiku.
_UNSOLVABLE = Decimal("999999999")

_CENTS = Decimal("0.01")
_NOTHING = Decimal(0)


# --------------------------------------------------------------------------- ulaz


@dataclass(frozen=True)
class PriceOption:
    """Jedan red iz `price_option`."""

    room_code: str
    capacity_adults: int
    capacity_extra: int
    slot: PriceSlot
    pricing_basis: PricingBasis
    amount: Decimal
    currency: str
    room_name: str | None = None
    child_age_from: int | None = None
    child_age_to: int | None = None
    #: Iz baze uvek stiže. `None` znači da se računa iz ležajeva (vidi `_capacity_total`).
    capacity_total: int | None = None
    #: Koliko osoba se najmanje naplaćuje; `None` kad agencija to ne navodi.
    min_paying: int | None = None


@dataclass(frozen=True)
class Party:
    adults: int
    #: Prima bilo koji Sequence (npr. obična list) radi udobnosti pozivaoca,
    #: ali se u __post_init__ zamrzava u tuple — pozivalac ne može da izmeni
    #: sastav grupe posle konstrukcije.
    child_ages: Sequence[int] = ()
    #: Ako je zadat, rešenje mora imati tačno toliko soba. `None` = optimizuj.
    rooms: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "child_ages", tuple(self.child_ages))
        if not 1 <= self.adults <= MAX_ADULTS:
            raise ValueError(f"broj odraslih mora biti 1..{MAX_ADULTS}")
        if len(self.child_ages) > MAX_CHILDREN:
            raise ValueError(f"najviše {MAX_CHILDREN} dece")
        if not all(0 <= age <= 17 for age in self.child_ages):
            raise ValueError("uzrast deteta mora biti 0..17")
        if self.rooms is not None and not 1 <= self.rooms <= MAX_ROOMS:
            raise ValueError(f"broj soba mora biti 1..{MAX_ROOMS}")

    @property
    def size(self) -> int:
        return self.adults + len(self.child_ages)


# --------------------------------------------------------------------------- izlaz


class ChildPricing(StrEnum):
    PRICE_LIST = "PRICE_LIST"  # cena za svu decu je od agencije
    AS_ADULT = "AS_ADULT"  # bar jedno dete je računato kao odrasli

@dataclass(frozen=True)
class RoomAssignment:
    room_code: str
    room_name: str | None
    adults: int
    child_ages: tuple[int, ...]
    amount: Decimal
    #: Bar jedno dete u sobi plaća cenu za odraslog, a agencija to nije rekla.
    child_as_adult: bool = False


@dataclass(frozen=True)
class Solution:
    total: Decimal
    currency: str
    rooms: list[RoomAssignment]

    @property
    def room_count(self) -> int:
        return len(self.rooms)

    @property
    def child_pricing(self) -> ChildPricing | None:
        """`None` kad nema dece."""
        if not any(room.child_ages for room in self.rooms):
            return None
        if any(room.child_as_adult for room in self.rooms):
            return ChildPricing.AS_ADULT
        return ChildPricing.PRICE_LIST

    def per_person(self, party_size: int) -> Decimal:
        if party_size <= 0:
            return Decimal("0")
        return (self.total / Decimal(party_size)).quantize(_CENTS, rounding=ROUND_HALF_UP)


# --------------------------------------------------------------------------- javni API


class OccupancySolver:
    def solve(
        self,
        options: list[PriceOption],
        party: Party,
        nights: int,
        room_surcharge: Decimal = _NOTHING,
    ) -> Solution | None:
        """
        Args:
            options: sve cene jednog termina
            party: ko putuje
            nights: broj noćenja (potrebno za cene po noći)
            room_surcharge: obavezne doplate za jednu sobu i ceo boravak, u valuti cena

        Returns:
            Najjeftiniji raspored, ili `None` ako grupa ne može da se smesti.
        """
        if room_surcharge < 0:
            raise ValueError("doplata ne može biti negativna")
        if not options:
            return None
        currency = options[0].currency
        if any(o.currency != currency for o in options):
            # Mešane valute u jednom terminu su greška u podacima; ne pogađamo kurs ovde.
            return None

        room_types = _build_room_types(options)
        if not room_types:
            return None

        age_classes = sorted(set(party.child_ages))
        initial_counts = tuple(party.child_ages.count(cls) for cls in age_classes)

        best = _make_best(
            room_types=room_types,
            age_classes=age_classes,
            nights=nights,
            required_rooms=party.rooms,
            room_surcharge=room_surcharge,
        )
        result = best(party.adults, initial_counts, 0)

        if result.cost >= _UNSOLVABLE:
            return None
        return Solution(
            # quantize, ne normalize — normalize bi za 600 dao 6E+2 u JSON-u.
            total=(result.cost - room_surcharge * len(result.rooms)).quantize(
                _CENTS, rounding=ROUND_HALF_UP
            ),
            currency=currency,
            rooms=result.rooms,
        )

    def minimum_for_adults(
        self,
        options: list[PriceOption],
        adults: int,
        nights: int,
        room_surcharge: Decimal = _NOTHING,
    ) -> Solution | None:
        """Minimalna cena za N odraslih bez dece.

        Koristi je job koji puni `departure_price_index`, pa mora biti jeftino
        za poziv u petlji.
        """
        try:
            party = Party(adults=adults)
        except ValueError:
            return None
        return self.solve(options, party, nights, room_surcharge)


# --------------------------------------------------------------------------- interno


@dataclass(frozen=True)
class _ChildBracket:
    age_from: int
    age_to: int
    amount: Decimal


@dataclass(frozen=True)
class _RoomType:
    code: str
    name: str | None
    capacity_adults: int
    capacity_total: int
    min_paying: int
    adult_price: Decimal | None
    extra_bed_price: Decimal | None
    single_supplement: Decimal | None
    unit_price: Decimal | None
    unit_per_night: bool
    person_per_night: bool
    child_brackets: tuple[_ChildBracket, ...]
    infant_brackets: tuple[_ChildBracket, ...]

    @property
    def capacity_extra(self) -> int:
        return self.capacity_total - self.capacity_adults

    def child_price(self, age: int) -> Decimal | None:
        return _bracket_price(self.child_brackets, age)

    def infant_price(self, age: int) -> Decimal | None:
        return _bracket_price(self.infant_brackets, age)


def _bracket_price(brackets: tuple[_ChildBracket, ...], age: int) -> Decimal | None:
    return min((b.amount for b in brackets if b.age_from <= age <= b.age_to), default=None)


@dataclass(frozen=True)
class _RoomCost:
    amount: Decimal
    child_as_adult: bool


@dataclass(frozen=True)
class _Result:
    cost: Decimal
    rooms: list[RoomAssignment]


def _capacity_total(group: list[PriceOption], capacity_adults: int) -> int:
    """Najveći navedeni kapacitet sobe. Kad ga nijedan red ne navodi, računa se kao
    najviše osnovnih plus najviše pomoćnih ležajeva preko svih redova."""
    stated = [o.capacity_total for o in group if o.capacity_total is not None]
    if stated:
        return max(*stated, capacity_adults)
    return capacity_adults + max(max(o.capacity_extra for o in group), 0)


def _brackets(
    group: list[PriceOption], slot: PriceSlot, default_to: int
) -> tuple[_ChildBracket, ...]:
    return tuple(
        _ChildBracket(
            age_from=o.child_age_from if o.child_age_from is not None else 0,
            age_to=o.child_age_to if o.child_age_to is not None else default_to,
            amount=o.amount,
        )
        for o in group
        if o.slot == slot
    )


def _build_room_types(options: list[PriceOption]) -> list[_RoomType]:
    groups: dict[str, list[PriceOption]] = {}
    for option in options:
        groups.setdefault(option.room_code, []).append(option)

    room_types: list[_RoomType] = []
    for code, group in groups.items():
        capacity_adults = max(max(o.capacity_adults for o in group), 1)
        name = next((o.room_name for o in group if o.room_name is not None), None)
        room_types.append(
            _RoomType(
                code=code,
                name=name,
                capacity_adults=capacity_adults,
                capacity_total=_capacity_total(group, capacity_adults),
                min_paying=max(o.min_paying or 0 for o in group),
                adult_price=min(
                    (o.amount for o in group if o.slot == PriceSlot.ADULT), default=None
                ),
                extra_bed_price=min(
                    (o.amount for o in group if o.slot == PriceSlot.EXTRA_BED), default=None
                ),
                single_supplement=min(
                    (o.amount for o in group if o.slot == PriceSlot.SINGLE_SUPPLEMENT),
                    default=None,
                ),
                unit_price=min(
                    (o.amount for o in group if o.slot == PriceSlot.UNIT), default=None
                ),
                unit_per_night=any(
                    o.slot == PriceSlot.UNIT and o.pricing_basis.per_night for o in group
                ),
                person_per_night=any(
                    o.slot != PriceSlot.UNIT and o.pricing_basis.per_night for o in group
                ),
                child_brackets=_brackets(group, PriceSlot.CHILD, default_to=11),
                infant_brackets=_brackets(group, PriceSlot.INFANT, default_to=1),
            )
        )
    return room_types


def _room_cost(
    room_type: _RoomType, adults: int, child_ages: list[int], nights: int
) -> _RoomCost | None:
    """Cena smeštanja tačno ovih ljudi u jednu sobu datog tipa, ili `None` ako ne može."""
    best = _beds_cost(room_type, adults, child_ages, nights)
    # pravilo 7: beba može i bez ležaja, ako je tako jeftinije ili drugačije ne staje
    for age in set(child_ages):
        infant_price = room_type.infant_price(age)
        if infant_price is None:
            continue
        others = list(child_ages)
        others.remove(age)
        rest = _beds_cost(room_type, adults, others, nights)
        if rest is None:
            continue
        if room_type.person_per_night:
            infant_price *= Decimal(nights)
        amount = rest.amount + infant_price
        if best is None or amount < best.amount:
            best = _RoomCost(amount, rest.child_as_adult)
    return best


def _beds_cost(
    room_type: _RoomType, adults: int, child_ages: list[int], nights: int
) -> _RoomCost | None:
    """Cena kad svako od ovih ljudi ima svoj ležaj."""
    occupants = adults + len(child_ages)
    if adults < 1:  # pravilo 1
        return None
    if occupants > room_type.capacity_total:
        return None

    if room_type.unit_price is not None:  # pravilo 5
        if room_type.unit_per_night:
            return _RoomCost(room_type.unit_price * Decimal(nights), child_as_adult=False)
        return _RoomCost(room_type.unit_price, child_as_adult=False)

    adult_price = room_type.adult_price
    if adult_price is None:
        return None

    # pravilo 2
    single_occupancy_allowed = occupants == 1 and room_type.single_supplement is not None
    if occupants < room_type.capacity_adults and not single_occupancy_allowed:
        return None

    extra_slots = max(occupants - room_type.capacity_adults, 0)
    if extra_slots > room_type.capacity_extra:
        return None

    extra_bed_price = (
        room_type.extra_bed_price if room_type.extra_bed_price is not None else adult_price
    )

    def price_on_extra(age: int) -> Decimal:
        price = room_type.child_price(age)
        return price if price is not None else extra_bed_price

    # pravilo 4: bira se po istoj ceni po kojoj se i naplaćuje
    ranked = sorted(child_ages, key=price_on_extra)
    children_on_extra = ranked[: min(len(ranked), extra_slots)]
    children_in_base = ranked[len(children_on_extra) :]

    adults_on_extra = extra_slots - len(children_on_extra)
    adults_in_base = adults - adults_on_extra
    if adults_in_base < 0:
        return None

    cost = adult_price * adults_in_base + extra_bed_price * adults_on_extra

    cost += sum((price_on_extra(age) for age in children_on_extra), Decimal(0))
    # pravilo 3: dete u osnovnom ležaju plaća kao odrasla osoba
    cost += adult_price * len(children_in_base)

    if occupants == 1 and room_type.capacity_adults >= 2:
        if room_type.single_supplement is None:
            return None
        cost += room_type.single_supplement

    # pravilo 6
    cost += adult_price * max(room_type.min_paying - occupants, 0)

    if room_type.person_per_night:
        cost *= Decimal(nights)

    # Cena deteta jednaka ceni odraslog znači da je agencija rekla da deca plaćaju isto.
    child_as_adult = any(room_type.child_price(age) is None for age in children_on_extra) or any(
        room_type.child_price(age) != adult_price for age in children_in_base
    )
    return _RoomCost(cost, child_as_adult)


@functools.cache
def _child_combinations(
    counts: tuple[int, ...], free_slots: int
) -> tuple[tuple[int, ...], ...]:
    """Sve kombinacije broja dece po uzrasnoj klasi koje staju u `free_slots`.

    Bio je rekurzivni generator (`yield from` ugnježdeno po uzrasnoj klasi) —
    237.182 rekurzivna poziva za samo 37.902 vrhova poziva u profajleru (poruka
    12), čist CPython generator/poziv-overhead, ne aritmetika. `counts` ima
    najviše `MAX_CHILDREN` (4) elemenata koji ukupno saberu najviše 4, pa je
    `itertools.product` nad malim opsezima jeftinije od ručne rekurzije, i
    rezultat zavisi SAMO od (counts, free_slots) — vredi keširati preko poziva
    `solve()`, ne samo unutar jednog (poruka 14, izmena 2). Isti skup i isti
    redosled kombinacija kao stara rekurzija: „poslednja klasa se menja
    najbrže" važi i za ugnježdene petlje i za `itertools.product`, a naknadno
    filtriranje po ukupnom zbiru ne remeti redosled preostalih.
    """
    if free_slots < 0:
        return ()
    ranges = [range(count + 1) for count in counts]
    return tuple(combo for combo in itertools.product(*ranges) if sum(combo) <= free_slots)


def _make_best(
    room_types: list[_RoomType],
    age_classes: list[int],
    nights: int,
    required_rooms: int | None,
    room_surcharge: Decimal,
) -> Callable[[int, tuple[int, ...], int], _Result]:
    """Pravi rekurzivno zatvorenje za jedan `solve()` poziv.

    `room_types`/`age_classes`/`nights`/`required_rooms` su konstantni kroz ceo
    poziv (isto važilo i za `memo` ranije) — hvatanjem u zatvorenje rekurzija
    prosleđuje samo (adults, counts, rooms_used) umesto osam imenovanih
    argumenata pri svakom od desetina hiljada poziva. Bez efekta na rezultat,
    samo manje CPython poziv-režije (poruka 14, izmena 1).
    """
    memo: dict[tuple[int, tuple[int, ...], int], _Result] = {}

    # `_room_cost(room_type, adults, child_ages, nights)` zavisi samo od
    # (kod sobe, broj odraslih, MULTISKUP uzrasta dece — redosled ne menja
    # cenu, `_room_cost` ih i sam sortira) jer je `nights` ovde
    # konstantno. Izmereno (poruka 14): 305 jedinstvenih ključeva od 34.382
    # poziva u najgorem slučaju, ~99% računanja je bilo ponavljanje iste
    # kombinacije. Keš je po pozivu `solve()` (fresh dict), isti obrazac
    # skupljanja kao `memo` iznad (izmena 3).
    room_cost_cache: dict[tuple[str, int, tuple[int, ...]], _RoomCost | None] = {}

    def cost_of(room_type: _RoomType, adults: int, child_ages: list[int]) -> _RoomCost | None:
        key = (room_type.code, adults, tuple(sorted(child_ages)))
        if key in room_cost_cache:
            return room_cost_cache[key]
        cost = _room_cost(room_type, adults, child_ages, nights)
        room_cost_cache[key] = cost
        return cost

    def best(adults: int, counts: tuple[int, ...], rooms_used: int) -> _Result:
        if adults == 0 and sum(counts) == 0:
            if required_rooms is None or rooms_used == required_rooms:
                # Doplata za sve sobe se dodaje ovde, kad im se zna broj: `rooms_used` je u ključu
                # `memo`, pa se isti prefiks poredi pošteno, a petlja ispod ne sabira ništa više.
                return _Result(room_surcharge * rooms_used, [])
            return _Result(_UNSOLVABLE, [])

        limit = required_rooms if required_rooms is not None else MAX_ROOMS
        if rooms_used >= limit:
            return _Result(_UNSOLVABLE, [])

        # NAMERNO ne uključuje required_rooms u ključ —
        # ispravno je SAMO zato što je required_rooms konstantan kroz ceo poziv
        # solve() (jedan memo po pozivu, jedno zatvorenje po pozivu). Ne deliti
        # memo između poziva sa različitim party.rooms.
        key = (adults, counts, rooms_used)
        cached = memo.get(key)
        if cached is not None:
            return cached

        best_cost = _UNSOLVABLE
        best_rooms: list[RoomAssignment] = []

        for room_type in room_types:
            max_adults_here = min(adults, room_type.capacity_total)
            for take_adults in range(1, max_adults_here + 1):
                free_slots = room_type.capacity_total - take_adults
                if room_type.infant_brackets:
                    free_slots += 1  # beba bez ležaja
                for combo in _child_combinations(counts, free_slots):
                    ages: list[int] = []
                    for i, take in enumerate(combo):
                        ages.extend([age_classes[i]] * take)

                    cost = cost_of(room_type, take_adults, ages)
                    if cost is not None:
                        remaining = tuple(counts[i] - combo[i] for i in range(len(counts)))
                        sub = best(adults - take_adults, remaining, rooms_used + 1)
                        if sub.cost < _UNSOLVABLE:
                            total = cost.amount + sub.cost
                            if total < best_cost:
                                best_cost = total
                                best_rooms = [
                                    RoomAssignment(
                                        room_code=room_type.code,
                                        room_name=room_type.name,
                                        adults=take_adults,
                                        child_ages=tuple(ages),
                                        # Zaokruženo OVDE, po sobi — total iznad ostaje
                                        # nezaokružen kroz rekurziju. Zbir cena po sobama
                                        # zato ne mora biti jednak ukupnoj ceni. Nije bug.
                                        amount=cost.amount.quantize(_CENTS, rounding=ROUND_HALF_UP),
                                        child_as_adult=cost.child_as_adult,
                                    ),
                                    *sub.rooms,
                                ]

        result = _Result(best_cost, best_rooms)
        memo[key] = result
        return result

    return best

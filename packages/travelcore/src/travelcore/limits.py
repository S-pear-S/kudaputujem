"""Granice velicine tekstova i lista u ponudi (bezbednost-v2 B3, ZADATAK 115).

Ponuda preko granice ne moze da bude prava, a u bazi i odgovorima API-ja bi zauzimala mesto
koliko god skreper (ili procureli kljuc) posalje. Zato je ovde spisak granica. Opise, slike i napomene
API skrati i prijavi (`trimmed`), jer ne menjaju ni cenu ni to o kojoj se ponudi radi. Ponudu koja je
i posle toga preko granice odbija, sa razlogom; ostale ponude iz serije se upisuju.
Nisu `max_length` u modelima namerno: greska u modelu bi oborila celu seriju (400) umesto jedne
ponude.

Granica je 10 puta najvise vidjeno u sacuvanim stranicama oba adaptera (izmereno nad
slucajevima iz `apps/scrapers/tests/test_adapter_conformance.py`, decembar 2026), ali ne manje
od razumnog minimuma: opise, slike i doplate danasnji adapteri ne preuzimaju (pravilo 8 u
apps/scrapers/CLAUDE.md), pa za njih merenje daje nulu.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator
from typing import Any

from .models import AccommodationIn, DepartureIn, OfferIn, SurchargeIn

#: Naslovi, imena, oznake soba, mesta, kodovi. Najduze vidjeno: naslov od 51 znaka.
SHORT_TEXT = 500
#: Adrese ponude i slika. Najduze vidjeno: 56 znakova.
URL = 2048
#: Opisi i napomene. Najduze vidjeno: napomena uz cenu od 33 znaka.
LONG_TEXT = 5000
#: Slike, istaknuto, ukljuceno i neukljuceno, sadrzaji smestaja. U fixture-ima prazno.
LIST_ITEMS = 50
#: Doplate po ponudi i po terminu. U fixture-ima prazno.
SURCHARGES = 50
#: Delovi puta po terminu. U fixture-ima prazno.
LEGS = 20
#: `raw_attributes` kao JSON, u bajtovima. Najvise vidjeno: 58.
RAW_ATTRIBUTES_BYTES = 10_000


def _text(where: str, value: str | None, limit: int) -> Iterator[str]:
    if value is not None and len(value) > limit:
        yield f"{where}: {len(value)} znakova, najviše je {limit}"


def _items(where: str, values: list[str], item_limit: int) -> Iterator[str]:
    if len(values) > LIST_ITEMS:
        yield f"{where}: {len(values)} stavki, najviše je {LIST_ITEMS}"
    for value in values:
        yield from _text(f"{where}[]", value, item_limit)


def _count(where: str, values: list[object], limit: int) -> Iterator[str]:
    if len(values) > limit:
        yield f"{where}: {len(values)} stavki, najviše je {limit}"


def _surcharges(where: str, surcharges: Iterable[SurchargeIn]) -> Iterator[str]:
    for surcharge in surcharges:
        yield from _text(f"{where}.name", surcharge.name, SHORT_TEXT)
        yield from _text(f"{where}.raw_text", surcharge.raw_text, LONG_TEXT)


def offer_problems(offer: OfferIn) -> list[str]:
    """Sve granice koje ponuda prelazi, sa mestom; prazno znaci da je u granicama."""
    return list(_offer_problems(offer))


def trimmed(offer: OfferIn) -> tuple[OfferIn, list[str]]:
    """Ponuda bez kontakata u sirovim poljima i sa skracenim opisima, i sta je skraceno."""
    offer = offer.model_copy(update={"raw_attributes": _without_contacts(offer.raw_attributes)})
    if not (before := offer_problems(offer)):
        return offer, []
    kept = offer.model_copy(
        update={
            "description": _cut(offer.description, LONG_TEXT),
            "images": _links(offer.images),
            "highlights": _short(offer.highlights),
            "included": _short(offer.included),
            "not_included": _short(offer.not_included),
            "raw_attributes": offer.raw_attributes if _raw_size(offer) <= RAW_ATTRIBUTES_BYTES else {},
            "accommodation": offer.accommodation and _trimmed_accommodation(offer.accommodation),
            "surcharges": _trimmed_surcharges(offer.surcharges),
            "departures": [_trimmed_departure(departure) for departure in offer.departures],
        }
    )
    after = offer_problems(kept)
    return kept, [f"skraceno, {problem}" for problem in before if problem not in after]


def _cut(text: str | None, limit: int) -> str | None:
    return None if text is None else text[:limit]


def _short(values: list[str]) -> list[str]:
    return [value[:SHORT_TEXT] for value in values[:LIST_ITEMS]]


def _links(values: list[str]) -> list[str]:
    """Skracena adresa ne vodi nikuda, pa se predugacka izostavlja."""
    return [value for value in values if len(value) <= URL][:LIST_ITEMS]


def _trimmed_accommodation(accommodation: AccommodationIn) -> AccommodationIn:
    return accommodation.model_copy(
        update={
            "description": _cut(accommodation.description, LONG_TEXT),
            "address": _cut(accommodation.address, SHORT_TEXT),
            "amenities": _short(accommodation.amenities),
            "images": _links(accommodation.images),
        }
    )


def _trimmed_departure(departure: DepartureIn) -> DepartureIn:
    prices = [
        price.model_copy(update={"notes": _cut(price.notes, LONG_TEXT)})
        for price in departure.prices
    ]
    surcharges = _trimmed_surcharges(departure.surcharges)
    return departure.model_copy(update={"prices": prices, "surcharges": surcharges})


def _trimmed_surcharges(surcharges: list[SurchargeIn]) -> list[SurchargeIn]:
    return [s.model_copy(update={"raw_text": _cut(s.raw_text, LONG_TEXT)}) for s in surcharges]


#: Mejl, i telefon: medjunarodni, ili domaci sa pozivnim brojem odvojenim od ostatka.
_CONTACT = re.compile(
    r"[^\s@<>\"',;:]+@[^\s@<>\"',;:]+\.\w{2,}"
    r"|(?<!\d)(?:\+|00)\d(?:[\s/().-]*\d){7,}"
    r"|(?<![\d.,])0\d{1,2}[\s/-]+\d(?:[\s/-]*\d){5,}"
)


def _without_contacts(value: Any) -> Any:
    """Mejl i telefon na strani agencije su cesto licni podaci zaposlenog."""
    if isinstance(value, str):
        return _CONTACT.sub("[kontakt]", value)
    if isinstance(value, dict):
        return {key: _without_contacts(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_without_contacts(item) for item in value]
    return value


def _raw_size(offer: OfferIn) -> int:
    return len(json.dumps(offer.raw_attributes, ensure_ascii=False, default=str).encode())


def _offer_problems(offer: OfferIn) -> Iterator[str]:
    for name in ("source_slug", "external_id", "title", "country_raw", "destination_raw"):
        yield from _text(name, getattr(offer, name), SHORT_TEXT)
    yield from _text("currency", offer.currency, SHORT_TEXT)
    yield from _text("url", offer.url, URL)
    yield from _text("description", offer.description, LONG_TEXT)
    yield from _items("images", offer.images, URL)
    for name in ("highlights", "included", "not_included"):
        yield from _items(name, getattr(offer, name), SHORT_TEXT)
    if (raw := _raw_size(offer)) > RAW_ATTRIBUTES_BYTES:
        yield f"raw_attributes: {raw} bajtova, najviše je {RAW_ATTRIBUTES_BYTES}"
    yield from _count("surcharges", list(offer.surcharges), SURCHARGES)
    yield from _surcharges("surcharges", offer.surcharges)

    if (acc := offer.accommodation) is not None:
        for name in ("name", "destination_raw", "address", "external_id"):
            yield from _text(f"accommodation.{name}", getattr(acc, name), SHORT_TEXT)
        yield from _text("accommodation.description", acc.description, LONG_TEXT)
        yield from _items("accommodation.amenities", acc.amenities, SHORT_TEXT)
        yield from _items("accommodation.images", acc.images, URL)

    for departure in offer.departures:
        where = f"termin {departure.start_date}"
        yield from _text(f"{where} external_id", departure.external_id, SHORT_TEXT)
        yield from _text(f"{where} departure_place_raw", departure.departure_place_raw, SHORT_TEXT)
        yield from _count(f"{where} surcharges", list(departure.surcharges), SURCHARGES)
        yield from _surcharges(f"{where} surcharges", departure.surcharges)
        yield from _count(f"{where} legs", list(departure.legs), LEGS)
        for leg in departure.legs:
            for name, value in leg.model_dump(include=_LEG_TEXTS).items():
                yield from _text(f"{where} legs.{name}", value, SHORT_TEXT)
        for price in departure.prices:
            for name in ("room_code", "room_name", "discount_label"):
                yield from _text(f"{where} {name}", getattr(price, name), SHORT_TEXT)
            yield from _text(f"{where} notes", price.notes, LONG_TEXT)


_LEG_TEXTS = {
    "direction",
    "carrier_name",
    "carrier_code",
    "vehicle_number",
    "from_place_raw",
    "from_terminal",
    "to_place_raw",
    "to_terminal",
    "depart_at",
    "arrive_at",
    "depart_local",
    "arrive_local",
}

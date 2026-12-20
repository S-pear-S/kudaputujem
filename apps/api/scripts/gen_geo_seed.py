#!/usr/bin/env python3
"""Poredi apps/api/data/geo.yaml sa bazom i piše novu migraciju za ono što bazi nedostaje.

    python apps/api/scripts/gen_geo_seed.py                          samo provera
    python apps/api/scripts/gen_geo_seed.py V21__nova_mesta.sql      piše migrations/sql/V21__...

Baza je u `DATABASE_URL`, sa primenjenim svim migracijama, i samo se čita. Postojeća migracija se
nikad ne prepisuje. Uz nov SQL fajl ide i revizija u migrations/versions, kao
0008_kefalonija.py.
"""

from __future__ import annotations

import os
import re
import sys
import unicodedata
from dataclasses import astuple, dataclass, field, fields
from pathlib import Path
from typing import Any

import psycopg
import yaml

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "data/geo.yaml"
MIGRATIONS = ROOT / "migrations/sql"

# Srpska latinica -> ASCII. unicodedata sam ne rešava đ/Đ.
TRANSLIT = {
    "č": "c", "ć": "c", "ž": "z", "š": "s", "đ": "dj",
    "Č": "C", "Ć": "C", "Ž": "Z", "Š": "S", "Đ": "Dj",
}


def deaccent(text: str) -> str:
    for src, dst in TRANSLIT.items():
        text = text.replace(src, dst)
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def slugify(text: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", deaccent(text).lower())).strip("-")


def normalize(text: str) -> str:
    """Mora da daje isti rezultat kao SQL funkcija norm_text()."""
    return re.sub(r"[^a-z0-9]+", " ", deaccent(text).lower()).strip()


def q(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    return "'" + str(value).replace("'", "''") + "'"


@dataclass(frozen=True)
class Place:
    """Jedan red tabele `destination`, sa roditeljem po slugu."""

    slug: str
    parent: str | None
    kind: str
    name_sr: str
    name_en: str | None
    country_code: str
    is_departure_hub: bool
    is_ski: bool
    # Početna vrednost. Posle se doteruje u bazi, pa se kod postojećeg mesta ne poredi ni ne menja.
    popularity: int = field(compare=False)


class Geography:
    """Mesta, roditelj pre deteta, i njihova imena."""

    def __init__(self) -> None:
        self.places: dict[str, Place] = {}
        self.aliases: dict[str, tuple[str, str]] = {}  # normalized -> (raw, slug), prvi pobeđuje

    def _unique_slug(self, base: str, country: str) -> str:
        slug = base
        if slug in self.places:
            slug = f"{base}-{country.lower()}"
        n = 2
        while slug in self.places:
            slug = f"{base}-{country.lower()}-{n}"
            n += 1
        return slug

    def add(self, node: dict[str, Any], country: str, parent: str | None, depth: int) -> None:
        name_sr = node["name_sr"]
        slug = self._unique_slug(slugify(name_sr), country)
        self.places[slug] = Place(
            slug=slug,
            parent=parent,
            kind=node.get("kind", "COUNTRY"),
            name_sr=name_sr,
            name_en=node.get("name_en"),
            country_code=country,
            is_departure_hub=bool(node.get("departure_hub")),
            is_ski=bool(node.get("ski")),
            # Popularnost pada sa dubinom.
            popularity=max(0, 100 - depth * 20),
        )
        for raw in (name_sr, node.get("name_en"), *(node.get("aliases") or [])):
            normalized = normalize(raw or "")
            if normalized:
                self.aliases.setdefault(normalized, (raw, slug))
        for child in node.get("children") or []:
            self.add(child, country, slug, depth + 1)


def read_seed(text: str) -> Geography:
    geography = Geography()
    for country, node in yaml.safe_load(text).items():
        geography.add(node, country, None, 0)
    return geography


@dataclass(frozen=True)
class Difference:
    statements: list[str]  # SQL koji bazu dovodi u sklad
    report: list[str]
    conflicts: list[str]  # ono što traži odluku, pa se SQL za njega ne piše


def _place_sql(place: Place) -> str:
    columns = [f.name for f in fields(place)]
    values = [q(value) for value in astuple(place)]
    parent = columns.index("parent")
    columns[parent] = "parent_id"
    if place.parent is not None:
        values[parent] = f"(SELECT id FROM destination WHERE slug = {values[parent]})"
    kept = ("slug", "popularity")
    updates = ", ".join(f"{name} = EXCLUDED.{name}" for name in columns if name not in kept)
    return (
        f"INSERT INTO destination ({', '.join(columns)})\n"
        f"VALUES ({', '.join(values)})\n"
        f"ON CONFLICT (slug) DO UPDATE SET {updates}, updated_at = now();"
    )


def _alias_sql(normalized: str, raw: str, slug: str) -> str:
    return (
        "INSERT INTO destination_alias (destination_id, source_id, raw_name, normalized, status)\n"
        f"VALUES ((SELECT id FROM destination WHERE slug = {q(slug)}), NULL, "
        f"{q(raw)}, {q(normalized)}, 'CONFIRMED');"
    )


def compare(geography: Geography, conn: psycopg.Connection[Any]) -> Difference:
    in_database = {
        row[0]: Place(*row)
        for row in conn.execute(
            """
            SELECT d.slug, p.slug, d.kind, d.name_sr, d.name_en, d.country_code,
                   d.is_departure_hub, d.is_ski, d.popularity
            FROM destination d LEFT JOIN destination p ON p.id = d.parent_id
            """
        )
    }
    aliases = {
        normalized: (slug, status)
        for normalized, slug, status in conn.execute(
            """
            SELECT a.normalized, d.slug, a.status
            FROM destination_alias a LEFT JOIN destination d ON d.id = a.destination_id
            WHERE a.source_id IS NULL
            """
        )
    }
    result = Difference([], [], [])
    for slug, place in geography.places.items():
        if in_database.get(slug) != place:
            result.statements.append(_place_sql(place))
            result.report.append(f"{'izmenjeno' if slug in in_database else 'novo'} mesto: {slug}")
    result.conflicts.extend(
        f"mesto je u bazi, a nije u geo.yaml: {slug}"
        for slug in in_database
        if slug not in geography.places
    )
    for normalized, (raw, slug) in geography.aliases.items():
        if normalized not in aliases:
            result.statements.append(_alias_sql(normalized, raw, slug))
            result.report.append(f"novo ime: {raw} -> {slug}")
        elif aliases[normalized] != (slug, "CONFIRMED"):
            found, status = aliases[normalized]
            result.conflicts.append(f"ime {raw}: geo.yaml {slug}, baza {found} ({status})")
    return result


def write_migration(name: str, statements: list[str], directory: Path = MIGRATIONS) -> Path:
    """Piše samo nov fajl sa brojem većim od svih postojećih."""
    match = re.fullmatch(r"V(\d+)__[a-z0-9_]+\.sql", name)
    if match is None:
        raise ValueError(f"Ime mora da bude kao V21__nova_mesta.sql, a ne {name}")
    last = max((int(p.name[1:].split("__")[0]) for p in directory.glob("V*__*.sql")), default=0)
    if int(match.group(1)) <= last:
        raise ValueError(f"Poslednja migracija je V{last}; primenjena se ne menja, broj mora veći")
    path = directory / name
    header = "-- Razlika između data/geo.yaml i baze, iz scripts/gen_geo_seed.py.\n\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(header + "\n".join(statements) + "\n")
    return path


def main(args: list[str]) -> int:
    database_url = os.environ.get("DATABASE_URL")
    if not database_url or len(args) > 1:
        print(__doc__, file=sys.stderr)
        return 2
    geography = read_seed(SEED.read_text(encoding="utf-8"))
    with psycopg.connect(database_url) as conn:
        conn.read_only = True
        difference = compare(geography, conn)

    for line in [*difference.report, *(f"REŠITI RUČNO: {c}" for c in difference.conflicts)]:
        print(line)
    if not difference.report and not difference.conflicts:
        print(f"Usklađeno: {len(geography.places)} mesta, {len(geography.aliases)} imena")
        return 0
    if not args or difference.conflicts or not difference.statements:
        return 1
    try:
        print(f"Napisano: {write_migration(args[0], difference.statements)}")
    except ValueError as exc:
        print(f"Odbijeno: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

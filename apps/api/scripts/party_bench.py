"""Brzina pretrage sa decom nad velikim izmišljenim skupom, sa granicom (docs/design/brzina-v1.md).

    python apps/api/scripts/party_bench.py              # meri i poredi sa granicama
    python apps/api/scripts/party_bench.py --samo-meri  # samo ispisuje brojeve

Radi samo nad `postgres-load` (port 5436), napunjenom sa `load_seed.py 100`; svaku drugu bazu
odbija pre povezivanja. Pokreće se ručno pre objave, ne u `scripts/check.sh`, jer punjenje traje.

Aplikacija radi u ovom procesu (bez mreže i servera), jedan zahtev za drugim, bez keša odgovora.
Za svaku stavku p95 u milisekundama mora da bude ispod granice iz `party_bench_limits.json`
(p95 iz merenja + 50 %, PORUKA 076). Izlaz 1 ako je stavka preko granice ili bez granice, ili ako je
neki odgovor 500. Odgovori 422 (preširoka pretraga) i 503 (rok) se broje i ispisuju, jer su to
namerna ponašanja; vreme do njih ulazi u p95.
"""

from __future__ import annotations

import json
import os
import random
import sys
import time
from collections import Counter
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

LIMITS = Path(__file__).with_name("party_bench_limits.json")
PLACES = ("hanioti", "pefkohori", "polihrono", "krf", "tasos", "solun", "lefkada", "budva", "sarti")
PARTY = "adults=2&childAges=5&childAges=9"  # dvoje odraslih i dvoje dece, kao 2+2 u search-v2
#: Najviše toliko zahteva po stavci, i najduže toliko sekundi; spore stavke staju ranije.
MAX_REQUESTS = 20
MAX_SECONDS = 60


def p95(values: list[float]) -> float:
    """p95 po najbližem rangu: vrednost ispod koje je 95 % merenja."""
    ordered = sorted(values)
    return ordered[max(0, -(-95 * len(ordered) // 100) - 1)]


def over_limits(measured: dict[str, float], limits: dict[str, float]) -> list[str]:
    problems = []
    for name, value in measured.items():
        limit = limits.get(name)
        if limit is None:
            problems.append(f"{name}: nema granice u {LIMITS.name}")
        elif value > limit:
            problems.append(f"{name}: p95 {value:.0f} ms, granica {limit:.0f} ms")
    problems += [
        f"{name}: granica za stavku koja se ne meri" for name in limits if name not in measured
    ]
    return problems


def _targets(offer_ids: list[int]) -> dict[str, Callable[[random.Random], str]]:
    def typical(rng: random.Random) -> str:
        start = date.today() + timedelta(days=rng.randrange(100))
        place = rng.choice(PLACES)
        return (
            f"/api/search?destinationSlug={place}&{PARTY}"
            f"&dateFrom={start}&dateTo={start + timedelta(days=30)}"
        )

    return {
        "mesto_i_mesec": typical,
        "cela_grcka": lambda rng: f"/api/search?destinationSlug=grcka&{PARTY}",
        "bez_mesta": lambda rng: f"/api/search?{PARTY}",
        "ponuda": lambda rng: f"/api/offers/{rng.choice(offer_ids)}?{PARTY}",
    }


def main(argv: list[str]) -> int:
    from travelapi.config import is_local_database

    url = os.environ.get("DATABASE_URL", "")
    if not is_local_database(url, port="5436", dbname="kudaputujem_load"):
        print(
            "Odbijeno: DATABASE_URL mora da bude postgres-load, localhost:5436/kudaputujem_load.",
            file=sys.stderr,
        )
        return 1
    # Pre uvoza aplikacije: podešavanja se čitaju pri uvozu.
    os.environ.update(
        RESPONSE_CACHE_SECONDS="0",
        WARM_UP_CACHE="false",
        SENTRY_DSN="",
        API_RATE_LIMIT_PER_MINUTE="100000000",
    )
    from fastapi.testclient import TestClient

    from travelapi.app import app

    client = TestClient(app)  # bez `with`: bez zagrevanja keša iz lifespan-a
    found = client.get("/api/search?destinationSlug=grcka&adults=2&pageSize=100").json()["data"]
    offer_ids = [int(offer["offerId"]) for offer in found]
    if not offer_ids:
        print("Baza je prazna: prvo apps/api/scripts/load_seed.py 100.", file=sys.stderr)
        return 1

    rng = random.Random(42)
    measured: dict[str, float] = {}
    broken: list[str] = []
    print(f"{'stavka':<15} {'zahteva':>7} {'p50':>7} {'p95':>7} {'max':>7}  odgovori")
    for name, target in _targets(offer_ids).items():
        times: list[float] = []
        statuses: Counter[int] = Counter()
        started = time.perf_counter()
        while len(times) < MAX_REQUESTS and time.perf_counter() - started < MAX_SECONDS:
            path = target(rng)
            begin = time.perf_counter()
            status = client.get(path).status_code
            times.append((time.perf_counter() - begin) * 1000)
            statuses[status] += 1
        measured[name] = p95(times)
        if statuses[500]:
            broken.append(f"{name}: {statuses[500]} odgovora 500")
        median = sorted(times)[len(times) // 2]
        answers = ", ".join(f"{code}: {count}" for code, count in sorted(statuses.items()))
        print(
            f"{name:<15} {len(times):>7} {median:>7.0f} {measured[name]:>7.0f} "
            f"{max(times):>7.0f}  {answers}"
        )

    if "--samo-meri" in argv:
        return 0
    limits = json.loads(LIMITS.read_text(encoding="utf-8"))
    problems = broken + over_limits(measured, limits)
    for problem in problems:
        print(f"PREKO: {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

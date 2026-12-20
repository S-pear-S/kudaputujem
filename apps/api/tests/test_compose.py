"""Lozinke baza su u docker-compose.yml, pa baza ne sme da se vidi iz mreže."""

from __future__ import annotations

from pathlib import Path

import yaml  # type: ignore[import-untyped]

_COMPOSE = Path(__file__).resolve().parents[3] / "docker-compose.yml"


def test_baze_se_vide_samo_sa_ovog_racunara() -> None:
    services = yaml.safe_load(_COMPOSE.read_text(encoding="utf-8"))["services"]
    assert services
    for name, service in services.items():
        hosts = {port.rpartition(":")[0].rpartition(":")[0] for port in service["ports"]}
        # Bez `::1` veza ka `localhost` na Windows-u čeka osam sekundi.
        assert hosts == {"127.0.0.1", "[::1]"}, name

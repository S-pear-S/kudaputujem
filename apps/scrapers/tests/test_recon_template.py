"""Šablon izveštaja `travelscrape recon` (PORUKA 067)."""

from __future__ import annotations

from travelscrape import cli


def test_izvestaj_trazi_pravilo_uzrasta_deteta() -> None:
    """Bez pravila uzrasta izvor bi tiho dobio podrazumevano, a olympic piše "2-11" sa "12+"."""
    md = cli._render_recon_md("proba", "https://proba.example", {})
    section = md.split("## Pravilo uzrasta deteta\n", 1)[1].split("\n## ", 1)[0]
    for field in ("Napisano:", "Primer:", "`child_age_upper`:", "`child_age_on`:"):
        assert field in section
    assert "- [ ] Upisati pravilo uzrasta deteta" in md

"""Sommaire et pagination calculés après la composition (GEN-15)."""

from __future__ import annotations

from app.services.rendus.sommaire import PageComposee, calculer_sommaire


def _ce(phases_en_cartes: int, echeancier: int) -> list[PageComposee]:
    """Une CE composée : couverture, sommaire, cartes, échéancier, budget, deux annexes."""
    return [
        PageComposee(),
        PageComposee(section="sommaire"),
        *[PageComposee(section="phases")] * phases_en_cartes,
        *[PageComposee(section="echeancier")] * echeancier,
        PageComposee(section="budget"),
        PageComposee(section="annexes", annexe=True),
        PageComposee(annexe=True),
    ]


def test_gen15_une_ce_a_douze_phases_porte_un_sommaire_et_un_total_exacts() -> None:
    quatre = calculer_sommaire(_ce(phases_en_cartes=1, echeancier=1))
    douze = calculer_sommaire(_ce(phases_en_cartes=2, echeancier=2))
    assert dict(quatre.sections) == {
        "sommaire": 2,
        "phases": 3,
        "echeancier": 4,
        "budget": 5,
        "annexes": 6,
    }
    assert dict(douze.sections) == {
        "sommaire": 2,
        "phases": 3,
        "echeancier": 5,
        "budget": 7,
        "annexes": 8,
    }
    assert (quatre.total_pages, douze.total_pages) == (7, 9)
    assert quatre.pages_annexe == douze.pages_annexe == 2


def test_gen15_une_section_commence_a_la_premiere_page_qui_la_porte() -> None:
    sommaire = calculer_sommaire([PageComposee(section="a"), PageComposee(section="a")])
    assert sommaire.numero("a") == 1
    assert sommaire.numero("absente") is None


def test_gen15_les_annexes_vont_jusqu_a_la_fin_marquees_ou_non() -> None:
    pages = [PageComposee(), PageComposee(annexe=True), PageComposee(), PageComposee()]
    assert calculer_sommaire(pages).pages_annexe == 3


def test_gen15_sans_annexe() -> None:
    assert calculer_sommaire([PageComposee(), PageComposee()]).pages_annexe == 0


def test_gen15_couverture_non_numerotee() -> None:
    pages = [PageComposee(), PageComposee(section="contexte")]
    sommaire = calculer_sommaire(pages, numero_premiere_page=0)
    assert sommaire.numero("contexte") == 1
    assert sommaire.total_pages == 2


def test_gen15_document_vide() -> None:
    sommaire = calculer_sommaire([])
    assert (sommaire.sections, sommaire.total_pages, sommaire.pages_annexe) == ((), 0, 0)

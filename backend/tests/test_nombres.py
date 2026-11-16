"""Le prédicat « un nombre » et les nombres servis en texte par HubSpot."""

from __future__ import annotations

import pytest

from app.core.nombres import ecrire_nombre, est_un_entier, est_un_nombre, lire_nombre


@pytest.mark.parametrize(
    ("valeur", "nombre", "fini"),
    [
        (3, True, True),
        (2.5, True, True),
        (True, False, False),
        ("3", False, False),
        (None, False, False),
        (float("nan"), True, False),
        (float("inf"), True, False),
    ],
)
def test_un_booleen_n_est_pas_un_nombre(valeur: object, nombre: bool, fini: bool) -> None:
    assert est_un_nombre(valeur) is nombre
    assert est_un_nombre(valeur, fini=True) is fini


def test_un_entier_n_est_ni_booleen_ni_flottant() -> None:
    assert est_un_entier(3)
    assert not est_un_entier(True)
    assert not est_un_entier(3.0)


@pytest.mark.parametrize(
    ("brut", "attendu"),
    [
        ("13790", 13790.0),
        (" 9170.0 ", 9170.0),
        (12.5, 12.5),
        ("", None),
        ("abc", None),
        ("nan", None),
        ("inf", None),
        (None, None),
        (True, None),
    ],
)
def test_lire_un_nombre_de_hubspot(brut: object, attendu: float | None) -> None:
    assert lire_nombre(brut) == attendu


@pytest.mark.parametrize(("valeur", "attendu"), [(12, "12"), (12.0, "12"), (12.5, "12.5")])
def test_ecrire_un_nombre_dans_hubspot(valeur: float, attendu: str) -> None:
    assert ecrire_nombre(valeur) == attendu

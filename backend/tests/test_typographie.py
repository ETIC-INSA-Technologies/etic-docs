"""Typographie française : le montant en lettres (GEN-18)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.core.typographie import (
    FINE_INSECABLE,
    INSECABLE,
    au_centime,
    date_courte,
    date_longue,
    montant_document,
    montant_ecran,
    montant_en_lettres,
    nombre_ecran,
    nombre_francais,
    pourcentage_francais,
)


@pytest.mark.parametrize(
    ("montant", "document", "ecran"),
    [
        (1800, "1 800,00", "1 800"),
        (1234.5, "1 234,50", "1 234,50"),
        (0, "0,00", "0"),
        # Rond une fois arrondi au centime : l'écran n'écrit pas « 4,00 ».
        (3.999, "4,00", "4"),
        (0.125, "0,13", "0,13"),
    ],
)
def test_un_montant_garde_ses_centimes_au_document_et_les_perd_rond_a_l_ecran(
    montant: float, document: str, ecran: str
) -> None:
    """Document : centimes toujours (valeur contractuelle). Écran : la règle de
    `formaterMontant` — sans centimes s'il est rond, les deux sinon."""
    euro = f"{INSECABLE}€"
    assert montant_document(montant) == document.replace(" ", FINE_INSECABLE) + euro
    assert montant_ecran(montant) == ecran.replace(" ", FINE_INSECABLE) + euro


@pytest.mark.parametrize(("nombre", "attendu"), [(4, "4"), (2.5, "2,50"), (0.125, "0,13")])
def test_un_nombre_d_ecran_arrondit_comme_un_montant(nombre: float, attendu: str) -> None:
    assert nombre_ecran(nombre) == attendu


@pytest.mark.parametrize(
    ("jour", "courte", "longue"),
    [
        (date(2026, 9, 1), "01/09/2026", "1er septembre 2026"),
        (date(2026, 12, 15), "15/12/2026", "15 décembre 2026"),
    ],
)
def test_une_date_courte_a_l_ecran_longue_au_document(jour: date, courte: str, longue: str) -> None:
    assert date_courte(jour) == courte
    assert date_longue(jour) == longue


@pytest.mark.parametrize(
    ("montant", "attendu"),
    [
        (0, "zéro euro"),
        (1, "un euro"),
        (2, "deux euros"),
        (16, "seize euros"),
        (17, "dix-sept euros"),
        (21, "vingt et un euros"),
        (22, "vingt-deux euros"),
        (70, "soixante-dix euros"),
        (71, "soixante et onze euros"),
        (80, "quatre-vingts euros"),
        (81, "quatre-vingt-un euros"),
        (91, "quatre-vingt-onze euros"),
        (99, "quatre-vingt-dix-neuf euros"),
        (100, "cent euros"),
        (101, "cent un euros"),
        (200, "deux cents euros"),
        (201, "deux cent un euros"),
        (280, "deux cent quatre-vingts euros"),
        (1_000, "mille euros"),
        (1_001, "mille un euros"),
        (2_000, "deux mille euros"),
        (3_900, "trois mille neuf cents euros"),
        (9_100, "neuf mille cent euros"),
        (13_000, "treize mille euros"),
        (21_000, "vingt et un mille euros"),
        (80_000, "quatre-vingt mille euros"),
        (200_000, "deux cent mille euros"),
        (1_000_000, "un million d'euros"),
        (2_000_000, "deux millions d'euros"),
        (1_000_001, "un million un euros"),
        (200_000_000, "deux cents millions d'euros"),
        (80_000_000, "quatre-vingts millions d'euros"),
        (1_000_000_000, "un milliard d'euros"),
        (2_500_000_000, "deux milliards cinq cents millions d'euros"),
    ],
)
def test_gen18_montant_entier_en_lettres(montant: int, attendu: str) -> None:
    assert montant_en_lettres(montant) == attendu


@pytest.mark.parametrize(
    ("montant", "attendu"),
    [
        (0.01, "un centime"),
        (0.5, "cinquante centimes"),
        (12.30, "douze euros et trente centimes"),
        (Decimal("1.01"), "un euro et un centime"),
        (Decimal("3900"), "trois mille neuf cents euros"),
        (1.005, "un euro et un centime"),
        (1.004, "un euro"),
        (0.004, "zéro euro"),
        (0.005, "un centime"),
        (1_999.999, "deux mille euros"),
        (80.80, "quatre-vingts euros et quatre-vingts centimes"),
    ],
)
def test_gen18_centimes_et_arrondi_au_centime(montant: float | Decimal, attendu: str) -> None:
    assert montant_en_lettres(montant) == attendu


@pytest.mark.parametrize(
    ("montant", "chiffres", "lettres"),
    [
        (0.125, "0,13", "treize centimes"),
        (1234.565, "1 234,57", "mille deux cent trente-quatre euros et cinquante-sept centimes"),
        (1.005, "1,01", "un euro et un centime"),
    ],
)
def test_gen18_un_montant_a_le_meme_centime_en_chiffres_et_en_lettres(
    montant: float, chiffres: str, lettres: str
) -> None:
    """Une convention ne dit pas deux prix pour un montant : même arrondi des deux côtés."""
    assert nombre_francais(montant, decimales=2) == chiffres
    assert montant_en_lettres(montant) == lettres


@pytest.mark.parametrize(
    "montant",
    [-1, -0.01, float("nan"), float("inf"), float("-inf"), Decimal("NaN"), 10**12],
)
def test_gen18_montant_negatif_non_fini_ou_trop_grand_refuse(montant: float | Decimal) -> None:
    with pytest.raises(ValueError, match="Montant"):
        montant_en_lettres(montant)


@pytest.mark.parametrize(
    ("montant", "attendu"),
    [
        (1234.125, Decimal("1234.13")),
        (0.125, Decimal("0.13")),
        (1.004, Decimal("1.00")),
        (Decimal("2.345"), Decimal("2.35")),
        (0, Decimal("0.00")),
        # Un demi-centime calculé, faussé par le binaire, s'arrondit comme celui qu'on écrit.
        (1000.02 / 0.8 * 0.2, Decimal("250.01")),
        (100.005, Decimal("100.01")),
        (-0.125, Decimal("-0.13")),
    ],
)
def test_au_centime_arrondit_la_moitie_vers_le_haut(
    montant: float | Decimal, attendu: Decimal
) -> None:
    """Même arrondi que l'impression (`nombre_francais`), et non l'arrondi au pair de `round`."""
    assert au_centime(montant) == attendu


def test_un_demi_centime_calcule_s_ecrit_comme_celui_qu_on_ecrit() -> None:
    """Chiffres, lettres et JSON arrondissent le même montant au même centime."""
    calcule = 1000.02 / 0.8 * 0.2  # 250.00499999999997
    assert nombre_francais(calcule, decimales=2) == "250,01"
    assert montant_en_lettres(calcule) == "deux cent cinquante euros et un centime"


def test_un_tres_grand_montant_s_arrondit_sans_erreur_de_precision() -> None:
    """Au-delà des 28 chiffres du contexte décimal par défaut : arrondi, et refus en lettres
    par le seul `ValueError` documenté."""
    assert au_centime(1e27) == Decimal(int(1e27))
    assert au_centime(float("inf")) == Decimal("Infinity")
    with pytest.raises(ValueError, match="trop grand"):
        montant_en_lettres(1e27)


@pytest.mark.parametrize(
    ("valeur", "attendu"),
    [(30, "30"), (30.0, "30"), (12.5, "12,5"), (0, "0"), (100, "100")],
)
def test_pourcentage_francais(valeur: float, attendu: str) -> None:
    """Virgule décimale, sans zéro inutile, insécable avant le signe."""
    assert pourcentage_francais(valeur) == f"{attendu}{INSECABLE}%"

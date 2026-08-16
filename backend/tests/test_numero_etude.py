"""Dérivation du numéro d'étude — MET-13, MET-14, MET-15 (cahier §5.1).

Le numéro est **dérivé**, jamais choisi : ces tests visent la voie unique
`services/numero_etude.py`, et vérifient que ses deux échecs (nom de transaction non
conforme, transaction renommée) restent bruyants et sans effet de bord.
"""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.services import etudes
from app.services.numero_etude import (
    detecter_ecart_numero,
    est_numero_valide,
    extraire_numero_etude,
    verifier_numero_inchange,
)

# --- MET-13 : les 4 premiers caractères du `dealname` -----------------------------------


def test_met13_cas_nominal() -> None:
    """MET-13 : « 0421 - Refonte du site X » → `0421`."""
    assert extraire_numero_etude("0421 - Refonte du site X") == "0421"


def test_met13_espaces_de_tete_ignores() -> None:
    """MET-13 : les espaces de tête sont invisibles à l'écran — ils ne font pas échouer."""
    assert extraire_numero_etude("   0421 - Refonte du site X") == "0421"
    assert extraire_numero_etude("\t0421 - Refonte\n") == "0421"


def test_met13_zeros_de_tete_preserves() -> None:
    """MET-13 : le numéro est du texte — « 0001 » ne devient jamais « 1 »."""
    assert extraire_numero_etude("0001 - Première étude") == "0001"


def test_met13_seules_les_quatre_premieres_positions_comptent() -> None:
    """MET-13 : un numéro plus loin dans le nom n'est pas cherché — la règle est positionnelle."""
    with pytest.raises(AppError):
        extraire_numero_etude("Etude 0421 - Refonte")


# --- MET-14 : refus explicite, citant le nom fautif -------------------------------------


def test_met14_nom_trop_court() -> None:
    """MET-14 : un nom de moins de 4 caractères est refusé, et l'erreur cite ce nom."""
    with pytest.raises(AppError) as capture:
        extraire_numero_etude("042")

    exc = capture.value
    assert exc.code == "invalid_deal_name"
    assert exc.http_status == 400
    assert "042" in exc.message
    assert exc.details["dealname"] == "042"


def test_met14_quatre_premiers_caracteres_non_numeriques() -> None:
    """MET-14 : « ETIC 0421 - … » ne dérive aucun numéro ; l'erreur cite le nom fautif."""
    with pytest.raises(AppError) as capture:
        extraire_numero_etude("ETIC 0421 - Refonte du site X")

    exc = capture.value
    assert exc.code == "invalid_deal_name"
    assert exc.http_status == 400
    assert "ETIC 0421 - Refonte du site X" in exc.message
    assert exc.details["dealname"] == "ETIC 0421 - Refonte du site X"


@pytest.mark.parametrize(
    "dealname",
    ["", "   ", "042 - X", "04 21 - X", "O421 - X", "٠٤٢١ - X", "-421 - X"],
    ids=["vide", "espaces", "trois-chiffres", "espace-interne", "lettre-O", "unicode", "tiret"],
)
def test_met14_noms_refuses(dealname: str) -> None:
    """MET-14 : aucun repli, aucune normalisation exotique — 4 chiffres ASCII ou rien."""
    with pytest.raises(AppError) as capture:
        extraire_numero_etude(dealname)

    assert capture.value.code == "invalid_deal_name"


def test_met14_dealname_absent_est_refuse_sans_500() -> None:
    """MET-14 : un `dealname` absent est une donnée invalide (400), pas une exception interne."""
    with pytest.raises(AppError) as capture:
        extraire_numero_etude(None)  # type: ignore[arg-type]

    assert capture.value.code == "invalid_deal_name"


def test_met14_nom_tres_long_borne_dans_le_message() -> None:
    """MET-14 : le nom est réinjecté dans le message — donc borné, jamais renvoyé en entier."""
    with pytest.raises(AppError) as capture:
        extraire_numero_etude("X" * 5000)

    assert len(capture.value.details["dealname"]) < 200


def test_est_numero_valide() -> None:
    """Forme canonique — miroir du `CHECK (numero ~ '^[0-9]{4}$')` de `DATABASE.md` §4.1."""
    assert est_numero_valide("0421")
    assert not est_numero_valide("421")
    assert not est_numero_valide("04211")
    assert not est_numero_valide("0421\n")
    assert not est_numero_valide(421)


# --- MET-15 : écart au renommage, sans renumérotation ------------------------------------


def test_met15_ecart_leve_study_number_mismatch() -> None:
    """MET-15 : le numéro dérivé diffère de celui en base → `study_number_mismatch` (409)."""
    with pytest.raises(AppError) as capture:
        verifier_numero_inchange(numero_en_base="0421", dealname="0422 - Autre étude")

    exc = capture.value
    assert exc.code == "study_number_mismatch"
    assert exc.http_status == 409
    assert exc.details["numero_en_base"] == "0421"
    assert exc.details["numero_derive"] == "0422"


def test_met15_concordance_retourne_le_numero_en_base() -> None:
    """MET-15 : pas d'écart, pas d'erreur — le numéro en base est retourné inchangé."""
    assert verifier_numero_inchange(numero_en_base="0421", dealname="0421 - Refonte") == "0421"


def test_met15_detection_non_levante_pour_affichage() -> None:
    """MET-15 : la variante non levante permet un bandeau sans casser une consultation."""
    assert detecter_ecart_numero(numero_en_base="0421", dealname="0421 - Refonte") is None
    assert detecter_ecart_numero(numero_en_base="0421", dealname="0422 - Refonte") == "0422"


def test_met15_nom_illisible_reste_une_erreur_met14() -> None:
    """MET-15 : un `dealname` non conforme n'est pas un écart, c'est un défaut à corriger."""
    with pytest.raises(AppError) as capture:
        detecter_ecart_numero(numero_en_base="0421", dealname="Refonte du site X")

    assert capture.value.code == "invalid_deal_name"


def test_met15_aucune_renumerotation_en_base(db: Session, make_etude) -> None:
    """MET-15 : détecter l'écart ne renumérote **rien** — les rattachements Drive tiennent."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    ecart = etudes.controler_coherence_numero(etude, "0422 - Transaction renommée")

    assert ecart == "0422"
    db.expire_all()
    assert etudes.obtenir(db, etude.id).numero == "0421"


def test_met13_voie_unique_de_derivation() -> None:
    """MET-13 : `services/etudes.py` n'importe que la dérivation, il ne la réimplémente pas.

    Critère d'acceptation vérifiable par recherche : une seule fonction dérive un numéro.
    """
    assert etudes.detecter_ecart_numero is detecter_ecart_numero

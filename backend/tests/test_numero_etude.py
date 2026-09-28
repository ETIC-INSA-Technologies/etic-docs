"""Identifiant d'étude — MET-13, MET-14, MET-15 et cahier §5.1.1.

L'identifiant est **dérivé**, jamais choisi : ces tests visent la voie unique
`services/numero_etude.py`. Ils couvrent les trois types de contrat, la forme stricte du nom
d'un bon de commande, et vérifient que chaque échec reste bruyant et sans effet de bord.
"""

from __future__ import annotations

import ast

import pytest

from app.core.constants import MOTIF_NUMERO_BC, MOTIF_NUMERO_CONVENTION, MOTIF_NUMERO_ETUDE
from app.core.errors import AppError
from app.services.numero_etude import (
    constater_ecarts,
    deriver_identifiant,
    lire_type_contrat,
)
from tests.aides import RACINE_APP, arbre_ast, modules_applicatifs

# --- CE et CC : les 4 premiers caractères du nom -----------------------------------------


@pytest.mark.parametrize(
    ("dealname", "type_contrat", "numero"),
    [
        ("3732 - Audit de l'infrastructure", "CE", "3732"),
        ("4117 - EDF", "CC", "4117"),
        ("0001 - Première étude", "CE", "0001"),
        ("   0421 - Refonte du site X", "CE", "0421"),
        ("\t0421 - Refonte\n", "CE", "0421"),
        ("0421Refonte", "CE", "0421"),
    ],
)
def test_met13_ce_et_cc_prennent_les_quatre_premiers_caracteres(
    dealname: str, type_contrat: str, numero: str
) -> None:
    identifiant = deriver_identifiant(dealname, type_contrat)

    assert identifiant.numero == numero
    assert identifiant.type_contrat == type_contrat
    assert identifiant.numero_convention == numero
    assert identifiant.numero_bc is None


# --- BC : numéro de la CC suivi du numéro de bon de commande ------------------------------


@pytest.mark.parametrize(
    ("dealname", "numero", "convention", "bc"),
    [
        ("3938 - BC 2", "39382", "3938", 2),
        ("4117 - BC 1 - Etude de marché", "41171", "4117", 1),
        ("4117 - BC 12 - Etude", "411712", "4117", 12),
        ("  3938 - BC 2  ", "39382", "3938", 2),
    ],
)
def test_bc_identifiant_par_concatenation(
    dealname: str, numero: str, convention: str, bc: int
) -> None:
    """§5.1.1 : « 3938 - BC 2 » → 39382, et « BC 12 » → 393812."""
    identifiant = deriver_identifiant(dealname, "BC")

    assert identifiant.numero == numero
    assert identifiant.numero_convention == convention
    assert identifiant.numero_bc == bc
    assert identifiant.est_bc


@pytest.mark.parametrize(
    ("dealname", "type_contrat", "titre"),
    [
        ("4123 - BC 3 - Refonte du site", "BC", "Refonte du site"),
        ("4123 - BC 3 - Lot 2 - Recette", "BC", "Lot 2 - Recette"),
        ("4123 - BC 3", "BC", None),
        ("3732 - Audit de l'infrastructure", "CE", "Audit de l'infrastructure"),
        ("  4117 - EDF  ", "CC", "EDF"),
        ("0421Refonte", "CE", "Refonte"),
        ("3732", "CE", None),
        ("3732 - ", "CE", None),
    ],
)
def test_titre_sans_prefixe_d_identifiant(
    dealname: str, type_contrat: str, titre: str | None
) -> None:
    """Le titre affiché est le nom de la transaction privé de son identifiant."""
    assert deriver_identifiant(dealname, type_contrat).titre == titre


@pytest.mark.parametrize(
    "dealname",
    [
        "3938-BC 2",
        "3938 - BC2",
        "3938 BC 2",
        "3938 - bc 2",
        "3938 - BC 02",
        "3938 - BC 0",
        "3938 - BC 2 Etude",
        "3938 - BC 2 -Etude",
        "3938 -  BC 2",
        "3938  - BC 2 - Etude",
        "3938\u00a0- BC 2",
    ],
)
def test_bc_forme_stricte_seulement(dealname: str) -> None:
    """§5.1.1 : seule l'écriture « NNNN - BC n » est reconnue — aucune variante tolérée,
    pas même des espaces multiples ou insécables.

    `BC 02` et `BC 0` sont refusés : un zéro de tête donnerait deux identifiants à un même BC.
    """
    with pytest.raises(AppError) as capture:
        deriver_identifiant(dealname, "BC")

    assert capture.value.code == "contract_type_mismatch"


# --- Type de contrat ----------------------------------------------------------------------


@pytest.mark.parametrize("valeur", [None, "", "  ", "Convention d'étude", "ce", "XX", 3])
def test_type_de_contrat_absent_ou_inconnu_refuse(valeur: object) -> None:
    """La propriété est obligatoire : jamais de repli sur « CE »."""
    with pytest.raises(AppError) as capture:
        lire_type_contrat(valeur)

    assert capture.value.code == "invalid_contract_type"
    assert capture.value.http_status == 400


@pytest.mark.parametrize(
    ("dealname", "type_contrat"),
    [
        ("3938 - BC 2", "CE"),
        ("3938 - BC 2", "CC"),
        ("3938-BC2 - Etude", "CE"),
        ("4117 - EDF", "BC"),
    ],
)
def test_type_contradictoire_avec_le_nom_refuse(dealname: str, type_contrat: str) -> None:
    """§5.1.1 : deviner lequel des deux se trompe reviendrait à choisir l'identifiant au hasard."""
    with pytest.raises(AppError) as capture:
        deriver_identifiant(dealname, type_contrat)

    assert capture.value.code == "contract_type_mismatch"
    assert capture.value.http_status == 409


# --- MET-14 : nom non conforme ------------------------------------------------------------


@pytest.mark.parametrize(
    "dealname",
    ["042", "Etude 0421 - Refonte", "ETIC 0421", "٠٤٢١ - chiffres arabes", "", "    "],
)
def test_met14_noms_refuses(dealname: str) -> None:
    with pytest.raises(AppError) as capture:
        deriver_identifiant(dealname, "CE")

    assert capture.value.code == "invalid_deal_name"
    assert capture.value.http_status == 400


def test_met14_dealname_absent_est_refuse_sans_500() -> None:
    with pytest.raises(AppError) as capture:
        deriver_identifiant(None, "CE")

    assert capture.value.code == "invalid_deal_name"


def test_met14_nom_tres_long_borne_dans_le_message() -> None:
    with pytest.raises(AppError) as capture:
        deriver_identifiant("X" * 5000, "CE")

    assert len(capture.value.details["dealname"]) < 200


def test_forme_canonique_des_numeros() -> None:
    """Forme canonique — miroir du `CHECK` de `etudes.numero`, par type.

    Contre les motifs de `core/constants.py` : ce sont eux que le nommage des dossiers Drive
    oppose à un identifiant avant de l'écrire (`integrations/drive.py`).
    """
    assert MOTIF_NUMERO_ETUDE.match("0421")
    assert MOTIF_NUMERO_ETUDE.match("39382")
    assert MOTIF_NUMERO_CONVENTION.match("0421")
    assert not MOTIF_NUMERO_CONVENTION.match("39382")
    assert MOTIF_NUMERO_BC.match("393812")
    assert not MOTIF_NUMERO_BC.match("3938")
    # Un bon de commande ne porte pas de rang nul : `39380` n'est pas le premier de l'étude 3938.
    assert not MOTIF_NUMERO_BC.match("39380")
    assert not MOTIF_NUMERO_ETUDE.match("421")
    # `\\A`/`\\Z` et non `^`/`$` : un saut de ligne final ne passe pas.
    assert not MOTIF_NUMERO_ETUDE.match("0421\n")


# --- MET-15 : écarts constatés, jamais corrigés ------------------------------------------


def test_met15_aucun_ecart_quand_tout_concorde() -> None:
    assert (
        constater_ecarts(
            numero_en_base="39382", type_en_base="BC", dealname="3938 - BC 2", type_contrat="BC"
        )
        == []
    )


def test_met15_renommage_constate_sans_lever() -> None:
    (ecart,) = constater_ecarts(
        numero_en_base="0421", type_en_base="CE", dealname="0422 - Autre", type_contrat="CE"
    )

    assert ecart.nature == "numero_divergent"
    assert ecart.erreur.code == "study_number_mismatch"
    assert ecart.details["numero_derive"] == "0422"


def test_met15_type_modifie_dans_hubspot_constate() -> None:
    (ecart,) = constater_ecarts(
        numero_en_base="4117", type_en_base="CC", dealname="4117 - EDF", type_contrat="CE"
    )

    assert ecart.nature == "type_contradictoire"
    assert ecart.erreur.code == "contract_type_mismatch"


def test_met15_nom_devenu_illisible_est_un_numero_divergent() -> None:
    (ecart,) = constater_ecarts(
        numero_en_base="0421", type_en_base="CE", dealname="Refonte", type_contrat="CE"
    )

    assert ecart.nature == "numero_divergent"
    assert ecart.erreur.code == "invalid_deal_name"


def test_met15_type_devenu_absent_est_un_type_contradictoire() -> None:
    (ecart,) = constater_ecarts(
        numero_en_base="0421", type_en_base="CE", dealname="0421 - Refonte", type_contrat=None
    )

    assert ecart.nature == "type_contradictoire"
    assert ecart.erreur.code == "invalid_contract_type"


def test_met15_deux_ecarts_simultanes() -> None:
    natures = {
        ecart.nature
        for ecart in constater_ecarts(
            numero_en_base="4117", type_en_base="CC", dealname="4118 - EDF", type_contrat="CE"
        )
    }

    assert natures == {"numero_divergent", "type_contradictoire"}


# --- MET-13 : voie unique ----------------------------------------------------------------


def test_met13_voie_unique_de_derivation() -> None:
    """Critère d'acceptation vérifiable par recherche : une seule fonction dérive l'identifiant.

    Aucun module applicatif autre que `numero_etude.py` ne découpe un nom de transaction
    (`dealname[:4]`, `.strip()[:4]`…) ni ne réimplémente la forme d'un bon de commande.
    """
    fautifs: list[str] = []
    for chemin in modules_applicatifs():
        if chemin.name == "numero_etude.py":
            continue
        for noeud in ast.walk(arbre_ast(chemin)):
            if (
                isinstance(noeud, ast.Subscript)
                and isinstance(noeud.slice, ast.Slice)
                and isinstance(noeud.value, ast.Name)
                and "dealname" in noeud.value.id
            ):
                fautifs.append(f"{chemin.relative_to(RACINE_APP)}:{noeud.lineno}")
            if (
                isinstance(noeud, ast.Constant)
                and isinstance(noeud.value, str)
                and (" - BC " in noeud.value and "(?P<" in noeud.value)
            ):
                fautifs.append(f"{chemin.relative_to(RACINE_APP)}:{noeud.lineno}")

    assert fautifs == [], f"dérivation hors de numero_etude.py : {fautifs}"

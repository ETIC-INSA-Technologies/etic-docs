"""Mapping rôle métier ↔ libellé d'association HubSpot — MET-03 (cahier §5.2).

Le piège du §5.2 est un risque contractuel, pas cosmétique : le rôle métier « client » porte
le nom interne HubSpot `signataire`, et le rôle métier « signataire » porte
`signataire_decideur`. Une confusion enverrait une convention d'étude au mauvais contact.
D'où deux familles de tests : la table elle-même, et l'invariant « la traduction n'existe
qu'à un seul endroit du code ».
"""

from __future__ import annotations

import pytest

from app.core.constants import ROLES_METIER
from app.core.errors import AppError
from app.services.roles_hubspot import (
    libelle_affiche,
    nom_interne_hubspot,
    noms_internes_hubspot,
    role_metier_connu,
    role_metier_depuis_nom_interne,
    roles_metier,
)
from tests.aides import RACINE_APP, litteraux_operants, modules_applicatifs

#: Le tableau §5.2 du cahier, recopié depuis le **cahier** et non depuis le code : un test
#: qui lirait le mapping qu'il vérifie ne vérifierait rien.
TABLEAU_5_2: dict[str, str] = {
    "client": "signataire",
    "intervenant": "intervenant",
    "signataire": "signataire_decideur",
    "payeur": "payeur",
}

#: Noms internes HubSpot qui ne coïncident avec aucune clé de rôle métier : ce sont eux qui
#: trahissent une traduction faite hors du module de mapping.
NOMS_INTERNES_DISTINCTIFS = sorted(set(TABLEAU_5_2.values()) - set(TABLEAU_5_2))


@pytest.mark.parametrize(("role", "nom_interne"), sorted(TABLEAU_5_2.items()))
def test_met03_mapping_conforme_au_tableau(role: str, nom_interne: str) -> None:
    """MET-03 : rôle métier → nom interne, exactement comme le tableau §5.2."""
    assert nom_interne_hubspot(role) == nom_interne


def test_met03_le_client_porte_le_nom_interne_signataire() -> None:
    """MET-03 : le piège, isolé — « client » ↔ `signataire` côté HubSpot."""
    assert nom_interne_hubspot("client") == "signataire"
    assert role_metier_depuis_nom_interne("signataire") == "client"


def test_met03_le_signataire_porte_le_nom_interne_signataire_decideur() -> None:
    """MET-03 : l'autre moitié du piège — « signataire » ↔ `signataire_decideur`."""
    assert nom_interne_hubspot("signataire") == "signataire_decideur"
    assert role_metier_depuis_nom_interne("signataire_decideur") == "signataire"


@pytest.mark.parametrize("role", sorted(TABLEAU_5_2))
def test_met03_mapping_bijectif(role: str) -> None:
    """MET-03 : aller-retour sans perte — le mapping est une bijection."""
    assert role_metier_depuis_nom_interne(nom_interne_hubspot(role)) == role


def test_met03_bijection_sans_collision() -> None:
    """MET-03 : deux rôles ne peuvent pas partager un nom interne."""
    assert len(set(noms_internes_hubspot())) == len(roles_metier())
    assert sorted(roles_metier()) == sorted(ROLES_METIER)
    assert sorted(noms_internes_hubspot()) == sorted(TABLEAU_5_2.values())


def test_met03_couverture_exacte_des_roles_metier() -> None:
    """MET-03 : le mapping couvre exactement le `CHECK` de `types_document.role_destinataire`."""
    assert set(roles_metier()) == set(ROLES_METIER)


def test_met03_role_inconnu_refuse_explicitement() -> None:
    """MET-03 : aucun repli — un rôle inconnu est une requête invalide, pas un `None` silencieux."""
    with pytest.raises(AppError) as capture:
        nom_interne_hubspot("tresorier")

    assert capture.value.code == "invalid_request"

    with pytest.raises(AppError):
        role_metier_depuis_nom_interne("signataire_principal")

    with pytest.raises(AppError):
        libelle_affiche("tresorier")


def test_met03_libelle_hubspot_hors_perimetre_ignore_sans_erreur() -> None:
    """MET-03 : un libellé hors périmètre ne doit pas faire échouer une synchronisation (NFR-06)."""
    assert role_metier_connu("signataire_decideur") == "signataire"
    assert role_metier_connu("prescripteur") is None


def test_met03_libelles_affiches_couvrent_tous_les_roles() -> None:
    """MET-03 : la colonne « Libellé affiché » du tableau §5.2, informative mais complète."""
    assert {role: libelle_affiche(role) for role in roles_metier()} == {
        "client": "Client.e",
        "intervenant": "Intervenant.e",
        "signataire": "Signataire",
        "payeur": "payeur",
    }


def test_met03_aucun_nom_interne_hubspot_hors_du_module_de_mapping() -> None:
    """MET-03 : critère d'acceptation vérifiable **par recherche dans le code**.

    Un nom interne distinctif (`signataire_decideur`) ne doit apparaître comme chaîne
    *opérante* que dans `services/roles_hubspot.py`. Les docstrings d'avertissement qui le
    citent sont exclues de l'analyse : de la prose n'est pas une traduction.
    """
    module_autorise = RACINE_APP / "services" / "roles_hubspot.py"
    fautifs: dict[str, list[str]] = {}

    for module in modules_applicatifs():
        if module == module_autorise:
            continue
        presents = [
            nom for nom in NOMS_INTERNES_DISTINCTIFS if nom in set(litteraux_operants(module))
        ]
        if presents:
            fautifs[str(module.relative_to(RACINE_APP))] = presents

    assert fautifs == {}, (
        "MET-03 : des noms internes HubSpot sont manipulés hors de services/roles_hubspot.py — "
        f"{fautifs}"
    )


def test_met03_les_valeurs_stockees_sont_des_roles_metier() -> None:
    """MET-03 : la base ne stocke que des clés de rôle métier (`DATABASE.md` §2)."""
    assert set(ROLES_METIER).isdisjoint(NOMS_INTERNES_DISTINCTIFS)

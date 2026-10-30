"""Mapping rôle métier ↔ libellé d'association HubSpot — MET-03 (cahier §5.2).

Le piège du §5.2 est un risque contractuel, pas cosmétique : le rôle métier « client » porte
le nom interne HubSpot `signataire`, et le rôle métier « signataire » porte
`signataire_decideur`. Une confusion enverrait une convention d'étude au mauvais contact.
Second piège, corrigé le 2026-10-14 : l'API ne sert que le **libellé affiché** (« Client.e »),
jamais le nom interne — un mapping sur les noms internes ne reconnaît aucun contact.
D'où trois familles de tests : la table elle-même, la lecture d'une vraie réponse de l'API, et
l'invariant « la traduction n'existe qu'à un seul endroit du code ».
"""

from __future__ import annotations

import httpx
import pytest
import respx

from app.core.constants import ROLES_METIER
from app.core.errors import AppError
from app.integrations.hubspot import HubSpotClient
from app.services import coherence_json
from app.services.roles_hubspot import (
    libelle_hubspot,
    role_metier_connu,
    role_metier_depuis_libelle,
    roles_metier,
)
from tests import HOTE_HUBSPOT
from tests.aides import RACINE_APP, litteraux_operants, modules_applicatifs

#: Le tableau §5.2 du cahier, colonne « Libellé affiché », recopié depuis le **cahier** et non
#: depuis le code : un test qui lirait le mapping qu'il vérifie ne vérifierait rien.
TABLEAU_5_2: dict[str, str] = {
    "client": "Client.e",
    "intervenant": "Intervenant.e",
    "signataire": "Signataire",
    "payeur": "payeur",
}

#: Libellés qui ne coïncident avec aucune clé de rôle métier : ce sont eux qui trahissent une
#: traduction faite hors du module de mapping.
LIBELLES_DISTINCTIFS = sorted(set(TABLEAU_5_2.values()) - set(TABLEAU_5_2))


@pytest.mark.parametrize(("role", "libelle"), sorted(TABLEAU_5_2.items()))
def test_met03_mapping_conforme_au_tableau(role: str, libelle: str) -> None:
    """MET-03 : rôle métier → libellé affiché, exactement comme le tableau §5.2."""
    assert libelle_hubspot(role) == libelle


def test_met03_le_client_n_est_pas_le_signataire() -> None:
    """MET-03 : le piège, isolé — « Client.e » est le client, « Signataire » le signataire."""
    assert role_metier_depuis_libelle("Client.e") == "client"
    assert role_metier_depuis_libelle("Signataire") == "signataire"


@pytest.mark.parametrize(
    "libelle",
    [
        # Noms internes : jamais servis par l'API. Les prendre pour des libellés serait le
        # piège du §5.2 à l'envers (`signataire` lu comme le signataire des documents).
        "signataire",
        "intervenant",
        "signataire_decideur",
        # Libellé comparé tel quel : le point d'« Intervenant.e » en fait partie.
        "intervenant.e",
        "Intervenant·e",
        "Intervenante",
        "Intervenant",
    ],
)
def test_met03_ni_nom_interne_ni_variante_ne_designe_un_role(libelle: str) -> None:
    assert role_metier_connu(libelle) is None


@pytest.mark.parametrize("role", sorted(TABLEAU_5_2))
def test_met03_mapping_bijectif(role: str) -> None:
    """MET-03 : aller-retour sans perte — le mapping est une bijection."""
    assert role_metier_depuis_libelle(libelle_hubspot(role)) == role


def test_met03_bijection_sans_collision() -> None:
    """MET-03 : deux rôles ne peuvent pas partager un libellé."""
    libelles = [libelle_hubspot(role) for role in roles_metier()]
    assert len(set(libelles)) == len(roles_metier())
    assert sorted(roles_metier()) == sorted(ROLES_METIER)
    assert sorted(libelles) == sorted(TABLEAU_5_2.values())


def test_met03_couverture_exacte_des_roles_metier() -> None:
    """MET-03 : le mapping couvre exactement le `CHECK` de `types_document.role_destinataire`."""
    assert set(roles_metier()) == set(ROLES_METIER)


def test_met03_role_inconnu_refuse_explicitement() -> None:
    """MET-03 : aucun repli — un rôle inconnu est une requête invalide, pas un `None` silencieux."""
    with pytest.raises(AppError) as capture:
        libelle_hubspot("tresorier")

    assert capture.value.code == "invalid_request"

    with pytest.raises(AppError):
        role_metier_depuis_libelle("Signataire principal")


def test_met03_libelle_hubspot_hors_perimetre_ignore_sans_erreur() -> None:
    """MET-03 : un libellé hors périmètre ne doit pas faire échouer une synchronisation (NFR-06)."""
    assert role_metier_connu("Signataire") == "signataire"
    assert role_metier_connu("Prescripteur") is None


async def test_met03_les_libelles_servis_par_l_api_designent_les_quatre_roles(
    respx_router: respx.MockRouter,
) -> None:
    """De la lecture des associations, telle que HubSpot la sert, aux rôles : le chemin réel.

    `associationTypes[].label` porte le libellé **affiché** ; l'association non libellée
    (`HUBSPOT_DEFINED`, `label: null`) l'accompagne toujours et ne désigne rien.
    """
    non_libellee = {"category": "HUBSPOT_DEFINED", "typeId": 3, "label": None}
    respx_router.route(
        method="GET", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/deals/D/associations/contacts"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    {
                        "toObjectId": 10 + rang,
                        "associationTypes": [
                            non_libellee,
                            {"category": "USER_DEFINED", "typeId": 40 + rang, "label": libelle},
                        ],
                    }
                    for rang, libelle in enumerate(TABLEAU_5_2.values())
                ]
            },
        )
    )

    contacts = await HubSpotClient().contacts_associes("D", proprietes=())

    assert [role_metier_connu(libelle) for c in contacts for libelle in c.libelles] == list(
        TABLEAU_5_2
    )
    assert coherence_json.identifiants_par_role(contacts) == {
        "intervenants": ["11"],
        "clients": ["10"],
    }


def test_met03_aucun_libelle_hubspot_hors_du_module_de_mapping() -> None:
    """MET-03 : critère d'acceptation vérifiable **par recherche dans le code**.

    Un libellé distinctif (« Signataire ») ne doit apparaître comme chaîne *opérante* que dans
    `services/roles_hubspot.py`. Les docstrings d'avertissement qui le citent sont exclues de
    l'analyse : de la prose n'est pas une traduction. `core/libelles.py` l'est aussi : il porte
    les mots que l'interface affiche, qui peuvent coïncider avec un libellé sans rien comparer.
    Le nom interne `signataire_decideur`, lui, n'est opérant nulle part, module de mapping
    compris : l'API ne le sert pas, le comparer ne reconnaîtrait aucun contact.
    """
    exclus = {RACINE_APP / "services" / "roles_hubspot.py", RACINE_APP / "core" / "libelles.py"}
    fautifs: dict[str, list[str]] = {}

    for module in modules_applicatifs():
        litteraux = set(litteraux_operants(module))
        interdits = ["signataire_decideur"] + ([] if module in exclus else LIBELLES_DISTINCTIFS)
        presents = [nom for nom in interdits if nom in litteraux]
        if presents:
            fautifs[str(module.relative_to(RACINE_APP))] = presents

    assert fautifs == {}, (
        "MET-03 : des libellés HubSpot sont manipulés hors de services/roles_hubspot.py — "
        f"{fautifs}"
    )

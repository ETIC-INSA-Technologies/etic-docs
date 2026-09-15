"""Contexte d'étude agrégé — GEN-01, AUTH-07, MET-03, NFR-06.

Critère d'acceptation de GEN-01 : « pour une étude de test, le service retourne un contexte
complet et typé, couvert par des tests, prêt à être consommé par la génération future ».
Ces tests l'exercent **par HTTP**, sources externes simulées au niveau réseau (`respx`) : ce
sont les vrais clients HubSpot et annuaire qui sont traversés, pas des doublures.

Le second axe est NFR-06 : une source indisponible dégrade le contexte, elle ne le fait pas
échouer — et surtout, elle n'est jamais remplacée par une valeur par défaut.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests.aides import erreur

CHEMIN = "/api/v1/etudes/{etude_id}/contexte"

PRESIDENT = {"id": 12, "first_name": "Alex", "last_name": "Martin", "position": "Président"}
SECRETAIRE = {"id": 13, "first_name": "Sam", "last_name": "Durand", "position": "SG"}
TRESORIER = {"id": 14, "first_name": "Noa", "last_name": "Petit", "position": "Trésorier"}

#: Libellés d'association **bruts** tels que HubSpot les sert (§5.2). Rappel du piège :
#: `signataire` désigne le *client*, et le signataire des documents porte `signataire_decideur`.
CONTACTS = (
    ("C-1", ("signataire",), {"email": "client@exemple.fr"}),
    ("C-2", ("intervenant",), {"firstname": "Camille"}),
    ("C-3", ("signataire_decideur", "payeur"), {}),
    ("C-4", ("libelle_hors_perimetre",), {}),
)


def _contexte(client, entetes, etude_id: int):
    return client.get(CHEMIN.format(etude_id=etude_id), headers=entetes)


def _texte(corps: Any) -> str:
    """Réponse entière en texte — pour affirmer qu'une chaîne n'y apparaît **nulle part**."""
    return json.dumps(corps, ensure_ascii=False)


def test_gen01_contexte_complet_et_type(
    client,
    entetes_manage,
    make_etude,
    sources_externes,
    contacts_hubspot,
    entreprise_hubspot,
    officiers_annuaire,
):
    """Les cinq sources de GEN-01 sont présentes dans une même réponse typée."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    sources_externes()
    contacts_hubspot(CONTACTS)
    entreprise_hubspot("E-9", proprietes={"name": "Cliente SAS", "city": "Lyon"})
    officiers_annuaire(PRESIDENT, SECRETAIRE, TRESORIER)

    reponse = _contexte(client, entetes_manage, etude.id)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["etude"]["numero"] == "0421"
    assert corps["transaction"]["dealname"] == "0421 - Transaction"
    assert corps["entreprise"]["nom"] == "Cliente SAS"
    assert corps["officiers"]["president"]["prenom"] == "Alex"
    assert corps["officiers"]["tresorier"]["membre_id"] == "14"
    assert corps["sources_indisponibles"] == []
    assert corps["genere_le"]


def test_met03_les_roles_sont_traduits_et_jamais_les_noms_internes(
    client, entetes_manage, make_etude, sources_externes, contacts_hubspot
):
    """§5.2 : `signataire` côté HubSpot est le **client**, `signataire_decideur` le signataire.

    Confondre les deux enverrait une convention au mauvais contact. Ce test est le garde-fou
    de bout en bout de cette traduction.
    """
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    sources_externes()
    contacts_hubspot(CONTACTS)

    corps = _contexte(client, entetes_manage, etude.id).json()

    par_contact = {
        (contact["hubspot_contact_id"], contact["role_metier"]) for contact in corps["contacts"]
    }
    assert ("C-1", "client") in par_contact
    assert ("C-2", "intervenant") in par_contact
    # Un contact à deux libellés connus apparaît une fois par rôle.
    assert ("C-3", "signataire") in par_contact
    assert ("C-3", "payeur") in par_contact
    # Un libellé hors périmètre n'est ni traduit ni masqué.
    assert ("C-4", None) in par_contact
    # Aucun nom interne HubSpot ne ressort dans le contrat.
    assert "signataire_decideur" not in _texte(corps)


def test_auth07_un_siege_vacant_vaut_null_et_non_une_erreur(
    client, entetes_manage, make_etude, sources_externes, officiers_annuaire
):
    """AUTH-07 : un poste non pourvu est un état normal de l'annuaire."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    sources_externes()
    officiers_annuaire(PRESIDENT, None, TRESORIER)

    corps = _contexte(client, entetes_manage, etude.id).json()

    assert corps["officiers"]["secretaire_general"] is None
    assert corps["sources_indisponibles"] == []


@pytest.mark.parametrize(
    ("source_en_panne", "attendu"),
    [("hubspot", "hubspot"), ("annuaire", "annuaire")],
)
def test_nfr06_une_source_indisponible_degrade_sans_faire_echouer(
    client,
    entetes_manage,
    make_etude,
    transaction_hubspot,
    contacts_hubspot,
    entreprise_hubspot,
    officiers_annuaire,
    source_en_panne: str,
    attendu: str,
):
    """NFR-06 : contexte partiel **explicitement marqué**, jamais d'échec en bloc.

    Et surtout : aucune valeur par défaut n'est inventée pour la source manquante — un nom de
    président par défaut finirait imprimé dans une convention signée.
    """
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(statut_http=503 if source_en_panne == "hubspot" else None)
    contacts_hubspot(CONTACTS, statut_http=503 if source_en_panne == "hubspot" else None)
    entreprise_hubspot()
    officiers_annuaire(PRESIDENT, statut_http=503 if source_en_panne == "annuaire" else None)

    reponse = _contexte(client, entetes_manage, etude.id)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["sources_indisponibles"] == [attendu]
    if attendu == "hubspot":
        assert corps["transaction"] is None
        assert corps["contacts"] == []
    else:
        assert corps["officiers"]["president"] is None


def test_nfr06_les_deux_sources_en_panne_donnent_un_contexte_vide_mais_valide(
    client,
    entetes_manage,
    make_etude,
    transaction_hubspot,
    contacts_hubspot,
    entreprise_hubspot,
    officiers_annuaire,
):
    """Le contexte reste typé et lisible : c'est l'étude qui fait foi, pas les sources."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(statut_http=503)
    contacts_hubspot(statut_http=503)
    entreprise_hubspot()
    officiers_annuaire(statut_http=503)

    corps = _contexte(client, entetes_manage, etude.id).json()

    assert sorted(corps["sources_indisponibles"]) == ["annuaire", "hubspot"]
    assert corps["etude"]["numero"] == "0421"


def test_gen01_le_json_d_etude_est_joint_quand_il_existe(
    client, entetes_manage, make_etude, sources_externes
):
    """Le contexte porte le JSON d'étude et sa fraîcheur : la génération en dépendra (MET-10)."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    sources_externes()
    client.put(
        f"/api/v1/etudes/{etude.id}/json",
        headers=entetes_manage,
        json={"payload": {"synthese": {"description": "Refonte"}}},
    )

    corps = _contexte(client, entetes_manage, etude.id).json()

    assert corps["json_etude"]["payload"]["synthese"]["description"] == "Refonte"
    assert corps["json_etude"]["fraicheur"]["sync_source"] == "admin"


def test_gen01_une_etude_sans_json_donne_un_contexte_sans_json(
    client, entetes_manage, make_etude, sources_externes
):
    """`null` explicite plutôt qu'un JSON vide inventé."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    sources_externes()

    corps = _contexte(client, entetes_manage, etude.id).json()

    assert corps["json_etude"] is None


def test_gen01_une_etude_inexistante_repond_404(client, entetes_manage):
    reponse = _contexte(client, entetes_manage, 999999)

    assert reponse.status_code == 404
    assert erreur(reponse)["code"] == "not_found"

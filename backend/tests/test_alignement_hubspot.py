"""Alignement d'une étude sur sa transaction HubSpot, et rattachement — cahier §5.1.1.

Cas d'origine : HubSpot mal renseigné à la création (type de contrat, nom), puis corrigé. La
transaction dit alors la réalité, et c'est l'étude qui doit la suivre — sur action explicite de
la carte, jamais automatiquement.

Propriétés vérifiées :

- ce que l'étude adopte est **relu dans HubSpot**, jamais transmis par la carte ; `write` suffit ;
- identifiant, type, convention cadre, JSON et dossier Drive suivent ; l'incohérence est levée ;
- une étude dont la transaction a disparu se rattache à celle qui en revendique l'identifiant ;
- les refus certains ne sont pas proposés : identifiant pris, convention cadre avec des BC,
  transaction détentrice qui désigne toujours l'étude, nom ou type non conformes.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.models import Etude, Incoherence
from app.services import etudes
from tests.aides import chemin_avec_params, erreur, evenements_audit

ALIGNER = "/api/v1/carte/aligner-etude"
RATTACHER = "/api/v1/carte/rattacher-etude"
CONTEXTE = "/api/v1/carte/contexte"


@pytest.fixture(autouse=True)
def _liaison(make_liaison, contacts_hubspot) -> None:
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    contacts_hubspot()


def _poster(client, entetes_carte, entetes_droits, route: str, deal_id: str):
    chemin = chemin_avec_params(route, userId="HS-1")
    corps = json.dumps({"hubspot_deal_id": deal_id}).encode()
    return client.post(
        chemin,
        content=corps,
        headers={
            **entetes_carte(chemin, methode="POST", corps=corps),
            **entetes_droits,
            "Content-Type": "application/json",
        },
    )


def _carte(client, entetes_carte, entetes_droits, deal_id: str) -> dict[str, Any]:
    chemin = chemin_avec_params(CONTEXTE, hubspot_deal_id=deal_id, userId="HS-1")
    reponse = client.get(chemin, headers={**entetes_carte(chemin), **entetes_droits})
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def _relire(db: Session, etude_id: int) -> Etude:
    db.expire_all()
    return db.get(Etude, etude_id)


@pytest.fixture
def aligner(client, entetes_carte, entetes_write):
    return lambda deal_id, entetes=entetes_write: _poster(
        client, entetes_carte, entetes, ALIGNER, deal_id
    )


@pytest.fixture
def carte(client, entetes_carte, entetes_write):
    return lambda deal_id: _carte(client, entetes_carte, entetes_write, deal_id)


# --- Type de contrat -------------------------------------------------------------------------


def test_une_ce_devient_la_cc_que_porte_hubspot(
    aligner, carte, transaction_hubspot, make_etude, db: Session
):
    """Le cas d'origine, de bout en bout : correction proposée, appliquée, bandeau levé."""
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-4117", type_contrat="CE")
    transaction_hubspot("4117 - EDF", type_contrat="CC")

    contexte = carte("DEAL-4117")
    assert [i["nature"] for i in contexte["incoherences"]] == ["type_contradictoire"]
    assert contexte["correction"] == {
        "action": "aligner_etude",
        "libelle": "Passer l'étude en Convention cadre",
    }

    reponse = aligner("DEAL-4117")

    assert reponse.status_code == 200, reponse.text
    assert (reponse.json()["numero"], reponse.json()["type_contrat"]) == ("4117", "CC")
    assert _relire(db, etude.id).type_contrat == "CC"
    assert db.query(Incoherence).one().levee_at is not None
    (entree,) = evenements_audit(db, action="etude.alignement_hubspot")
    assert entree.acteur_type == "membre"
    assert (entree.details["ancien_type"], entree.details["nouveau_type"]) == ("CE", "CC")
    apres = carte("DEAL-4117")
    assert (apres["incoherences"], apres["correction"]) == ([], None)


def test_le_json_d_etude_reprend_la_nouvelle_identite(
    client, aligner, entetes_manage, transaction_hubspot, make_etude
):
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-4117", type_contrat="CE")
    transaction_hubspot("4118 - EDF", type_contrat="CC")

    assert aligner("DEAL-4117").status_code == 200

    json_etude = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()
    assert json_etude["payload"]["etude"]["numero"] == "4118"
    assert json_etude["payload"]["etude"]["type_contrat"] == "CC"


def test_sans_ecart_rien_n_est_reecrit(aligner, transaction_hubspot, make_etude, db: Session):
    """Double clic : ni erreur, ni seconde entrée d'audit."""
    make_etude(numero="4117", hubspot_deal_id="DEAL-4117", type_contrat="CE")
    transaction_hubspot("4117 - EDF", type_contrat="CC")

    for _ in range(2):
        assert aligner("DEAL-4117").status_code == 200

    assert len(evenements_audit(db, action="etude.alignement_hubspot")) == 1


# --- Identifiant -----------------------------------------------------------------------------


def test_une_etude_creee_sous_un_mauvais_numero_se_renumerote(
    aligner, carte, transaction_hubspot, make_etude, db: Session
):
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-4117")
    transaction_hubspot("4118 - EDF")

    assert carte("DEAL-4117")["correction"]["libelle"] == "Renuméroter l'étude en 4118"

    assert aligner("DEAL-4117").status_code == 200

    assert _relire(db, etude.id).numero == "4118"
    (entree,) = evenements_audit(db, action="etude.alignement_hubspot")
    assert (entree.details["ancien_numero"], entree.details["nouveau_numero"]) == ("4117", "4118")
    assert carte("DEAL-4117")["incoherences"] == []


def test_le_dossier_drive_suit_l_etude_et_sert_aux_imports_suivants(
    client,
    aligner,
    entetes_manage,
    transaction_hubspot,
    make_etude,
    make_type_document,
    drive_simule,
    db: Session,
):
    """Dossier désigné par son nom : sans renommage, l'import suivant en créerait un second."""
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-4117", type_contrat="CE")
    type_document = make_type_document(code="CC")
    route = transaction_hubspot("4117 - EDF", type_contrat="CE")

    def _importer():
        return client.post(
            "/api/v1/documents",
            headers=entetes_manage,
            files={"fichier": ("convention.pdf", b"%PDF-1.7", "application/pdf")},
            data={"etude_id": etude.id, "type_document_id": type_document.id},
        )

    assert _importer().status_code == 201
    route.side_effect = None
    transaction_hubspot("4118 - EDF", type_contrat="CC")

    assert aligner("DEAL-4117").status_code == 200
    assert _importer().status_code == 201

    dossiers = {nom for (_, nom) in drive_simule.dossiers}
    assert "4118 - CC" in dossiers
    assert "4117 - CE" not in dossiers
    crees = [
        a["body"]["name"] for a in drive_simule.parametres("create") if "mimeType" in a["body"]
    ]
    assert crees.count("4117 - CE") == 1
    assert "4118 - CC" not in crees
    (entree,) = evenements_audit(db, action="etude.alignement_hubspot")
    assert entree.details["dossier_drive_renomme"]


def test_l_ancien_nom_du_dossier_ne_designe_plus_le_dossier_renomme(
    client,
    aligner,
    entetes_manage,
    transaction_hubspot,
    make_etude,
    make_type_document,
    drive_simule,
):
    """Le renommage passe par le client Drive **partagé** : c'est lui qui garde en cache les
    dossiers déjà résolus. Renommé par un client à part, le dossier resterait connu du cache
    sous son ancien nom, et une nouvelle étude reprenant cet identifiant verserait ses
    documents dans le dossier d'une autre."""
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-4117", type_contrat="CE")
    type_document = make_type_document(code="CC")
    route = transaction_hubspot("4117 - EDF", type_contrat="CE")

    def _importer(etude_id: int):
        return client.post(
            "/api/v1/documents",
            headers=entetes_manage,
            files={"fichier": ("convention.pdf", b"%PDF-1.7", "application/pdf")},
            data={"etude_id": etude_id, "type_document_id": type_document.id},
        )

    assert _importer(etude.id).status_code == 201
    route.side_effect = None
    transaction_hubspot("4118 - EDF", type_contrat="CC")
    assert aligner("DEAL-4117").status_code == 200
    dossier_renomme = next(
        identifiant for (_, nom), identifiant in drive_simule.dossiers.items() if nom == "4118 - CC"
    )

    successeur = make_etude(numero="4117", hubspot_deal_id="DEAL-4117-BIS", type_contrat="CE")
    assert _importer(successeur.id).status_code == 201

    crees = [
        a["body"]["name"] for a in drive_simule.parametres("create") if "mimeType" in a["body"]
    ]
    assert crees.count("4117 - CE") == 2
    dernier_fichier = drive_simule.fichiers[-1]
    assert dossier_renomme not in dernier_fichier["parents"]


def test_sans_document_drive_n_est_pas_sollicite(
    aligner, transaction_hubspot, make_etude, drive_simule
):
    make_etude(numero="4117", hubspot_deal_id="DEAL-4117")
    transaction_hubspot("4118 - EDF")

    assert aligner("DEAL-4117").status_code == 200
    assert drive_simule.appels == []


def test_un_identifiant_deja_pris_n_est_ni_propose_ni_applique(
    aligner, carte, transaction_hubspot, make_etude, db: Session
):
    """Deux transactions désignent alors la même étude : c'est à HubSpot de trancher."""
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-4117")
    make_etude(numero="4118", hubspot_deal_id="DEAL-4118")
    transaction_hubspot(
        transactions={"DEAL-4117": ("4118 - EDF", "CE"), "DEAL-4118": ("4118 - Autre", "CE")}
    )

    assert carte("DEAL-4117")["correction"] is None

    reponse = aligner("DEAL-4117")

    assert reponse.status_code == 409
    assert erreur(reponse)["code"] == "study_identifier_taken"
    assert _relire(db, etude.id).numero == "4117"
    assert evenements_audit(db, action="etude.alignement_hubspot") == []


def test_une_transaction_non_conforme_ne_propose_rien(
    aligner, carte, transaction_hubspot, make_etude, db: Session
):
    """Type BC sans nom de BC : c'est la transaction qui est fausse, pas l'étude."""
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-4117")
    transaction_hubspot("4117 - EDF", type_contrat="BC")

    assert carte("DEAL-4117")["correction"] is None

    reponse = aligner("DEAL-4117")

    assert reponse.status_code == 409
    assert erreur(reponse)["code"] == "contract_type_mismatch"
    assert _relire(db, etude.id).type_contrat == "CE"


# --- Bons de commande et conventions cadres ------------------------------------------------


def test_une_ce_qui_etait_un_bc_rejoint_sa_convention_cadre(
    aligner, carte, transaction_hubspot, recherche_hubspot, make_etude, db: Session
):
    """L'étude libère l'identifiant de la CC, qui est créée depuis HubSpot dans la foulée."""
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-BC", type_contrat="CE")
    transaction_hubspot(
        transactions={
            "DEAL-BC": ("4117 - BC 1 - Étude", "BC"),
            "DEAL-CC": ("4117 - EDF", "CC"),
        }
    )
    recherche_hubspot((("DEAL-CC", "4117 - EDF", "CC"),))

    assert carte("DEAL-BC")["correction"]["libelle"] == "Passer l'étude en 41171 (Bon de commande)"

    reponse = aligner("DEAL-BC")

    assert reponse.status_code == 200, reponse.text
    bc = _relire(db, etude.id)
    convention = db.get(Etude, bc.convention_cadre_id)
    assert (bc.numero, bc.type_contrat) == ("41171", "BC")
    assert (convention.numero, convention.type_contrat, convention.hubspot_deal_id) == (
        "4117",
        "CC",
        "DEAL-CC",
    )
    (entree,) = evenements_audit(db, action="etude.alignement_hubspot")
    assert entree.details["nouvelle_convention_cadre"] == "4117"


def test_un_bc_change_de_convention_cadre(aligner, transaction_hubspot, make_etude, db: Session):
    ancienne = make_etude(numero="4117", type_contrat="CC")
    nouvelle = make_etude(numero="4118", type_contrat="CC")
    bc = make_etude(
        numero="41171", hubspot_deal_id="DEAL-BC", type_contrat="BC", convention_cadre=ancienne
    )
    transaction_hubspot(transactions={"DEAL-BC": ("4118 - BC 1", "BC")})

    assert aligner("DEAL-BC").status_code == 200

    bc = _relire(db, bc.id)
    assert (bc.numero, bc.convention_cadre_id) == ("41181", nouvelle.id)


def test_une_cc_qui_encadre_des_bc_ne_bouge_pas(
    aligner, carte, transaction_hubspot, make_etude, db: Session
):
    convention = make_etude(numero="4117", hubspot_deal_id="DEAL-4117", type_contrat="CC")
    make_etude(numero="41171", type_contrat="BC", convention_cadre=convention)
    transaction_hubspot(transactions={"DEAL-4117": ("4117 - EDF", "CE")})

    assert carte("DEAL-4117")["correction"] is None

    reponse = aligner("DEAL-4117")

    assert reponse.status_code == 409
    assert erreur(reponse)["code"] == "contract_type_mismatch"
    assert erreur(reponse)["details"]["bons_de_commande"] == ["41171"]
    assert _relire(db, convention.id).type_contrat == "CC"


# --- Rattachement à une autre transaction ---------------------------------------------------


def _creer(client, entetes_carte, entetes_write, deal_id: str):
    return _poster(client, entetes_carte, entetes_write, "/api/v1/carte/etudes", deal_id)


def test_une_etude_orpheline_se_rattache_a_la_transaction_qui_la_revendique(
    client, entetes_carte, entetes_write, carte, transaction_hubspot, make_etude, db: Session
):
    """Transaction d'origine supprimée ; la bonne transaction se voit refuser la création."""
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-A", type_contrat="CE")
    # DEAL-A absent : HubSpot répond 404. DEAL-B est une CC — le type suivra.
    transaction_hubspot(transactions={"DEAL-B": ("4117 - EDF", "CC")})
    assert _creer(client, entetes_carte, entetes_write, "DEAL-B").status_code == 409

    contexte = carte("DEAL-B")
    assert contexte["correction"] == {
        "action": "rattacher_etude",
        "libelle": "Rattacher l'étude 4117 à cette transaction",
    }
    assert "rattachez-la" in contexte["incoherences"][0]["message"]

    reponse = _poster(client, entetes_carte, entetes_write, RATTACHER, "DEAL-B")

    assert reponse.status_code == 200, reponse.text
    etude = _relire(db, etude.id)
    assert (etude.hubspot_deal_id, etude.numero, etude.type_contrat) == ("DEAL-B", "4117", "CC")
    (rattachement,) = evenements_audit(db, action="etude.rattachement")
    assert rattachement.details["ancienne_transaction"] == "DEAL-A"
    assert len(evenements_audit(db, action="etude.alignement_hubspot")) == 1
    apres = carte("DEAL-B")
    assert apres["etude"]["numero"] == "4117"
    assert (apres["incoherences"], apres["correction"]) == ([], None)


def test_pas_de_rattachement_tant_que_l_autre_transaction_revendique_l_etude(
    client, entetes_carte, entetes_write, carte, transaction_hubspot, make_etude, db: Session
):
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-A")
    transaction_hubspot(
        transactions={"DEAL-A": ("4117 - EDF", "CE"), "DEAL-B": ("4117 - Doublon", "CE")}
    )
    _creer(client, entetes_carte, entetes_write, "DEAL-B")

    assert carte("DEAL-B")["correction"] is None

    reponse = _poster(client, entetes_carte, entetes_write, RATTACHER, "DEAL-B")

    assert reponse.status_code == 409
    assert erreur(reponse)["code"] == "study_identifier_taken"
    assert _relire(db, etude.id).hubspot_deal_id == "DEAL-A"


def test_une_transaction_fusionnee_ne_revendique_plus_son_etude(make_etude):
    """HubSpot rend la transaction survivante d'une fusion, sous son propre identifiant."""
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-A")

    class _HubSpotFusion:
        async def transaction(self, deal_id: str) -> dict[str, Any]:
            return {
                "id": "DEAL-B",
                "properties": {"dealname": "4117 - EDF", "type_de_contrat": "CE"},
            }

    assert asyncio.run(etudes.transaction_revendique(_HubSpotFusion(), etude)) is False


# --- Droits ---------------------------------------------------------------------------------


@pytest.mark.parametrize("route", [ALIGNER, RATTACHER])
def test_un_read_ne_corrige_rien(
    client, entetes_carte, entetes_read, transaction_hubspot, make_etude, db: Session, route
):
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-4117")
    transaction_hubspot("4118 - EDF", type_contrat="CC")

    reponse = _poster(client, entetes_carte, entetes_read, route, "DEAL-4117")

    assert reponse.status_code == 403
    assert _relire(db, etude.id).numero == "4117"


def test_aligner_une_transaction_sans_etude(aligner):
    reponse = aligner("DEAL-9999")

    assert reponse.status_code == 404
    assert erreur(reponse)["code"] == "not_found"

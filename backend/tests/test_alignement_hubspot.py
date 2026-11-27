"""Alignement d'une étude sur sa transaction HubSpot, et rattachement — cahier §5.1.1.

Cas d'origine : HubSpot mal renseigné à la création (type de contrat, nom), puis corrigé. La
transaction dit alors la réalité, et c'est l'étude qui doit la suivre — sur action explicite de
la carte, jamais automatiquement.

Propriétés vérifiées :

- ce que l'étude adopte est **relu dans HubSpot**, jamais transmis par la carte : `/corriger`
  ne reçoit que la transaction et l'action choisie, recalcule les corrections proposées et
  refuse une action qui n'en est pas ; `write` suffit ;
- une même incohérence peut proposer les deux sens : l'étude suit HubSpot, ou HubSpot reçoit
  le type de contrat de l'étude (si son nom le permet), ou les dates et la garantie corrigées
  dans le JSON d'étude ;
- identifiant, type, convention cadre, JSON et dossier Drive suivent ; l'incohérence est levée ;
- une étude dont la transaction a disparu se rattache à celle qui en revendique l'identifiant ;
- les refus certains ne sont pas proposés : identifiant pris, convention cadre avec des BC,
  transaction détentrice qui désigne toujours l'étude, nom ou type non conformes.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core.constants import PERMISSION_WRITE
from app.core.errors import AppError
from app.integrations.hubspot import CorrespondanceHubSpot, installer_correspondance
from app.models import Etude, Incoherence
from app.services import alignement_hubspot, audit, etudes, etudes_json
from app.services.redaction_incoherences import CHEMINS_ECRIVABLES
from tests.aides import erreur, evenements_audit
from tests.conftest import CHEMIN_CARTE_CONTEXTE, CHEMIN_CARTE_CORRIGER, CHEMIN_CARTE_ETUDES


@pytest.fixture(autouse=True)
def _carte_liee(liaison_carte, contacts_hubspot) -> None:
    """Chaque test ouvre la carte d'un compte lié ; les associations de contacts répondent."""
    contacts_hubspot()


def _relire(db: Session, etude_id: int) -> Etude:
    db.expire_all()
    return db.get(Etude, etude_id)


def _refus_du_service(action) -> AppError:
    """Refus levé par le service lui-même, appelé sans passer par la proposition.

    `/corriger` n'applique que ce que `proposer_corrections` propose : un refus certain n'y
    arrive donc plus. Le service **revérifie** pourtant tout — HubSpot a pu changer depuis la
    dernière ouverture de la carte — et c'est ce garde-fou que ces appels directs éprouvent.
    """
    with pytest.raises(AppError) as refus:
        asyncio.run(action)
    return refus.value


@pytest.fixture
def corriger(requete_carte, entetes_write):
    """Clic sur l'un des boutons de correction : la transaction et l'`action` choisie sont
    transmises, rien d'autre.

    Les corrections parmi lesquelles choisir sont celles que la dernière ouverture de la carte
    a consignées : un test ouvre donc la carte (`carte`) avant de corriger, comme le fait un
    utilisateur.
    """

    def _corriger(
        deal_id: str,
        entetes: dict[str, str] = entetes_write,
        *,
        action: str = alignement_hubspot.ACTION_ALIGNER,
    ):
        return requete_carte(
            CHEMIN_CARTE_CORRIGER,
            corps={"hubspot_deal_id": deal_id, "action": action},
            entetes_droits=entetes,
        )

    return _corriger


def _actions(contexte: dict[str, Any]) -> list[str]:
    """Les actions des corrections proposées par la carte, dans l'ordre servi."""
    return [correction["action"] for correction in contexte["corrections"]]


def _proposee(contexte: dict[str, Any], action: str) -> dict[str, Any]:
    """La correction `action` proposée par la carte — qui doit l'être."""
    (correction,) = [c for c in contexte["corrections"] if c["action"] == action]
    return correction


@pytest.fixture
def carte(requete_carte, entetes_write):
    """Ouverture de la carte sur une transaction : rend le contexte, qui doit être servi."""

    def _ouvrir(deal_id: str, entetes: dict[str, str] = entetes_write) -> dict[str, Any]:
        reponse = requete_carte(
            CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=deal_id, entetes_droits=entetes
        )
        assert reponse.status_code == 200, reponse.text
        return reponse.json()

    return _ouvrir


# --- Type de contrat -------------------------------------------------------------------------


def test_une_ce_devient_la_cc_que_porte_hubspot(
    corriger, carte, transaction_hubspot, make_etude, db: Session
):
    """Le cas d'origine, de bout en bout : correction proposée, appliquée, bandeau levé.

    `/corriger` rend le contexte complet de la carte, bandeau déjà levé : la carte l'applique
    sans relire `/contexte`.
    """
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-4117", type_contrat="CE")
    transaction_hubspot("4117 - EDF", type_contrat="CC")

    contexte = carte("DEAL-4117")
    assert [i["nature_libelle"] for i in contexte["incoherences"]] == ["Type de contrat incohérent"]
    # « 4117 - EDF » dérive aussi 4117 en CE : l'autre sens, écrire CE dans HubSpot, est offert.
    assert _actions(contexte) == ["aligner_etude", "ecrire_type_hubspot"]
    alignement = _proposee(contexte, "aligner_etude")
    assert alignement["libelle"] == "Passer l'étude en Convention cadre"
    # La correction se place dans l'alerte de l'incohérence qu'elle lève.
    assert alignement["incoherences_levees"] == [contexte["incoherences"][0]["id"]]

    reponse = corriger("DEAL-4117")

    assert reponse.status_code == 200, reponse.text
    rendu = reponse.json()
    assert rendu["etude"] == {"numero": "4117"}
    assert (rendu["incoherences"], rendu["corrections"]) == ([], [])
    assert rendu["documents"]["total"] == 0
    assert _relire(db, etude.id).type_contrat == "CC"
    assert db.query(Incoherence).one().levee_at is not None
    (entree,) = evenements_audit(db, action="etude.alignement_hubspot")
    assert entree.acteur_type == "membre"
    assert (entree.details["ancien_type"], entree.details["nouveau_type"]) == ("CE", "CC")
    apres = carte("DEAL-4117")
    assert (apres["incoherences"], apres["corrections"]) == ([], [])


def test_le_json_d_etude_reprend_la_nouvelle_identite(
    client, corriger, carte, entetes_manage, transaction_hubspot, make_etude
):
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-4117", type_contrat="CE")
    transaction_hubspot("4118 - EDF", type_contrat="CC")
    carte("DEAL-4117")

    assert corriger("DEAL-4117").status_code == 200

    json_etude = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()
    assert json_etude["payload"]["etude"]["numero"] == "4118"
    assert json_etude["payload"]["etude"]["type_contrat"] == "CC"


def test_sans_ecart_rien_n_est_reecrit(
    corriger, carte, transaction_hubspot, make_etude, db: Session
):
    """Double clic : le second ne trouve plus rien à corriger — `conflict`, aucune seconde
    entrée d'audit."""
    make_etude(numero="4117", hubspot_deal_id="DEAL-4117", type_contrat="CE")
    transaction_hubspot("4117 - EDF", type_contrat="CC")
    carte("DEAL-4117")

    premier = corriger("DEAL-4117")
    second = corriger("DEAL-4117")

    assert premier.status_code == 200, premier.text
    assert second.status_code == 409
    assert erreur(second)["code"] == "conflict"
    assert len(evenements_audit(db, action="etude.alignement_hubspot")) == 1


def test_sans_correction_proposee_rien_n_est_applique(
    corriger, carte, transaction_hubspot, make_etude, db: Session
):
    """Étude qui concorde avec sa transaction : `/corriger` n'a rien à appliquer — `conflict`,
    jamais une écriture « au cas où »."""
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-4117")
    transaction_hubspot("4117 - EDF")
    assert carte("DEAL-4117")["corrections"] == []

    for action in ("aligner_etude", "ecrire_type_hubspot", "ecrire_dates_hubspot"):
        reponse = corriger("DEAL-4117", action=action)

        assert reponse.status_code == 409, action
        assert erreur(reponse)["code"] == "conflict"
    assert _relire(db, etude.id).numero == "4117"
    assert evenements_audit(db) == []


def test_une_action_hors_vocabulaire_est_invalide(corriger, carte, transaction_hubspot, make_etude):
    """L'action est validée par le schéma : une action inconnue n'atteint pas le recalcul."""
    make_etude(numero="4117", hubspot_deal_id="DEAL-4117", type_contrat="CE")
    transaction_hubspot("4117 - EDF", type_contrat="CC")
    carte("DEAL-4117")

    reponse = corriger("DEAL-4117", action="supprimer_etude")

    assert reponse.status_code == 422
    assert erreur(reponse)["code"] == "validation_error"


# --- Identifiant -----------------------------------------------------------------------------


def test_une_etude_creee_sous_un_mauvais_numero_se_renumerote(
    corriger, carte, transaction_hubspot, make_etude, db: Session
):
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-4117")
    transaction_hubspot("4118 - EDF")

    contexte = carte("DEAL-4117")
    # L'identifiant ne s'écrit jamais dans HubSpot (MET-13) : un seul sens.
    assert _actions(contexte) == ["aligner_etude"]
    assert contexte["corrections"][0]["libelle"] == "Renuméroter l'étude en 4118"

    reponse = corriger("DEAL-4117")

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["etude"]["numero"] == "4118"

    assert _relire(db, etude.id).numero == "4118"
    (entree,) = evenements_audit(db, action="etude.alignement_hubspot")
    assert (entree.details["ancien_numero"], entree.details["nouveau_numero"]) == ("4117", "4118")
    assert carte("DEAL-4117")["incoherences"] == []


def test_le_dossier_drive_suit_l_etude_et_l_ancien_nom_ne_le_designe_plus(
    client,
    corriger,
    carte,
    entetes_manage,
    transaction_hubspot,
    make_etude,
    make_type_document,
    drive_simule,
    db: Session,
):
    """Dossier désigné par son nom : sans renommage, l'import suivant de l'étude en créerait un
    second.

    Le renommage passe par le client Drive **partagé** : c'est lui qui garde en cache les
    dossiers déjà résolus. Renommé par un client à part, le dossier resterait connu du cache
    sous son ancien nom, et une nouvelle étude reprenant cet identifiant verserait ses
    documents dans le dossier d'une autre."""
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-4117", type_contrat="CE")
    type_document = make_type_document(code="CX")
    route = transaction_hubspot("4117 - EDF", type_contrat="CE")

    def _importer(etude_id: int):
        return client.post(
            "/api/v1/documents",
            headers=entetes_manage,
            files={"fichier": ("convention.pdf", b"%PDF-1.7", "application/pdf")},
            data={
                "etude_id": etude_id,
                "type_document_id": type_document.id,
                "statut": "brouillon",
            },
        )

    assert _importer(etude.id).status_code == 201
    route.side_effect = None
    transaction_hubspot("4118 - EDF", type_contrat="CC")
    carte("DEAL-4117")
    assert corriger("DEAL-4117").status_code == 200
    dossier_renomme = next(
        identifiant for (_, nom), identifiant in drive_simule.dossiers.items() if nom == "4118 - CC"
    )

    # L'étude renommée importe dans son dossier renommé, sans en créer un second.
    assert _importer(etude.id).status_code == 201
    dossiers = {nom for (_, nom) in drive_simule.dossiers}
    assert "4118 - CC" in dossiers, "étude renommée"
    assert "4117 - CE" not in dossiers, "étude renommée"
    crees = drive_simule.dossiers_crees()
    assert crees.count("4117 - CE") == 1, "étude renommée"
    assert "4118 - CC" not in crees, "étude renommée"
    (entree,) = evenements_audit(db, action="etude.alignement_hubspot")
    assert entree.details["dossier_drive_renomme"], "étude renommée"

    # La transaction du successeur revendique `4117` : sans elle, la resynchronisation qui
    # ouvre l'import (MET-10) refuserait une étude incohérente, et rien ne serait déposé.
    successeur = make_etude(numero="4117", hubspot_deal_id="DEAL-4117-BIS", type_contrat="CE")
    transaction_hubspot(
        transactions={
            "DEAL-4117": ("4118 - EDF", "CC"),
            "DEAL-4117-BIS": ("4117 - EDF", "CE"),
        }
    )
    assert _importer(successeur.id).status_code == 201

    assert drive_simule.dossiers_crees().count("4117 - CE") == 2, "successeur"
    dernier_fichier = drive_simule.fichiers[-1]
    assert dossier_renomme not in dernier_fichier["parents"]


def test_sans_document_drive_n_est_pas_sollicite(
    corriger, carte, transaction_hubspot, make_etude, drive_simule
):
    make_etude(numero="4117", hubspot_deal_id="DEAL-4117")
    transaction_hubspot("4118 - EDF")
    carte("DEAL-4117")

    assert corriger("DEAL-4117").status_code == 200
    assert drive_simule.appels == []


def test_un_identifiant_deja_pris_n_est_ni_propose_ni_applique(
    corriger, carte, transaction_hubspot, make_etude, principal_write, db: Session
):
    """Deux transactions désignent alors la même étude : c'est à HubSpot de trancher."""
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-4117")
    make_etude(numero="4118", hubspot_deal_id="DEAL-4118")
    transaction_hubspot(
        transactions={"DEAL-4117": ("4118 - EDF", "CE"), "DEAL-4118": ("4118 - Autre", "CE")}
    )

    assert carte("DEAL-4117")["corrections"] == []

    reponse = corriger("DEAL-4117")

    assert reponse.status_code == 409
    assert erreur(reponse)["code"] == "conflict"
    refus = _refus_du_service(
        alignement_hubspot.aligner_etude(db, etude_id=etude.id, principal=principal_write)
    )
    assert refus.code == "study_identifier_taken"
    assert _relire(db, etude.id).numero == "4117"
    assert evenements_audit(db, action="etude.alignement_hubspot") == []


def test_une_transaction_non_conforme_ne_propose_que_d_ecrire_le_type(
    corriger, carte, transaction_hubspot, make_etude, principal_write, db: Session
):
    """Type BC sans nom de BC : c'est la transaction qui est fausse, pas l'étude. L'étude ne
    la suit pas ; HubSpot peut recevoir son type, que le nom permet."""
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-4117")
    transaction_hubspot("4117 - EDF", type_contrat="BC")

    assert _actions(carte("DEAL-4117")) == ["ecrire_type_hubspot"]

    reponse = corriger("DEAL-4117")

    assert reponse.status_code == 409
    assert erreur(reponse)["code"] == "conflict"
    refus = _refus_du_service(
        alignement_hubspot.aligner_etude(db, etude_id=etude.id, principal=principal_write)
    )
    assert refus.code == "contract_type_mismatch"
    assert _relire(db, etude.id).type_contrat == "CE"


# --- Bons de commande et conventions cadres ------------------------------------------------


def test_une_ce_qui_etait_un_bc_rejoint_sa_convention_cadre(
    corriger, carte, transaction_hubspot, recherche_hubspot, make_etude, db: Session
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

    contexte = carte("DEAL-BC")
    assert _actions(contexte) == ["aligner_etude"]
    assert contexte["corrections"][0]["libelle"] == "Passer l'étude en 41171 (Bon de commande)"

    reponse = corriger("DEAL-BC")

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["etude"]["numero"] == "41171"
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


def test_un_bc_change_de_convention_cadre(
    corriger, carte, transaction_hubspot, make_etude, db: Session
):
    ancienne = make_etude(numero="4117", type_contrat="CC")
    nouvelle = make_etude(numero="4118", type_contrat="CC")
    bc = make_etude(
        numero="41171", hubspot_deal_id="DEAL-BC", type_contrat="BC", convention_cadre=ancienne
    )
    transaction_hubspot(transactions={"DEAL-BC": ("4118 - BC 1", "BC")})
    carte("DEAL-BC")

    assert corriger("DEAL-BC").status_code == 200

    bc = _relire(db, bc.id)
    assert (bc.numero, bc.convention_cadre_id) == ("41181", nouvelle.id)


def test_une_cc_qui_encadre_des_bc_ne_bouge_pas(
    corriger, carte, transaction_hubspot, make_etude, principal_write, db: Session
):
    """L'étude ne peut pas suivre HubSpot ; HubSpot peut recevoir « Convention cadre »."""
    convention = make_etude(numero="4117", hubspot_deal_id="DEAL-4117", type_contrat="CC")
    make_etude(numero="41171", type_contrat="BC", convention_cadre=convention)
    transaction_hubspot(transactions={"DEAL-4117": ("4117 - EDF", "CE")})

    assert _actions(carte("DEAL-4117")) == ["ecrire_type_hubspot"]

    reponse = corriger("DEAL-4117")

    assert reponse.status_code == 409
    assert erreur(reponse)["code"] == "conflict"
    refus = _refus_du_service(
        alignement_hubspot.aligner_etude(db, etude_id=convention.id, principal=principal_write)
    )
    assert refus.code == "contract_type_mismatch"
    assert refus.details["bons_de_commande"] == ["41171"]
    assert _relire(db, convention.id).type_contrat == "CC"


# --- Rattachement à une autre transaction ---------------------------------------------------


def test_une_etude_orpheline_se_rattache_a_la_transaction_qui_la_revendique(
    requete_carte, entetes_write, corriger, carte, transaction_hubspot, make_etude, db: Session
):
    """Transaction d'origine supprimée ; la bonne transaction se voit refuser la création."""
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-A", type_contrat="CE")
    # DEAL-A absent : HubSpot répond 404. DEAL-B est une CC — le type suivra.
    transaction_hubspot(transactions={"DEAL-B": ("4117 - EDF", "CC")})
    creation = requete_carte(
        CHEMIN_CARTE_ETUDES, corps={"hubspot_deal_id": "DEAL-B"}, entetes_droits=entetes_write
    )
    assert creation.status_code == 409

    contexte = carte("DEAL-B")
    assert contexte["etude"] is None
    (rattachement,) = contexte["corrections"]
    assert rattachement["action"] == "rattacher_etude"
    assert rattachement["libelle"] == "Rattacher l'étude 4117 à cette transaction"
    assert "rattachez-la" in contexte["incoherences"][0]["message"]

    reponse = corriger("DEAL-B", action="rattacher_etude")

    assert reponse.status_code == 200, reponse.text
    rendu = reponse.json()
    assert rendu["etude"] == {"numero": "4117"}
    assert (rendu["incoherences"], rendu["corrections"]) == ([], [])
    etude = _relire(db, etude.id)
    assert (etude.hubspot_deal_id, etude.numero, etude.type_contrat) == ("DEAL-B", "4117", "CC")
    (rattachement,) = evenements_audit(db, action="etude.rattachement")
    assert rattachement.details["ancienne_transaction"] == "DEAL-A"
    assert len(evenements_audit(db, action="etude.alignement_hubspot")) == 1
    apres = carte("DEAL-B")
    assert apres["etude"]["numero"] == "4117"
    assert (apres["incoherences"], apres["corrections"]) == ([], [])


def test_pas_de_rattachement_tant_que_l_autre_transaction_revendique_l_etude(
    requete_carte,
    entetes_write,
    corriger,
    carte,
    transaction_hubspot,
    make_etude,
    principal_write,
    db: Session,
):
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-A")
    transaction_hubspot(
        transactions={"DEAL-A": ("4117 - EDF", "CE"), "DEAL-B": ("4117 - Doublon", "CE")}
    )
    requete_carte(
        CHEMIN_CARTE_ETUDES, corps={"hubspot_deal_id": "DEAL-B"}, entetes_droits=entetes_write
    )

    assert carte("DEAL-B")["corrections"] == []

    reponse = corriger("DEAL-B", action="rattacher_etude")

    assert reponse.status_code == 409
    assert erreur(reponse)["code"] == "conflict"
    refus = _refus_du_service(
        alignement_hubspot.rattacher_etude(db, hubspot_deal_id="DEAL-B", principal=principal_write)
    )
    assert refus.code == "study_identifier_taken"
    assert _relire(db, etude.id).hubspot_deal_id == "DEAL-A"


def test_une_transaction_fusionnee_ne_revendique_plus_son_etude(make_etude):
    """HubSpot rend la transaction survivante d'une fusion, sous son propre identifiant."""
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-A")

    class _HubSpotFusion:
        async def transaction(self, deal_id: str, **_options: Any) -> dict[str, Any]:
            return {
                "id": "DEAL-B",
                "properties": {"dealname": "4117 - EDF", "type_de_contrat": "CE"},
            }

    assert asyncio.run(etudes.transaction_revendique(_HubSpotFusion(), etude)) is False


# --- Droits ---------------------------------------------------------------------------------


def test_un_read_ne_corrige_rien(
    corriger, carte, entetes_read, transaction_hubspot, make_etude, db: Session
):
    """Une correction proposable n'en est pas moins une écriture : `eticdocs.write` requis."""
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-4117")
    transaction_hubspot("4118 - EDF", type_contrat="CC")
    assert carte("DEAL-4117")["corrections"] != []

    reponse = corriger("DEAL-4117", entetes=entetes_read)

    assert reponse.status_code == 403
    assert erreur(reponse)["details"]["required_permission"] == PERMISSION_WRITE
    assert _relire(db, etude.id).numero == "4117"


def test_la_correction_n_est_proposee_qu_a_qui_peut_l_appliquer(
    carte, entetes_read, entetes_write, transaction_hubspot, make_etude
):
    """Un `read` voit le bandeau, pas les boutons : `corrections` lui est servie vide.

    Même transaction, même incohérence ouverte : seul le droit du compte lié change la
    réponse — c'est bien la permission qui masque la correction, pas les données.
    """
    make_etude(numero="4117", hubspot_deal_id="DEAL-4117", type_contrat="CE")
    transaction_hubspot("4117 - EDF", type_contrat="CC")

    lecteur = carte("DEAL-4117", entetes=entetes_read)
    redacteur = carte("DEAL-4117", entetes=entetes_write)

    assert [i["nature_libelle"] for i in lecteur["incoherences"]] == ["Type de contrat incohérent"]
    assert lecteur["corrections"] == []
    assert _actions(redacteur) == ["aligner_etude", "ecrire_type_hubspot"]
    assert redacteur["corrections"][0]["libelle"] == "Passer l'étude en Convention cadre"


def test_corriger_une_transaction_sans_etude_ni_incoherence(corriger, db: Session):
    """Rien à rattacher ni à aligner : `conflict`, et la carte invite à se recharger."""
    reponse = corriger("DEAL-9999")

    assert reponse.status_code == 409
    assert erreur(reponse)["code"] == "conflict"
    assert erreur(reponse)["details"]["hubspot_deal_id"] == "DEAL-9999"
    assert evenements_audit(db) == []


# --- Depuis l'admin (ADM-06) ------------------------------------------------------------------


@pytest.fixture
def admin(client, entetes_manage):
    """L'admin sur une étude : corrections proposées, et application de l'une d'elles."""

    class _Admin:
        def corrections(self, etude_id: int, entetes: dict[str, str] = entetes_manage):
            return client.get(f"/api/v1/etudes/{etude_id}/corrections", headers=entetes)

        def corriger(
            self,
            etude_id: int,
            deal_id: str,
            entetes: dict[str, str] = entetes_manage,
            *,
            action: str = alignement_hubspot.ACTION_ALIGNER,
        ):
            return client.post(
                f"/api/v1/etudes/{etude_id}/corriger",
                json={"hubspot_deal_id": deal_id, "action": action},
                headers=entetes,
            )

    return _Admin()


def _effets(db: Session, etude_id: int) -> tuple[list[tuple[str, bool]], list[tuple[str, str]]]:
    """Ce qu'une correction laisse sur une étude : ses incohérences (nature, levée) et son
    journal (action, acteur), dans l'ordre."""
    lignes = db.query(Incoherence).filter(Incoherence.etude_id == etude_id)
    incoherences = sorted((i.nature, i.levee_at is not None) for i in lignes)
    journal = [
        (e.action, e.acteur_type)
        for e in evenements_audit(db)
        if (e.cible_type, e.cible_id) == (audit.CIBLE_ETUDE, str(etude_id))
    ]
    return incoherences, journal


def test_la_carte_et_l_admin_corrigent_a_l_identique(
    corriger, carte, admin, transaction_hubspot, make_etude, db: Session
):
    """Même incohérence consignée, corrigée par la carte sur une étude et par l'admin sur une
    autre : même libellé proposé, même étude obtenue, mêmes incohérences levées, même audit."""
    transaction_hubspot(
        transactions={"DEAL-4117": ("4118 - EDF", "CC"), "DEAL-5117": ("5118 - EDF", "CC")}
    )
    par_la_carte = make_etude(numero="4117", hubspot_deal_id="DEAL-4117", type_contrat="CE")
    par_l_admin = make_etude(numero="5117", hubspot_deal_id="DEAL-5117", type_contrat="CE")
    # « 4118 - EDF » en CE ne dérive pas 4117 : le type ne s'écrit pas dans HubSpot.
    (proposee_carte,) = carte("DEAL-4117")["corrections"]
    carte("DEAL-5117")
    (proposee_admin,) = admin.corrections(par_l_admin.id).json()
    a_lever = [
        i.id for i in db.query(Incoherence.id).filter(Incoherence.etude_id == par_l_admin.id)
    ]

    assert corriger("DEAL-4117").status_code == 200
    reponse = admin.corriger(par_l_admin.id, "DEAL-5117")

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["numero"] == "5118"
    assert proposee_carte["libelle"] == "Passer l'étude en 4118 (Convention cadre)"
    # Numéro divergent et type contradictoire : l'alignement lève les deux.
    assert len(a_lever) == 2
    assert sorted(proposee_admin.pop("incoherences_levees")) == sorted(a_lever)
    assert proposee_admin == {
        "hubspot_deal_id": "DEAL-5117",
        "action": "aligner_etude",
        "action_libelle": "Aligner sur HubSpot",
        "libelle": "Passer l'étude en 5118 (Convention cadre)",
        "detail": None,
    }
    etudes_apres = [_relire(db, e.id) for e in (par_la_carte, par_l_admin)]
    assert [(e.numero, e.type_contrat) for e in etudes_apres] == [("4118", "CC"), ("5118", "CC")]
    effets_carte, effets_admin = _effets(db, par_la_carte.id), _effets(db, par_l_admin.id)
    assert effets_carte == effets_admin
    incoherences, journal = effets_admin
    assert incoherences
    assert all(levee for _, levee in incoherences)
    assert ("etude.alignement_hubspot", "membre") in journal
    assert admin.corrections(par_l_admin.id).json() == []


def test_l_admin_aligne_une_etude_sans_passer_par_la_carte(
    client, entetes_manage, admin, transaction_hubspot, make_etude, db: Session
):
    """La resynchronisation de l'admin consigne l'écart qu'elle refuse ; la correction proposée
    s'applique depuis l'étude, et l'incohérence est levée."""
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-4117", type_contrat="CE")
    transaction_hubspot("4117 - EDF", type_contrat="CC")
    resynchro = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage)
    assert resynchro.status_code == 409

    # Les identifiants seuls : la session ne garde pas une incohérence que l'admin lèvera.
    (contradiction,) = db.query(Incoherence.id).all()
    # Les deux sens, pour la même transaction : l'étude suit HubSpot, ou HubSpot reçoit CE.
    assert admin.corrections(etude.id).json() == [
        {
            "hubspot_deal_id": "DEAL-4117",
            "action": "aligner_etude",
            "action_libelle": "Aligner sur HubSpot",
            "libelle": "Passer l'étude en Convention cadre",
            "detail": None,
            "incoherences_levees": [contradiction.id],
        },
        {
            "hubspot_deal_id": "DEAL-4117",
            "action": "ecrire_type_hubspot",
            "action_libelle": "Écrire le type dans HubSpot",
            "libelle": "Écrire dans HubSpot",
            "detail": (
                "Sera écrit dans HubSpot : type de contrat Convention cadre → Convention d'étude."
            ),
            "incoherences_levees": [contradiction.id],
        },
    ]
    reponse = admin.corriger(etude.id, "DEAL-4117")

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["type_contrat"] == "CC"
    assert db.query(Incoherence).one().levee_at is not None
    (entree,) = evenements_audit(db, action="etude.alignement_hubspot")
    assert (entree.acteur_type, entree.details["nouveau_type"]) == ("membre", "CC")
    second = admin.corriger(etude.id, "DEAL-4117")
    assert second.status_code == 409
    assert erreur(second)["code"] == "conflict"
    assert len(evenements_audit(db, action="etude.alignement_hubspot")) == 1


def test_l_admin_rattache_l_etude_a_la_transaction_qui_la_revendique(
    requete_carte, entetes_write, carte, admin, transaction_hubspot, make_etude, db: Session
):
    """La correction d'une autre transaction, sans étude, qui fait suivre celle-ci : proposée
    sous l'étude, avec la transaction à laquelle elle passerait."""
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-A", type_contrat="CE")
    transaction_hubspot(transactions={"DEAL-B": ("4117 - EDF", "CC")})
    requete_carte(
        CHEMIN_CARTE_ETUDES, corps={"hubspot_deal_id": "DEAL-B"}, entetes_droits=entetes_write
    )
    carte("DEAL-B")
    (doublon,) = db.query(Incoherence.id).filter(Incoherence.hubspot_deal_id == "DEAL-B").all()

    assert admin.corrections(etude.id).json() == [
        {
            "hubspot_deal_id": "DEAL-B",
            "action": "rattacher_etude",
            "action_libelle": "Rattacher à cette transaction",
            "libelle": "Rattacher l'étude 4117 à cette transaction",
            "detail": None,
            "incoherences_levees": [doublon.id],
        }
    ]
    reponse = admin.corriger(etude.id, "DEAL-B", action="rattacher_etude")

    assert reponse.status_code == 200, reponse.text
    etude = _relire(db, etude.id)
    assert (etude.hubspot_deal_id, etude.type_contrat) == ("DEAL-B", "CC")
    (rattachement,) = evenements_audit(db, action="etude.rattachement")
    assert rattachement.details["ancienne_transaction"] == "DEAL-A"
    assert admin.corrections(etude.id).json() == []


def test_l_admin_ne_corrige_pas_une_etude_par_la_transaction_d_une_autre(
    carte, admin, transaction_hubspot, make_etude, db: Session
):
    """La correction proposée pour DEAL-5117 fait suivre l'étude 5117 : demandée depuis l'étude
    4117, elle est refusée (`409`), rien n'est écrit."""
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-4117")
    autre = make_etude(numero="5117", hubspot_deal_id="DEAL-5117", type_contrat="CE")
    transaction_hubspot(
        transactions={"DEAL-4117": ("4117 - EDF", "CE"), "DEAL-5117": ("5117 - EDF", "CC")}
    )
    assert _actions(carte("DEAL-5117")) == ["aligner_etude", "ecrire_type_hubspot"]

    for action in ("aligner_etude", "ecrire_type_hubspot"):
        reponse = admin.corriger(etude.id, "DEAL-5117", action=action)

        assert reponse.status_code == 409, action
        assert erreur(reponse)["details"] == {
            "etude_id": etude.id,
            "hubspot_deal_id": "DEAL-5117",
        }
    assert _relire(db, autre.id).type_contrat == "CE"
    assert evenements_audit(db, action="etude.alignement_hubspot") == []


def test_un_rattachement_qui_designe_une_autre_etude_est_refuse(
    requete_carte, entetes_write, carte, transaction_hubspot, make_etude, principal_manage, db
):
    """La transaction relue dérive l'identifiant d'une autre étude que celle d'où l'admin agit :
    refus avant toute écriture (`etude_attendue`)."""
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-A")
    transaction_hubspot(transactions={"DEAL-B": ("4117 - EDF", "CE")})

    refus = _refus_du_service(
        alignement_hubspot.rattacher_etude(
            db, hubspot_deal_id="DEAL-B", principal=principal_manage, etude_attendue=etude.id + 1
        )
    )

    assert refus.code == "conflict"
    assert _relire(db, etude.id).hubspot_deal_id == "DEAL-A"
    assert evenements_audit(db) == []


def test_l_admin_exige_manage_et_une_etude_existante(
    carte, admin, entetes_write, transaction_hubspot, make_etude, db: Session
):
    """`eticdocs.write` suffit à la carte, pas à l'admin (AUTH-08) ; étude inconnue : `404`.
    Une correction pourtant proposée n'est ni lue ni appliquée."""
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-4117")
    transaction_hubspot("4118 - EDF")
    carte("DEAL-4117")

    lecture = admin.corrections(etude.id, entetes=entetes_write)
    correction = admin.corriger(etude.id, "DEAL-4117", entetes=entetes_write)

    for refus in (lecture, correction):
        assert refus.status_code == 403, refus.text
        assert erreur(refus)["details"]["required_permission"] == "eticdocs.manage"
    assert admin.corrections(987654).status_code == 404
    assert admin.corriger(987654, "DEAL-4117").status_code == 404
    assert _relire(db, etude.id).numero == "4117"


# --- Dans l'autre sens : HubSpot reçoit ce que porte l'étude ---------------------------------


@pytest.mark.parametrize(
    ("valeurs_portail", "type_hubspot", "envoye"),
    [
        # Sans correspondance, le code part tel quel.
        ({}, "CC", "CE"),
        # Le portail nomme CE « Etude » : c'est cette valeur qui part, et qui se relit CE.
        ({"CE": "Etude", "CC": "Cadre"}, "Cadre", "Etude"),
    ],
)
def test_le_type_de_l_etude_s_ecrit_dans_hubspot(
    corriger,
    carte,
    transaction_hubspot_modifiable,
    make_etude,
    db: Session,
    valeurs_portail: dict[str, str],
    type_hubspot: str,
    envoye: str,
):
    """HubSpot se trompe de type, le nom « 4117 - EDF » permet celui de l'étude : le type part
    dans la transaction, traduit pour le portail ; l'étude ne bouge pas, l'incohérence est
    levée par la resynchronisation qui suit, et l'écriture est journalisée."""
    installer_correspondance(CorrespondanceHubSpot(valeurs_type_contrat=valeurs_portail))
    etude = make_etude(numero="4117", hubspot_deal_id="DEAL-4117", type_contrat="CE")
    ecritures = transaction_hubspot_modifiable(
        {"dealname": "4117 - EDF", "type_de_contrat": type_hubspot}
    )

    contexte = carte("DEAL-4117")
    assert _actions(contexte) == ["aligner_etude", "ecrire_type_hubspot"]
    ecriture = _proposee(contexte, "ecrire_type_hubspot")
    assert ecriture["libelle"] == "Écrire dans HubSpot"
    assert ecriture["detail"] == (
        "Sera écrit dans HubSpot : type de contrat Convention cadre → Convention d'étude."
    )
    assert ecriture["incoherences_levees"] == [contexte["incoherences"][0]["id"]]

    reponse = corriger("DEAL-4117", action="ecrire_type_hubspot")

    assert reponse.status_code == 200, reponse.text
    rendu = reponse.json()
    assert (rendu["incoherences"], rendu["corrections"]) == ([], [])
    assert ecritures == [{"type_de_contrat": envoye}]
    etude = _relire(db, etude.id)
    assert (etude.numero, etude.type_contrat) == ("4117", "CE")
    assert db.query(Incoherence).one().levee_at is not None
    (entree,) = evenements_audit(db, action=audit.ACTION_TRANSACTION_ECRITURE_TYPE)
    assert entree.acteur_type == "membre"
    assert (entree.cible_type, entree.cible_id) == (audit.CIBLE_ETUDE, str(etude.id))
    assert (entree.details["type_avant"], entree.details["type_apres"]) == ("CC", "CE")
    assert evenements_audit(db, action="etude.alignement_hubspot") == []
    assert carte("DEAL-4117")["incoherences"] == []


def test_un_bc_dont_le_nom_n_est_pas_celui_d_un_bc_n_ecrit_pas_son_type(
    corriger,
    carte,
    transaction_hubspot_modifiable,
    make_etude,
    principal_write,
    db: Session,
):
    """« 4117 - EDF » n'a pas la forme « NNNN - BC n » : écrire BC dans HubSpot laisserait la
    transaction incohérente. Non proposé, refusé si on le force, et refusé par le service
    lui-même sur la transaction relue — rien n'est écrit."""
    convention = make_etude(numero="4117", type_contrat="CC")
    bc = make_etude(
        numero="41171", hubspot_deal_id="DEAL-BC", type_contrat="BC", convention_cadre=convention
    )
    ecritures = transaction_hubspot_modifiable({"dealname": "4117 - EDF", "type_de_contrat": "CE"})

    assert "ecrire_type_hubspot" not in _actions(carte("DEAL-BC"))

    reponse = corriger("DEAL-BC", action="ecrire_type_hubspot")

    assert reponse.status_code == 409
    assert erreur(reponse)["code"] == "conflict"
    refus = _refus_du_service(
        alignement_hubspot.ecrire_type_hubspot(db, etude_id=bc.id, principal=principal_write)
    )
    assert refus.code == "conflict"
    assert ecritures == []
    assert evenements_audit(db, action=audit.ACTION_TRANSACTION_ECRITURE_TYPE) == []
    assert _relire(db, bc.id).type_contrat == "BC"


#: Une transaction cohérente avec l'étude `0421` : montants concordants, dates et garantie.
TRANSACTION_DATEE = {
    "dealname": "0421 - Site",
    "type_de_contrat": "CE",
    "amount": "13790",
    "montant_total_sans_frais": "12300",
    "frais_de_gestion": "1360",
    "eco_participation": "130",
    "nombre_de_jeh": "30",
    "date_signature": "2027-01-15",
    "date_de_fin": "2027-04-29",
    "garantie": "3",
}


@pytest.fixture
def editer_json(client, entetes_manage):
    """L'édition du JSON d'étude par l'administrateur (MET-17), confirmée : `modifier` reçoit
    le payload relu et le rend corrigé."""

    def _editer(etude_id: int, modifier) -> dict[str, Any]:
        lu = client.get(f"/api/v1/etudes/{etude_id}/json", headers=entetes_manage).json()
        reponse = client.put(
            f"/api/v1/etudes/{etude_id}/json",
            headers=entetes_manage,
            json={
                "payload": modifier(lu["payload"]),
                "confirmation": True,
                "updated_at_lu": lu["updated_at"],
            },
        )
        assert reponse.status_code == 200, reponse.text
        return reponse.json()["payload"]

    return _editer


@pytest.fixture
def etude_datee(client, entetes_manage, make_etude, transaction_hubspot_modifiable):
    """L'étude `0421`, synchronisée sur `TRANSACTION_DATEE` ; rend l'étude et les écritures
    que HubSpot recevra."""
    ecritures = transaction_hubspot_modifiable(dict(TRANSACTION_DATEE))
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    synchro = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage)
    assert synchro.status_code == 200, synchro.text
    return etude, ecritures


def _ouvertes(db: Session) -> list[str]:
    db.expire_all()
    return sorted(i.nature for i in db.query(Incoherence).filter(Incoherence.levee_at.is_(None)))


def test_les_dates_corrigees_dans_le_json_s_ecrivent_dans_hubspot(
    client, entetes_manage, corriger, carte, editer_json, etude_datee, db: Session
):
    """MET-17 : l'administrateur corrige la date de signature et la garantie dans le JSON.
    HubSpot les reçoit — ces seules propriétés, ni montant ni ligne —, le JSON garde ce qui a
    été écrit, l'incohérence est levée."""
    etude, ecritures = etude_datee

    def _corriger_dates(payload: dict[str, Any]) -> dict[str, Any]:
        return {
            **payload,
            "dates": {**payload["dates"], "signature": "2027-01-20"},
            "transaction": {**payload["transaction"], "garantie_mois": 6},
        }

    editer_json(etude.id, _corriger_dates)
    assert _ouvertes(db) == ["json_divergent"]

    contexte = carte("DEAL-0421")
    assert _actions(contexte) == ["ecrire_dates_hubspot"]
    ecriture = _proposee(contexte, "ecrire_dates_hubspot")
    assert ecriture["libelle"] == "Écrire dans HubSpot"
    assert ecriture["detail"] == (
        "Sera écrit dans HubSpot : date de signature 15/01/2027 → 20/01/2027, "
        "durée de la garantie (en mois) 3 mois → 6 mois."
    )

    reponse = corriger("DEAL-0421", action="ecrire_dates_hubspot")

    assert reponse.status_code == 200, reponse.text
    assert (reponse.json()["incoherences"], reponse.json()["corrections"]) == ([], [])
    assert ecritures == [{"date_signature": "2027-01-20", "garantie": "6"}]
    assert _ouvertes(db) == []
    relu = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()
    assert relu["payload"]["dates"]["signature"] == "2027-01-20"
    assert relu["payload"]["transaction"]["garantie_mois"] == 6
    (entree,) = evenements_audit(db, action=audit.ACTION_TRANSACTION_ECRITURE_DATES)
    assert (entree.cible_type, entree.cible_id) == (audit.CIBLE_ETUDE, str(etude.id))
    assert evenements_audit(db, action=audit.ACTION_TRANSACTION_ALIGNEMENT_MONTANTS) == []

    # Plus rien à écrire : la même action, renvoyée, est refusée sans écriture.
    second = corriger("DEAL-0421", action="ecrire_dates_hubspot")
    assert second.status_code == 409
    assert len(ecritures) == 1


def test_un_nombre_de_jeh_corrige_dans_le_json_renvoie_aux_phases(
    corriger, carte, editer_json, etude_datee, db: Session
):
    """Le nombre de JEH vient des phases (§15.39) : il ne s'écrit pas dans HubSpot depuis le
    JSON, et le message le dit."""
    etude, ecritures = etude_datee

    editer_json(
        etude.id,
        lambda payload: {
            **payload,
            "transaction": {**payload["transaction"], "nombre_de_jeh": 32.0},
        },
    )
    assert _ouvertes(db) == ["json_divergent"]

    contexte = carte("DEAL-0421")
    assert "ecrire_dates_hubspot" not in _actions(contexte)
    (divergence,) = contexte["incoherences"]
    assert "ils viennent des phases" in divergence["message"]
    assert "Écrire dans HubSpot" not in divergence["message"]

    reponse = corriger("DEAL-0421", action="ecrire_dates_hubspot")

    assert reponse.status_code == 409
    assert ecritures == []


def test_les_dates_ne_s_ecrivent_pas_tant_que_l_identite_diverge(
    editer_json, etude_datee, db: Session
):
    """L'écriture est suivie d'une resynchronisation, qu'une identité incohérente refuserait
    (MET-15) après que HubSpot a été écrit : elle n'est pas proposée."""
    etude, _ = etude_datee
    editer_json(
        etude.id,
        lambda payload: {**payload, "dates": {**payload["dates"], "signature": "2027-01-20"}},
    )
    ouvertes = list(db.query(Incoherence).filter(Incoherence.levee_at.is_(None)))
    contradiction = Incoherence(
        nature="type_contradictoire",
        hubspot_deal_id=etude.hubspot_deal_id,
        etude_id=etude.id,
        details={"type_en_base": "CE", "type_hubspot": "CC", "numero_en_base": "0421"},
    )

    proposees = alignement_hubspot.proposer_corrections(
        db,
        etude=etude,
        ligne_json=etudes_json.chercher(db, etude.id),
        ouvertes=[*ouvertes, contradiction],
    )

    assert "ecrire_dates_hubspot" not in [c.action for c in proposees]


def test_la_consigne_et_l_ecriture_des_dates_citent_les_memes_champs() -> None:
    """La rédaction ne peut importer ni ce module ni `coherence_json` : ses chemins sont
    recopiés, et ce test les tient en phase."""
    assert tuple(alignement_hubspot.CHAMPS_ECRIVABLES) == CHEMINS_ECRIVABLES

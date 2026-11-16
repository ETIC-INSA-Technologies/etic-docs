"""Carte HubSpot sur la fiche Transaction — HUB-01 à HUB-06 (cahier §7).

Règle structurante de cette surface : **une transaction sans étude n'est pas une erreur**
(HUB-06). La carte doit afficher une invitation, jamais un écran rouge sur une transaction
qui n'a simplement pas encore d'étude.
"""

from __future__ import annotations

import asyncio
import json
import threading
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from sqlalchemy.orm import Session

from app.api.v1 import carte
from app.core import chronometrage
from app.core.constants import PERMISSION_READ, PERMISSION_WRITE
from app.core.logging import cle_sensible
from app.integrations import drive
from app.integrations.drive import SOUS_DOSSIER_ETUDES, DriveClient
from app.integrations.hubspot import CorrespondanceHubSpot, installer_correspondance
from app.models import AnalysePhasage, Document, EtudeJson
from app.services import incoherences, noms_intervenants
from tests import VARIABLES
from tests.aides import corps_carte, erreur, evenements_audit, requetes_sql
from tests.conftest import (
    CHEMIN_CARTE_CONTENU,
    CHEMIN_CARTE_CONTEXTE,
    CHEMIN_CARTE_RESUME,
    CHEMIN_CARTE_RESYNC,
)
from tests.faux_drive import FauxServiceDrive

CHEMIN_CARTE_DOSSIER_DRIVE = "/api/v1/carte/dossier-drive"

#: Documents d'une transaction sans étude : sections présentes, vides (HUB-06).
SANS_DOCUMENT = {
    "commerciaux": [],
    "contractuels": [],
    "tresorerie": [],
    "autres": [],
    "total": 0,
    "tronque": False,
}

# Les routes de lecture exigent `eticdocs.read` (AUTH-06) : un test HUB-xx qui ne parle pas
# d'autorisation passe donc les droits du compte lié (`entetes_droits=entetes_read`), sans quoi
# il testerait un 403 au lieu de ce qu'il annonce.


# --- HUB-06 : état vide explicite ---------------------------------------------------------


def test_hub06_transaction_sans_etude_etat_vide_explicite(
    requete_carte, entetes_read, make_liaison
) -> None:
    """HUB-06 : `etude: null`, jamais une erreur — la carte en tire son invitation.

    Même sans étude, la carte trouve ses sections de documents dans la réponse — vides, et sans
    qu'aucun document n'ait été lu : il n'y a rien à lire.
    """
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")

    with requetes_sql() as requetes:
        reponse = requete_carte(
            CHEMIN_CARTE_CONTEXTE, hubspot_deal_id="DEAL-SANS-ETUDE", entetes_droits=entetes_read
        )

    assert reponse.status_code == 200, reponse.text
    charge = reponse.json()
    assert charge["etude"] is None
    assert charge["fraicheur"] is None
    assert charge["intervenants"] == []
    assert charge["lien_admin"] is None
    assert charge["incoherences"] == []
    assert charge["correction"] is None
    assert charge["documents"] == SANS_DOCUMENT
    assert charge["phasage_attendu"] is False
    assert not [requete for requete in requetes if "FROM documents" in requete]


def test_hub06_etude_sans_json_est_aussi_un_etat_vide(
    requete_carte, entetes_read, make_liaison, make_etude, transaction_hubspot
) -> None:
    """HUB-06 : une étude sans JSON se signale par `fraicheur: null`, pas par une erreur."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot()
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )

    assert reponse.status_code == 200, reponse.text
    charge = reponse.json()
    assert charge["etude"] == {"numero": "0421"}
    assert charge["fraicheur"] is None
    assert charge["intervenants"] == []


# --- MET-15 et §5.1.1 : les incohérences sont couvertes par `tests/test_incoherences.py` ---


# --- HUB-01, HUB-02, HUB-05 -----------------------------------------------------------------


def test_hub01_hub02_documents_repartis_par_famille(
    requete_carte,
    entetes_read,
    make_liaison,
    make_etude,
    make_type_document,
    type_reference,
    make_document,
    transaction_hubspot,
) -> None:
    """HUB-01/HUB-02 : la répartition vient du référentiel, pas d'une heuristique de la carte.

    L'ouverture de la carte tient en un aller-retour : `/contexte` embarque les documents.
    Chaque `hubspot.fetch()` est relayé par HubSpot et repasse par la signature, la liaison et
    les droits ; une route de documents à part doublait ce coût à chaque ouverture.
    """
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot()
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    proposition = type_reference("PC")
    convention = type_reference("CE")
    facture = make_type_document(code="FA", famille="tresorerie", role_destinataire="payeur")
    divers = make_type_document(code="ZZ", famille="autre", role_destinataire="client")
    make_document(etude=etude, type_document=proposition)
    make_document(etude=etude, type_document=convention)
    make_document(etude=etude, type_document=facture)
    make_document(etude=etude, type_document=divers)

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )

    assert reponse.status_code == 200, reponse.text
    charge = reponse.json()["documents"]
    assert charge["total"] == 4
    assert charge["tronque"] is False
    assert [d["type_code"] for d in charge["commerciaux"]] == ["PC"]
    assert [d["type_code"] for d in charge["contractuels"]] == ["CE"]
    assert [d["type_code"] for d in charge["tresorerie"]] == ["FA"]
    assert [d["type_code"] for d in charge["autres"]] == ["ZZ"]

    # HUB-01 : la carte affiche le nom du fichier, son statut et son lien d'ouverture Drive.
    # Les asserter ici évite qu'un champ disparaisse sans qu'aucun test ne bronche (INT-04).
    ligne = charge["contractuels"][0]
    assert set(ligne) == {
        "id",
        "nom_fichier",
        "type_code",
        # Le code tel qu'il s'affiche (§15.29) : `CE AV` pour CEAV.
        "type_code_affiche",
        "statut",
        "lien_drive",
        "statut_libelle",
        # Lot 2 : le lien du PDF exporté (GEN-05, HUB-10) et l'origine du fichier, qui décide
        # de l'action « Exporter en PDF » — seul un document généré s'exporte.
        "lien_pdf",
        "origine",
        # Avenants (§15.14), prêts à afficher : le document complété, le rang de l'avenant, les
        # types que le document accepte à l'import et ceux qu'on peut y générer.
        "document_parent_id",
        "rang_avenant",
        "types_avenant_acceptes",
        "types_avenant_possibles",
        # Lot 3 : la signature électronique — dernier envoi, suivi, actions (SIG-09).
        "signature",
        # « Supprimer » dans le menu « … » (HUB-13, DATA-04).
        "supprimable",
    }
    assert ligne["nom_fichier"]
    assert ligne["statut"] == "brouillon"
    assert ligne["statut_libelle"] == "Brouillon"
    assert ligne["lien_drive"]


def test_hub01_une_liste_coupee_se_dit_coupee(
    requete_carte,
    entetes_read,
    make_liaison,
    make_etude,
    make_type_document,
    make_document,
    transaction_hubspot,
    monkeypatch,
) -> None:
    """Au-delà de la limite, la carte reçoit `tronque` : une liste coupée ne se dit pas complète.

    Les documents rendus sont les plus récents ; `total` reste le compte réel, pour que la carte
    puisse dire combien lui échappent et renvoyer vers l'admin.
    """
    from app.api.v1 import carte as module_carte

    monkeypatch.setattr(module_carte, "LIMITE_DOCUMENTS_CARTE", 2)
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot()
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    convention = make_type_document(code="CX")
    for _ in range(3):
        make_document(etude=etude, type_document=convention)

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )

    assert reponse.status_code == 200, reponse.text
    charge = reponse.json()["documents"]
    assert charge["total"] == 3
    assert len(charge["contractuels"]) == 2
    assert charge["tronque"] is True

    monkeypatch.setattr(module_carte, "LIMITE_DOCUMENTS_CARTE", 3)
    entiere = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    ).json()["documents"]
    assert len(entiere["contractuels"]) == 3
    assert entiere["tronque"] is False


def test_le_contexte_publie_son_chronometrage(
    requete_carte, entetes_read, make_liaison, make_etude, transaction_hubspot, caplog
) -> None:
    """Diagnostic de latence : chaque étape du traitement est mesurée et publiée.

    Le relais de HubSpot ne rend pas les en-têtes à la carte : le relevé part aussi dans le
    corps, que la carte joint à sa propre mesure — l'écart est le coût du relais.
    """
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot()
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    with caplog.at_level("INFO", logger="app.core.chronometrage"):
        reponse = requete_carte(
            CHEMIN_CARTE_CONTEXTE,
            hubspot_deal_id=etude.hubspot_deal_id,
            entetes_droits=entetes_read,
        )

    assert reponse.status_code == 200, reponse.text
    etapes = {
        mesure.split(";")[0].strip() for mesure in reponse.headers["Server-Timing"].split(",")
    }
    assert {"verification_hubspot", "coherence", "lecture", "total"} <= etapes
    # Une étape au nom sensible sortirait masquée (`***`) de la ligne JSON des logs.
    assert not any(cle_sensible(etape) for etape in etapes)
    (releve,) = [r for r in caplog.records if r.getMessage() == "carte.chronometrage"]
    assert releve.route == "contexte"
    assert releve.statut == 200
    assert set(releve.etapes_ms) == etapes
    assert "correction" not in etapes
    corps = reponse.json()["chronometrage"]
    assert set(corps["etapes"]) | {"total"} == etapes
    assert corps["total_ms"] == releve.etapes_ms["total"]
    assert corps["requete"] == reponse.headers["X-Request-ID"]
    assert corps["seuil_lent_ms"] == 1500


def test_un_refus_de_la_carte_porte_aussi_son_chronometrage(
    requete_carte, entetes_read, make_liaison, make_etude, caplog
) -> None:
    """Un appel lent qui finit en refus ou en panne doit rester mesurable : relevé journalisé
    et joint à l'enveloppe d'erreur, comme pour une réponse réussie."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(hubspot_deal_id="DEAL-0421")

    with caplog.at_level("INFO", logger="app.core.chronometrage"):
        reponse = requete_carte(
            CHEMIN_CARTE_RESYNC,
            corps={"hubspot_deal_id": etude.hubspot_deal_id},
            entetes_droits=entetes_read,
        )

    assert reponse.status_code == 403, reponse.text
    corps = reponse.json()
    assert erreur(reponse)["details"]["required_permission"] == PERMISSION_WRITE
    assert {"verification_hubspot", "liaison"} <= set(corps["chronometrage"]["etapes"])
    (releve,) = [r for r in caplog.records if r.getMessage() == "carte.chronometrage"]
    assert releve.statut == 403
    assert releve.route == "resynchroniser"


@pytest.mark.parametrize(
    ("corps", "attendu"),
    [
        (b'{"a":1}', {"a": 1, "chronometrage": {"total_ms": 1.0}}),
        (b"{}", {"chronometrage": {"total_ms": 1.0}}),
        (b"[1]", [1]),
    ],
)
def test_le_releve_s_insere_dans_les_octets_d_un_objet(corps: bytes, attendu: Any) -> None:
    """Le relevé rejoint un objet JSON sans réencodage ; tout autre corps reste tel quel."""
    assert json.loads(chronometrage._avec_releve(corps, {"total_ms": 1.0})) == attendu
    assert chronometrage._avec_releve(b"pas du JSON", {}) == b"pas du JSON"


def test_le_chronometrage_ne_touche_que_la_carte(client) -> None:
    """Hors `/api/v1/carte/*`, ni champ ajouté ni en-tête : l'admin n'en a pas l'usage."""
    reponse = client.get("/health")

    assert "chronometrage" not in reponse.json()
    assert "server-timing" not in reponse.headers


def test_la_recherche_de_correction_a_sa_propre_etape(
    requete_carte, entetes_write, make_liaison, make_etude, transaction_hubspot
) -> None:
    """Une incohérence ouverte et un compte `write` : la correction est chronométrée à part,
    pas sous `lecture`."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421", type_contrat="CE")
    transaction_hubspot("0421 - EDF", type_contrat="CC")

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE,
        hubspot_deal_id=etude.hubspot_deal_id,
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["correction"] is not None
    etapes = {
        mesure.split(";")[0].strip() for mesure in reponse.headers["Server-Timing"].split(",")
    }
    assert "correction" in etapes


def test_contexte_en_base_seule_sans_hubspot_ni_correction(
    requete_carte, entetes_write, make_liaison, make_etude, transaction_hubspot, respx_router
) -> None:
    """`verifier=false` : ce que la carte affiche en attendant la vérification — incohérences
    déjà connues, aucune lecture HubSpot, ni correction ni noms, et `verifie` faux pour que la
    carte masque ses écritures."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421", type_contrat="CE")
    transaction_hubspot("0421 - EDF", type_contrat="CC")
    verifie = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_write
    ).json()
    assert verifie["verifie"] is True
    assert verifie["incoherences"]
    assert verifie["correction"] is not None
    respx_router.calls.clear()

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE,
        hubspot_deal_id=etude.hubspot_deal_id,
        verifier="false",
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    en_base = reponse.json()
    assert en_base["verifie"] is False
    assert en_base["incoherences"] == verifie["incoherences"]
    assert en_base["correction"] is None
    assert en_base["etude"] == verifie["etude"]
    assert "coherence" not in en_base["chronometrage"]["etapes"]
    assert respx_router.calls.call_count == 0


def test_hub05_lien_profond_vers_l_admin(
    requete_carte, entetes_manage, make_liaison, make_etude, transaction_hubspot
) -> None:
    """HUB-05 : la carte reçoit un lien profond construit depuis `ADMIN_BASE_URL`."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot()
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE,
        hubspot_deal_id=etude.hubspot_deal_id,
        entetes_droits=entetes_manage,
    )

    assert reponse.json()["lien_admin"] == f"https://docs.test/etudes/{etude.id}"


@pytest.mark.parametrize("droits", ["entetes_read", "entetes_write"])
def test_hub05_pas_de_lien_admin_sans_manage(
    requete_carte, make_liaison, make_etude, transaction_hubspot, request, droits
) -> None:
    """HUB-05/AUTH-08 : l'admin est réservée à `eticdocs.manage` — un `read` ou un `write`
    n'y trouverait que sa page de profil. La carte ne leur sert donc pas de lien."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot()
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE,
        hubspot_deal_id=etude.hubspot_deal_id,
        entetes_droits=request.getfixturevalue(droits),
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["etude"] == {"numero": "0421"}
    assert reponse.json()["lien_admin"] is None


def test_hub04_json_et_fraicheur_servis_a_la_carte(
    client,
    requete_carte,
    entetes_read,
    entetes_manage,
    make_liaison,
    make_etude,
    transaction_hubspot,
    contacts_hubspot,
) -> None:
    """HUB-04 : la carte affiche la fraîcheur du JSON (MET-08) — aucune pour un JSON jamais
    synchronisé — et les intervenants (HUB-03) — rien d'autre du payload."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot(proprietes={"amount": ""})
    contacts_hubspot((("C-7", ("Intervenant.e",), {}),))
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    ecriture = client.put(
        f"/api/v1/etudes/{etude.id}/json",
        json={
            "payload": {
                "synthese": {"description": "Refonte"},
                "personnes": {"intervenants": [{"hubspot_contact_id": "C-7"}]},
            },
            "confirmation": True,
        },
        headers=entetes_manage,
    )
    assert ecriture.status_code == 200, ecriture.text

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )

    charge = reponse.json()
    # JSON écrit par l'admin, jamais synchronisé : la carte affiche « Jamais synchronisée ».
    assert charge["fraicheur"] is None
    # Contact sans prénom, nom ni type de contact : pas de nom, et « invalide ».
    assert charge["intervenants"] == [
        {
            "hubspot_contact_id": "C-7",
            "nom": None,
            "validite": "invalide",
            "validite_libelle": "Invalide",
            "nb_jeh": None,
            "documents": [],
        }
    ]
    assert "Refonte" not in reponse.text


def test_hub03_un_json_non_conforme_ne_fait_pas_echouer_la_carte(
    requete_carte,
    entetes_read,
    make_liaison,
    make_etude,
    make_document,
    transaction_hubspot,
    contacts_hubspot,
    db: Session,
) -> None:
    """Un payload stocké non conforme au schéma n'éteint pas la carte entière.

    Le payload n'est pas revalidé pour la carte : documents, incohérences et fraîcheur restent
    servis, et seuls les intervenants lisibles — porteurs d'un identifiant de contact — le
    sont, JEH illisibles écartés. La non-conformité se signale et se corrige dans l'admin
    (MET-07).
    """
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    # Transaction renommée : une incohérence est ouverte à l'ouverture de la carte.
    transaction_hubspot("0999 - Autre")
    contacts_hubspot()
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    make_document(etude=etude)
    db.add(
        EtudeJson(
            etude_id=etude.id,
            payload={
                "cle_inconnue": True,
                "synthese": "pas un objet",
                "personnes": {
                    "intervenants": [
                        {"hubspot_contact_id": "C-1", "nom": "champ interdit"},
                        {"nom": "sans identifiant"},
                        {"hubspot_contact_id": ""},
                        "pas une personne",
                    ]
                },
                "totaux": {
                    "jeh_par_intervenant": [
                        {"hubspot_contact_id": "C-1", "nb_jeh": "beaucoup"},
                        "pas une entrée",
                    ]
                },
            },
            schema_version=1,
            sync_at=datetime.now(UTC),
        )
    )
    db.commit()

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )

    assert reponse.status_code == 200, reponse.text
    charge = reponse.json()
    assert charge["intervenants"] == [
        {
            "hubspot_contact_id": "C-1",
            "nom": None,
            "validite": None,
            "validite_libelle": None,
            "nb_jeh": None,
            "documents": [],
        }
    ]
    assert set(charge["fraicheur"]) == {"sync_at"}
    assert charge["documents"]["total"] == 1
    assert [i["nature_libelle"] for i in charge["incoherences"]] == ["Transaction renommée"]


def _ecrire_json(client, entetes_manage, etude, payload) -> None:
    """Écrit le JSON d'étude par la route de l'admin (ADM-05) : pas de payload forgé en base."""
    reponse = client.put(
        f"/api/v1/etudes/{etude.id}/json",
        json={"payload": payload, "confirmation": True},
        headers=entetes_manage,
    )
    assert reponse.status_code == 200, reponse.text


def test_met16_un_rm_apparait_sous_son_intervenant(
    client,
    requete_carte,
    entetes_read,
    entetes_manage,
    make_liaison,
    make_etude,
    type_reference,
    make_document,
    transaction_hubspot,
    contacts_hubspot,
) -> None:
    """MET-16, critère d'acceptation côté carte : « un RM apparaît sous son intervenant ».

    Le rapprochement est fait par le serveur : le document intervenant sort des sections
    d'étude (HUB-01) et se range sous la personne qu'il désigne (HUB-03). Il compte toujours
    dans `total` — la carte annonce ce qu'elle référence, pas ce qu'elle a rangé.
    """
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot(proprietes={"amount": ""})
    contacts_hubspot((("C-7", ("Intervenant.e",), {}), ("C-8", ("Intervenant.e",), {})))
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    _ecrire_json(
        client,
        entetes_manage,
        etude,
        {
            "personnes": {
                "intervenants": [{"hubspot_contact_id": "C-7"}, {"hubspot_contact_id": "C-8"}]
            }
        },
    )
    recapitulatif = type_reference("RM")
    convention = type_reference("CE")
    make_document(
        etude=etude,
        type_document=recapitulatif,
        nom_fichier="RM C-7.docx",
        hubspot_contact_id="C-7",
    )
    make_document(etude=etude, type_document=convention)

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )

    assert reponse.status_code == 200, reponse.text
    charge = reponse.json()
    premier, second = charge["intervenants"]
    assert premier["hubspot_contact_id"] == "C-7"
    assert [document["nom_fichier"] for document in premier["documents"]] == ["RM C-7.docx"]
    assert premier["documents"][0]["type_code"] == "RM"
    assert premier["documents"][0]["statut_libelle"] == "Brouillon"
    assert premier["documents"][0]["lien_drive"]
    # Un intervenant sans document n'est pas un intervenant absent (HUB-03).
    assert second == {
        "hubspot_contact_id": "C-8",
        "nom": None,
        "validite": "invalide",
        "validite_libelle": "Invalide",
        "nb_jeh": None,
        "documents": [],
    }

    documents_etude = charge["documents"]
    assert [d["type_code"] for d in documents_etude["contractuels"]] == ["CE"]
    assert documents_etude["commerciaux"] == []
    assert documents_etude["autres"] == []
    assert documents_etude["total"] == 2
    assert documents_etude["tronque"] is False


def test_hub03_les_jeh_par_intervenant_viennent_du_phasage(
    client,
    requete_carte,
    entetes_read,
    entetes_manage,
    make_liaison,
    make_etude,
    transaction_hubspot,
    contacts_hubspot,
) -> None:
    """HUB-03 : les JEH servis sont ceux du JSON (MET-06), intervenant par intervenant.

    Un intervenant qu'aucune phase ne cite n'a **pas** de JEH : `null`, et non `0`. Tant que
    l'analyse du phasage n'a rien produit, la section n'en affiche donc aucun — ce n'est pas un
    manque, c'est ce que l'étude sait d'elle-même.
    """
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot(proprietes={"amount": ""})
    contacts_hubspot((("C-7", ("Intervenant.e",), {}), ("C-8", ("Intervenant.e",), {})))
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    _ecrire_json(
        client,
        entetes_manage,
        etude,
        {
            "personnes": {
                "intervenants": [{"hubspot_contact_id": "C-7"}, {"hubspot_contact_id": "C-8"}]
            },
            "phases": [
                {
                    "numero": 1,
                    "titre": "Cadrage",
                    "nb_jeh": 3,
                    "prix_jeh": 300,
                    "intervenants": [{"hubspot_contact_id": "C-7", "nb_jeh": 3}],
                },
                {
                    "numero": 2,
                    "titre": "Réalisation",
                    "nb_jeh": 4,
                    "prix_jeh": 300,
                    "intervenants": [{"hubspot_contact_id": "C-7", "nb_jeh": 4}],
                },
            ],
        },
    )

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )

    assert reponse.status_code == 200, reponse.text
    assert [
        (intervenant["hubspot_contact_id"], intervenant["nb_jeh"])
        for intervenant in reponse.json()["intervenants"]
    ] == [("C-7", 7), ("C-8", None)]


def test_hub03_un_document_dont_l_intervenant_a_quitte_le_json_reste_visible(
    client,
    requete_carte,
    entetes_read,
    entetes_manage,
    make_liaison,
    make_etude,
    type_reference,
    make_document,
    transaction_hubspot,
    contacts_hubspot,
) -> None:
    """Un RM survit au retrait de son intervenant du JSON — et reste visible sous lui.

    MET-16 contrôle l'intervenant **à l'import** ; une dissociation du contact dans HubSpot le
    fait ensuite sortir du bloc Personnes à la resynchronisation. Le document, lui, demeure
    référencé : le masquer le rendrait introuvable depuis la carte. Il est donc servi sous son
    contact, après les intervenants du JSON, sans JEH.
    """
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot(proprietes={"amount": ""})
    contacts_hubspot((("C-7", ("Intervenant.e",), {}),))
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    _ecrire_json(
        client,
        entetes_manage,
        etude,
        {"personnes": {"intervenants": [{"hubspot_contact_id": "C-7"}]}},
    )
    recapitulatif = type_reference("RM")
    make_document(
        etude=etude,
        type_document=recapitulatif,
        nom_fichier="RM C-9.docx",
        hubspot_contact_id="C-9",
    )

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )

    assert reponse.status_code == 200, reponse.text
    charge = reponse.json()
    assert [intervenant["hubspot_contact_id"] for intervenant in charge["intervenants"]] == [
        "C-7",
        "C-9",
    ]
    parti = charge["intervenants"][1]
    assert parti["nb_jeh"] is None
    assert [document["nom_fichier"] for document in parti["documents"]] == ["RM C-9.docx"]
    assert charge["documents"]["total"] == 1
    assert charge["documents"]["tronque"] is False


def test_hub03_les_intervenants_sont_nommes_depuis_hubspot(
    client,
    requete_carte,
    entetes_read,
    entetes_manage,
    make_liaison,
    make_etude,
    transaction_hubspot,
    contacts_hubspot,
    db: Session,
    caplog,
) -> None:
    """HUB-03 (amendée le 2026-10-04) : chaque intervenant est servi **nommé**, nom lu dans
    HubSpot à l'instant — deux propriétés demandées, rien d'écrit en base ni au journal (MET-18).

    Un contact sans prénom ni nom reste désigné par son identifiant : `nom` vaut `null`.
    """
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot(proprietes={"amount": ""})
    lecture_noms = contacts_hubspot(
        (
            ("C-7", ("Intervenant.e",), {"firstname": "Léa", "lastname": " Martin "}),
            ("C-8", ("Intervenant.e",), {"firstname": "", "lastname": None}),
        )
    )
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    _ecrire_json(
        client,
        entetes_manage,
        etude,
        {
            "personnes": {
                "intervenants": [{"hubspot_contact_id": "C-7"}, {"hubspot_contact_id": "C-8"}]
            }
        },
    )

    with caplog.at_level("DEBUG"):
        reponse = requete_carte(
            CHEMIN_CARTE_CONTEXTE,
            hubspot_deal_id=etude.hubspot_deal_id,
            entetes_droits=entetes_read,
        )

    assert reponse.status_code == 200, reponse.text
    assert [(i["hubspot_contact_id"], i["nom"]) for i in reponse.json()["intervenants"]] == [
        ("C-7", "Léa Martin"),
        ("C-8", None),
    ]
    assert lecture_noms is not None
    corps = json.loads(lecture_noms.calls.last.request.content)
    assert corps["properties"] == ["firstname", "lastname", "type_de_contact"]
    assert sorted(entree["id"] for entree in corps["inputs"]) == ["C-7", "C-8"]
    assert "noms;" in reponse.headers["Server-Timing"]
    # Ni stocké ni journalisé.
    db.expire_all()
    assert "Martin" not in json.dumps(db.get(EtudeJson, etude.id).payload)
    assert not [r for r in caplog.records if "Martin" in r.getMessage() + str(r.__dict__)]


def test_les_contacts_a_associer_sont_nommes_avec_les_intervenants(
    client,
    requete_carte,
    entetes_read,
    entetes_manage,
    make_liaison,
    make_etude,
    transaction_hubspot,
    contacts_hubspot,
    db: Session,
) -> None:
    """Un phasage incohérent qui cite un contact non associé le nomme dans le bandeau : lu dans
    la même lecture que les intervenants (MET-18), jamais stocké."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot(proprietes={"amount": ""})
    lecture_noms = contacts_hubspot(
        (
            ("C-7", ("Intervenant.e",), {"firstname": "Léa", "lastname": "Martin"}),
            ("C-9", (), {"firstname": "Marc", "lastname": "Roux"}),
        )
    )
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    _ecrire_json(
        client,
        entetes_manage,
        etude,
        {"personnes": {"intervenants": [{"hubspot_contact_id": "C-7"}]}},
    )
    incoherences.synchroniser(
        db,
        hubspot_deal_id=etude.hubspot_deal_id,
        natures_verifiees=("phasage_incoherent",),
        constats=[
            incoherences.Constat(
                nature="phasage_incoherent",
                etude_id=etude.id,
                details={
                    "controles": ["intervenant_non_associe"],
                    "valeurs": {"intervenant_non_associe": {"etic_docs": ["C-9"]}},
                },
            )
        ],
    )
    db.commit()

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )

    assert reponse.status_code == 200, reponse.text
    (incoherence,) = [
        i for i in reponse.json()["incoherences"] if i["nature_libelle"] == "Phasage incohérent"
    ]
    assert incoherence["contacts_a_associer"] == [{"hubspot_contact_id": "C-9", "nom": "Marc Roux"}]
    assert lecture_noms is not None
    corps = json.loads(lecture_noms.calls.last.request.content)
    assert sorted(entree["id"] for entree in corps["inputs"]) == ["C-7", "C-9"]


def test_hub03_la_validite_de_chaque_intervenant_suit_son_type_de_contact(
    client,
    requete_carte,
    entetes_read,
    entetes_manage,
    make_liaison,
    make_etude,
    transaction_hubspot,
    contacts_hubspot,
) -> None:
    """Valide et alumni pour leurs deux valeurs — celles du portail, via la correspondance —,
    invalide pour toute autre, vide comprise."""
    installer_correspondance(
        CorrespondanceHubSpot(valeurs_type_contact={"intervenant alumni": "Ancien"})
    )
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot(proprietes={"amount": ""})
    types = {
        "C-1": "intervenant valide",
        "C-2": "Ancien",
        "C-3": "intervenant invalide",
        "C-4": "partenaire",
        "C-5": None,
        # La valeur d'ETIC, remplacée sur ce portail, n'y vaut plus alumni.
        "C-6": "intervenant alumni",
    }
    contacts_hubspot(
        tuple(
            (contact, ("Intervenant.e",), {"type_de_contact": valeur})
            for contact, valeur in types.items()
        )
    )
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    _ecrire_json(
        client,
        entetes_manage,
        etude,
        {"personnes": {"intervenants": [{"hubspot_contact_id": c} for c in types]}},
    )

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )

    assert reponse.status_code == 200, reponse.text
    assert [
        (i["hubspot_contact_id"], i["validite"], i["validite_libelle"])
        for i in reponse.json()["intervenants"]
    ] == [
        ("C-1", "valide", "Valide"),
        ("C-2", "alumni", "Alumni"),
        ("C-3", "invalide", "Invalide"),
        ("C-4", "invalide", "Invalide"),
        ("C-5", "invalide", "Invalide"),
        ("C-6", "invalide", "Invalide"),
    ]


def test_hub03_hubspot_muet_la_carte_sert_les_intervenants_sans_nom(
    client,
    requete_carte,
    entetes_read,
    entetes_manage,
    make_liaison,
    make_etude,
    transaction_hubspot,
    contacts_hubspot,
) -> None:
    """NFR-06 : un nom est un confort de lecture — HubSpot en panne, la carte s'ouvre quand
    même, chaque intervenant désigné par son identifiant."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot(proprietes={"amount": ""})
    lecture_noms = contacts_hubspot((("C-7", ("Intervenant.e",), {"firstname": "Léa"}),))
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    payload = {"personnes": {"intervenants": [{"hubspot_contact_id": "C-7"}]}}
    _ecrire_json(client, entetes_manage, etude, payload)
    assert lecture_noms is not None
    lecture_noms.mock(return_value=httpx.Response(503))

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )

    assert reponse.status_code == 200, reponse.text
    # Ni nom ni validité devinée : la carte n'affiche rien dans la colonne.
    assert reponse.json()["intervenants"] == [
        {
            "hubspot_contact_id": "C-7",
            "nom": None,
            "validite": None,
            "validite_libelle": None,
            "nb_jeh": None,
            "documents": [],
        }
    ]


def test_hub03_sans_intervenant_aucun_nom_n_est_demande(
    requete_carte, entetes_read, make_liaison, make_etude, transaction_hubspot
) -> None:
    """Rien à nommer, rien à demander : sans intervenant, HubSpot n'est pas interrogé pour des
    noms (un appel non déclaré ferait échouer ce test, `respx_router`)."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot()
    etude = make_etude(hubspot_deal_id="DEAL-0421")

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["intervenants"] == []


def test_contexte_lit_transaction_et_noms_en_meme_temps(
    client,
    requete_carte,
    entetes_read,
    entetes_manage,
    principal_read,
    make_liaison,
    make_etude,
    transaction_hubspot,
    contacts_hubspot,
    respx_router,
    db: Session,
) -> None:
    """Les deux lectures HubSpot de `/contexte` — la transaction (cohérence) et les noms — sont
    **simultanées**, et la réponse est celle de l'enchaînement en série qui les précédait.

    Chaque lecture n'aboutit que si l'autre est en vol au même moment : en série, la première
    attend 2 s puis échoue, et l'incohérence ou le nom manque à la réponse. Une lecture de
    chaque, pas une de plus.
    """
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    lecture_transaction = transaction_hubspot("9999 - Transaction renommée")
    lecture_noms = contacts_hubspot(
        (("C-7", ("Intervenant.e",), {"firstname": "Léa", "lastname": "Martin"}),)
    )
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    payload = {"personnes": {"intervenants": [{"hubspot_contact_id": "C-7"}]}}
    _ecrire_json(client, entetes_manage, etude, payload)
    assert lecture_noms is not None

    en_vol: set[str] = set()
    abouties: set[str] = set()
    toutes_en_vol = asyncio.Event()

    async def attendre_l_autre(lecture: str) -> None:
        en_vol.add(lecture)
        if len(en_vol) == 2:
            toutes_en_vol.set()
        try:
            await asyncio.wait_for(toutes_en_vol.wait(), timeout=2)
        finally:
            en_vol.discard(lecture)
        abouties.add(lecture)

    repondre_transaction = lecture_transaction.side_effect
    reponse_noms = lecture_noms.return_value

    async def transaction_simultanee(requete: httpx.Request) -> httpx.Response:
        await attendre_l_autre("transaction")
        return repondre_transaction(requete)

    async def noms_simultanes(_requete: httpx.Request) -> httpx.Response:
        await attendre_l_autre("noms")
        return reponse_noms

    lecture_transaction.side_effect = transaction_simultanee
    lecture_noms.side_effect = noms_simultanes
    # L'écriture du JSON par l'admin a déjà lu HubSpot : seules comptent les lectures qui suivent.
    for appels in (respx_router.calls, lecture_transaction.calls, lecture_noms.calls):
        appels.clear()

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )

    assert reponse.status_code == 200, reponse.text
    charge = corps_carte(reponse)
    assert abouties == {"transaction", "noms"}
    assert [i["nom"] for i in charge["intervenants"]] == ["Léa Martin"]
    assert [i["nature_libelle"] for i in charge["incoherences"]], charge
    assert lecture_transaction.call_count == 1
    assert lecture_noms.call_count == 1
    assert respx_router.calls.call_count == 2
    # Même réponse que la composition en série : contexte relu en base après la cohérence, puis
    # nommé.
    db.expire_all()
    attendu = carte._contexte_apres_ecriture(db, principal_read, etude.hubspot_deal_id)
    attendu = attendu.model_copy(
        update={
            "intervenants": carte._identifies(
                attendu.intervenants,
                {
                    "C-7": noms_intervenants.IdentiteIntervenant(
                        nom="Léa Martin", validite="invalide"
                    )
                },
            )
        }
    )
    assert charge == attendu.model_dump(mode="json")


# --- §15.37 : vérification des montants impossible, un avertissement ---------------------------


def _contexte_apres_resynchronisation(
    client, requete_carte, entetes_read, entetes_manage, etude
) -> dict[str, Any]:
    resynchro = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage)
    assert resynchro.status_code == 200, resynchro.text
    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def test_15_37_une_ce_sans_frais_est_avertie_sans_incoherence(
    client,
    requete_carte,
    entetes_read,
    entetes_manage,
    make_liaison,
    make_etude,
    transaction_hubspot,
    contacts_hubspot,
) -> None:
    """Une CE dont HubSpot ne porte pas les frais : la vérification des montants est
    impossible, et la carte comme l'admin le disent en nommant ce qui manque. Ce n'est pas une
    incohérence : rien n'est ouvert, aucune action n'est fermée."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot(
        proprietes={
            "amount": "1000",
            "montant_total_sans_frais": "1000",
            "frais_de_gestion": "",
            "eco_participation": "",
        }
    )
    contacts_hubspot()
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    charge = _contexte_apres_resynchronisation(
        client, requete_carte, entetes_read, entetes_manage, etude
    )

    attendu = {
        "message": "Vérification des montants impossible : frais de gestion et éco-participation "
        "non renseignés dans HubSpot.",
    }
    assert charge["verification_montants"] == attendu
    assert charge["incoherences"] == []
    json_admin = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()
    assert json_admin["verification_montants"] == attendu


def test_15_37_une_convention_cadre_sans_montant_n_est_pas_avertie(
    client,
    requete_carte,
    entetes_read,
    entetes_manage,
    make_liaison,
    make_etude,
    transaction_hubspot,
    contacts_hubspot,
) -> None:
    """Une convention cadre n'a pas de montant : rien à vérifier, rien à signaler."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot(type_contrat="CC", proprietes={"amount": ""})
    contacts_hubspot()
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421", type_contrat="CC")

    charge = _contexte_apres_resynchronisation(
        client, requete_carte, entetes_read, entetes_manage, etude
    )

    assert charge["verification_montants"] is None
    assert charge["incoherences"] == []


@pytest.mark.parametrize(("type_contrat", "attendu"), [("CE", True), ("CC", False)])
def test_hub07_le_contexte_dit_si_un_phasage_est_attendu(
    requete_carte,
    entetes_read,
    make_liaison,
    make_etude,
    transaction_hubspot,
    type_contrat,
    attendu,
) -> None:
    """HUB-07, §5.6 : l'onglet Phasage n'existe que pour un type de contrat qui en attend un ;
    la carte le sait dès `/contexte`, sans lire `/carte/phasage`."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot(type_contrat=type_contrat)
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421", type_contrat=type_contrat)

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["phasage_attendu"] is attendu


# --- AUTH-06 : les droits sont ceux du compte lié ---------------------------------------------


def test_auth06_carte_sans_droit_write_refusee_sur_une_ecriture(
    requete_carte, entetes_read, make_liaison, make_etude, db: Session
) -> None:
    """AUTH-06 : le contrôle reste **côté serveur** et le 403 porte `required_permission`."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(hubspot_deal_id="DEAL-0421")

    reponse = requete_carte(
        CHEMIN_CARTE_RESYNC,
        corps={"hubspot_deal_id": etude.hubspot_deal_id},
        entetes_droits=entetes_read,
    )

    assert reponse.status_code == 403, reponse.text
    assert erreur(reponse)["details"]["required_permission"] == PERMISSION_WRITE
    assert list(evenements_audit(db)) == []


def test_auth06_carte_sans_droit_du_tout_ne_lit_rien(
    requete_carte, droits_carte, make_liaison, make_etude
) -> None:
    """AUTH-06 : sans aucun droit, la carte ne **lit** pas non plus — 403, jamais un repli.

    Un membre lié n'est pas pour autant autorisé sur ETIC Docs : `/authz/permissions` peut
    répondre `200` avec une liste vide (« tout membre actif peut se connecter, l'identité ne
    confère aucun droit en soi »). Les lectures de la carte exigent `eticdocs.read`.
    """
    droits_carte("M-1", permissions=())
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    make_etude(hubspot_deal_id="DEAL-0421")

    reponse = requete_carte(CHEMIN_CARTE_CONTEXTE, hubspot_deal_id="DEAL-0421")

    assert reponse.status_code == 403, reponse.text
    assert erreur(reponse)["details"]["required_permission"] == PERMISSION_READ


def test_auth06_carte_sans_droit_du_tout_refusee(
    requete_carte, droits_carte, make_liaison, make_etude
) -> None:
    """AUTH-06 : sans droits résolus, la carte n'écrit pas — 403, jamais un repli."""
    droits_carte("M-1", permissions=())
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(hubspot_deal_id="DEAL-0421")

    reponse = requete_carte(CHEMIN_CARTE_RESYNC, corps={"hubspot_deal_id": etude.hubspot_deal_id})

    assert reponse.status_code == 403
    assert erreur(reponse)["details"]["required_permission"] == PERMISSION_WRITE


# HUB-06 côté écriture (« pas d'étude » n'est pas « pas le droit ») : couvert par
# `tests/test_resynchronisation.py::test_hub06_une_transaction_sans_etude_repond_404_et_non_403`.


def test_nfr05_la_carte_ne_renvoie_aucun_email(
    requete_carte, entetes_read, make_liaison, make_etude, transaction_hubspot
) -> None:
    """NFR-05 : l'e-mail n'est pas persisté et ne remonte pas de la liaison."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot()
    etude = make_etude(hubspot_deal_id="DEAL-0421")

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )

    assert "@" not in reponse.text


def test_carte_deal_id_obligatoire(requete_carte, entetes_read, make_liaison) -> None:
    """Contrat : `hubspot_deal_id` est requis — un appel sans transaction est une erreur client."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")

    reponse = requete_carte(CHEMIN_CARTE_CONTEXTE, entetes_droits=entetes_read)

    assert reponse.status_code == 422
    assert erreur(reponse)["code"] == "validation_error"


# --- Aperçu des documents, carte de la barre latérale (§7.1, §15.31) -------------------------


def test_resume_documents_a_plat_plus_recents_d_abord_sans_tresorerie(
    requete_carte,
    entetes_read,
    make_liaison,
    make_etude,
    make_type_document,
    type_reference,
    make_document,
    transaction_hubspot,
    contacts_hubspot,
    respx_router,
) -> None:
    """§7.1 : documents d'étude et d'intervenant à plat, plus récents d'abord ; la trésorerie,
    importée de la comptabilité, n'y est pas.

    Lu en base seule : les routes HubSpot que lit `/contexte` sont déclarées, et aucune n'est
    appelée — ni la vérification de cohérence, ni les noms (MET-18).
    """
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    lecture_transaction = transaction_hubspot()
    contacts_hubspot((("C-7", ("Intervenant.e",), {"firstname": "Léa"}),))
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    make_document(etude=etude, type_document=type_reference("PC"), nom_fichier="PC.docx")
    facture = make_type_document(code="FA", famille="tresorerie", role_destinataire="payeur")
    make_document(etude=etude, type_document=facture, nom_fichier="FA.pdf")
    recapitulatif = make_document(
        etude=etude,
        type_document=type_reference("RM"),
        nom_fichier="RM C-7.docx",
        hubspot_contact_id="C-7",
    )
    recapitulatif.numero_intervenant = 2
    make_document(etude=etude, type_document=type_reference("CE"), nom_fichier="CE.docx")

    with requetes_sql() as requetes:
        reponse = requete_carte(
            CHEMIN_CARTE_RESUME, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
        )

    assert reponse.status_code == 200, reponse.text
    charge = corps_carte(reponse)
    assert set(charge) == {"etude", "documents", "lien_phasage"}
    assert charge["etude"] == {"numero": "0421"}
    assert charge["lien_phasage"] is None
    # Désignés comme leur nom de fichier, qui n'est pas servi : le RM par le numéro de son
    # intervenant.
    assert [document["designation"] for document in charge["documents"]] == ["CE", "RM2", "PC"]
    assert "nom_fichier" not in charge["documents"][0]
    assert charge["documents"][0]["statut_libelle"] == "Brouillon"
    assert charge["documents"][0]["lien_drive"]
    # Aucun appel sortant : ni HubSpot (cohérence, noms), ni ETIC Members (droits en en-têtes).
    assert not lecture_transaction.called
    assert respx_router.calls.call_count == 0
    # Quatre requêtes : liaison, étude, page des documents (type joint, trésorerie exclue dans la
    # requête), analyse de phasage. Ni compte ni types d'avenant, que l'aperçu n'affiche pas ;
    # sans avenant dans la page, la relation d'origine ne coûte rien. Le N+1 est gardé par le
    # test suivant.
    assert len(requetes) == 4, requetes
    assert "server-timing" in reponse.headers


def test_resume_donne_le_lien_du_phasage_technique(
    requete_carte, entetes_read, make_liaison, make_etude, db
) -> None:
    """§7.1, §15.40 : le PDF de l'unique analyse de phasage, quel qu'en soit l'état."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    db.add(
        AnalysePhasage(
            etude_id=etude.id,
            drive_file_id="PDF-1",
            source="phasage",
            fichier_depose=True,
            etat="abandonnee",
            ecarts=[],
            contexte=None,
            nom_fichier="0421 - Phasage - Refonte.pdf",
            membre_id="M-1",
        )
    )
    db.commit()

    reponse = requete_carte(
        CHEMIN_CARTE_RESUME, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["lien_phasage"] == "https://drive.google.com/open?id=PDF-1"


def test_resume_cout_sql_independant_du_nombre_de_documents(
    requete_carte, entetes_read, make_liaison, make_etude, type_reference, make_document, db
) -> None:
    """Sans N+1 : dix documents de plus — signés, avec ou sans avenant — ne coûtent aucune
    requête de plus. Le rang de chaque avenant est servi."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    convention = type_reference("CE")
    avenant_type = type_reference("CEAV")

    def _avenant_de(origine: Document) -> Document:
        avenant = make_document(etude=etude, type_document=avenant_type)
        avenant.document_parent_id = origine.id
        db.commit()
        return avenant

    _avenant_de(make_document(etude=etude, type_document=convention, statut="signe"))

    def _compter() -> tuple[int, list[dict[str, Any]]]:
        with requetes_sql() as requetes:
            reponse = requete_carte(
                CHEMIN_CARTE_RESUME,
                hubspot_deal_id=etude.hubspot_deal_id,
                entetes_droits=entetes_read,
            )
        assert reponse.status_code == 200, reponse.text
        return len(requetes), reponse.json()["documents"]

    un_avenant, _ = _compter()
    for rang in range(5):
        signee = make_document(etude=etude, type_document=convention, statut="signe")
        if rang % 2:
            _avenant_de(signee)
            _avenant_de(signee)

    compte, servis = _compter()
    assert compte == un_avenant
    assert sorted(document["rang_avenant"] or 0 for document in servis) == [0] * 6 + [1, 1, 1, 2, 2]
    assert sorted(document["designation"] for document in servis) == (
        ["CE"] * 6 + ["CE AV1"] * 3 + ["CE AV2"] * 2
    )


def test_resume_transaction_sans_etude_etat_vide(
    requete_carte, entetes_read, make_liaison, respx_router
) -> None:
    """HUB-06 : `etude: null` et aucun document, jamais une erreur — et rien de plus n'est lu."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")

    with requetes_sql() as requetes:
        reponse = requete_carte(
            CHEMIN_CARTE_RESUME, hubspot_deal_id="DEAL-SANS-ETUDE", entetes_droits=entetes_read
        )

    assert reponse.status_code == 200, reponse.text
    assert corps_carte(reponse) == {"etude": None, "documents": [], "lien_phasage": None}
    assert not [requete for requete in requetes if "FROM documents" in requete]
    assert respx_router.calls.call_count == 0


def test_resume_sans_droit_du_tout_ne_lit_rien(
    requete_carte, droits_carte, make_liaison, make_etude
) -> None:
    """AUTH-06 : sans `eticdocs.read`, 403 avant toute lecture de l'étude ou de ses documents."""
    droits_carte("M-1", permissions=())
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    make_etude(hubspot_deal_id="DEAL-0421")

    with requetes_sql() as requetes:
        reponse = requete_carte(CHEMIN_CARTE_RESUME, hubspot_deal_id="DEAL-0421")

    assert reponse.status_code == 403, reponse.text
    assert erreur(reponse)["details"]["required_permission"] == PERMISSION_READ
    assert not [requete for requete in requetes if "FROM etudes" in requete]
    assert not [requete for requete in requetes if "FROM documents" in requete]


# --- Contenu en vigueur de l'étude (onglet Contenu) -----------------------------------------


def test_contenu_sert_phases_livrables_et_elements_client_en_vigueur(
    client,
    requete_carte,
    entetes_read,
    entetes_manage,
    make_liaison,
    make_etude,
    transaction_hubspot,
    contacts_hubspot,
    respx_router,
) -> None:
    """Les blocs de provenance phasage du JSON d'étude, totaux calculés compris ; lus en base
    seule, sans appel à HubSpot."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot(proprietes={"amount": ""})
    contacts_hubspot((("C-7", ("Intervenant.e",), {}),))
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    _ecrire_json(
        client,
        entetes_manage,
        etude,
        {
            "personnes": {"intervenants": [{"hubspot_contact_id": "C-7"}]},
            "phases": [
                {
                    "numero": 1,
                    "titre": "Cadrage",
                    "nb_jeh": 3,
                    "prix_jeh": 300,
                    "intervenants": [{"hubspot_contact_id": "C-7", "nb_jeh": 3}],
                },
            ],
            "livrables": [{"nom": "Site", "phase": 1}],
            "elements_client": [{"nom": "Charte graphique", "phases": [1]}],
        },
    )
    appels_avant = respx_router.calls.call_count

    reponse = requete_carte(
        CHEMIN_CARTE_CONTENU, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )

    assert reponse.status_code == 200, reponse.text
    contenu = reponse.json()["contenu"]
    assert [(phase["numero"], phase["titre"]) for phase in contenu["phases"]] == [(1, "Cadrage")]
    assert contenu["phases"][0]["prix_phase"] == 900
    assert [(livrable["nom"], livrable["phase"]) for livrable in contenu["livrables"]] == [
        ("Site", 1)
    ]
    assert [(element["nom"], element["phases"]) for element in contenu["elements_client"]] == [
        ("Charte graphique", [1])
    ]
    assert contenu["totaux"]["nb_jeh_total"] == 3
    # Ni identifiant de livrable (MET-20) ni montants HubSpot : ce n'est pas un aperçu.
    assert "id" not in contenu["livrables"][0]
    assert "montants_hubspot" not in contenu
    assert respx_router.calls.call_count == appels_avant


def test_contenu_etude_sans_json_est_vide(
    requete_carte, entetes_read, make_liaison, make_etude
) -> None:
    """`contenu: null` : l'étude n'a pas encore de JSON, ce n'est pas une erreur."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    reponse = requete_carte(
        CHEMIN_CARTE_CONTENU, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )

    assert reponse.status_code == 200, reponse.text
    assert corps_carte(reponse) == {"contenu": None, "corrections": None}


def test_contenu_transaction_sans_etude_404(requete_carte, entetes_read, make_liaison) -> None:
    """Comme `/phasage` : la carte n'ouvre l'onglet que sur une étude ; sans elle, `not_found`."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")

    reponse = requete_carte(
        CHEMIN_CARTE_CONTENU, hubspot_deal_id="DEAL-SANS-ETUDE", entetes_droits=entetes_read
    )

    assert reponse.status_code == 404, reponse.text
    assert erreur(reponse)["code"] == "not_found"


def test_contenu_sans_droit_du_tout_ne_lit_rien(
    requete_carte, droits_carte, make_liaison, make_etude
) -> None:
    """AUTH-06 : sans `eticdocs.read`, 403 avant toute lecture de l'étude."""
    droits_carte("M-1", permissions=())
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    make_etude(hubspot_deal_id="DEAL-0421")

    with requetes_sql() as requetes:
        reponse = requete_carte(CHEMIN_CARTE_CONTENU, hubspot_deal_id="DEAL-0421")

    assert reponse.status_code == 403, reponse.text
    assert erreur(reponse)["details"]["required_permission"] == PERMISSION_READ
    assert not [requete for requete in requetes if "FROM etudes" in requete]


# --- Dossier Drive de l'étude (INT-03) ----------------------------------------------------


def test_dossier_drive_lien_du_dossier_de_l_etude(
    requete_carte, entetes_read, make_liaison, make_etude, drive_simule: FauxServiceDrive
) -> None:
    """Le dossier `Etudes/3732 - CE` est retrouvé par son nom et rendu en lien de dossier."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    make_etude(numero="3732", hubspot_deal_id="DEAL-0421")
    etudes = drive_simule.dossier(VARIABLES["GOOGLE_SHARED_DRIVE_ID"], SOUS_DOSSIER_ETUDES)
    dossier = drive_simule.dossier(etudes, "3732 - CE")

    reponse = requete_carte(
        CHEMIN_CARTE_DOSSIER_DRIVE, hubspot_deal_id="DEAL-0421", entetes_droits=entetes_read
    )

    assert reponse.status_code == 200, reponse.text
    assert corps_carte(reponse) == {"lien": f"https://drive.google.com/open?id={dossier}"}


def test_dossier_drive_absent_lien_nul_et_rien_n_est_cree(
    requete_carte, entetes_read, make_liaison, make_etude, drive_simule: FauxServiceDrive
) -> None:
    """Sans dépôt, pas de dossier : `lien: null`, et la lecture n'en crée aucun."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    make_etude(numero="3732", hubspot_deal_id="DEAL-0421")

    reponse = requete_carte(
        CHEMIN_CARTE_DOSSIER_DRIVE, hubspot_deal_id="DEAL-0421", entetes_droits=entetes_read
    )

    assert reponse.status_code == 200, reponse.text
    assert corps_carte(reponse) == {"lien": None}
    assert drive_simule.dossiers_crees() == []


def test_dossier_drive_lent_502_au_bout_du_budget(
    requete_carte, entetes_read, make_liaison, make_etude, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un Drive qui ne répond pas sort en `502 service=drive` au bout du budget interactif :
    ni faux `lien: null`, ni réponse après les 15 s où la carte abandonne."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    make_etude(numero="3732", hubspot_deal_id="DEAL-0421")
    liberer = threading.Event()

    class _ServiceBloque:
        def files(self) -> _ServiceBloque:
            return self

        def list(self, **_kw: Any) -> _ServiceBloque:
            return self

        def execute(self, num_retries: int = 0) -> dict[str, Any]:
            liberer.wait(timeout=5)
            return {"files": []}

    monkeypatch.setattr(DriveClient, "_service", lambda self, delai=None: _ServiceBloque())
    monkeypatch.setattr(drive, "BUDGET_APPEL_INTERACTIF_SECONDES", 0.05)
    try:
        reponse = requete_carte(
            CHEMIN_CARTE_DOSSIER_DRIVE, hubspot_deal_id="DEAL-0421", entetes_droits=entetes_read
        )
    finally:
        liberer.set()

    assert reponse.status_code == 502, reponse.text
    assert erreur(reponse)["details"]["service"] == "drive"


def test_dossier_drive_transaction_sans_etude_404(
    requete_carte, entetes_read, make_liaison, drive_simule: FauxServiceDrive
) -> None:
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")

    reponse = requete_carte(
        CHEMIN_CARTE_DOSSIER_DRIVE, hubspot_deal_id="DEAL-SANS-ETUDE", entetes_droits=entetes_read
    )

    assert reponse.status_code == 404, reponse.text
    assert drive_simule.appels == []


def test_dossier_drive_sans_droit_du_tout_n_interroge_pas_le_drive(
    requete_carte, droits_carte, make_liaison, make_etude, drive_simule: FauxServiceDrive
) -> None:
    """AUTH-06 : sans `eticdocs.read`, 403 avant toute lecture de la base ou du Drive."""
    droits_carte("M-1", permissions=())
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    make_etude(hubspot_deal_id="DEAL-0421")

    reponse = requete_carte(CHEMIN_CARTE_DOSSIER_DRIVE, hubspot_deal_id="DEAL-0421")

    assert reponse.status_code == 403, reponse.text
    assert erreur(reponse)["details"]["required_permission"] == PERMISSION_READ
    assert drive_simule.appels == []


def test_dossier_drive_depuis_l_admin_meme_lien_que_la_carte(
    client,
    requete_carte,
    entetes_read,
    entetes_write,
    entetes_manage,
    make_liaison,
    make_etude,
    drive_simule: FauxServiceDrive,
) -> None:
    """ADM-06 : l'admin ouvre le même dossier depuis l'étude ; `manage` exigé, `404` sans étude,
    et aucun refus n'interroge le Drive."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="3732", hubspot_deal_id="DEAL-0421")
    etudes = drive_simule.dossier(VARIABLES["GOOGLE_SHARED_DRIVE_ID"], SOUS_DOSSIER_ETUDES)
    drive_simule.dossier(etudes, "3732 - CE")
    chemin = "/api/v1/etudes/{}/dossier-drive"

    refus = client.get(chemin.format(etude.id), headers=entetes_write)
    absente = client.get(chemin.format(987654), headers=entetes_manage)
    assert drive_simule.appels == []
    admin = client.get(chemin.format(etude.id), headers=entetes_manage)
    carte = requete_carte(
        CHEMIN_CARTE_DOSSIER_DRIVE, hubspot_deal_id="DEAL-0421", entetes_droits=entetes_read
    )

    assert refus.status_code == 403, refus.text
    assert absente.status_code == 404, absente.text
    assert admin.status_code == 200, admin.text
    assert admin.json() == corps_carte(carte)
    assert admin.json()["lien"] is not None

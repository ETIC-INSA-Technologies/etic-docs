"""Carte HubSpot sur la fiche Transaction — HUB-01 à HUB-06 (cahier §7).

Règle structurante de cette surface : **une transaction sans étude n'est pas une erreur**
(HUB-06). La carte doit afficher une invitation, jamais un écran rouge sur une transaction
qui n'a simplement pas encore d'étude.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy.orm import Session

from app.core.constants import PERMISSION_READ, PERMISSION_WRITE
from app.models import EtudeJson
from tests.aides import erreur, evenements_audit, requetes_sql
from tests.conftest import CHEMIN_CARTE_CONTEXTE, CHEMIN_CARTE_RESYNC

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
    proposition = make_type_document(code="PC", famille="commercial", role_destinataire="client")
    convention = make_type_document(code="CE", famille="contractuel")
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
    convention = make_type_document(code="CE", famille="contractuel")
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

    La carte relit `Server-Timing` quand un appel est lent : l'écart avec sa propre mesure est
    le coût du relais HubSpot, que le serveur ne voit pas.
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
    assert {"signature", "coherence", "lecture", "total"} <= etapes
    (releve,) = [r for r in caplog.records if r.getMessage() == "carte.chronometrage"]
    assert releve.route == "contexte"
    assert set(releve.etapes_ms) == etapes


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
    assert charge["intervenants"] == [
        {"hubspot_contact_id": "C-7", "nom": None, "nb_jeh": None, "documents": []}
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
        {"hubspot_contact_id": "C-1", "nom": None, "nb_jeh": None, "documents": []}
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
    make_type_document,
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
    recapitulatif = make_type_document(
        code="RM", famille="intervenant", role_destinataire="intervenant"
    )
    convention = make_type_document(code="CE", famille="contractuel")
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
    assert reponse.json()["intervenants"] == [
        {"hubspot_contact_id": "C-7", "nom": None, "nb_jeh": 7, "documents": []},
        {"hubspot_contact_id": "C-8", "nom": None, "nb_jeh": None, "documents": []},
    ]


def test_hub03_un_document_dont_l_intervenant_a_quitte_le_json_reste_visible(
    client,
    requete_carte,
    entetes_read,
    entetes_manage,
    make_liaison,
    make_etude,
    make_type_document,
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
    recapitulatif = make_type_document(
        code="RM", famille="intervenant", role_destinataire="intervenant"
    )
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
    assert corps["properties"] == ["firstname", "lastname"]
    assert sorted(entree["id"] for entree in corps["inputs"]) == ["C-7", "C-8"]
    assert "noms;" in reponse.headers["Server-Timing"]
    # Ni stocké ni journalisé.
    db.expire_all()
    assert "Martin" not in json.dumps(db.get(EtudeJson, etude.id).payload)
    assert not [r for r in caplog.records if "Martin" in r.getMessage() + str(r.__dict__)]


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
    assert reponse.json()["intervenants"] == [
        {"hubspot_contact_id": "C-7", "nom": None, "nb_jeh": None, "documents": []}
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

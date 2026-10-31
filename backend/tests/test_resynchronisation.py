"""Resynchronisation du JSON d'étude depuis HubSpot — MET-09, MET-08, MET-15, INT-01, NFR-04.

Critère d'acceptation de MET-09 : « après resynchronisation, les données issues de HubSpot et
les métadonnées de fraîcheur sont à jour ; l'opération est journalisée ». Critère d'INT-01 :
« la resynchronisation alimente correctement le JSON depuis une transaction de test et ses
associations ».

Le point le plus important de ce fichier n'est pas ce qui est écrit, c'est ce qui ne l'est
**pas** : phases, livrables et synthèse viennent du phasage, les taux de rétribution de la
génération. Les écraser depuis HubSpot ferait perdre un devis à chaque synchronisation — d'où
le test dédié.
"""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from app.auth.deps import Principal
from app.core.errors import AppError
from app.integrations.base import IntegrationError
from app.models import Incoherence
from app.services import etudes_json, incoherences, synchronisation_action
from app.services.redaction_incoherences import rediger
from tests.aides import erreur, evenements_audit
from tests.conftest import CHEMIN_CARTE_RESYNC
from tests.phasage_exemples import MONTANTS_CONCORDANTS

CHEMIN_ADMIN = "/api/v1/etudes/{etude_id}/resynchroniser"

CONTACTS = (
    ("C-1", ("Client.e",), {}),
    ("C-2", ("Intervenant.e",), {}),
    ("C-3", ("Intervenant.e", "payeur"), {}),
    ("C-4", ("libelle_inconnu",), {}),
)

PAYLOAD_SAISI = {
    "synthese": {"description": "Refonte du site", "objectifs": "Livrer en décembre"},
    "phases": [{"numero": 1, "titre": "Cadrage", "nb_jeh": 4, "prix_jeh": 400.0}],
    "livrables": [{"nom": "Maquettes"}],
    "personnes": {"intervenants": [{"hubspot_contact_id": "ANCIEN"}], "clients": []},
}


@pytest.fixture(autouse=True)
def _hubspot_par_defaut(transaction_hubspot, contacts_hubspot) -> None:
    """Transaction et associations déclarées d'emblée : l'édition préalable de `_preparer` relit
    la transaction pour contrôler la cohérence (MET-17). Chaque test redéclare ensuite ce qu'il
    veut voir resynchronisé."""
    transaction_hubspot(proprietes={"amount": ""})
    contacts_hubspot()


def _version_lue(client: TestClient, entetes: dict[str, str], etude_id: int) -> str | None:
    """`updated_at` servi par `GET /etudes/{id}/json`, `None` sans JSON : le verrou optimiste de
    l'édition, renvoyé tel quel comme le fait l'admin."""
    lu = client.get(f"/api/v1/etudes/{etude_id}/json", headers=entetes)
    return lu.json()["updated_at"] if lu.status_code == 200 else None


def _editer(client, entetes_manage, etude_id: int, payload: dict):
    """Édition confirmée (MET-17) — la confirmation est exigée par le serveur."""
    return client.put(
        f"/api/v1/etudes/{etude_id}/json",
        headers=entetes_manage,
        json={
            "payload": payload,
            "confirmation": True,
            "updated_at_lu": _version_lue(client, entetes_manage, etude_id),
        },
    )


def _preparer(client, entetes_manage, make_etude, payload=None):
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    if payload is not None:
        reponse = _editer(client, entetes_manage, etude.id, payload)
        assert reponse.status_code == 200, reponse.text
    return etude


def _resynchroniser(client, entetes_manage, etude_id: int):
    return client.post(CHEMIN_ADMIN.format(etude_id=etude_id), headers=entetes_manage)


# --- Chemin nominal (MET-09, MET-08, INT-01) --------------------------------------------


def test_met09_le_bloc_personnes_vient_de_hubspot(
    client, entetes_manage, make_etude, sources_externes, contacts_hubspot
):
    """INT-01 / §5.2 : les intervenants et les clients sont déduits des **associations**."""
    etude = _preparer(client, entetes_manage, make_etude, PAYLOAD_SAISI)
    sources_externes()
    lecture_groupee = contacts_hubspot(CONTACTS)

    reponse = _resynchroniser(client, entetes_manage, etude.id)

    assert reponse.status_code == 200, reponse.text
    personnes = reponse.json()["payload"]["personnes"]
    assert [p["hubspot_contact_id"] for p in personnes["intervenants"]] == ["C-2", "C-3"]
    # `signataire` côté HubSpot = le **client** (MET-03) ; le contact au libellé inconnu est ignoré.
    assert [p["hubspot_contact_id"] for p in personnes["clients"]] == ["C-1"]
    # Seuls l'identifiant et les libellés servent : ni nom, ni e-mail lus pour rien (NFR-05).
    assert not lecture_groupee.called


def test_met08_la_synchronisation_pose_la_fraicheur(
    client, entetes_manage, make_etude, sources_externes
):
    """MET-08 / HUB-04 : un JSON créé par l'admin n'a pas de fraîcheur ; la première
    synchronisation pose le bloc `sync` et `sync_at`, ce que la carte affiche."""
    etude = _preparer(client, entetes_manage, make_etude, PAYLOAD_SAISI)
    avant = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()
    assert avant["fraicheur"]["sync_at"] is None
    assert avant["fraicheur"]["perimee"] is True
    sources_externes()

    corps = _resynchroniser(client, entetes_manage, etude.id).json()

    assert set(corps["payload"]["sync"]) == {"synchronise_le"}
    assert corps["fraicheur"]["sync_at"] is not None
    assert corps["fraicheur"]["perimee"] is False
    assert corps["fraicheur"]["age_secondes"] < 60


def test_met09_les_champs_saisis_dans_etic_docs_sont_preserves(
    client, entetes_manage, make_etude, sources_externes, contacts_hubspot
):
    """§5.4 : une resynchronisation ne réécrit **que** les blocs de provenance HubSpot.

    Un devis perdrait sinon ses phases à la première synchronisation.
    """
    etude = _preparer(client, entetes_manage, make_etude, PAYLOAD_SAISI)
    sources_externes()
    contacts_hubspot(CONTACTS)

    payload = _resynchroniser(client, entetes_manage, etude.id).json()["payload"]

    assert payload["synthese"]["description"] == "Refonte du site"
    assert [phase["titre"] for phase in payload["phases"]] == ["Cadrage"]
    assert [livrable["nom"] for livrable in payload["livrables"]] == ["Maquettes"]
    # MET-06 : les champs calculés restent recalculés, pas recopiés.
    assert payload["totaux"]["prix_total"] == 1600.0


def test_met09_une_etude_sans_json_en_obtient_un(
    client, entetes_manage, make_etude, sources_externes, contacts_hubspot
):
    """La première synchronisation crée la ligne : `PUT` préalable non requis."""
    etude = _preparer(client, entetes_manage, make_etude)
    sources_externes()
    contacts_hubspot(CONTACTS)

    reponse = _resynchroniser(client, entetes_manage, etude.id)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["payload"]["etude"]["numero"] == "0421"


def test_nfr04_la_resynchronisation_est_journalisee(
    client, entetes_manage, make_etude, sources_externes, contacts_hubspot, db: Session
):
    """NFR-04 : une entrée `json.resynchronisation` par opération, avec son acteur."""
    etude = _preparer(client, entetes_manage, make_etude)
    sources_externes()
    contacts_hubspot(CONTACTS)

    _resynchroniser(client, entetes_manage, etude.id)

    (entree,) = evenements_audit(db, action="json.resynchronisation")
    assert entree.cible_type == "etude"
    assert entree.cible_id == str(etude.id)
    assert entree.acteur_id == "membre-gestionnaire"
    assert entree.details["numero"] == "0421"
    assert entree.details["nb_contacts_associes"] == 4


def test_les_montants_et_les_dates_viennent_de_la_transaction(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot, db: Session
):
    """§5.4.1 : montant, frais, éco-participation et dates sont lus dans HubSpot.

    Cas réel de l'étude 3732 : le JSON annonçait 0 € — le seul montant du payload était le
    total **calculé** des phases, encore vides — alors que la transaction en porte 13 790 €.
    """
    etude = _preparer(client, entetes_manage, make_etude, PAYLOAD_SAISI)
    transaction_hubspot(
        proprietes={
            "amount": "13790",
            "total_signe_sans_frais": "12300",
            "frais_de_gestion": "1360",
            "eco_participation": "130.0",
            "date_signature": "2026-01-07",
            "date_de_fin": "2026-04-29",
        }
    )
    contacts_hubspot(CONTACTS)

    payload = _resynchroniser(client, entetes_manage, etude.id).json()["payload"]

    assert payload["transaction"] == {
        "montant": 13790.0,
        "total_signe_sans_frais": 12300.0,
        "montant_frais_gestion": 1360.0,
        "montant_eco_participation": 130.0,
    }
    assert payload["dates"] == {"signature": "2026-01-07", "fin_etude": "2026-04-29"}
    # Le total du devis reste calculé depuis les phases (MET-06), indépendamment du montant.
    assert payload["totaux"]["prix_total"] == 1600.0
    (entree,) = evenements_audit(db, action="json.resynchronisation")
    assert entree.details["montant_transaction"] == 13790.0

    # MET-17 : une édition ultérieure corrige librement ces blocs — jusqu'à la resynchronisation
    # suivante, qui les réécrit depuis HubSpot.
    edite = dict(payload, transaction={"montant": 0}, dates={"signature": None})
    corrigee = _editer(client, entetes_manage, etude.id, edite)
    assert corrigee.status_code == 200, corrigee.text
    assert corrigee.json()["payload"]["transaction"]["montant"] == 0.0

    reprise = _resynchroniser(client, entetes_manage, etude.id)
    assert reprise.json()["payload"]["transaction"]["montant"] == 13790.0
    assert reprise.json()["payload"]["dates"]["signature"] == "2026-01-07"


def test_une_propriete_vide_ou_illisible_laisse_le_champ_vide(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot
):
    """Une convention cadre n'a pas de montant ; une valeur inattendue ne bloque rien."""
    etude = _preparer(client, entetes_manage, make_etude)
    transaction_hubspot(
        proprietes={
            "amount": "",
            "frais_de_gestion": "n/a",
            "date_signature": "07/01/2026",
            "date_de_fin": "2026-04-29T00:00:00.000Z",
        }
    )
    contacts_hubspot(CONTACTS)

    reponse = _resynchroniser(client, entetes_manage, etude.id)

    assert reponse.status_code == 200, reponse.text
    payload = reponse.json()["payload"]
    assert payload["transaction"] == {
        "montant": None,
        "total_signe_sans_frais": None,
        "montant_frais_gestion": None,
        "montant_eco_participation": None,
    }
    assert payload["dates"] == {"signature": None, "fin_etude": "2026-04-29"}


def test_des_dates_incoherentes_dans_hubspot_ne_bloquent_pas_la_synchronisation(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot
):
    """Fin avant signature : les dates restent vides, le reste du JSON se synchronise.

    L'éditeur conserve les blocs détenus par HubSpot : un refus en bloc ne laisserait aucun
    moyen de synchroniser les personnes avant la correction de la transaction.
    """
    etude = _preparer(client, entetes_manage, make_etude)
    transaction_hubspot(
        proprietes={"amount": "1200", "date_signature": "2026-05-01", "date_de_fin": "2026-04-01"}
    )
    contacts_hubspot(CONTACTS)

    reponse = _resynchroniser(client, entetes_manage, etude.id)

    assert reponse.status_code == 200, reponse.text
    payload = reponse.json()["payload"]
    assert payload["dates"] == {"signature": None, "fin_etude": None}
    assert payload["transaction"]["montant"] == 1200.0
    assert [p["hubspot_contact_id"] for p in payload["personnes"]["clients"]] == ["C-1"]


# --- Renommage de transaction (MET-15) ---------------------------------------------------


def test_le_titre_suit_le_nom_de_la_transaction(
    client, entetes_manage, make_etude, sources_externes, db: Session
):
    """Le libellé après l'identifiant n'est pas un écart : il est repris tel que HubSpot le porte,
    sur l'étude (liste) comme dans le bloc `etude` du JSON — et survit à une édition du JSON."""
    etude = _preparer(client, entetes_manage, make_etude)
    sources_externes("0421 - Refonte du site vitrine")

    reponse = _resynchroniser(client, entetes_manage, etude.id)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["payload"]["etude"]["titre"] == "Refonte du site vitrine"
    db.expire_all()
    assert db.get(type(etude), etude.id).titre == "Refonte du site vitrine"

    edition = _editer(client, entetes_manage, etude.id, PAYLOAD_SAISI)
    assert edition.json()["payload"]["etude"]["titre"] == "Refonte du site vitrine"
    liste = client.get("/api/v1/etudes", headers=entetes_manage).json()["items"]
    assert [ligne["titre"] for ligne in liste] == ["Refonte du site vitrine"]


def test_met15_un_renommage_signale_l_ecart_sans_renumeroter(
    client, entetes_manage, make_etude, sources_externes, db: Session
):
    """Critère d'acceptation de MET-15 : signaler, ne pas renuméroter, ne rien casser."""
    etude = _preparer(client, entetes_manage, make_etude, PAYLOAD_SAISI)
    sources_externes("0999 - Transaction renommée")

    reponse = _resynchroniser(client, entetes_manage, etude.id)

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["code"] == "study_number_mismatch"
    assert corps["details"] == {
        "numero_en_base": "0421",
        "numero_derive": "0999",
        "dealname": "0999 - Transaction renommée",
    }
    db.expire_all()
    assert db.get(type(etude), etude.id).numero == "0421"
    # Aucune écriture, donc aucune trace : le refus précède le travail. Le constat, lui, est
    # consigné malgré le 409 (cahier §5.1.1).
    assert list(evenements_audit(db, action="json.resynchronisation")) == []
    assert "numero_divergent" in {ligne.nature for ligne in db.query(Incoherence)}


def test_met14_un_nom_de_transaction_non_conforme_bloque_la_synchronisation(
    client, entetes_manage, make_etude, sources_externes, db: Session
):
    """MET-14 : ici, contrairement à une lecture de carte, le nom fautif **bloque**."""
    etude = _preparer(client, entetes_manage, make_etude)
    sources_externes("Refonte du site (sans numéro)")

    reponse = _resynchroniser(client, entetes_manage, etude.id)

    assert reponse.status_code == 400, reponse.text
    assert erreur(reponse)["code"] == "invalid_deal_name"
    # Rien n'est synchronisé ; l'incohérence, elle, est consignée malgré le refus (§5.1.1).
    assert [e.action for e in evenements_audit(db)] == ["incoherence.detection"]


# --- Indisponibilité de HubSpot (NFR-06) -------------------------------------------------


def test_nfr06_hubspot_indisponible_ne_laisse_aucune_ecriture_partielle(
    client, entetes_manage, make_etude, transaction_hubspot, db: Session
):
    """NFR-06 : `502` explicite, JSON inchangé, aucune entrée d'audit."""
    etude = _preparer(client, entetes_manage, make_etude, PAYLOAD_SAISI)
    avant = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()
    transaction_hubspot(statut_http=503)

    reponse = _resynchroniser(client, entetes_manage, etude.id)

    assert reponse.status_code == 502, reponse.text
    corps = erreur(reponse)
    assert corps["code"] == "external_service_unavailable"
    assert corps["details"]["service"] == "hubspot"
    apres = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()
    assert apres["fraicheur"]["sync_at"] == avant["fraicheur"]["sync_at"]
    assert list(evenements_audit(db, action="json.resynchronisation")) == []


# --- Depuis la carte (HUB-04) -------------------------------------------------------------


def test_hub04_rafraichir_la_synchro_depuis_la_carte(
    client,
    requete_carte,
    entetes_manage,
    make_liaison,
    make_etude,
    sources_externes,
    contacts_hubspot,
    db: Session,
):
    """HUB-04 : « Rafraîchir la synchro » aboutit depuis une requête signée par HubSpot.

    La réponse est le contexte complet de la carte, fraîcheur à jour : la carte l'applique tel
    quel, sans relire `/contexte` par un second aller-retour relayé par HubSpot.
    """
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = _preparer(client, entetes_manage, make_etude)
    sources_externes()
    # Les noms des intervenants accompagnent aussi le contexte rendu par une écriture : la
    # carte le substitue au sien, et un contexte sans noms les effacerait (HUB-03).
    nomme = ("C-2", ("Intervenant.e",), {"firstname": "Léa", "lastname": "Martin"})
    contacts_hubspot((CONTACTS[0], nomme, *CONTACTS[2:]))

    reponse = requete_carte(
        CHEMIN_CARTE_RESYNC,
        corps={"hubspot_deal_id": etude.hubspot_deal_id},
        entetes_droits=entetes_manage,
    )

    assert reponse.status_code == 200, reponse.text
    contexte = reponse.json()
    assert contexte["etude"] == {"numero": "0421"}
    assert set(contexte["fraicheur"]) == {"sync_at"}
    assert contexte["intervenants"] == [
        {"hubspot_contact_id": "C-2", "nom": "Léa Martin", "nb_jeh": None, "documents": []},
        {"hubspot_contact_id": "C-3", "nom": None, "nb_jeh": None, "documents": []},
    ]
    assert contexte["incoherences"] == []
    assert contexte["documents"]["total"] == 0
    assert contexte["permissions"]
    assert len(evenements_audit(db, action="json.resynchronisation")) == 1


def test_hub06_une_transaction_sans_etude_repond_404_et_non_403(
    requete_carte, entetes_manage, make_liaison
):
    """HUB-06 : « pas d'étude » et « pas le droit » sont deux réponses distinctes.

    « Transaction sans étude » ne doit pas emprunter le code d'erreur d'AUTH-02 (`forbidden`).
    """
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")

    reponse = requete_carte(
        CHEMIN_CARTE_RESYNC,
        corps={"hubspot_deal_id": "DEAL-INCONNU"},
        entetes_droits=entetes_manage,
    )

    assert reponse.status_code == 404, reponse.text
    assert erreur(reponse)["code"] == "not_found"


# --- Performance : lectures HubSpot en parallèle ------------------------------------------


class _HubSpotSynchronise:
    """Faux client dont la transaction ne répond **qu'une fois les contacts demandés**.

    Une resynchronisation qui enchaînerait les deux lectures resterait bloquée sur la
    transaction jusqu'au délai de garde : c'est ce qui prouve qu'elles partent ensemble.
    """

    def __init__(self, *, dealname: str = "0421 - Transaction", contacts_en_panne: bool = False):
        self.contacts_demandes = asyncio.Event()
        self.dealname = dealname
        self.contacts_en_panne = contacts_en_panne

    async def transaction(self, deal_id: str, **_options) -> dict:
        await asyncio.wait_for(self.contacts_demandes.wait(), timeout=1)
        return {"id": deal_id, "properties": {"dealname": self.dealname, "type_de_contrat": "CE"}}

    async def contacts_associes(self, deal_id: str, **_options) -> list:
        self.contacts_demandes.set()
        if self.contacts_en_panne:
            raise IntegrationError("hubspot", "http_503", "Panne simulée.", 503)
        return []


_PRINCIPAL = Principal(
    membre_id="M-1",
    email=None,
    permissions=frozenset({"eticdocs.write"}),
    is_superadmin=False,
    origine="carte",
)


async def test_transaction_et_contacts_sont_lus_en_parallele(make_etude, db: Session) -> None:
    """« Rafraîchir la synchro » n'attend pas la transaction pour demander les contacts."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    resynchronisation = await etudes_json.resynchroniser(
        db, etude_id=etude.id, principal=_PRINCIPAL, hubspot=_HubSpotSynchronise()
    )

    assert resynchronisation.ligne.sync_at is not None


async def test_un_refus_de_coherence_abandonne_la_lecture_des_contacts(
    make_etude, db: Session
) -> None:
    """Transaction renommée : le refus de cohérence l'emporte sur la panne des contacts,
    lus pour rien — l'appelant voit l'écart à corriger, pas une indisponibilité."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    hubspot = _HubSpotSynchronise(dealname="0999 - Transaction renommée", contacts_en_panne=True)

    with pytest.raises(AppError) as capture:
        await etudes_json.resynchroniser(
            db, etude_id=etude.id, principal=_PRINCIPAL, hubspot=hubspot
        )

    assert capture.value.code == "study_number_mismatch"


# --- Fraîcheur et édition (MET-08) ----------------------------------------------------------


def test_met08_une_edition_ne_rafraichit_pas_la_fraicheur(
    client, entetes_manage, make_etude, sources_externes, db: Session
):
    """La fraîcheur date la dernière lecture de HubSpot, pas la dernière écriture.

    Une édition ne relit rien du CRM : si elle avançait `sync_at`, une étude périmée
    paraîtrait « à jour » après une simple correction de synthèse, et la fraîcheur affichée
    (MET-08) masquerait une donnée HubSpot périmée.
    """
    from datetime import UTC, datetime, timedelta

    from app.models import EtudeJson

    etude = _preparer(client, entetes_manage, make_etude)
    sources_externes()
    assert _resynchroniser(client, entetes_manage, etude.id).status_code == 200
    db.expire_all()
    ligne = db.query(EtudeJson).filter(EtudeJson.etude_id == etude.id).one()
    vieillie = datetime.now(UTC) - timedelta(seconds=etudes_json.SEUIL_FRAICHEUR_SECONDES + 60)
    ligne.sync_at = vieillie
    ligne.payload = {
        **ligne.payload,
        "sync": {"synchronise_le": vieillie.isoformat()},
    }
    db.commit()
    avant = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()

    edition = _editer(
        client,
        entetes_manage,
        etude.id,
        {**avant["payload"], "synthese": {"description": "Corrigée"}},
    )

    assert edition.status_code == 200, edition.text
    corps = edition.json()
    assert corps["payload"]["synthese"]["description"] == "Corrigée"
    assert corps["fraicheur"]["sync_at"] == avant["fraicheur"]["sync_at"]
    assert corps["payload"]["sync"] == avant["payload"]["sync"]
    assert corps["fraicheur"]["perimee"] is True
    # L'édition reste datée : `updated_at` de la ligne, et l'audit.
    assert corps["updated_at"] >= avant["updated_at"]
    assert len(evenements_audit(db, action="json.edition")) == 1


def test_met08_la_resynchronisation_suivante_rafraichit_la_fraicheur(
    client, entetes_manage, make_etude, sources_externes, db: Session
):
    """Seule une lecture de HubSpot remet la fraîcheur à zéro."""
    from datetime import UTC, datetime, timedelta

    from app.models import EtudeJson

    etude = _preparer(client, entetes_manage, make_etude)
    sources_externes()
    _resynchroniser(client, entetes_manage, etude.id)
    db.expire_all()
    ligne = db.query(EtudeJson).filter(EtudeJson.etude_id == etude.id).one()
    ligne.sync_at = datetime.now(UTC) - timedelta(days=3)
    db.commit()

    corps = _resynchroniser(client, entetes_manage, etude.id).json()

    assert corps["fraicheur"]["perimee"] is False
    assert corps["fraicheur"]["age_secondes"] < 60


# --- Frais : saisie de la carte, puis transaction, puis % par défaut (§5.4.4, §15.8) -------


def _regler_pourcentages(client, entetes_manage, frais: float, eco: float) -> None:
    for cle, valeur in (
        ("pourcentage.frais_gestion_defaut", frais),
        ("pourcentage.eco_participation_defaut", eco),
    ):
        reponse = client.put(
            f"/api/v1/parametres/{cle}", json={"valeur": valeur}, headers=entetes_manage
        )
        assert reponse.status_code == 200, reponse.text


def test_les_pourcentages_par_defaut_portent_sur_le_prix_total_signe(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot
):
    """§5.4.4 : sans propriété, le défaut est un % du prix total signé, **frais compris**.
    1000 € sans frais, 15 % et 3 % : total 1219,51 €, soit 182,93 € et 36,59 €."""
    etude = _preparer(client, entetes_manage, make_etude)
    transaction_hubspot(proprietes={"amount": "", "total_signe_sans_frais": "1000"})
    contacts_hubspot()

    payload = _resynchroniser(client, entetes_manage, etude.id).json()["payload"]

    assert payload["transaction"]["montant_frais_gestion"] == 182.93
    assert payload["transaction"]["montant_eco_participation"] == 36.59


def test_les_pourcentages_regles_dans_les_parametres_s_appliquent(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot
):
    _regler_pourcentages(client, entetes_manage, 10, 0)
    etude = _preparer(client, entetes_manage, make_etude)
    transaction_hubspot(proprietes={"amount": "", "total_signe_sans_frais": "900"})
    contacts_hubspot()

    payload = _resynchroniser(client, entetes_manage, etude.id).json()["payload"]

    assert payload["transaction"]["montant_frais_gestion"] == 100.0
    assert payload["transaction"]["montant_eco_participation"] == 0.0


def test_sans_prix_connu_les_frais_par_defaut_restent_vides(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot
):
    """Rien n'est inventé : sans total signé ni phase, aucun montant ne se calcule, et c'est la
    génération qui refusera la donnée manquante (GEN-04)."""
    etude = _preparer(client, entetes_manage, make_etude)
    transaction_hubspot(proprietes={"amount": "13790"})
    contacts_hubspot()

    payload = _resynchroniser(client, entetes_manage, etude.id).json()["payload"]

    assert payload["transaction"]["montant_frais_gestion"] is None
    assert payload["transaction"]["montant_eco_participation"] is None


def test_la_propriete_de_la_transaction_prime_sur_le_pourcentage_par_defaut(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot
):
    """Un frais porté par la transaction est un montant fixe ; l'autre se calcule en % d'un
    total qui le contient : (1000 + 150) / 0,97 × 3 % = 35,57 €."""
    etude = _preparer(client, entetes_manage, make_etude)
    transaction_hubspot(
        proprietes={"amount": "", "total_signe_sans_frais": "1000", "frais_de_gestion": "150"}
    )
    contacts_hubspot()

    payload = _resynchroniser(client, entetes_manage, etude.id).json()["payload"]

    assert payload["transaction"]["montant_frais_gestion"] == 150.0
    assert payload["transaction"]["montant_eco_participation"] == 35.57


def test_des_frais_negocies_a_zero_ne_sont_pas_remplaces_par_le_defaut(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot
):
    """Le repli se décide sur l'absence de propriété, pas sur la fausseté : une étude sans
    frais de gestion porte `0`, un montant négocié, que le défaut ne doit pas écraser."""
    etude = _preparer(client, entetes_manage, make_etude)
    transaction_hubspot(
        proprietes={"amount": "", "total_signe_sans_frais": "1000", "frais_de_gestion": "0"}
    )
    contacts_hubspot()

    payload = _resynchroniser(client, entetes_manage, etude.id).json()["payload"]

    assert payload["transaction"]["montant_frais_gestion"] == 0.0


def test_un_montant_hubspot_illisible_retombe_sur_le_defaut(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot, caplog
):
    """Une propriété illisible est journalisée et laissée vide, sans bloquer la
    resynchronisation : le pourcentage par défaut s'applique alors, comme si elle était vide."""
    import logging

    _regler_pourcentages(client, entetes_manage, 10, 0)
    etude = _preparer(client, entetes_manage, make_etude)
    transaction_hubspot(
        proprietes={"amount": "", "total_signe_sans_frais": "900", "frais_de_gestion": "n/a"}
    )
    contacts_hubspot()

    with caplog.at_level(logging.WARNING, logger="app.services.coherence_json"):
        payload = _resynchroniser(client, entetes_manage, etude.id).json()["payload"]

    assert payload["transaction"]["montant_frais_gestion"] == 100.0
    assert [r for r in caplog.records if "illisible" in r.getMessage()]


def test_une_correction_de_montant_est_reprise_a_la_resynchronisation(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot
):
    """MET-17 : la correction d'un administrateur vaut jusqu'à la prochaine écriture du bloc par
    sa provenance — le bloc `transaction` est recalculé à chaque resynchronisation (§5.4.1)."""
    _regler_pourcentages(client, entetes_manage, 10, 0)
    etude = _preparer(client, entetes_manage, make_etude)
    transaction_hubspot(proprietes={"amount": "", "total_signe_sans_frais": "900"})
    contacts_hubspot()
    lu = _resynchroniser(client, entetes_manage, etude.id).json()["payload"]
    corrigee = _editer(
        client,
        entetes_manage,
        etude.id,
        {**lu, "transaction": {**lu["transaction"], "montant_frais_gestion": 42}},
    )
    assert corrigee.status_code == 200, corrigee.text
    assert corrigee.json()["payload"]["transaction"]["montant_frais_gestion"] == 42.0

    reprise = _resynchroniser(client, entetes_manage, etude.id).json()["payload"]

    assert reprise["transaction"] == {
        "montant": None,
        "total_signe_sans_frais": 900.0,
        "montant_frais_gestion": 100.0,
        "montant_eco_participation": 0.0,
    }


def test_un_frais_fixe_depuis_la_carte_prime_et_survit_a_la_resynchronisation(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot
):
    """§5.4.4 : `frais_saisis` appartient à ETIC Docs. Il prime sur la propriété de la
    transaction comme sur le défaut, et une resynchronisation le conserve."""
    etude = _preparer(client, entetes_manage, make_etude)
    transaction_hubspot(
        proprietes={"amount": "", "total_signe_sans_frais": "1000", "frais_de_gestion": "150"}
    )
    contacts_hubspot()
    lu = _resynchroniser(client, entetes_manage, etude.id).json()["payload"]
    saisi = _editer(
        client,
        entetes_manage,
        etude.id,
        {**lu, "frais_saisis": {"montant_frais_gestion": 2000, "montant_eco_participation": 40}},
    )
    assert saisi.status_code == 200, saisi.text

    reprise = _resynchroniser(client, entetes_manage, etude.id).json()["payload"]

    assert reprise["frais_saisis"] == {
        "montant_frais_gestion": 2000.0,
        "montant_eco_participation": 40.0,
    }
    assert reprise["transaction"]["montant_frais_gestion"] == 2000.0
    assert reprise["transaction"]["montant_eco_participation"] == 40.0


# --- Montant de la transaction (§15.37) --------------------------------------------------


def _ouvertes(db: Session) -> list[Incoherence]:
    db.expire_all()
    return list(incoherences.ouvertes_pour_transaction(db, "DEAL-0421"))


def test_15_37_un_montant_qui_ne_vaut_pas_total_et_frais_ouvre_une_incoherence(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot, db: Session
):
    """La synchro aboutit, mais ouvre `montant_incoherent`, rédigée avec la somme attendue ; un
    montant corrigé dans HubSpot la lève à la synchro suivante."""
    etude = _preparer(client, entetes_manage, make_etude)
    transaction_hubspot(proprietes={**MONTANTS_CONCORDANTS, "amount": "15000"})
    contacts_hubspot()

    assert _resynchroniser(client, entetes_manage, etude.id).status_code == 200

    (ouverte,) = _ouvertes(db)
    assert ouverte.nature == "montant_incoherent"
    assert ouverte.details["valeurs"]["montant_transaction"]["etic_docs"] == 13790.0
    assert ouverte.details["valeurs"]["montant_transaction"]["hubspot"] == 15000.0
    redaction = rediger(ouverte.nature, ouverte.details)
    assert [(ligne.etic_docs, ligne.hubspot) for ligne in redaction.comparaison] == [
        ("13 790,00 €", "15 000,00 €")
    ]
    assert "le total signé sans frais (12 300,00 €)" in redaction.message
    assert "« Montant »" in redaction.message

    transaction_hubspot(proprietes=MONTANTS_CONCORDANTS)
    assert _resynchroniser(client, entetes_manage, etude.id).status_code == 200

    assert _ouvertes(db) == []


@pytest.mark.parametrize(
    ("proprietes", "attendue"),
    [
        # Arrondi des frais : moins d'un euro d'écart ne dit rien de faux.
        ({**MONTANTS_CONCORDANTS, "amount": "13790.9"}, False),
        ({**MONTANTS_CONCORDANTS, "amount": "13791.5"}, True),
        # Une convention cadre n'a pas de montant : rien à comparer.
        ({**MONTANTS_CONCORDANTS, "amount": ""}, False),
        ({**MONTANTS_CONCORDANTS, "total_signe_sans_frais": ""}, False),
    ],
)
def test_15_37_tolerance_et_montant_absent(
    client,
    entetes_manage,
    make_etude,
    transaction_hubspot,
    contacts_hubspot,
    db: Session,
    proprietes,
    attendue,
):
    etude = _preparer(client, entetes_manage, make_etude)
    transaction_hubspot(proprietes=proprietes)
    contacts_hubspot()

    assert _resynchroniser(client, entetes_manage, etude.id).status_code == 200

    assert ("montant_incoherent" in {i.nature for i in _ouvertes(db)}) is attendue


def test_15_37_des_frais_fixes_depuis_la_carte_entrent_dans_la_somme(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot, db: Session
):
    """Les frais comparés sont ceux que les documents impriment : fixés depuis la carte, ils
    priment sur la transaction, et un montant qui ne les suit pas est incohérent."""
    etude = _preparer(client, entetes_manage, make_etude)
    transaction_hubspot(proprietes=MONTANTS_CONCORDANTS)
    contacts_hubspot()
    lu = _resynchroniser(client, entetes_manage, etude.id).json()["payload"]

    saisi = _editer(
        client,
        entetes_manage,
        etude.id,
        {**lu, "frais_saisis": {"montant_frais_gestion": 2000, "montant_eco_participation": 130}},
    )

    assert saisi.status_code == 200, saisi.text
    assert _resynchroniser(client, entetes_manage, etude.id).status_code == 200

    (ouverte,) = _ouvertes(db)
    assert ouverte.nature == "montant_incoherent"
    assert ouverte.details["valeurs"]["montant_transaction"]["etic_docs"] == 14430.0


@pytest.mark.parametrize(
    ("action", "refusee"),
    [
        (synchronisation_action.ACTION_GENERATION, True),
        (synchronisation_action.ACTION_RETRIBUTION, True),
        (synchronisation_action.ACTION_IMPORT, True),
        # Des frais mal fixés la causent : les refixer doit rester possible.
        (synchronisation_action.ACTION_FRAIS, False),
        (synchronisation_action.ACTION_PHASAGE, False),
        (synchronisation_action.ACTION_CORRECTION, False),
        (synchronisation_action.ACTION_APERCU, False),
    ],
)
def test_15_37_un_montant_incoherent_refuse_la_generation_pas_les_frais(action, refusee):
    assert synchronisation_action.refuse("montant_incoherent", action) is refusee

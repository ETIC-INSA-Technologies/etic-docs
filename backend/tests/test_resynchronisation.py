"""Resynchronisation du JSON d'étude depuis HubSpot — MET-09, MET-08, MET-15, INT-01, NFR-04.

Critère d'acceptation de MET-09 : « après resynchronisation, les données issues de HubSpot et
les métadonnées de fraîcheur sont à jour ; l'opération est journalisée ». Critère d'INT-01 :
« la resynchronisation alimente correctement le JSON depuis une transaction de test et ses
associations ».

Le point le plus important de ce fichier n'est pas ce qui est écrit, c'est ce qui ne l'est
**pas** : phases, livrables et synthèse sont saisis dans ETIC Docs. Les écraser depuis HubSpot
ferait perdre un devis à chaque synchronisation — d'où le test dédié.
"""

from __future__ import annotations

import json

from sqlalchemy.orm import Session

from tests.aides import chemin_avec_params, erreur, evenements_audit

CHEMIN_ADMIN = "/api/v1/etudes/{etude_id}/resynchroniser"
CHEMIN_CARTE = "/api/v1/carte/resynchroniser"

CONTACTS = (
    ("C-1", ("signataire",), {}),
    ("C-2", ("intervenant",), {}),
    ("C-3", ("intervenant", "payeur"), {}),
    ("C-4", ("libelle_inconnu",), {}),
)

PAYLOAD_SAISI = {
    "synthese": {"description": "Refonte du site", "objectifs": "Livrer en décembre"},
    "phases": [{"numero": 1, "titre": "Cadrage", "nb_jeh": 4, "prix_jeh": 400.0}],
    "livrables": [{"nom": "Maquettes"}],
    "personnes": {"intervenants": [{"hubspot_contact_id": "ANCIEN"}], "clients": []},
}


def _preparer(client, entetes_manage, make_etude, payload=None):
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    if payload is not None:
        reponse = client.put(
            f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage, json={"payload": payload}
        )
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
    contacts_hubspot(CONTACTS)

    reponse = _resynchroniser(client, entetes_manage, etude.id)

    assert reponse.status_code == 200, reponse.text
    personnes = reponse.json()["payload"]["personnes"]
    assert [p["hubspot_contact_id"] for p in personnes["intervenants"]] == ["C-2", "C-3"]
    # `signataire` côté HubSpot = le **client** (MET-03) ; le contact au libellé inconnu est ignoré.
    assert [p["hubspot_contact_id"] for p in personnes["clients"]] == ["C-1"]


def test_met08_la_fraicheur_est_a_jour_et_porte_sa_provenance(
    client, entetes_manage, make_etude, sources_externes
):
    """MET-08 / HUB-04 : `sync_at` et la provenance sont ce que la carte affiche."""
    etude = _preparer(client, entetes_manage, make_etude, PAYLOAD_SAISI)
    sources_externes()

    corps = _resynchroniser(client, entetes_manage, etude.id).json()

    assert corps["fraicheur"]["sync_source"] == "hubspot"
    assert corps["fraicheur"]["perimee"] is False
    assert corps["fraicheur"]["age_secondes"] < 60


def test_met09_les_champs_saisis_dans_etic_docs_sont_preserves(
    client, entetes_manage, make_etude, sources_externes, contacts_hubspot
):
    """§15.5 : ce qui est saisi ici n'est **pas** écrasé par HubSpot.

    Un devis perdrait ses phases à la première synchronisation ; c'est précisément le risque
    qui justifiait de ne pas deviner la répartition champ par champ.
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


# --- Renommage de transaction (MET-15) ---------------------------------------------------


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
    # Aucune écriture, donc aucune trace : le refus précède le travail.
    assert list(evenements_audit(db, action="json.resynchronisation")) == []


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
    entetes_carte,
    entetes_manage,
    make_liaison,
    make_etude,
    sources_externes,
    contacts_hubspot,
    db: Session,
):
    """HUB-04 : « Rafraîchir la synchro » aboutit depuis une requête signée par HubSpot."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = _preparer(client, entetes_manage, make_etude)
    sources_externes()
    contacts_hubspot(CONTACTS)

    chemin = chemin_avec_params(CHEMIN_CARTE, userId="HS-1")
    corps = json.dumps({"hubspot_deal_id": etude.hubspot_deal_id}).encode()
    reponse = client.post(
        chemin,
        content=corps,
        headers={
            **entetes_carte(chemin, methode="POST", corps=corps),
            **entetes_manage,
            "Content-Type": "application/json",
        },
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["fraicheur"]["sync_source"] == "hubspot"
    assert len(evenements_audit(db, action="json.resynchronisation")) == 1


def test_hub06_une_transaction_sans_etude_repond_404_et_non_403(
    client, entetes_carte, entetes_manage, make_liaison
):
    """HUB-06 : « pas d'étude » et « pas le droit » sont deux réponses distinctes."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    chemin = chemin_avec_params(CHEMIN_CARTE, userId="HS-1")
    corps = json.dumps({"hubspot_deal_id": "DEAL-INCONNU"}).encode()

    reponse = client.post(
        chemin,
        content=corps,
        headers={
            **entetes_carte(chemin, methode="POST", corps=corps),
            **entetes_manage,
            "Content-Type": "application/json",
        },
    )

    assert reponse.status_code == 404, reponse.text
    assert erreur(reponse)["code"] == "not_found"

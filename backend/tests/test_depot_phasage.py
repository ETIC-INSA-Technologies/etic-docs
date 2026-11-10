"""Lien de dépôt du phasage technique — AUTH-09 (cahier §4.5), et le parcours de la carte.

Le lien de dépôt est le seul moyen, pour un intervenant qui n'ouvre jamais l'admin, de faire
entrer dans ETIC Docs un fichier que `hubspot.fetch()` ne peut pas transporter (§4.5). Il est
donc à la fois une **autorisation** — un dépôt, pour une étude, au nom d'un membre — et un
**porteur** : quiconque l'ouvre en dispose. Les critères d'AUTH-09 découlent des deux :

- un lien expiré, déjà utilisé, altéré ou présenté pour une autre étude est refusé (401) ;
- un utilisateur `read` n'en obtient pas (403) ;
- le dépôt est journalisé au nom du membre qui a demandé le lien ;
- la page n'accède à aucune autre donnée ni action.

Ce fichier couvre aussi les routes de phasage de la carte (HUB-07) : ce sont les mêmes services
que ceux de l'admin, mais gardés par la signature v3 et l'anti-rejeu (NFR-09).
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.auth import depot_phasage, jeton_usage_unique
from app.core.constants import PERMISSION_READ, PERMISSION_WRITE
from app.models import AnalysePhasage, JetonDepot
from app.schemas.extraction_phasage import ExtractionPhasage
from app.services import audit
from tests.aides import erreur, evenements_audit
from tests.phasage_exemples import (
    JEANNE,
    PAUL,
    PDF_PHASAGE,
    REPARTITION_JEANNE_PAUL,
    extraction_complete,
    installateur_hubspot,
)

CHEMIN_LIEN = "/api/v1/carte/phasage/lien-depot"
CHEMIN_DEPOT = "/api/v1/phasage/depot"
CHEMIN_CONTEXTE = "/api/v1/phasage/depot/contexte"
CHEMIN_CARTE_PHASAGE = "/api/v1/carte/phasage"


@pytest.fixture(autouse=True)
def _liaison(liaison_carte):
    """La carte parle au nom d'un compte lié (AUTH-04) : `HS-1` ↔ membre `M-1`."""
    return liaison_carte


@pytest.fixture(autouse=True)
def _droits_au_depot(droits_carte):
    """Droits de `M-1` relus dans ETIC Members au dépôt : `write` par défaut.

    La demande de lien passe par le mode `mock` (`entetes_write`), qui ne touche ni
    `/authz/permissions` ni son cache : la relecture du dépôt voit ce que le test déclare.
    """
    return droits_carte("M-1", permissions=(PERMISSION_READ, PERMISSION_WRITE))


@pytest.fixture
def etude(make_etude):
    return make_etude(numero="0421", hubspot_deal_id="DEAL-0421")


@pytest.fixture
def hubspot(transaction_hubspot, contacts_hubspot, entreprise_hubspot, officiers_annuaire):
    return installateur_hubspot(
        transaction_hubspot, contacts_hubspot, entreprise_hubspot, officiers_annuaire
    )


def _demander_lien(requete_carte, entetes_droits, etude) -> Any:
    return requete_carte(
        CHEMIN_LIEN,
        corps={"hubspot_deal_id": etude.hubspot_deal_id},
        entetes_droits=entetes_droits,
    )


def _jeton_de(url: str) -> str:
    """Jeton du lien : il voyage dans le fragment (`#jeton=…`), jamais en query string."""
    return url.rsplit("#jeton=", 1)[-1]


def _analyse_appliquee(db: Session, etude, *, contexte: str) -> None:
    """Une analyse close de l'étude, porteuse de son contexte commun."""
    db.add(
        AnalysePhasage(
            etude_id=etude.id,
            drive_file_id="PDF-1",
            source="phasage",
            fichier_depose=True,
            etat="appliquee",
            ecarts=[],
            contexte=contexte,
            nom_fichier="0421 - Phasage - Refonte.pdf",
            membre_id="M-1",
        )
    )
    db.commit()


def _deposer(
    client, jeton: str, *, contenu: bytes = PDF_PHASAGE, nom: str = "phasage.pdf", **champs
):
    return client.post(
        CHEMIN_DEPOT,
        files={"fichier": (nom, contenu, "application/pdf")},
        data={"jeton": jeton, "nature": "phasage", **champs},
    )


# --- AUTH-09 : émission du lien ------------------------------------------------------------


def test_auth09_un_write_obtient_un_lien_de_depot_de_courte_duree(
    requete_carte, entetes_write, etude, db: Session
):
    """AUTH-09 : le lien est signé, rattaché à l'étude et au membre qui l'a demandé."""
    reponse = _demander_lien(requete_carte, entetes_write, etude)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["url"].endswith(_jeton_de(corps["url"]))
    assert depot_phasage.CHEMIN_PAGE_DEPOT in corps["url"]
    ligne = db.query(JetonDepot).one()
    assert ligne.etude_id == etude.id
    assert ligne.membre_id == "M-1"
    assert ligne.consomme_at is None
    # Ni le nonce en clair, ni la moindre donnée personnelle (NFR-05).
    assert _jeton_de(corps["url"]) not in ligne.nonce_hash


def test_auth09_un_read_n_obtient_pas_de_lien(requete_carte, entetes_read, etude, db: Session):
    """CA d'AUTH-09 : un utilisateur `read` reçoit 403, et aucun lien n'est émis."""
    reponse = _demander_lien(requete_carte, entetes_read, etude)

    assert reponse.status_code == 403
    assert erreur(reponse)["details"]["required_permission"] == "eticdocs.write"
    assert db.query(JetonDepot).count() == 0


def test_auth09_une_transaction_sans_etude_n_obtient_pas_de_lien(
    requete_carte, entetes_write, db: Session
):
    """HUB-06 : sans étude, il n'y a rien où déposer — `404`, jamais un refus de permission."""
    reponse = requete_carte(
        CHEMIN_LIEN, corps={"hubspot_deal_id": "DEAL-INCONNUE"}, entetes_droits=entetes_write
    )

    assert reponse.status_code == 404
    assert db.query(JetonDepot).count() == 0


def test_nfr09_la_demande_de_lien_est_une_action_non_rejouable(
    client, entetes_carte, etude, entetes_write, db: Session
):
    """NFR-09 : la même requête signée n'émet pas deux liens."""
    import json as _json

    from tests import PORTAIL_HUBSPOT
    from tests.aides import chemin_avec_params
    from tests.conftest import USER_ID_CARTE

    chemin = chemin_avec_params(CHEMIN_LIEN, userId=USER_ID_CARTE, portalId=PORTAIL_HUBSPOT)
    corps = _json.dumps({"hubspot_deal_id": etude.hubspot_deal_id}).encode()
    entetes = {
        **entetes_carte(chemin, methode="POST", corps=corps),
        **entetes_write,
        "Content-Type": "application/json",
    }

    premiere = client.post(chemin, content=corps, headers=entetes)
    seconde = client.post(chemin, content=corps, headers=entetes)

    assert premiere.status_code == 200
    assert seconde.status_code == 401
    assert db.query(JetonDepot).count() == 1


# --- AUTH-09 : consommation du lien --------------------------------------------------------


def test_auth09_le_depot_par_le_lien_est_journalise_au_nom_du_membre(
    client, requete_carte, entetes_write, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA d'AUTH-09 : le dépôt a lieu au nom du membre qui a demandé le lien."""
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    url = _demander_lien(requete_carte, entetes_write, etude).json()["url"]

    reponse = _deposer(client, _jeton_de(url))

    assert reponse.status_code == 200, reponse.text
    # Le dépôt rend la main aussitôt : l'analyse est `en_cours`, la tâche de fond suit (NFR-10).
    assert reponse.json()["etat"] == "en_cours"
    depot = evenements_audit(db, action=audit.ACTION_PHASAGE_DEPOT)[0]
    assert depot.acteur_id == "M-1"
    assert depot.acteur_type == "membre"
    assert db.query(AnalysePhasage).one().membre_id == "M-1"


def test_auth09_un_lien_deja_utilise_est_refuse(
    client, requete_carte, entetes_write, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA d'AUTH-09 : usage unique, tranché par la base — le second dépôt reçoit 401."""
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    jeton = _jeton_de(_demander_lien(requete_carte, entetes_write, etude).json()["url"])
    assert _deposer(client, jeton).status_code == 200

    reponse = _deposer(client, jeton, nom="phasage-bis.pdf")

    assert reponse.status_code == 401
    assert erreur(reponse)["details"]["raison"] == "jeton_depot_deja_utilise"
    assert db.query(AnalysePhasage).count() == 1


def test_pha01_le_contexte_du_depot_par_le_lien_part_avec_la_premiere_analyse(
    client, requete_carte, entetes_write, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """Décision de Lino du 2026-10-28 : le contexte part dans la même requête que le fichier."""
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    jeton = _jeton_de(_demander_lien(requete_carte, entetes_write, etude).json()["url"])

    reponse = _deposer(client, jeton, contexte="Les livrables sont remis en phase 3.")

    assert reponse.status_code == 200, reponse.text
    assert ia_factice.appels[0].contexte == "Les livrables sont remis en phase 3."
    assert db.query(AnalysePhasage).one().contexte == "Les livrables sont remis en phase 3."


def test_pha01_la_page_lit_le_contexte_de_l_etude_sans_consommer_le_lien(
    client, requete_carte, entetes_write, etude, db: Session
):
    """La page pré-remplit son champ avec le contexte commun de l'étude ; le lien sert encore."""
    _analyse_appliquee(db, etude, contexte="La phase 2 est offerte.")
    jeton = _jeton_de(_demander_lien(requete_carte, entetes_write, etude).json()["url"])

    reponse = client.post(CHEMIN_CONTEXTE, json={"jeton": jeton})

    assert reponse.status_code == 200, reponse.text
    assert reponse.json() == {
        "contexte": "La phase 2 est offerte.",
        "natures": ["phasage", "PC", "CE"],
    }
    assert db.query(JetonDepot).one().consomme_at is None


def test_pha01_une_etude_sans_analyse_n_a_pas_de_contexte(
    client, requete_carte, entetes_write, etude
):
    jeton = _jeton_de(_demander_lien(requete_carte, entetes_write, etude).json()["url"])

    reponse = client.post(CHEMIN_CONTEXTE, json={"jeton": jeton})

    assert reponse.status_code == 200, reponse.text
    assert reponse.json() == {"contexte": None, "natures": ["phasage", "PC", "CE"]}


def test_pha08_la_page_ne_propose_que_les_natures_qu_une_etude_bc_admet(
    client, requete_carte, entetes_write, make_etude
):
    """Une nature refusée consommerait le lien : la page ne propose que celles de l'étude."""
    cadre = make_etude(numero="0422", hubspot_deal_id="DEAL-0422", type_contrat="CC")
    etude_bc = make_etude(
        numero="04221", hubspot_deal_id="DEAL-04221", type_contrat="BC", convention_cadre=cadre
    )
    jeton = _jeton_de(_demander_lien(requete_carte, entetes_write, etude_bc).json()["url"])

    reponse = client.post(CHEMIN_CONTEXTE, json={"jeton": jeton})

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["natures"] == ["phasage", "PC", "BC"]


def test_auth09_la_lecture_du_contexte_refuse_un_lien_deja_utilise(
    client, requete_carte, entetes_write, etude, hubspot, drive_simule, ia_factice
):
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    jeton = _jeton_de(_demander_lien(requete_carte, entetes_write, etude).json()["url"])
    assert _deposer(client, jeton).status_code == 200

    reponse = client.post(CHEMIN_CONTEXTE, json={"jeton": jeton})

    assert reponse.status_code == 401
    assert erreur(reponse)["details"]["raison"] == "jeton_depot_deja_utilise"


def test_auth09_la_lecture_du_contexte_relit_les_droits(
    client, requete_carte, entetes_write, etude, droits_carte, db: Session
):
    """Comme le dépôt : un droit `write` retiré depuis l'émission du lien ne lit rien."""
    _analyse_appliquee(db, etude, contexte="Secret de l'étude.")
    jeton = _jeton_de(_demander_lien(requete_carte, entetes_write, etude).json()["url"])
    droits_carte("M-1", permissions=(PERMISSION_READ,))

    reponse = client.post(CHEMIN_CONTEXTE, json={"jeton": jeton})

    assert reponse.status_code == 403
    assert "Secret" not in reponse.text


def test_auth09_la_lecture_du_contexte_refuse_un_lien_altere(client) -> None:
    reponse = client.post(CHEMIN_CONTEXTE, json={"jeton": "A" * 43})

    assert reponse.status_code == 401
    assert erreur(reponse)["details"]["raison"] == "jeton_depot_invalide"


def test_pha01_un_contexte_trop_long_ne_consomme_pas_le_lien(
    client, requete_carte, entetes_write, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """Refusé avant le jeton : l'utilisateur raccourcit son texte et redépose avec le même lien."""
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    jeton = _jeton_de(_demander_lien(requete_carte, entetes_write, etude).json()["url"])

    refus = _deposer(client, jeton, contexte="a" * 4001)

    assert refus.status_code == 422
    assert erreur(refus)["details"]["errors"][0]["loc"] == ["body", "contexte"]
    assert drive_simule.fichiers == []
    assert _deposer(client, jeton, contexte="a" * 4000).status_code == 200


def test_auth09_un_droit_retire_apres_l_emission_refuse_le_depot(
    client,
    requete_carte,
    entetes_write,
    etude,
    hubspot,
    drive_simule,
    ia_factice,
    db: Session,
    droits_carte,
):
    """Les droits sont relus au dépôt, pas seulement à l'émission du lien.

    Rien n'est déposé ni analysé, et le lien est brûlé : redemandé depuis la carte, il sera
    refusé dès l'émission.
    """
    hubspot()
    jeton = _jeton_de(_demander_lien(requete_carte, entetes_write, etude).json()["url"])
    droits_carte("M-1", permissions=(PERMISSION_READ,))

    reponse = _deposer(client, jeton)

    assert reponse.status_code == 403, reponse.text
    assert erreur(reponse)["details"]["required_permission"] == PERMISSION_WRITE
    assert db.query(AnalysePhasage).count() == 0
    assert drive_simule.fichiers == []
    assert len(ia_factice.appels) == 0
    assert db.query(JetonDepot).one().consomme_at is not None
    assert evenements_audit(db, action=audit.ACTION_PHASAGE_DEPOT) == []


def test_auth09_un_compte_desactive_apres_l_emission_ne_depose_rien(
    client,
    requete_carte,
    entetes_write,
    etude,
    drive_simule,
    ia_factice,
    db: Session,
    droits_carte,
):
    """Un membre passé `disabled` dans ETIC Members : même refus que sur la carte."""
    jeton = _jeton_de(_demander_lien(requete_carte, entetes_write, etude).json()["url"])
    droits_carte("M-1", permissions=(PERMISSION_WRITE,), status="disabled")

    reponse = _deposer(client, jeton)

    assert reponse.status_code == 403, reponse.text
    assert erreur(reponse)["code"] == "account_disabled"
    assert db.query(AnalysePhasage).count() == 0
    assert drive_simule.fichiers == []
    assert len(ia_factice.appels) == 0


def test_auth09_etic_members_indisponible_au_depot_est_un_502_sans_depot(
    client,
    requete_carte,
    entetes_write,
    etude,
    drive_simule,
    ia_factice,
    db: Session,
    droits_carte,
):
    """NFR-06 : une panne n'est pas « aucun droit » — `502`, et l'utilisateur redemande un lien."""
    jeton = _jeton_de(_demander_lien(requete_carte, entetes_write, etude).json()["url"])
    droits_carte("M-1", statut_http=503)

    reponse = _deposer(client, jeton)

    assert reponse.status_code == 502, reponse.text
    assert erreur(reponse)["code"] == "external_service_unavailable"
    assert db.query(AnalysePhasage).count() == 0
    assert drive_simule.fichiers == []
    assert len(ia_factice.appels) == 0


def test_auth09_un_lien_altere_est_refuse(
    client, requete_carte, entetes_write, etude, drive_simule, db: Session
):
    """CA d'AUTH-09 : un jeton altéré ne désigne aucune ligne — et ne consomme pas la vraie."""
    jeton = _jeton_de(_demander_lien(requete_carte, entetes_write, etude).json()["url"])

    reponse = _deposer(client, jeton[:-3] + "AAA")

    assert reponse.status_code == 401
    assert erreur(reponse)["details"]["raison"] == "jeton_depot_invalide"
    assert db.query(JetonDepot).one().consomme_at is None


def test_auth09_un_lien_expire_est_refuse(
    client, requete_carte, entetes_write, etude, drive_simule, db: Session, monkeypatch
):
    """CA d'AUTH-09 : au-delà de sa courte durée de vie, le lien ne vaut plus rien."""
    jeton = _jeton_de(_demander_lien(requete_carte, entetes_write, etude).json()["url"])
    plus_tard = jeton_usage_unique.instant() + timedelta(
        seconds=depot_phasage.DUREE_JETON_SECONDES + 1
    )
    monkeypatch.setattr(jeton_usage_unique, "instant", lambda: plus_tard)

    reponse = _deposer(client, jeton)

    assert reponse.status_code == 401
    assert erreur(reponse)["details"]["raison"] == "jeton_depot_expire"
    assert db.query(AnalysePhasage).count() == 0


def test_auth09_le_jeton_fixe_l_etude_la_route_n_en_recoit_aucune(application) -> None:
    """CA d'AUTH-09 : le lien est rattaché à **une** étude — il n'en ouvre aucune autre.

    Tenu par construction : la route de dépôt ne reçoit que le jeton, le fichier, sa nature
    (PHA-08) et un contexte facultatif en texte libre, aucun champ d'étude. Il n'existe donc
    pas de jeton
    « présenté pour une autre étude ».
    """
    schema = application.openapi()["paths"][CHEMIN_DEPOT]["post"]
    assert not schema.get("parameters")
    reference = schema["requestBody"]["content"]["multipart/form-data"]["schema"]["$ref"]
    corps = application.openapi()["components"]["schemas"][reference.rsplit("/", 1)[-1]]
    assert set(corps["properties"]) == {"jeton", "fichier", "nature", "contexte"}


def test_auth09_un_jeton_de_forme_inattendue_est_refuse(client, drive_simule) -> None:
    """Un lien tronqué en le recopiant est refusé sans consulter la base."""
    reponse = _deposer(client, "trop-court")

    assert reponse.status_code == 401
    assert erreur(reponse)["details"]["raison"] == "jeton_depot_illisible"


def test_auth09_un_jeton_illisible_journalise_sa_forme_jamais_sa_valeur(
    client, drive_simule, caplog: pytest.LogCaptureFixture
) -> None:
    """Le refus illisible laisse une trace : la longueur reçue et les caractères hors alphabet,
    de quoi reconnaître ce qu'un intermédiaire a accolé au lien — sans la valeur du jeton."""
    jeton = "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789-_AbCdE"
    presente = f"{jeton}?userId=1&portalId=2"

    with caplog.at_level(logging.WARNING, logger=jeton_usage_unique.__name__):
        reponse = _deposer(client, presente)

    assert reponse.status_code == 401
    assert erreur(reponse)["details"]["raison"] == "jeton_depot_illisible"
    (ligne,) = [r for r in caplog.records if r.name == jeton_usage_unique.__name__]
    assert ligne.getMessage() == "jeton de dépôt de document refusé"
    assert ligne.raison == "illisible"
    assert ligne.service == "hubspot"
    assert ligne.longueur == len(presente)
    assert ligne.caracteres_hors_alphabet == ["&", "=", "?"]
    portions = {jeton[i : i + 8] for i in range(len(jeton) - 7)}
    assert not [
        portion for valeur in vars(ligne).values() for portion in portions if portion in str(valeur)
    ]


def test_auth09_un_jeton_illisible_journalise_au_plus_vingt_caracteres(
    client, drive_simule, caplog: pytest.LogCaptureFixture
) -> None:
    """La route est ouverte sans session : une saisie démesurée ne remplit pas les journaux."""
    presente = "".join(chr(0x4E00 + i) for i in range(500))

    with caplog.at_level(logging.WARNING, logger=jeton_usage_unique.__name__):
        _deposer(client, presente)

    (ligne,) = [r for r in caplog.records if r.name == jeton_usage_unique.__name__]
    assert ligne.longueur == 500
    assert len(ligne.caracteres_hors_alphabet) == 20


def test_auth09_le_lien_porte_le_jeton_dans_le_fragment(
    requete_carte, entetes_write, etude
) -> None:
    """Audit S2 : un fragment n'est jamais envoyé au serveur — le jeton n'entre dans aucun
    journal d'accès (nginx, Traefik)."""
    url = _demander_lien(requete_carte, entetes_write, etude).json()["url"]

    assert "?" not in url
    assert url.startswith(f"https://docs.test{depot_phasage.CHEMIN_PAGE_DEPOT}#jeton=")


def test_pha01_le_corps_du_depot_est_plafonne_a_la_mesure_du_phasage(client) -> None:
    """Audit S5 : 20 Mo de fichier et la marge du multipart, pas les 25 Mo de l'import."""
    from app.integrations.ia.base import TAILLE_MAX_PDF_OCTETS
    from app.main import MARGE_MULTIPART_OCTETS

    reponse = client.post(
        CHEMIN_DEPOT,
        content=b"",
        headers={
            "Content-Length": str(TAILLE_MAX_PDF_OCTETS + MARGE_MULTIPART_OCTETS + 1),
            "Content-Type": "multipart/form-data; boundary=x",
        },
    )

    assert reponse.status_code == 413
    assert erreur(reponse)["details"]["taille_max_octets"] == TAILLE_MAX_PDF_OCTETS
    assert "20 Mo" in erreur(reponse)["message"]


def test_auth09_la_page_de_depot_n_ouvre_aucune_autre_donnee(
    client, requete_carte, entetes_write, etude, drive_simule, db: Session
):
    """CA d'AUTH-09 : le jeton n'authentifie rien d'autre que le dépôt.

    Le lien ne donne ni session admin ni signature de carte : les routes de lecture de l'étude
    restent inaccessibles, même en présentant le jeton.
    """
    jeton = _jeton_de(_demander_lien(requete_carte, entetes_write, etude).json()["url"])

    assert client.get(f"/api/v1/phasage/{etude.id}", params={"jeton": jeton}).status_code == 401
    assert client.get(f"/api/v1/etudes/{etude.id}", params={"jeton": jeton}).status_code == 401
    assert client.get(f"/api/v1/etudes/{etude.id}/json").status_code == 401


def test_pha01_le_depot_par_le_lien_refuse_un_fichier_non_pdf(
    client, requete_carte, entetes_write, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """PHA-01 : le refus est le même des deux côtés — le service est commun."""
    hubspot()
    jeton = _jeton_de(_demander_lien(requete_carte, entetes_write, etude).json()["url"])

    reponse = _deposer(client, jeton, contenu=b"PK\x03\x04zip", nom="phasage.docx")

    assert reponse.status_code == 400
    assert erreur(reponse)["details"]["raison"] == "format_non_accepte"
    assert drive_simule.fichiers == []


# --- HUB-07 : le parcours depuis la carte ---------------------------------------------------


def test_hub07_le_parcours_complet_se_deroule_depuis_la_carte(
    client, requete_carte, entetes_write, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA de HUB-07 et §13.4 étapes 2 à 4 : du dépôt à l'application, sans quitter la carte."""
    hubspot(contacts=())
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))

    # 2. dépôt depuis la page ouverte par la carte : la transaction n'a pas d'intervenant.
    # Le dépôt rend `en_cours` sans attendre le fournisseur ; la carte suit l'état ensuite.
    url = _demander_lien(requete_carte, entetes_write, etude).json()["url"]
    assert _deposer(client, _jeton_de(url)).json()["etat"] == "en_cours"

    suivi = requete_carte(
        CHEMIN_CARTE_PHASAGE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_write
    ).json()
    assert [ecart["ecart"] for ecart in suivi["analyse"]["ecarts"]] == ["aucun_intervenant"]

    # 3. deux intervenants sont associés dans HubSpot, « revérifier » attend la répartition,
    # que la carte saisit — le tout sans appel à l'IA.
    hubspot(contacts=(JEANNE, PAUL))
    appels_avant = len(ia_factice.appels)
    reverification = requete_carte(
        "/api/v1/carte/phasage/reverifier",
        corps={"hubspot_deal_id": etude.hubspot_deal_id},
        entetes_droits=entetes_write,
    )
    assert reverification.status_code == 200, reverification.text
    assert reverification.json()["etat"] == "en_attente"
    assert reverification.json()["repartition"]["intervenants"] == ["C-1", "C-2"]
    repartition = requete_carte(
        "/api/v1/carte/phasage/repartir",
        corps={"hubspot_deal_id": etude.hubspot_deal_id, "phases": REPARTITION_JEANNE_PAUL},
        entetes_droits=entetes_write,
    )
    assert repartition.status_code == 200, repartition.text
    assert repartition.json()["etat"] == "prete"
    assert len(ia_factice.appels) == appels_avant

    # 4. aperçu puis confirmation.
    apercu = requete_carte(
        CHEMIN_CARTE_PHASAGE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_write
    ).json()["analyse"]["apercu"]
    # L'aperçu de la carte ne porte que les blocs que la confirmation écrit (PHA-06) : le reste
    # du JSON d'étude ne change pas, et n'a donc rien à faire dans une réponse de carte.
    # Et les montants que l'application écrira dans HubSpot (§15.39), annoncés avant de
    # confirmer : les frais à 0 que porte la transaction sont gardés.
    assert set(apercu) == {
        "synthese",
        "phases",
        "livrables",
        "elements_client",
        "totaux",
        "montants_hubspot",
        "changements",
        "type_client",
        "avertissement_phases_gratuites",
    }
    # Aucun montant ne change dans HubSpot : le prix, les JEH et les frais y sont déjà — le JSON
    # reflète les JEH de la transaction, et un texte qui les annoncerait mentirait. Seules les
    # lignes, que la transaction n'a pas encore, sont annoncées (§15.41).
    assert apercu["montants_hubspot"] == {
        "message": "Écrit aussi dans HubSpot : lignes de la transaction : 4 créées."
    }
    assert apercu["totaux"]["nb_jeh_total"] == 20
    assert apercu["phases"][0]["semaine_debut"] == 1

    application = requete_carte(
        "/api/v1/carte/phasage/appliquer",
        corps={"hubspot_deal_id": etude.hubspot_deal_id},
        entetes_droits=entetes_write,
    )
    assert application.status_code == 200, application.text
    assert application.json()["etat"] == "appliquee"


def test_hub07_un_read_voit_l_etat_sans_aucune_action(
    client, requete_carte, entetes_write, entetes_read, etude, hubspot, drive_simule, ia_factice
):
    """CA de HUB-07 : un utilisateur `read` voit l'état de l'analyse, et rien d'autre."""
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    url = _demander_lien(requete_carte, entetes_write, etude).json()["url"]
    _deposer(client, _jeton_de(url))

    lecture = requete_carte(
        CHEMIN_CARTE_PHASAGE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )

    assert lecture.status_code == 200
    assert lecture.json()["analyse"]["etat"] == "prete"
    # La carte tient `phasage_attendu` du contexte : cette route ne le sert pas.
    assert "phasage_attendu" not in lecture.json()
    # Diagnostic de latence, comme `/contexte` (hubspot-card/README.md § « la carte est lente »).
    assert "lecture;dur=" in lecture.headers["Server-Timing"]
    for chemin in ("reverifier", "completer", "appliquer", "abandonner"):
        corps = {"hubspot_deal_id": etude.hubspot_deal_id}
        if chemin == "completer":
            corps["contexte"] = "Un complément."
        refus = requete_carte(
            f"{CHEMIN_CARTE_PHASAGE}/{chemin}", corps=corps, entetes_droits=entetes_read
        )
        assert refus.status_code == 403, chemin


def test_pha05_la_carte_refuse_un_contexte_de_plus_de_4000_caracteres(
    client, requete_carte, entetes_write, etude, hubspot, drive_simule, ia_factice
):
    """PHA-05 : la borne est la même sur la carte que dans l'admin, et refusée au bord."""
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    url = _demander_lien(requete_carte, entetes_write, etude).json()["url"]
    _deposer(client, _jeton_de(url))
    appels_avant = len(ia_factice.appels)

    reponse = requete_carte(
        f"{CHEMIN_CARTE_PHASAGE}/completer",
        corps={"hubspot_deal_id": etude.hubspot_deal_id, "contexte": "a" * 4001},
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 422
    assert len(ia_factice.appels) == appels_avant

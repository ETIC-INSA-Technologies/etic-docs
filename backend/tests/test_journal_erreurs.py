"""Journal des erreurs — cahier ADM-07 (`DATABASE.md` §4.21, `services/journal_erreurs.py`).

Le handler est posé sur la racine par chaque test qui en a besoin (fixture `journal`) et vidé
dans le fil du test (`JournalErreurs.vider`) : sur SQLite, le journal ne démarre pas de fil.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import get_args

import httpx
import pytest
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import constants
from app.core.config import get_settings
from app.core.constants import DOMAINE_ERREUR_SYSTEME
from app.core.errors import (
    AppError,
    _journaliser_exception_non_geree,
    register_exception_handlers,
)
from app.core.logging import AU_JOURNAL_ERREURS
from app.integrations import base
from app.integrations.annuaire import AnnuaireClient
from app.integrations.base import (
    IntegrationError,
    appeler_json,
    client_http,
    traduire_en_app_error,
)
from app.models import Erreur
from app.schemas import erreur as schemas_erreur
from app.services import incoherences, journal_erreurs, synchronisation_action
from app.services.journal_erreurs import (
    JournalErreurs,
    domaine_du_logger,
    enregistrer,
    occurrence_de,
    purger,
    service_du_logger,
)
from tests import BASE_ETIC_MEMBERS, BASE_HUBSPOT, HOTE_ETIC_MEMBERS
from tests.aides import (
    RACINE_APP,
    charger_module,
    erreur_members,
    modules_applicatifs,
    source,
)
from tests.phasage_exemples import MONTANTS_CONCORDANTS


@pytest.fixture
def journal() -> Iterator[JournalErreurs]:
    racine = logging.getLogger()
    niveau = racine.level
    handler = JournalErreurs()
    racine.addHandler(handler)
    racine.setLevel(logging.INFO)
    try:
        yield handler
    finally:
        racine.removeHandler(handler)
        racine.setLevel(niveau)


def _erreurs(db: Session) -> list[Erreur]:
    db.expire_all()
    return list(db.scalars(select(Erreur).order_by(Erreur.id)))


def _lever(exception: Exception) -> None:
    raise exception


# --- Capture et étiquettes -----------------------------------------------------------------


def test_un_avertissement_est_ecrit_avec_ses_etiquettes_et_masque(
    journal: JournalErreurs, db: Session
) -> None:
    logging.getLogger("app.services.notifications_slack").warning(
        "notification Slack non envoyée",
        extra={"service": "slack", "code": "channel_not_found", "jeton": "xoxb-secret"},
    )
    logging.getLogger("app.services.etudes").info("synchronisation faite")

    assert journal.vider() == 1
    (erreur,) = _erreurs(db)
    assert erreur.niveau == "warning"
    assert erreur.domaine == "slack"
    assert erreur.service == "slack"
    assert erreur.code == "channel_not_found"
    assert erreur.logger == "app.services.notifications_slack"
    assert erreur.message == "notification Slack non envoyée"
    assert erreur.details is not None
    assert erreur.details["jeton"] == "***"
    assert erreur.occurrences == 1
    assert erreur.traitee_le is None


def test_une_info_marquee_y_entre_en_gravite_info(journal: JournalErreurs, db: Session) -> None:
    """Une ligne `INFO` n'y entre que marquée `AU_JOURNAL_ERREURS` : un fait à relire, pas un
    incident."""
    logging.getLogger("app.services.retribution").info(
        "taux de rétribution inhabituels confirmés", extra={AU_JOURNAL_ERREURS: True}
    )
    logging.getLogger("app.services.etudes").info("synchronisation faite")
    logging.getLogger("app.services.etudes").debug("détail", extra={AU_JOURNAL_ERREURS: True})

    assert journal.vider() == 1
    (erreur,) = _erreurs(db)
    assert erreur.niveau == "info"
    assert erreur.domaine == "generation"


def test_le_tri_par_gravite_suit_la_gravite_pas_l_alphabet(
    client, entetes_manage, journal: JournalErreurs
) -> None:
    racine = logging.getLogger("app.services.etudes")
    racine.warning("lent")
    racine.info("à relire", extra={AU_JOURNAL_ERREURS: True})
    racine.critical("panne")
    racine.error("échec")
    journal.vider()

    reponse = client.get(
        "/api/v1/erreurs", params={"tri": "niveau", "sens": "desc"}, headers=entetes_manage
    )
    assert reponse.status_code == 200, reponse.text
    niveaux = [erreur["niveau"] for erreur in reponse.json()["items"]]
    assert niveaux == ["critical", "error", "warning", "info"]


def test_une_query_string_est_masquee_dans_le_message(journal: JournalErreurs, db: Session) -> None:
    logging.getLogger("uvicorn.error").error("appel GET /x?email=alice@etic.test échoué")

    journal.vider()
    (erreur,) = _erreurs(db)
    assert "alice" not in erreur.message
    assert erreur.domaine == DOMAINE_ERREUR_SYSTEME
    assert erreur.service is None


def test_une_exception_donne_son_service_son_code_et_sa_trace(
    journal: JournalErreurs, db: Session
) -> None:
    try:
        _lever(IntegrationError(service="drive", status=500, code="erreur_drive", message="x"))
    except IntegrationError:
        logging.getLogger("app.services.generation.ecriture").exception("génération interrompue")

    journal.vider()
    (erreur,) = _erreurs(db)
    assert erreur.niveau == "error"
    assert erreur.domaine == "generation"
    assert erreur.service == "google"
    assert erreur.code == "erreur_drive"
    assert erreur.trace is not None
    assert "IntegrationError" in erreur.trace


def test_une_incoherence_detectee_n_y_entre_pas(
    journal: JournalErreurs, db: Session, make_etude
) -> None:
    """Elle se traite et se lève depuis sa page : pas une seconde fois dans le journal."""
    etude = make_etude(numero="0421")
    incoherences.synchroniser(
        db,
        hubspot_deal_id=etude.hubspot_deal_id,
        natures_verifiees=incoherences.NATURES_ETUDE_EXISTANTE,
        constats=[
            incoherences.Constat(
                nature="numero_divergent",
                etude_id=etude.id,
                details={"numero_en_base": etude.numero, "numero_derive": "0999"},
            )
        ],
    )
    db.commit()

    assert journal.vider() == 0


@pytest.mark.parametrize(
    ("dealname", "proprietes"),
    [
        # Incohérence ouverte qui survit à la resynchronisation : l'action est refusée.
        (None, {**MONTANTS_CONCORDANTS, "amount": "15000"}),
        # Transaction renommée : c'est la resynchronisation elle-même qui est refusée.
        ("9999 - Autre étude", MONTANTS_CONCORDANTS),
    ],
)
async def test_une_action_refusee_pour_incoherence_n_y_entre_pas(
    journal: JournalErreurs,
    db: Session,
    make_etude,
    principal_manage,
    transaction_hubspot,
    contacts_hubspot,
    dealname,
    proprietes,
) -> None:
    """Le refus renvoie à l'incohérence, qui se traite depuis sa page : pas d'incident en plus."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(dealname, proprietes=proprietes)
    contacts_hubspot()

    with pytest.raises(AppError):
        await synchronisation_action.resynchroniser_avant(
            db,
            etude_id=etude.id,
            action=synchronisation_action.ACTION_RETRIBUTION,
            principal=principal_manage,
        )

    assert incoherences.ouvertes_pour_transaction(db, etude.hubspot_deal_id)
    assert journal.vider() == 0


def test_ce_que_le_journal_ecrit_de_lui_meme_n_y_entre_pas(
    journal: JournalErreurs, db: Session
) -> None:
    logging.getLogger("app.services.journal_erreurs").error("occurrences non écrites")

    assert journal.vider() == 0
    assert _erreurs(db) == []


# --- Un incident, une ligne -----------------------------------------------------------------


def _client_qui_traduit(erreur: IntegrationError) -> TestClient:
    """Application minimale dont l'unique route rend `erreur` en `502`, comme un service."""
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/essai")
    def _essai() -> None:
        raise traduire_en_app_error(erreur)

    return TestClient(app)


async def test_une_nouvelle_tentative_reste_hors_du_journal(
    journal: JournalErreurs,
    db: Session,
    respx_router: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("EXTERNAL_MAX_RETRIES", "1")
    get_settings.cache_clear()
    monkeypatch.setattr(base, "_ATTENTE_BASE", lambda _etat: 0.0)
    respx_router.get(f"{BASE_HUBSPOT}/essai").mock(
        side_effect=[httpx.Response(503), httpx.Response(200, json={})]
    )
    async with client_http(BASE_HUBSPOT) as http:
        await appeler_json(http, "GET", "/essai", service="hubspot")

    assert journal.vider() == 0


def test_une_nouvelle_tentative_de_googleapiclient_reste_hors_du_journal(
    journal: JournalErreurs, db: Session
) -> None:
    logging.getLogger("googleapiclient.http").warning(
        "Sleeping %.2f seconds before retry %d of %d for %s: %s %s, after %s",
        1.07,
        1,
        2,
        "request",
        "GET",
        "https://www.googleapis.com/drive/v3/files",
        BrokenPipeError(32, "Broken pipe"),
    )

    assert journal.vider() == 0


async def _echec_hubspot(respx_router: respx.MockRouter, statut: int) -> IntegrationError:
    respx_router.get(f"{BASE_HUBSPOT}/essai").mock(return_value=httpx.Response(statut))
    async with client_http(BASE_HUBSPOT) as http:
        with pytest.raises(IntegrationError) as capture:
            await appeler_json(http, "GET", "/essai", service="hubspot")
    return capture.value


async def test_un_echec_externe_rattrape_par_l_appelant_n_y_entre_pas(
    journal: JournalErreurs, db: Session, respx_router: respx.MockRouter
) -> None:
    """Un `404` attendu, un refus que l'appelant guérit : à lui d'en faire un incident."""
    await _echec_hubspot(respx_router, 404)

    assert journal.vider() == 0


async def test_un_echec_externe_rendu_en_502_y_fait_une_ligne_etiquetee(
    journal: JournalErreurs, db: Session, respx_router: respx.MockRouter
) -> None:
    erreur = await _echec_hubspot(respx_router, 404)

    assert _client_qui_traduit(erreur).get("/essai").status_code == 502

    journal.vider()
    (ligne,) = _erreurs(db)
    assert ligne.message == "app_error"
    assert ligne.service == "hubspot"
    assert ligne.details is not None
    assert ligne.code == "not_found"
    assert ligne.details["detail"] == "Réponse 404 sur GET /essai."


async def test_un_refus_d_acces_y_entre_une_fois_meme_rendu_en_502(
    journal: JournalErreurs, db: Session, respx_router: respx.MockRouter
) -> None:
    """Un réglage à corriger, inscrit où il est signalé, même si l'appelant le tait."""
    erreur = await _echec_hubspot(respx_router, 403)

    assert _client_qui_traduit(erreur).get("/essai").status_code == 502

    journal.vider()
    (ligne,) = _erreurs(db)
    assert ligne.message == "integration.acces_refuse"
    assert ligne.service == "hubspot"


def test_une_exception_non_geree_relayee_au_serveur_n_y_entre_qu_une_fois(
    journal: JournalErreurs, db: Session
) -> None:
    try:
        _lever(RuntimeError("panne"))
    except RuntimeError as exc:
        _journaliser_exception_non_geree({"path": "/x", "method": "GET"}, exc)
        logging.getLogger("uvicorn.error").error("Exception in ASGI application", exc_info=exc)

    journal.vider()
    assert [e.message for e in _erreurs(db)] == ["unhandled_exception"]


async def test_un_refus_de_l_annuaire_y_entre_une_fois_avec_son_diagnostic(
    journal: JournalErreurs, db: Session, respx_router: respx.MockRouter
) -> None:
    respx_router.route(method="GET", host=HOTE_ETIC_MEMBERS).mock(return_value=erreur_members(403))
    with pytest.raises(IntegrationError) as capture:
        await AnnuaireClient(base_url=BASE_ETIC_MEMBERS).officiers()

    assert _client_qui_traduit(capture.value).get("/essai").status_code == 502

    journal.vider()
    (ligne,) = _erreurs(db)
    assert ligne.message == "annuaire.refus_de_configuration"
    assert ligne.details is not None
    assert "ETIC Members a refusé la demande (HTTP 403" in ligne.details["detail"]


def test_un_502_sans_cause_journalisee_y_entre(journal: JournalErreurs, db: Session) -> None:
    erreur = IntegrationError("slack", "invalid_response", "Réponse hors contrat.")

    assert _client_qui_traduit(erreur).get("/essai").status_code == 502

    journal.vider()
    (ligne,) = _erreurs(db)
    assert ligne.message == "app_error"
    assert (ligne.domaine, ligne.service) == ("api", "slack")


# --- Regroupement --------------------------------------------------------------------------


def test_une_meme_erreur_ouverte_regroupe_ses_occurrences(
    journal: JournalErreurs, db: Session
) -> None:
    log = logging.getLogger("app.services.signature.suivi")
    log.warning("dossier %s en échec", 11, extra={"dossier_id": 11})
    journal.vider()
    log.warning("dossier %s en échec", 12, extra={"dossier_id": 12})
    log.warning("dossier %s en échec", 13, extra={"dossier_id": 13})
    log.warning("autre chose")

    # Un lot de deux occurrences de la même erreur s'ajoute à la ligne déjà ouverte.
    journal.vider()
    regroupee, autre = _erreurs(db)
    assert regroupee.occurrences == 3
    assert regroupee.message == "dossier 13 en échec"
    assert regroupee.details == {"dossier_id": 13}
    assert regroupee.derniere_occurrence >= regroupee.premiere_occurrence
    assert autre.occurrences == 1


def test_deux_exceptions_nees_a_deux_endroits_sont_deux_erreurs(
    journal: JournalErreurs, db: Session
) -> None:
    log = logging.getLogger("app.core.errors")
    for _ in range(2):
        try:
            _lever(ValueError("a"))
        except ValueError:
            log.exception("unhandled_exception")
    try:
        raise ValueError("b")
    except ValueError:
        log.exception("unhandled_exception")

    journal.vider()
    assert sorted(erreur.occurrences for erreur in _erreurs(db)) == [1, 2]


def test_une_erreur_traitee_qui_se_reproduit_ouvre_une_nouvelle_ligne(
    journal: JournalErreurs, db: Session
) -> None:
    log = logging.getLogger("app.integrations.slack")
    log.warning("Slack indisponible")
    journal.vider()
    assert journal_erreurs.marquer_traitees(db, membre_id="membre-gestionnaire") == 1
    db.commit()

    log.warning("Slack indisponible")
    journal.vider()

    traitee, nouvelle = _erreurs(db)
    assert traitee.traitee_par == "membre-gestionnaire"
    assert traitee.occurrences == 1
    assert nouvelle.traitee_le is None
    assert nouvelle.empreinte == traitee.empreinte


# --- Purge ---------------------------------------------------------------------------------


def test_la_purge_supprime_les_erreurs_vues_il_y_a_plus_de_90_jours(db: Session) -> None:
    instant = datetime(2026, 11, 4, 12, tzinfo=UTC)
    for nom, age in (("ancienne", 91), ("recente", 89)):
        enregistrer(
            db,
            [occurrence_de(logging.makeLogRecord({"name": nom, "msg": nom, "levelno": 30}))],
        )
        db.flush()
        db.execute(
            Erreur.__table__.update()
            .where(Erreur.logger == nom)
            .values(derniere_occurrence=instant - timedelta(days=age))
        )
    db.commit()

    assert purger(db, instant=instant) == 1
    db.commit()
    assert [erreur.logger for erreur in _erreurs(db)] == ["recente"]


def test_le_journal_ne_demarre_pas_sur_sqlite() -> None:
    assert journal_erreurs.demarrer() is None


# --- Classement ----------------------------------------------------------------------------


#: Modules qui journalisent et relèvent bien du système : réglages en base, client HTTP commun,
#: et le journal lui-même (ses logs n'y entrent pas).
_SYSTEME_ASSUME = {
    "app.services.parametres",
    "app.integrations.base",
    "app.services.journal_erreurs",
}


def test_chaque_module_qui_journalise_a_un_domaine() -> None:
    """Un module ajouté à `services/`, `integrations/` ou `auth/` qui journalise doit être
    classé (`DOMAINES_PAR_LOGGER`) : sinon ses erreurs tomberaient dans « Système »."""
    non_classes = []
    for chemin in modules_applicatifs():
        if "getLogger(__name__)" not in source(chemin):
            continue
        nom = ".".join(("app", *chemin.relative_to(RACINE_APP).with_suffix("").parts))
        nom = re.sub(r"\.__init__$", "", nom)
        if not nom.startswith(("app.services.", "app.integrations.", "app.auth.")):
            continue
        if nom not in _SYSTEME_ASSUME and domaine_du_logger(nom) == DOMAINE_ERREUR_SYSTEME:
            non_classes.append(nom)
    assert non_classes == []


def test_le_prefixe_suit_les_segments_du_nom() -> None:
    assert domaine_du_logger("app.services.etudes") == "synchronisation"
    assert domaine_du_logger("app.services.signature.suivi") == "signature"
    assert domaine_du_logger("app.services.etudes_inconnu") == DOMAINE_ERREUR_SYSTEME


def test_le_service_se_deduit_du_module_d_integration() -> None:
    assert service_du_logger("app.integrations.docs_slides") == "google"
    assert service_du_logger("app.integrations.annuaire") == "etic_members"
    assert service_du_logger("etic_auth.transport") == "etic_members"
    assert domaine_du_logger("etic_auth.session") == "authentification"
    assert service_du_logger("app.integrations.base") is None
    assert service_du_logger("app.services.etudes") is None


def test_0057_recopie_les_niveaux_et_0048_les_precedents() -> None:
    """Le dernier instantané des niveaux (`0057`) suit le code ; celui qu'il remplace est celui
    de `0048`."""
    versions = RACINE_APP.parent / "alembic" / "versions"
    (chemin_0048,) = versions.glob("0048_*.py")
    (chemin_0057,) = versions.glob("0057_*.py")
    m0048, m0057 = charger_module(chemin_0048), charger_module(chemin_0057)

    assert m0057.NIVEAUX == constants.NIVEAUX_ERREUR
    assert ", ".join(f"'{niveau}'" for niveau in m0057._AVANT) == m0048._NIVEAUX


def test_les_listes_du_contrat_suivent_les_constantes() -> None:
    assert get_args(schemas_erreur.NiveauErreur) == constants.NIVEAUX_ERREUR
    assert get_args(schemas_erreur.DomaineErreur) == constants.DOMAINES_ERREUR
    assert get_args(schemas_erreur.ServiceErreur) == constants.SERVICES_ERREUR
    assert set(get_args(schemas_erreur.TriErreurs)) == set(journal_erreurs.TRIS)
    assert set(journal_erreurs.DOMAINES_PAR_LOGGER.values()) <= set(constants.DOMAINES_ERREUR)
    assert set(journal_erreurs.ALIAS_SERVICES.values()) <= set(constants.SERVICES_ERREUR)


# --- API -----------------------------------------------------------------------------------


@pytest.fixture
def trois_erreurs(journal: JournalErreurs) -> None:
    logging.getLogger("app.services.notifications_slack").warning(
        "notification Slack non envoyée", extra={"service": "slack"}
    )
    logging.getLogger("app.services.signature.suivi").error("balayage en échec")
    logging.getLogger("app.services.etudes").warning("HubSpot lent", extra={"service": "hubspot"})
    journal.vider()


def test_api_liste_et_filtre_les_erreurs(client, entetes_manage, trois_erreurs) -> None:
    reponse = client.get("/api/v1/erreurs", headers=entetes_manage)
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["total"] == 3

    slack = client.get(
        "/api/v1/erreurs", params={"domaine": "slack"}, headers=entetes_manage
    ).json()
    assert [erreur["message"] for erreur in slack["items"]] == ["notification Slack non envoyée"]
    assert slack["items"][0]["domaine_libelle"] == "Slack"
    assert slack["items"][0]["service_libelle"] == "Slack"

    hubspot = client.get(
        "/api/v1/erreurs", params={"service": "hubspot"}, headers=entetes_manage
    ).json()
    assert hubspot["total"] == 1

    erreurs = client.get(
        "/api/v1/erreurs",
        params={"niveau": "error", "recherche": "balayage"},
        headers=entetes_manage,
    ).json()
    assert [erreur["domaine"] for erreur in erreurs["items"]] == ["signature"]

    sans_accent = client.get(
        "/api/v1/erreurs", params={"recherche": "NON ENVOYEE"}, headers=entetes_manage
    ).json()
    assert [erreur["domaine"] for erreur in sans_accent["items"]] == ["slack"]


def test_api_marque_traitees_par_ids_puis_par_filtre(
    client, entetes_manage, trois_erreurs, db: Session
) -> None:
    ids = [erreur.id for erreur in _erreurs(db) if erreur.domaine == "slack"]

    reponse = client.post("/api/v1/erreurs/traitement", json={"ids": ids}, headers=entetes_manage)
    assert reponse.status_code == 200, reponse.text
    assert reponse.json() == {"traitees": 1}
    ouvertes = client.get(
        "/api/v1/erreurs", params={"traitee": "false"}, headers=entetes_manage
    ).json()
    assert ouvertes["total"] == 2

    reponse = client.post(
        "/api/v1/erreurs/traitement", json={"niveau": "warning"}, headers=entetes_manage
    )
    assert reponse.json() == {"traitees": 1}

    reponse = client.post(
        "/api/v1/erreurs/traitement", json={"recherche": "inconnu"}, headers=entetes_manage
    )
    assert reponse.json() == {"traitees": 0}
    reponse = client.post(
        "/api/v1/erreurs/traitement", json={"recherche": "balayage"}, headers=entetes_manage
    )
    assert reponse.json() == {"traitees": 1}
    assert all(erreur.traitee_par == "membre-gestionnaire" for erreur in _erreurs(db))


def test_api_refuse_des_ids_et_des_filtres_ensemble(client, entetes_manage) -> None:
    reponse = client.post(
        "/api/v1/erreurs/traitement",
        json={"ids": [1], "domaine": "slack"},
        headers=entetes_manage,
    )
    assert reponse.status_code == 422


def test_api_reservee_a_manage(client, entetes_write) -> None:
    assert client.get("/api/v1/erreurs", headers=entetes_write).status_code == 403
    reponse = client.post("/api/v1/erreurs/traitement", json={}, headers=entetes_write)
    assert reponse.status_code == 403

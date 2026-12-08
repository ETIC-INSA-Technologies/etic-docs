"""Notifications et alertes Slack — INT-12, INT-13 (cahier §6.7, §15.50, §15.51).

Un message dans le canal d'étude que désigne la transaction (`slack_canal_etude_id`), une alerte
dans le canal réglé `slack.canal_alertes`, au mieux : un échec est journalisé, jamais levé.
HubSpot et Slack sont simulés au niveau HTTP ; le branchement sur l'envoi, le retour de statut et
le balayage est testé dans `test_signature_envoi.py`.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import respx
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.integrations import base as integrations_base
from app.integrations import drive
from app.integrations.base import IntegrationError
from app.integrations.drive import lien_fichier
from app.integrations.hubspot import CorrespondanceHubSpot, installer_correspondance
from app.integrations.signature.base import StatutSignature
from app.main import create_app
from app.models import Parametre
from app.services import notifications_slack, parametres
from app.services.notifications_slack import Notification
from tests.aides import dossier_signature, erreur

CANAL = "C-ETUDE"
NOM = "0421 - CE - Convention d'étude"


@pytest.fixture
def slack(respx_router: respx.MockRouter, monkeypatch: pytest.MonkeyPatch):
    """Slack répond `ok` à tout, sauf les refus posés : `refus[methode]`, un par appel — un code
    de Slack (`{"ok": false}`) ou un statut HTTP."""
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-test")
    get_settings.cache_clear()
    appels: list[tuple[str, dict[str, Any]]] = []
    refus: dict[str, list[str | int]] = {}

    def _repondre(requete: httpx.Request) -> httpx.Response:
        methode = requete.url.path.rsplit("/", 1)[-1]
        assert requete.headers["Authorization"] == "Bearer xoxb-test"
        appels.append((methode, json.loads(requete.content) if requete.content else {}))
        if refus.get(methode):
            code = refus[methode].pop(0)
            if isinstance(code, int):
                return httpx.Response(code)
            return httpx.Response(200, json={"ok": False, "error": code})
        return httpx.Response(200, json={"ok": True, "channel": {"id": CANAL}, "ts": "1.2"})

    respx_router.route(host="slack.com").mock(side_effect=_repondre)
    return appels, refus


def _notification(etape: str = StatutSignature.SIGNE, **champs: Any) -> Notification:
    return Notification(
        etape=etape, dossier_id=7, hubspot_deal_id="DEAL-0421", nom_fichier=NOM, **champs
    )


# --- Le message ----------------------------------------------------------------------------


def test_le_message_cite_le_document_le_motif_et_le_pdf_signe() -> None:
    assert _notification(StatutSignature.ENVOYE).texte() == (
        f":incoming_envelope: Envoyé en signature : *{NOM}*"
    )
    assert _notification(pdf_signe_drive_file_id="PDF-S").texte() == (
        f":white_check_mark: Signé par toutes les parties : *{NOM}*\n"
        f"<{lien_fichier('PDF-S')}|PDF signé>"
    )
    assert _notification(
        StatutSignature.REFUSE, motif="La demande de signature a été refusée (Client)."
    ).texte() == (
        f":x: Signature refusée : *{NOM}*\nLa demande de signature a été refusée (Client)."
    )


def test_un_envoi_ne_cite_ni_motif_ni_pdf_d_une_cloture_survenue_avant_sa_lecture() -> None:
    lu_apres_cloture = _notification(
        StatutSignature.ENVOYE, motif="Refusée (Client).", pdf_signe_drive_file_id="PDF-S"
    )

    assert lu_apres_cloture.texte() == f":incoming_envelope: Envoyé en signature : *{NOM}*"


def test_le_rappel_d_expiration_cite_l_echeance_a_paris() -> None:
    # 22 h UTC le 9 novembre : déjà le 10 à Paris.
    rappel = _notification(
        notifications_slack.EXPIRATION_PROCHE, expire_le=datetime(2026, 11, 9, 23, 30, tzinfo=UTC)
    )

    assert rappel.texte() == (
        f":alarm_clock: Signature à relancer : *{NOM}*\n"
        "La demande expire le 10/11/2026 sans toutes les signatures : relancez-la depuis la carte."
    )
    # Une autre étape ne cite pas l'échéance.
    assert "expire le" not in _notification(expire_le=datetime(2026, 11, 9, tzinfo=UTC)).texte()


def test_un_texte_venu_d_ailleurs_est_echappe() -> None:
    texte = Notification(
        etape=StatutSignature.EXPIRE,
        dossier_id=1,
        hubspot_deal_id="D",
        nom_fichier="R&D <!channel>",
        motif="a > b",
    ).texte()

    assert "*R&amp;D &lt;!channel&gt;*" in texte
    assert texte.endswith("a &gt; b")


# --- La publication ------------------------------------------------------------------------


async def test_poste_dans_le_canal_que_designe_la_transaction(slack, transaction_hubspot) -> None:
    appels, _ = slack
    route = transaction_hubspot(proprietes={"slack_canal_etude_id": CANAL})

    assert await notifications_slack.notifier(_notification()) is True

    assert route.calls.last.request.url.params["properties"] == "slack_canal_etude_id"
    ((methode, corps),) = appels
    assert methode == "chat.postMessage"
    assert corps["channel"] == CANAL
    assert corps["text"].startswith(":white_check_mark:")
    assert (corps["unfurl_links"], corps["unfurl_media"]) == (False, False)


async def test_le_nom_de_la_propriete_suit_la_correspondance(slack, transaction_hubspot) -> None:
    installer_correspondance(
        CorrespondanceHubSpot(proprietes_transaction={"slack_canal_etude_id": "canal_etude"})
    )
    route = transaction_hubspot(proprietes={"canal_etude": CANAL})

    assert await notifications_slack.notifier(_notification()) is True
    assert route.calls.last.request.url.params["properties"] == "canal_etude"


async def test_hors_du_canal_public_le_bot_le_rejoint_puis_poste(
    slack, transaction_hubspot
) -> None:
    appels, refus = slack
    refus["chat.postMessage"] = ["not_in_channel"]
    transaction_hubspot(proprietes={"slack_canal_etude_id": CANAL})

    assert await notifications_slack.notifier(_notification()) is True

    assert [methode for methode, _ in appels] == [
        "chat.postMessage",
        "conversations.join",
        "chat.postMessage",
    ]


async def test_sans_canal_d_etude_rien_n_est_poste(slack, transaction_hubspot) -> None:
    appels, _ = slack
    transaction_hubspot(proprietes={"slack_canal_etude_id": ""})

    assert await notifications_slack.notifier(_notification()) is False
    assert appels == []


async def test_un_canal_prive_sans_l_app_est_journalise_sans_lever(
    slack, transaction_hubspot, caplog: pytest.LogCaptureFixture
) -> None:
    appels, refus = slack
    refus["chat.postMessage"] = ["channel_not_found"]
    transaction_hubspot(proprietes={"slack_canal_etude_id": CANAL})

    with caplog.at_level(logging.WARNING):
        assert await notifications_slack.notifier(_notification()) is False

    assert [methode for methode, _ in appels] == ["chat.postMessage"]
    (enregistrement,) = [r for r in caplog.records if r.message == "notification Slack non envoyée"]
    assert enregistrement.code == "channel_not_found"
    assert NOM not in caplog.text


async def test_un_message_n_est_jamais_rejoue(slack, transaction_hubspot, monkeypatch) -> None:
    appels, refus = slack
    monkeypatch.setenv("EXTERNAL_MAX_RETRIES", "2")
    get_settings.cache_clear()
    refus["chat.postMessage"] = [503, 503]
    transaction_hubspot(proprietes={"slack_canal_etude_id": CANAL})

    assert await notifications_slack.notifier(_notification()) is False
    assert [methode for methode, _ in appels] == ["chat.postMessage"]


async def test_hubspot_indisponible_est_journalise_sans_lever(
    slack, transaction_hubspot, caplog: pytest.LogCaptureFixture
) -> None:
    appels, _ = slack
    transaction_hubspot(statut_http=404)

    with caplog.at_level(logging.WARNING):
        assert await notifications_slack.notifier(_notification()) is False

    assert appels == []
    assert "notification Slack non envoyée" in caplog.text


# --- Le signal -----------------------------------------------------------------------------


@pytest.fixture
def publications(monkeypatch: pytest.MonkeyPatch) -> list[Notification]:
    recues: list[Notification] = []

    async def notifier(notification: Notification) -> bool:
        recues.append(notification)
        return True

    monkeypatch.setattr(notifications_slack, "notifier", notifier)
    return recues


async def _signaler(dossier_id: int, statut: StatutSignature) -> None:
    notifications_slack.signaler(dossier_id, statut)
    await asyncio.gather(*notifications_slack._en_cours)


async def test_le_signal_lit_le_dossier_et_publie_en_tache_detachee(
    slack, db: Session, make_document, make_etude, publications
) -> None:
    document = make_document(etude=make_etude(hubspot_deal_id="DEAL-9"), nom_fichier=NOM)
    clos = dossier_signature(
        document, statut="signe", motif_fin=None, pdf_signe_drive_file_id="PDF-S"
    )
    db.add(clos)
    db.commit()

    await _signaler(clos.id, StatutSignature.SIGNE)

    assert publications == [
        Notification(
            etape=StatutSignature.SIGNE,
            dossier_id=clos.id,
            hubspot_deal_id="DEAL-9",
            nom_fichier=NOM,
            pdf_signe_drive_file_id="PDF-S",
        )
    ]


async def test_le_motif_de_fin_est_cite(slack, db: Session, make_document, publications) -> None:
    clos = dossier_signature(make_document(), statut="refuse", motif_fin="Refusée (Client).")
    db.add(clos)
    db.commit()

    await _signaler(clos.id, StatutSignature.REFUSE)

    assert [p.motif for p in publications] == ["Refusée (Client)."]


async def test_une_annulation_ne_se_notifie_pas(
    slack, db: Session, make_document, publications
) -> None:
    clos = dossier_signature(make_document(), statut="annule")
    db.add(clos)
    db.commit()

    await _signaler(clos.id, StatutSignature.ANNULE)

    assert publications == []


async def test_sans_app_slack_rien_n_est_lu_ni_publie(
    monkeypatch: pytest.MonkeyPatch, publications
) -> None:
    monkeypatch.setenv("SLACK_BOT_TOKEN", "")
    get_settings.cache_clear()
    monkeypatch.setattr(notifications_slack, "_lire", _interdit)

    await _signaler(999, StatutSignature.SIGNE)

    assert publications == []
    assert notifications_slack._en_cours == set()


def test_hors_de_la_boucle_le_signal_ne_leve_pas(
    slack, publications, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.ERROR, logger=notifications_slack.logger.name):
        notifications_slack.signaler(1, StatutSignature.SIGNE)

    assert "message Slack non lancé" in caplog.text
    assert publications == []


async def test_une_notification_interrompue_est_journalisee(
    slack, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def sans_fin(_: Notification) -> bool:
        await asyncio.Event().wait()
        return True

    monkeypatch.setattr(notifications_slack, "_lire", lambda *_: _notification())
    monkeypatch.setattr(notifications_slack, "notifier", sans_fin)
    notifications_slack.signaler(7, StatutSignature.SIGNE)
    (tache,) = notifications_slack._en_cours
    await asyncio.sleep(0)  # la tâche démarre et s'arrête à sa première attente, dans le `try`

    tache.cancel()
    with caplog.at_level(logging.WARNING), pytest.raises(asyncio.CancelledError):
        await tache
    assert "notification Slack interrompue" in caplog.text


async def test_une_lecture_en_echec_ne_leve_pas(
    slack, monkeypatch: pytest.MonkeyPatch, publications
) -> None:
    monkeypatch.setattr(notifications_slack, "_lire", _interdit)

    await _signaler(1, StatutSignature.SIGNE)

    assert publications == []


def _interdit(*_: Any) -> None:
    raise RuntimeError("lecture interdite")


# --- Les alertes (INT-13) ------------------------------------------------------------------

CANAL_ALERTES = "C0ALERTES"


@pytest.fixture(autouse=True)
def _alertes_oubliees() -> None:
    """Le délai entre deux alertes est tenu en mémoire du processus : chaque test repart à zéro."""
    notifications_slack._dernieres_alertes.clear()


@pytest.fixture
def canal_alertes(db: Session) -> str:
    db.add(Parametre(cle=parametres.CLE_SLACK_CANAL_ALERTES, valeur=CANAL_ALERTES))
    db.commit()
    return CANAL_ALERTES


async def _attendre() -> None:
    await asyncio.gather(*notifications_slack._en_cours)


def _alertes(appels: list[tuple[str, dict[str, Any]]]) -> list[str]:
    return [
        corps["text"]
        for methode, corps in appels
        if methode == "chat.postMessage" and corps["channel"] == CANAL_ALERTES
    ]


async def test_une_alerte_part_dans_le_canal_regle_une_fois_par_jour(slack, canal_alertes) -> None:
    appels, _ = slack

    notifications_slack.alerter_credits_signature()
    await _attendre()
    notifications_slack.alerter_credits_signature()
    await _attendre()

    (texte,) = _alertes(appels)
    assert texte.startswith(":rotating_light: Crédits de signature électronique épuisés")


async def test_sans_canal_regle_aucune_alerte(slack) -> None:
    appels, _ = slack

    notifications_slack.alerter_credits_signature()
    await _attendre()

    assert appels == []


async def test_un_acces_refuse_a_la_frontiere_d_un_client_est_alerte(
    slack, canal_alertes, respx_router: respx.MockRouter
) -> None:
    appels, _ = slack
    notifications_slack.abonner()
    respx_router.get("https://tiers.test/ressource").respond(403)

    for signaler in (True, False):
        with pytest.raises(IntegrationError):
            await integrations_base.appeler_json(
                integrations_base.client_http_partage("https://tiers.test"),
                "GET",
                "/ressource",
                service=integrations_base.SERVICE_HUBSPOT,
                signaler_refus=signaler,
            )
        await _attendre()

    # Un seul : le second appel ne signale pas (`signaler_refus=False`).
    (texte,) = _alertes(appels)
    assert "HubSpot refuse l'accès à ETIC Docs (forbidden)" in texte


def test_l_application_abonne_les_alertes_aux_refus_d_acces(monkeypatch) -> None:
    monkeypatch.setattr(integrations_base, "_observateurs_acces_refuse", [])

    create_app()
    # Une seconde application abonnerait de nouveau : l'abonnement est idempotent.
    notifications_slack.abonner()

    assert integrations_base._observateurs_acces_refuse == [
        notifications_slack.alerter_acces_refuse
    ]


async def test_un_canal_d_etude_inaccessible_est_alerte(
    slack, canal_alertes, transaction_hubspot
) -> None:
    appels, refus = slack
    refus["chat.postMessage"] = ["channel_not_found"]
    transaction_hubspot(proprietes={"slack_canal_etude_id": CANAL})

    assert await notifications_slack.notifier(_notification()) is False
    await _attendre()

    (texte,) = _alertes(appels)
    assert f"canal d'étude de *{NOM}* (channel_not_found)" in texte


async def test_une_panne_passagere_de_slack_n_est_pas_un_canal_a_corriger(
    slack, canal_alertes, transaction_hubspot
) -> None:
    appels, refus = slack
    refus["chat.postMessage"] = [503]
    transaction_hubspot(proprietes={"slack_canal_etude_id": CANAL})

    assert await notifications_slack.notifier(_notification()) is False
    await _attendre()

    assert _alertes(appels) == []


async def test_une_alerte_depuis_un_thread_d_anyio_part_sur_la_boucle(slack, canal_alertes) -> None:
    """Route synchrone (lister les modèles d'IA) : l'alerte est créée sur la boucle."""
    appels, _ = slack

    await run_in_threadpool(notifications_slack.alerter_credits_signature)
    await _attendre()

    assert len(_alertes(appels)) == 1


def test_hors_de_toute_boucle_l_alerte_n_est_pas_comptee(slack) -> None:
    notifications_slack.alerter_credits_signature()

    assert notifications_slack._dernieres_alertes == {}


async def test_un_dossier_bloque_par_un_refus_d_acces_n_a_pas_d_alerte_de_plus(
    slack, canal_alertes
) -> None:
    appels, _ = slack

    notifications_slack.alerter_dossier_bloque(
        12, IntegrationError(integrations_base.SERVICE_SIGNATURE, "unauthorized", "refus", 401)
    )
    await _attendre()

    assert _alertes(appels) == []


@pytest.mark.parametrize(
    ("details", "raison", "quota"),
    [
        ([{"reason": "dailyLimitExceeded"}], "", True),
        ([{"reason": "storageQuotaExceeded"}], "", True),
        # Un mot du message ne vaut pas raison : seule `error_details` dit un quota.
        (None, "Quota exceeded for quota metric 'Queries'", False),
        (None, "User Rate Limit Exceeded", False),
        ([{"reason": "insufficientFilePermissions"}], "The user does not have access", False),
    ],
)
def test_un_quota_drive_n_est_pas_un_refus_d_acces(details, raison, quota) -> None:
    exc = SimpleNamespace(error_details=details, reason=raison)

    assert drive._quota_depasse(exc) is quota


async def test_un_dossier_bloque_est_alerte_avec_sa_cause(slack, canal_alertes) -> None:
    appels, _ = slack

    notifications_slack.alerter_dossier_bloque(
        12, IntegrationError(integrations_base.SERVICE_DRIVE, "http_500", "panne", 500)
    )
    await _attendre()

    (texte,) = _alertes(appels)
    assert "dossier de signature n° 12 échoue (Google Drive : http_500)" in texte


# --- L'essai du canal des alertes (page Paramètres) ----------------------------------------


def _essayer(client, entetes: dict[str, str], canal: str = CANAL_ALERTES):
    return client.post(
        "/api/v1/parametres/slack/essai-alertes", json={"canal": canal}, headers=entetes
    )


def test_l_essai_poste_dans_le_canal_saisi_meme_non_enregistre(
    slack, client, entetes_manage
) -> None:
    appels, _ = slack

    for _ in range(2):
        reponse = _essayer(client, entetes_manage)
        assert reponse.status_code == 204, reponse.text

    # Pas de délai entre deux essais : chacun part.
    assert _alertes(appels) == [notifications_slack.MESSAGE_ESSAI_ALERTES] * 2


def test_l_essai_rejoint_un_canal_public(slack, client, entetes_manage) -> None:
    appels, refus = slack
    refus["chat.postMessage"] = ["not_in_channel"]

    reponse = _essayer(client, entetes_manage)

    assert reponse.status_code == 204, reponse.text
    assert [methode for methode, _ in appels] == [
        "chat.postMessage",
        "conversations.join",
        "chat.postMessage",
    ]


@pytest.mark.parametrize("code", sorted(notifications_slack.CODES_CANAL_INACCESSIBLE))
def test_l_essai_dit_quoi_faire_d_un_canal_inaccessible(
    slack, client, entetes_manage, code: str
) -> None:
    _, refus = slack
    # `not_in_channel` : le bot n'a pas pu rejoindre le canal.
    refus["chat.postMessage"] = [code, code]
    refus["conversations.join"] = [code]

    reponse = _essayer(client, entetes_manage)

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert "invitez-y @ETIC Docs" in corps["message"]
    assert corps["details"]["raison"] == notifications_slack.RAISON_CANAL_ALERTES_INACCESSIBLE


def test_l_essai_sans_app_slack_est_refuse(client, entetes_manage, monkeypatch) -> None:
    monkeypatch.setenv("SLACK_BOT_TOKEN", "")
    get_settings.cache_clear()

    reponse = _essayer(client, entetes_manage)

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == notifications_slack.RAISON_SLACK_DESACTIVE


def test_l_essai_d_une_panne_de_slack_est_un_502(slack, client, entetes_manage) -> None:
    _, refus = slack
    refus["chat.postMessage"] = [503]

    reponse = _essayer(client, entetes_manage)

    assert reponse.status_code == 502, reponse.text


@pytest.mark.parametrize("canal", ["", "#alertes", "c0alertes", "C0A"])
def test_l_essai_refuse_un_identifiant_mal_forme(slack, client, entetes_manage, canal) -> None:
    appels, _ = slack

    reponse = _essayer(client, entetes_manage, canal)

    assert reponse.status_code == 422, reponse.text
    assert appels == []


def test_l_essai_est_reserve_a_un_manage(slack, client, entetes_read) -> None:
    appels, _ = slack

    reponse = _essayer(client, entetes_read)

    assert reponse.status_code == 403, reponse.text
    assert appels == []

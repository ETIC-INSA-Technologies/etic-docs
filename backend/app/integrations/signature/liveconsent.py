"""Fournisseur de signature **LiveConsent** (Lot 3, INT-06) — `INTEGRATIONS.md` §4.

Implémente `FournisseurSignature` sur l'API REST de LiveConsent (`LIVECONSENT_API_BASE`,
`https://api.liveconsent.com/LCSWS`). Rien d'autre dans le code ne connaît ce prestataire : le
domaine ne voit que l'interface neutre de `base.py`.

**Authentification** : `POST /account/auth/api-secret-key` échange le nom d'utilisateur, la clé
développeur et la clé secrète contre un `authorization_token` valable une heure. Chaque appel
porte ensuite deux en-têtes, `developer_key` et `authorization_token`. Le jeton est gardé **en
mémoire du processus** (jamais en base, jamais journalisé), sous un verrou : des envois
simultanés ne déclenchent qu'une authentification. Il est renouvelé `MARGE_RENOUVELLEMENT` avant
son expiration — LiveConsent rend le **même** jeton tant qu'il lui reste plus de 5 minutes, et
recommande de se réauthentifier environ 4 minutes avant l'échéance : une marge de 5 minutes
retomberait sur le jeton en cours. Un `401` sur un appel oublie le jeton et rejoue l'appel une
fois : un `401` n'a rien consommé côté serveur, ce rejeu est sûr même pour une création.

**Rejeu** : les lectures passent par `appeler_json` (timeouts, `429`, `5xx` rejoués). Les
écritures — création, abandon, prolongation — ne sont **jamais** rejouées : la création est
facturée, et une prolongation renvoie un e-mail aux signataires. Une création au sort incertain
(délai dépassé, `5xx`) se vérifie par `retrouver` : `GET /request/status` avec
`request_id_type=unique_submit_id`, la référence du dossier côté ETIC Docs — le service d'envoi
l'appelle avant de renoncer (`services/signature/envoi.py`), et le balayage pour un envoi
interrompu (`services/signature/suivi.py`).

**Abandon et prolongation** : un succès HTTP vaut effet accompli ; l'état rendu est ensuite relu
par `statut()`, la réponse de l'écriture n'étant pas tenue de le porter.

**Journalisation** (NFR-05, NFR-08) : ni corps, ni PDF, ni jeton, ni clé — `appeler_json` ne
journalise que méthode, chemin, statut, code et le motif de LiveConsent (sa `description`,
telle qu'il l'écrit : elle peut citer l'adresse d'un destinataire refusé). Les identifiants de
demande voyagent en en-tête, pas dans le chemin.

**Refus** : `{"return_code", "description"}` (`400`, `412`), `{"description"}` seul (`401`,
`403`). Le `return_code` est le code machine de LiveConsent (table « Values and Description
for Errors ») : il est gardé (`details["code_service"]`) et cité avec la description.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import io
import logging
import re
import zipfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any, BinaryIO, Final

import httpx
from starlette.concurrency import run_in_threadpool

from app.core.asynchrone import ensemble
from app.core.config import get_settings
from app.core.horloge import en_utc, maintenant
from app.integrations.base import (
    BUDGET_APPEL_INTERACTIF_SECONDES,
    SERVICE_SIGNATURE,
    STATUTS_ACCES_REFUSE,
    IntegrationError,
    appeler_json,
    client_http_partage,
    reponse_hors_contrat,
    signaler_acces_refuse,
)
from app.integrations.signature.base import (
    CODE_CREDITS_INSUFFISANTS,
    CODE_DEMANDE_REFUSEE,
    ROLES_SIGNATAIRE,
    DemandeSignature,
    DossierSignature,
    SignataireSignature,
    StatutSignataire,
    StatutSignature,
    SuiviSignataire,
)

logger = logging.getLogger(__name__)

NOM_FOURNISSEUR: Final[str] = "liveconsent"

#: Avance prise sur l'expiration du jeton (voir l'en-tête du module).
MARGE_RENOUVELLEMENT: Final[timedelta] = timedelta(minutes=4)

#: Délai d'un appel qui transporte un PDF (création, téléchargement d'archive) : le document
#: voyage en base64 dans le JSON, plus lourd qu'une lecture de statut.
DELAI_TRANSFERT_SECONDES: Final[float] = 30.0

#: Taille maximale d'un PDF extrait d'une archive : une archive ne doit pas pouvoir remplir le
#: disque ou la mémoire en se décompressant.
TAILLE_MAX_PDF: Final[int] = 50 * 1024 * 1024

#: Longueurs maximales de l'API de création.
_LONGUEUR_MAX_TEXTE: Final[int] = 255
_LONGUEUR_MAX_URL_RETOUR: Final[int] = 240

#: `request_status` → statut neutre du dossier.
STATUTS_DOSSIER: Final[Mapping[int, StatutSignature]] = {
    2: StatutSignature.BROUILLON,  # REQUEST_DRAFT
    3: StatutSignature.SIGNE,  # REQUEST_ACCEPTED : tous les destinataires ont signé
    4: StatutSignature.ENVOYE,  # REQUEST_LIVE : en attente d'une ou plusieurs signatures
    5: StatutSignature.ANNULE,  # REQUEST_CANCELED : annulée par le demandeur
    6: StatutSignature.REFUSE,  # REQUEST_REJECTED : refusée par un destinataire
    7: StatutSignature.EXPIRE,  # REQUEST_EXPIRED
}

#: `recipient_status` → statut neutre d'un signataire.
STATUTS_SIGNATAIRE: Final[Mapping[int, StatutSignataire]] = {
    1: StatutSignataire.EN_ATTENTE,  # RECIPIENT_TREATED : pas encore sollicité (ordre, brouillon)
    2: StatutSignataire.ENVOYE,  # RECIPIENT_SENT
    3: StatutSignataire.OUVERT,  # RECIPIENT_OPENED
    4: StatutSignataire.SIGNE,  # RECIPIENT_SIGNED
    5: StatutSignataire.REFUSE,  # RECIPIENT_REJECTED
}

_CARACTERES_INTERDITS_NOM_FICHIER: Final[re.Pattern[str]] = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


# --------------------------------------------------------------------------------------------
# Jeton d'autorisation, partagé par le processus
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Jeton:
    valeur: str
    expire_le: datetime

    def est_frais(self) -> bool:
        return maintenant() < self.expire_le - MARGE_RENOUVELLEMENT


# Au niveau du module et non de l'instance : une instance est construite par action, et un
# jeton par action coûterait une authentification à chaque envoi. Clé : base et compte.
_jetons: dict[tuple[str, str], _Jeton] = {}
# Un `asyncio.Lock` appartient à la boucle qui l'a vu en premier : en production il n'y en a
# qu'une ; la suite de tests en ouvre plusieurs, et un changement de boucle repart de zéro.
_verrou: asyncio.Lock | None = None
_boucle_du_verrou: asyncio.AbstractEventLoop | None = None


def _verrou_jeton() -> asyncio.Lock:
    global _verrou, _boucle_du_verrou
    boucle = asyncio.get_running_loop()
    if _verrou is None or boucle is not _boucle_du_verrou:
        _verrou = asyncio.Lock()
        _boucle_du_verrou = boucle
    return _verrou


def vider_cache_jeton_liveconsent() -> None:
    """Oublie les jetons gardés en mémoire (tests, `ARCHITECTURE.md` §11)."""
    global _verrou, _boucle_du_verrou
    _jetons.clear()
    _verrou = None
    _boucle_du_verrou = None


# --------------------------------------------------------------------------------------------
# Fournisseur
# --------------------------------------------------------------------------------------------


class FournisseurSignatureLiveConsent:
    """Implémentation LiveConsent de `FournisseurSignature` (INT-06, `INTEGRATIONS.md` §4).

    Identifiants lus dans la configuration (`LIVECONSENT_*`), jamais journalisés. Connexions
    partagées (`client_http_partage`), sans en-tête d'authentification : les deux en-têtes
    voyagent avec chaque appel.
    """

    nom = NOM_FOURNISSEUR

    def __init__(
        self,
        *,
        base_url: str | None = None,
        username: str | None = None,
        developer_key: str | None = None,
        secret_key: str | None = None,
    ) -> None:
        settings = get_settings()
        self._base_url = base_url or settings.LIVECONSENT_API_BASE
        self._username = username or settings.LIVECONSENT_USERNAME
        self._developer_key = developer_key or settings.LIVECONSENT_DEVELOPER_KEY
        self._secret_key = secret_key or settings.LIVECONSENT_SECRET_KEY

    @property
    def _client(self) -> httpx.AsyncClient:
        return client_http_partage(self._base_url)

    # ------------------------------------------------------------------ contrat

    async def envoyer(self, demande: DemandeSignature) -> DossierSignature:
        """`POST /createrequest` — **jamais rejoué** : une création est facturée."""
        # Le PDF en base64 : un calcul sur plusieurs Mio, hors de la boucle d'événements.
        corps = await run_in_threadpool(_corps_creation, demande)
        reponse = await self._appeler(
            "POST",
            "/createrequest",
            rejouable=False,
            si_refus=_refus_creation,
            json=corps,
            timeout=DELAI_TRANSFERT_SECONDES,
        )
        request_id = _objet(reponse, "/createrequest").get("request_id")
        if not isinstance(request_id, str) or not request_id:
            raise _reponse_invalide("/createrequest", "request_id absent")
        instant = maintenant()
        signataires = sorted(demande.signataires, key=lambda s: s.ordre)
        return DossierSignature(
            fournisseur=NOM_FOURNISSEUR,
            dossier_id=request_id,
            statut=StatutSignature.ENVOYE,
            document_id=demande.document_id,
            horodatage=instant,
            signataires=tuple(
                SuiviSignataire(
                    ordre=signataire.ordre,
                    role=_role_connu(signataire.role),
                    statut=StatutSignataire.ENVOYE if rang == 0 else StatutSignataire.EN_ATTENTE,
                    horodatage=instant if rang == 0 else None,
                )
                for rang, signataire in enumerate(signataires)
            ),
        )

    async def retrouver(self, reference: str) -> DossierSignature | None:
        """`GET /request/status` par `unique_submit_id` → `request_id`, puis `statut()`.

        `None` sur le seul `return_code` qui dit que la demande n'existe pas. Toute autre
        défaillance lève, un `404` sans ce code compris : conclure à tort à l'absence ferait
        renvoyer, et facturer, une demande déjà partie (`INTEGRATIONS.md` §4.5).
        """
        chemin = "/request/status"
        try:
            reponse = await self._appeler(
                "GET",
                chemin,
                entetes={"request_id": reference, "request_id_type": "unique_submit_id"},
            )
        except IntegrationError as exc:
            if exc.details.get("code_service") == _CODE_LC_DEMANDE_INEXISTANTE:
                return None
            raise
        request_id = _objet(reponse, chemin).get("request_id")
        if not isinstance(request_id, str) or not request_id:
            raise _reponse_invalide(chemin, "request_id absent d'une recherche par référence")
        return await self.statut(request_id)

    async def statut(self, dossier_id: str) -> DossierSignature:
        """`GET /request/status` et `GET /request/recipientsstatus`, ensemble."""
        entetes = {"request_id": dossier_id}
        etat_brut, destinataires_brut = await ensemble(
            self._appeler("GET", "/request/status", entetes=entetes),
            self._appeler("GET", "/request/recipientsstatus", entetes=entetes),
        )
        etat = _objet(etat_brut, "/request/status")
        destinataires = _objet(destinataires_brut, "/request/recipientsstatus").get(
            "recipients_status"
        )
        if not isinstance(destinataires, list):
            raise _reponse_invalide("/request/recipientsstatus", "recipients_status absent")
        return DossierSignature(
            fournisseur=NOM_FOURNISSEUR,
            dossier_id=dossier_id,
            statut=_statut_dossier(etat, "/request/status"),
            horodatage=_date(etat.get("request_status_date")),
            signataires=tuple(
                _suivi(destinataire, rang) for rang, destinataire in enumerate(destinataires)
            ),
        )

    async def annuler(self, dossier_id: str, *, motif: str | None = None) -> DossierSignature:
        """`POST /request/abandon`, signataires prévenus.

        Le `motif` reste chez ETIC Docs (journal) : il n'est pas transmis aux signataires, qui
        reçoivent la notification standard du prestataire.
        """
        del motif
        await self._appeler(
            "POST",
            "/request/abandon",
            rejouable=False,
            si_refus=_refus_statut,
            json={"request_id": dossier_id, "send_notification": True},
        )
        return await self._relire(dossier_id, repli=StatutSignature.ANNULE)

    async def relancer(self, dossier_id: str) -> DossierSignature:
        """`POST /request/addextratime` : prolonge la demande et renotifie les signataires.

        La nouvelle échéance (`expire_date`) est lue dans la réponse si elle y est."""
        reponse = await self._appeler(
            "POST",
            "/request/addextratime",
            rejouable=False,
            si_refus=_refus_statut,
            json={"request_id": dossier_id, "send_notification": True},
        )
        expire_le = _date(reponse.get("expire_date")) if isinstance(reponse, dict) else None
        etat = await self._relire(dossier_id, repli=StatutSignature.ENVOYE)
        return replace(etat, expire_le=expire_le or etat.expire_le)

    async def telecharger_signe(self, dossier_id: str, destination: BinaryIO) -> int:
        """`GET /request/documents` : archive zip en base64, dont le PDF signé est extrait."""
        return await self._telecharger_archive("/request/documents", dossier_id, destination, {})

    # ------------------------------------------------------------------ hors contrat

    async def telecharger_certificat(
        self, dossier_id: str, destination: BinaryIO, *, langue: str = "fr"
    ) -> int:
        """`GET /request/certificates` : certificat de preuve, en PDF, écrit dans `destination`.

        Propre à LiveConsent, donc hors du `Protocol` : un appelant le trouve par
        `isinstance(fournisseur, FournisseurSignatureLiveConsent)` ou `getattr`.
        """
        return await self._telecharger_archive(
            "/request/certificates", dossier_id, destination, {"language": langue}
        )

    # ------------------------------------------------------------------ interne

    async def _relire(self, dossier_id: str, *, repli: StatutSignature) -> DossierSignature:
        """L'état relu après une écriture réussie ; si la relecture échoue, l'effet de
        l'écriture (`repli`), sans suivi : l'écriture a eu lieu, son échec serait un mensonge."""
        try:
            return await self.statut(dossier_id)
        except IntegrationError as exc:
            logger.warning(
                "état LiveConsent non relu après une écriture réussie",
                extra=exc.contexte_journal,
            )
            return DossierSignature(
                fournisseur=NOM_FOURNISSEUR,
                dossier_id=dossier_id,
                statut=repli,
                horodatage=maintenant(),
            )

    async def _telecharger_archive(
        self, chemin: str, dossier_id: str, destination: BinaryIO, entetes: dict[str, str]
    ) -> int:
        reponse = await self._appeler(
            "GET",
            chemin,
            entetes={"request_id": dossier_id, "download_type": "base64", **entetes},
            timeout=DELAI_TRANSFERT_SECONDES,
        )
        contenu = _objet(reponse, chemin).get("archive_content")
        if not isinstance(contenu, str) or not contenu:
            raise _reponse_invalide(chemin, "archive_content absent")
        # Décodage et décompression hors de la boucle d'événements : plusieurs Mio de calcul.
        return await run_in_threadpool(_decoder_archive, contenu, destination, chemin)

    async def _jeton(self, *, perime: str | None = None) -> str:
        """Jeton valide, renouvelé à l'approche de l'échéance ou s'il vient d'être refusé.

        `perime` est le jeton qu'un `401` vient de refuser : il n'est jeté que s'il est encore
        celui du cache — un autre appel l'a peut-être déjà remplacé.
        """
        if not (self._username and self._developer_key and self._secret_key):
            raise IntegrationError(
                SERVICE_SIGNATURE,
                "configuration_absente",
                "Identifiants LiveConsent absents (LIVECONSENT_USERNAME, "
                "LIVECONSENT_DEVELOPER_KEY, LIVECONSENT_SECRET_KEY).",
            )
        cle = (self._base_url, self._username)
        async with _verrou_jeton():
            jeton = _jetons.get(cle)
            if jeton is not None and jeton.valeur != perime and jeton.est_frais():
                return jeton.valeur
            jeton = await self._authentifier()
            _jetons[cle] = jeton
            return jeton.valeur

    async def _authentifier(self) -> _Jeton:
        chemin = "/account/auth/api-secret-key"
        try:
            reponse = await appeler_json(
                self._client,
                "POST",
                chemin,
                service=SERVICE_SIGNATURE,
                budget_secondes=BUDGET_APPEL_INTERACTIF_SECONDES,
                # Signalé ci-dessous, un `403` précisé : son diagnostic est celui qu'on lit.
                signaler_refus=False,
                headers={"Content-Type": "application/json"},
                json={
                    "username": self._username,
                    "developer_key": self._developer_key,
                    "secret_key": self._secret_key,
                },
            )
        except IntegrationError as exc:
            exc = _avec_code_service(exc)
            if exc.status == 403:
                # La cause est celle que LiveConsent écrit ; sa documentation ne prévoit ce
                # refus que pour une IP non autorisée (`INTEGRATIONS.md` §4.6).
                precisee = exc.preciser(
                    "acces_refuse",
                    f"LiveConsent refuse l'authentification (HTTP 403){exc.cause}. Sa "
                    "documentation réserve ce refus à une adresse IP du serveur non autorisée "
                    "pour la clé API.",
                )
                signaler_acces_refuse(precisee)
                raise precisee from exc
            if exc.status in STATUTS_ACCES_REFUSE:
                signaler_acces_refuse(exc)
            raise
        corps = _objet(reponse, chemin)
        valeur = corps.get("authorization_token")
        expire_le = _date(corps.get("expires_at"))
        if not isinstance(valeur, str) or not valeur or expire_le is None:
            raise _reponse_invalide(chemin, "authorization_token ou expires_at absent")
        return _Jeton(valeur, expire_le)

    async def _appeler(
        self,
        methode: str,
        chemin: str,
        *,
        rejouable: bool = True,
        entetes: dict[str, str] | None = None,
        si_refus: Callable[[IntegrationError], IntegrationError | None] | None = None,
        **kw: Any,
    ) -> Any:
        """Appel authentifié ; un `401` renouvelle le jeton et rejoue l'appel **une** fois.

        `si_refus` précise un refus définitif de l'opération (ou rend `None` : l'erreur part
        telle quelle)."""
        perime: str | None = None
        for tentative in (1, 2):
            jeton = await self._jeton(perime=perime)
            try:
                return await appeler_json(
                    self._client,
                    methode,
                    chemin,
                    service=SERVICE_SIGNATURE,
                    rejouable=rejouable,
                    budget_secondes=BUDGET_APPEL_INTERACTIF_SECONDES,
                    # Un premier `401` se guérit en renouvelant le jeton : signalé ci-dessous
                    # seulement s'il persiste.
                    signaler_refus=False,
                    headers={
                        "Content-Type": "application/json",
                        "developer_key": self._developer_key,
                        "authorization_token": jeton,
                        **(entetes or {}),
                    },
                    **kw,
                )
            except IntegrationError as exc:
                if exc.status == 401 and tentative == 1:
                    perime = jeton
                    continue
                exc = _avec_code_service(exc)
                if exc.status in STATUTS_ACCES_REFUSE:
                    signaler_acces_refuse(exc)
                if si_refus is not None and (precise := si_refus(exc)) is not None:
                    raise precise from exc
                raise
        raise AssertionError("_appeler : sortie de boucle inatteignable")  # pragma: no cover


# --------------------------------------------------------------------------------------------
# Refus du prestataire : la cause est celle que LiveConsent écrit, jamais déduite du statut
# --------------------------------------------------------------------------------------------

#: `return_code` de LiveConsent pour un crédit insuffisant (table « Values and Description for
#: Errors » ; `412` de `createrequest`, qui rend aussi la limite de brouillons, code 3).
_CODE_LC_CREDIT_INSUFFISANT: Final[int] = 2
#: `return_code` d'une demande qui n'existe pas (« request_id not exist », même table).
_CODE_LC_DEMANDE_INEXISTANTE: Final[int] = 21


def _return_code(exc: IntegrationError) -> int | None:
    """Le code machine d'un refus de LiveConsent (`{"return_code", "description"}`)."""
    code = exc.corps.get("return_code") if isinstance(exc.corps, Mapping) else None
    return code if isinstance(code, int) and not isinstance(code, bool) else None


def _avec_code_service(exc: IntegrationError) -> IntegrationError:
    """L'erreur, son `return_code` gardé en `details["code_service"]` s'il y en a un."""
    code = _return_code(exc)
    if code is not None:
        exc.details = {**exc.details, "code_service": code}
    return exc


def _numero(exc: IntegrationError) -> str:
    """« , code LiveConsent n », à suivre le statut d'un refus ; vide sans `return_code`."""
    code = exc.details.get("code_service")
    return f", code LiveConsent {code}" if code is not None else ""


def _refus_creation(exc: IntegrationError) -> IntegrationError | None:
    """`4xx` à la création (hors refus d'accès) : rien n'a été créé. Manque de crédits sur le
    seul `return_code` qui le dit ; sinon la description et le code de LiveConsent."""
    if exc.status is None or not 400 <= exc.status < 500 or exc.status in STATUTS_ACCES_REFUSE:
        return None
    if exc.status == 412 and exc.details.get("code_service") == _CODE_LC_CREDIT_INSUFFISANT:
        return exc.preciser(
            CODE_CREDITS_INSUFFISANTS,
            "Crédits LiveConsent insuffisants : la demande de signature n'a pas été créée. "
            "Recharger les crédits du groupe LiveConsent, puis renvoyer.",
        )
    return exc.preciser(
        CODE_DEMANDE_REFUSEE,
        f"LiveConsent a refusé la demande de signature (HTTP {exc.status}{_numero(exc)})"
        f"{exc.cause}. Rien n'a été créé chez LiveConsent.",
    )


def _refus_statut(exc: IntegrationError) -> IntegrationError | None:
    """`412` à l'abandon ou à la prolongation (« invalid request status » selon la
    documentation) : la relecture de l'état de la demande tranche la suite
    (`services/signature/envoi.py`) ; le message cite le code et la description de LiveConsent."""
    if exc.status != 412:
        return None
    return exc.preciser(
        "statut_incompatible",
        "LiveConsent refuse d'annuler ou de relancer la demande de signature "
        f"(HTTP 412{_numero(exc)}){exc.cause}.",
    )


# --------------------------------------------------------------------------------------------
# Traductions, sans état
# --------------------------------------------------------------------------------------------


def _corps_creation(demande: DemandeSignature) -> dict[str, Any]:
    """Corps de `POST /createrequest`, signataires dans l'ordre, un document PDF."""
    if demande.mime_type != "application/pdf":
        raise _demande_invalide("seul un PDF peut être envoyé en signature")
    signataires = sorted(demande.signataires, key=lambda s: s.ordre)
    if not signataires:
        raise _demande_invalide("un dossier de signature exige au moins un signataire")
    identifiants = [_identifiant(s, rang) for rang, s in enumerate(signataires)]
    if len(set(identifiants)) != len(identifiants):
        raise _demande_invalide("deux signataires portent le même rôle")
    if demande.url_retour is not None and (
        not demande.url_retour.startswith("https://")
        or len(demande.url_retour) > _LONGUEUR_MAX_URL_RETOUR
    ):
        raise _demande_invalide(
            f"l'adresse de rappel doit être en HTTPS et tenir en {_LONGUEUR_MAX_URL_RETOUR} "
            "caractères"
        )

    nom_fichier = _nom_fichier(demande.nom_document)
    requete: dict[str, Any] = {
        "request_name": demande.nom_document[:_LONGUEUR_MAX_TEXTE] or nom_fichier,
        "signatures_order": True,
        "request_custom": demande.document_id[:_LONGUEUR_MAX_TEXTE],
    }
    if demande.reference:
        requete["unique_submit_id"] = demande.reference[:_LONGUEUR_MAX_TEXTE]
    if demande.url_retour:
        requete["request_callback_url"] = demande.url_retour
    if demande.message:
        requete["request_message"] = demande.message[:_LONGUEUR_MAX_TEXTE]

    return {
        "request": requete,
        "documents": [
            {
                "document_type": "base64",
                "document_content": base64.b64encode(demande.contenu.read()).decode("ascii"),
                "document_filename": nom_fichier,
            }
        ],
        "recipients": [
            _destinataire(signataire, identifiant)
            for signataire, identifiant in zip(signataires, identifiants, strict=True)
        ],
        "signatures": [
            {
                "signature_recipient": signataire.email,
                "recipient_unique_id": identifiant,
                "signature_document": nom_fichier,
                "signature_page_number": emplacement.page,
                "signature_position": f"{round(emplacement.x)},{round(emplacement.y)}",
                "coordinates_type": "pdf",
            }
            for signataire, identifiant in zip(signataires, identifiants, strict=True)
            for emplacement in signataire.emplacements
        ],
    }


def _destinataire(signataire: SignataireSignature, identifiant: str) -> dict[str, Any]:
    prenom, nom = signataire.prenom, signataire.nom
    if not (prenom and nom):
        premier, _, reste = signataire.nom_complet.strip().partition(" ")
        prenom = prenom or premier
        nom = nom or reste.strip() or premier
    destinataire: dict[str, Any] = {
        "firstname": prenom,
        "lastname": nom,
        "email": signataire.email,
        # Code de validation par e-mail, pas par SMS (décision, 2026-10-29).
        "code_delivery": "email",
        "recipient_unique_id": identifiant,
        "order": signataire.ordre,
    }
    if signataire.telephone:
        destinataire["phone"] = signataire.telephone
    return destinataire


def _identifiant(signataire: SignataireSignature, rang: int) -> str:
    """Identifiant du signataire chez le prestataire : son rôle métier, jamais son e-mail."""
    return signataire.role or f"signataire_{rang + 1}"


def _nom_fichier(nom_document: str) -> str:
    propre = _CARACTERES_INTERDITS_NOM_FICHIER.sub(" ", nom_document).strip()
    return f"{(propre or 'document')[:200]}.pdf"


def _suivi(destinataire: Any, rang: int) -> SuiviSignataire:
    """Suivi d'un signataire, **sans** son e-mail (MET-18).

    La réponse ne porte pas l'ordre de signature, et LiveConsent ne rend **pas** ses destinataires
    dans l'ordre de création (`INTEGRATIONS.md` §7) : le rang n'est qu'indicatif, le domaine
    rétablit l'ordre par le rôle (`suivi.normaliser`). Le rôle est l'identifiant donné à la
    création — `None` s'il est absent ou n'est pas un rôle métier : le domaine écarte alors le
    signataire du suivi, plutôt que de le rattacher par un rang non fiable.
    """
    chemin = "/request/recipientsstatus"
    if not isinstance(destinataire, dict):
        raise _reponse_invalide(chemin, "destinataire mal formé")
    statut = STATUTS_SIGNATAIRE.get(destinataire.get("recipient_status"))
    if statut is None:
        raise _reponse_invalide(chemin, "recipient_status inconnu")
    return SuiviSignataire(
        ordre=rang + 1,
        role=_role_connu(destinataire.get("recipient_unique_id")),
        statut=statut,
        horodatage=_date(destinataire.get("recipient_status_date")),
    )


def _role_connu(role: Any) -> str | None:
    """Le rôle s'il est l'un des `ROLES_SIGNATAIRE`, `None` sinon : jamais un rôle inventé."""
    return role if isinstance(role, str) and role in ROLES_SIGNATAIRE else None


def _statut_dossier(etat: dict[str, Any], chemin: str) -> StatutSignature:
    statut = STATUTS_DOSSIER.get(etat.get("request_status"))
    if statut is None:
        raise _reponse_invalide(chemin, "request_status inconnu")
    return statut


def _date(valeur: Any) -> datetime | None:
    """Date ISO 8601 du prestataire (`2020-09-23T15:27:08Z`), en UTC ; `None` si illisible."""
    if not isinstance(valeur, str) or not valeur:
        return None
    try:
        return en_utc(datetime.fromisoformat(valeur))
    except ValueError:
        return None


def _decoder_archive(contenu: str, destination: BinaryIO, chemin: str) -> int:
    """L'archive en base64 décodée, puis son PDF copié dans `destination` (`_extraire_pdf`)."""
    try:
        archive = base64.b64decode(contenu, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise _reponse_invalide(chemin, "archive non décodable") from exc
    return _extraire_pdf(archive, destination, chemin)


def _extraire_pdf(archive: bytes, destination: BinaryIO, chemin: str) -> int:
    """Copie **le** PDF de l'archive dans `destination`, par blocs, taille bornée."""
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as zip_:
            pdfs = [
                info
                for info in zip_.infolist()
                if not info.is_dir() and info.filename.lower().endswith(".pdf")
            ]
            if len(pdfs) != 1:
                raise _reponse_invalide(chemin, f"{len(pdfs)} PDF dans l'archive, 1 attendu")
            if pdfs[0].file_size > TAILLE_MAX_PDF:
                raise _reponse_invalide(chemin, "PDF trop volumineux")
            ecrits = 0
            with zip_.open(pdfs[0]) as source:
                while bloc := source.read(1024 * 1024):
                    ecrits += len(bloc)
                    if ecrits > TAILLE_MAX_PDF:
                        raise _reponse_invalide(chemin, "PDF trop volumineux")
                    destination.write(bloc)
            return ecrits
    except zipfile.BadZipFile as exc:
        raise _reponse_invalide(chemin, "archive illisible") from exc


def _objet(reponse: Any, chemin: str) -> dict[str, Any]:
    if not isinstance(reponse, dict):
        raise _reponse_invalide(chemin, "objet JSON attendu")
    return reponse


def _reponse_invalide(chemin: str, raison: str) -> IntegrationError:
    return reponse_hors_contrat(SERVICE_SIGNATURE, chemin, raison)


def _demande_invalide(raison: str) -> IntegrationError:
    return IntegrationError(
        SERVICE_SIGNATURE, "invalid_request", f"Demande de signature invalide : {raison}.", 400
    )

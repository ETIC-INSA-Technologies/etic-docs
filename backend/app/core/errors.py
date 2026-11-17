"""Enveloppe d'erreur unique et handlers d'exception — contrat `ARCHITECTURE.md` §3.3.

Toute reponse d'erreur de l'API a exactement cette forme :

```json
{ "error": { "code": "forbidden", "message": "Permission insuffisante.",
             "details": { "required_permission": "eticdocs.manage" } } }
```

Le front branche sa logique sur `error.code` : un code renomme doit casser la compilation du
front (types derives de l'OpenAPI, `ARCHITECTURE.md` §8), pas produire un `undefined` au runtime.
D'ou les constantes `CODE_*` ci-dessous — aucune chaine litterale de code d'erreur ailleurs.

**Jamais** de trace, de secret, de jeton ni d'interne SQL dans une reponse.

Note de couche : ce module construit l'enveloppe a la main plutot que d'importer
`app.schemas.common` — `core` ne depend pas de `schemas`. Les deux representations doivent rester
alignees ; `schemas/common.py::ErrorEnvelope` porte le meme avertissement.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any, Final, Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core import libelles
from app.core.logging import HORS_JOURNAL_ERREURS

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------------------------
# Codes metier stables (anglais, machine) — tableau `ARCHITECTURE.md` §3.3
# --------------------------------------------------------------------------------------------

# Socle
CODE_UNAUTHENTICATED: Final[str] = "unauthenticated"
CODE_FORBIDDEN: Final[str] = "forbidden"
CODE_NOT_FOUND: Final[str] = "not_found"
CODE_CONFLICT: Final[str] = "conflict"
CODE_VALIDATION_ERROR: Final[str] = "validation_error"
CODE_INTERNAL_ERROR: Final[str] = "internal_error"
# Code du helper `invalid_request()` (400) : requete syntaxiquement recevable mais inexploitable.
CODE_INVALID_REQUEST: Final[str] = "invalid_request"
# 413 — leve par la limite de taille du corps (`main.py`).
CODE_PAYLOAD_TOO_LARGE: Final[str] = "payload_too_large"
# 429 — emis par le limiteur de debit (`core/limitation_debit.py`), avec `Retry-After` et
# `details.retry_after_seconds`. Meme code et meme forme qu'ETIC Members.
CODE_RATE_LIMITED: Final[str] = "rate_limited"

# Metier
CODE_NOT_IMPLEMENTED: Final[str] = "not_implemented"  # 501 — stub §1.1
CODE_INVALID_DEAL_NAME: Final[str] = "invalid_deal_name"  # 400 — MET-14
CODE_STUDY_NUMBER_MISMATCH: Final[str] = "study_number_mismatch"  # 409 — MET-15
# 400 — §5.1.1 : propriété HubSpot `type_de_contrat` absente ou hors de CE / CC / BC.
CODE_INVALID_CONTRACT_TYPE: Final[str] = "invalid_contract_type"
# 409 — §5.1.1 : le type de contrat contredit la forme du nom, ou ne correspond plus à l'étude.
CODE_CONTRACT_TYPE_MISMATCH: Final[str] = "contract_type_mismatch"
# 409 — §5.1.1 : l'identifiant dérivé est déjà celui de l'étude d'une autre transaction.
CODE_STUDY_IDENTIFIER_TAKEN: Final[str] = "study_identifier_taken"
# 409 — §5.1.1 : la transaction est déjà rattachée à une étude.
CODE_STUDY_ALREADY_EXISTS: Final[str] = "study_already_exists"
# 400 — §5.1.1 : la convention cadre d'un bon de commande est introuvable ou ambiguë.
CODE_FRAMEWORK_AGREEMENT_UNRESOLVED: Final[str] = "framework_agreement_unresolved"
CODE_JSON_SCHEMA_INVALID: Final[str] = "json_schema_invalid"  # 422 — MET-07
CODE_INVALID_STATUS_TRANSITION: Final[str] = "invalid_status_transition"  # 409 — DATA-03
CODE_ACCOUNT_LINK_REQUIRED: Final[str] = "account_link_required"  # 401 — AUTH-05
# 409 — AUTH-06 : la liaison locale désigne un membre qu'ETIC Members ne connaît plus (404 sur
# `/authz/permissions`). Ni une panne (502) ni un défaut de droit (403) : une incohérence entre
# les deux systèmes, qu'un administrateur doit trancher.
CODE_ACCOUNT_LINK_STALE: Final[str] = "account_link_stale"
# 403 — AUTH-06 : le compte ETIC Members lié est désactivé. Distinct de `forbidden` pour que la
# carte affiche « compte désactivé » plutôt que « permission insuffisante ».
CODE_ACCOUNT_DISABLED: Final[str] = "account_disabled"
# 403 — AUTH-06 : le compte ETIC Members lié est celui d'un ancien membre (`alumni`).
CODE_ACCOUNT_ALUMNI: Final[str] = "account_alumni"
CODE_EXTERNAL_SERVICE_UNAVAILABLE: Final[str] = "external_service_unavailable"  # 502 — NFR-06


# --------------------------------------------------------------------------------------------
# Exception applicative
# --------------------------------------------------------------------------------------------


class AppError(Exception):
    """Erreur metier destinee a l'appelant HTTP.

    `code` est une chaine machine stable (anglais), `message` est destine a l'utilisateur (en
    francais), `details` porte le contexte structure que le front peut exploiter — jamais de
    donnee sensible : le contenu de `details` part tel quel dans la reponse.
    """

    #: Sa cause est deja au journal des erreurs (`IntegrationError.journalisee`) : le handler
    #: ne l'y remet pas, la ligne du conteneur reste.
    journalisee: bool = False
    #: Diagnostic de la cause, pour les journaux seulement — jamais dans la reponse : le
    #: `message` de l'`IntegrationError` traduite (`traduire_en_app_error`).
    diagnostic: str | None = None

    def __init__(
        self,
        code: str,
        message: str,
        http_status: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.details: dict[str, Any] = details or {}

    def __repr__(self) -> str:  # pragma: no cover - confort de debogage
        return f"AppError(code={self.code!r}, http_status={self.http_status})"


def deja_journalisee(erreur: AppError) -> AppError:
    """`erreur`, dont l'appelant vient d'inscrire l'incident au journal des erreurs avec son
    contexte : le handler ne l'y réinscrit pas (`journalisee`), sa ligne du conteneur reste."""
    erreur.journalisee = True
    return erreur


# --------------------------------------------------------------------------------------------
# Helpers de construction (`ARCHITECTURE.md` §3.3)
# --------------------------------------------------------------------------------------------


def unauthenticated(message: str = "Authentification requise.", **details: Any) -> AppError:
    """401 — aucune session valide (AUTH-01) ou signature HubSpot invalide (AUTH-03)."""
    return AppError(CODE_UNAUTHENTICATED, message, 401, details)


def forbidden(message: str = "Permission insuffisante.", **details: Any) -> AppError:
    """403 — identite connue, droit manquant (AUTH-02).

    L'appelant passe `required_permission=...` pour que le front sache quoi afficher.
    """
    return AppError(CODE_FORBIDDEN, message, 403, details)


def not_found(message: str = "Ressource introuvable.", **details: Any) -> AppError:
    """404 — la ressource n'existe pas, ou n'est pas visible de l'appelant."""
    return AppError(CODE_NOT_FOUND, message, 404, details)


def conflict(
    message: str = "Conflit avec l'état actuel de la ressource.", **details: Any
) -> AppError:
    """409 — violation d'unicite ou de coherence (MET-01, MET-15, DATA-03)."""
    return AppError(CODE_CONFLICT, message, 409, details)


def invalid_request(message: str = "Requête invalide.", **details: Any) -> AppError:
    """400 — requete recevable mais inexploitable (parametres incoherents entre eux)."""
    return AppError(CODE_INVALID_REQUEST, message, 400, details)


#: `details.errors[0].type` d'un champ `confirmation` exigé et absent : édition du JSON d'étude
#: (MET-17), régénération d'un document envoyé ou signé (GEN-06), confirmation des taux de
#: rétribution (GEN-08), suppression d'une étude qui référence des documents (paramètre de
#: requête). Chaîne machine stable, sur laquelle l'admin et la carte branchent leur
#: écran de confirmation. Déclarée **ici**, à côté de `champ_refuse()` qui la porte, et nulle
#: part ailleurs — même règle que les codes `CODE_*`, à ceci près que le code d'erreur reste
#: `validation_error` : c'est bien un champ de la requête qui est refusé, pas une famille
#: d'erreur.
TYPE_CONFIRMATION_REQUISE: Final[str] = "confirmation_requise"

#: `details.raison` du `409` d'une correction de phases que la transaction HubSpot contredit,
#: refusée sans rien écrire : celle de l'aperçu d'une analyse (PHA-06, écarts nommés dans
#: `details.ecarts`), et celle de la fenêtre de génération dont la répartition omet un
#: intervenant de la transaction relue (GEN-17, décision du 2026-10-21 ; écart
#: `repartition_a_saisir`). Sur ce refus de la fenêtre, l'admin et la carte relancent l'aperçu
#: de la génération, qui ajoute l'intervenant à l'éditeur, saisie gardée.
RAISON_CORRECTION_INCOHERENTE: Final[str] = "correction_incoherente"


def champ_refuse(
    champ: str,
    message: str,
    *,
    type_: str,
    emplacement: Literal["body", "query"] = "body",
    **details: Any,
) -> AppError:
    """422 sur un champ du corps (ou un paramètre de requête), refuse par une regle metier
    plutot que par le schema.

    Meme code et meme enveloppe (`details.errors[].loc/type/msg`) que le rejet d'une requete
    invalide par FastAPI : le front signale le champ fautif sans traitement particulier.
    """
    return AppError(
        CODE_VALIDATION_ERROR,
        message,
        422,
        {"errors": [{"loc": [emplacement, champ], "type": type_, "msg": message}], **details},
    )


@dataclass(frozen=True, slots=True)
class ErreurChamp:
    """Un champ refusé parmi plusieurs (`champs_refuses`) : `loc` sans l'emplacement."""

    loc: tuple[str, ...]
    message: str
    type_: str


def champs_refuses(
    message: str, erreurs: Sequence[ErreurChamp], *, emplacement: Literal["body", "query"] = "body"
) -> AppError:
    """422 portant **toutes** les erreurs, une par champ — le pendant de `champ_refuse` pour un
    formulaire refusé en bloc, dont l'écran place chaque erreur sur son champ.

    `loc` est un chemin (`("valeurs", "hubspot.association.client")`), préfixé de `emplacement`.
    """
    return AppError(
        CODE_VALIDATION_ERROR,
        message,
        422,
        {
            "errors": [
                {"loc": [emplacement, *erreur.loc], "type": erreur.type_, "msg": erreur.message}
                for erreur in erreurs
            ]
        },
    )


def not_implemented(
    message: str = "Fonctionnalité non disponible pour le moment.", **details: Any
) -> AppError:
    """501 — endpoint stub (`ARCHITECTURE.md` §1.1).

    Un stub repond 501, jamais 200 avec une donnee inventee : un stub ne ment pas sur son etat.
    """
    return AppError(CODE_NOT_IMPLEMENTED, message, 501, details)


def external_service_unavailable(message: str | None = None, **details: Any) -> AppError:
    """502 — traduction au bord d'une `IntegrationError` (NFR-06, `ARCHITECTURE.md` §6).

    `details["service"]` porte le nom du service externe ; son libelle accompagne le code dans
    `details["service_libelle"]` (`core/libelles.py`). Sans `message` de l'appelant, le message
    nomme ce service (« HubSpot ne répond pas ») : les écrans affichent toujours le message,
    qui peut dire aussi ce qui a été fait malgré la panne (« Ne renvoyez pas le document »).
    """
    service = details.get("service")
    libelle_service = None
    if isinstance(service, str):
        libelle_service = libelles.libelle(libelles.SERVICES_EXTERNES, service)
        details["service_libelle"] = libelle_service
    if message is None:
        message = (
            f"{libelle_service or 'Un service externe'} ne répond pas. "
            "Réessayez dans quelques instants."
        )
    return AppError(CODE_EXTERNAL_SERVICE_UNAVAILABLE, message, 502, details)


# --------------------------------------------------------------------------------------------
# Construction de la reponse
# --------------------------------------------------------------------------------------------


def enveloppe_erreur(
    code: str, message: str, details: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Corps JSON canonique d'une erreur. `details` est toujours present, eventuellement vide."""
    return {"error": {"code": code, "message": message, "details": details or {}}}


def reponse_erreur(
    code: str,
    message: str,
    http_status: int,
    details: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Reponse d'erreur prete a emettre.

    Publique car les middlewares ASGI purs (limite de taille du corps, limiteur de debit) sont
    **en dehors** de la pile de handlers d'exception de Starlette : ils doivent produire
    l'enveloppe eux-memes, et surement pas la reecrire a la main.
    """
    return JSONResponse(
        status_code=http_status,
        content=enveloppe_erreur(code, message, details),
        headers=headers,
    )


# Correspondance statut HTTP -> code metier, pour les `HTTPException` levees par Starlette et
# FastAPI eux-memes (corps illisible, 404 de routage, 405...) : elles doivent sortir dans la meme
# enveloppe que le reste, sinon le front a deux formats a gerer. L'application, elle, ne leve que
# des `AppError` : les statuts qu'elle seule produit (409, 501, 502...) n'ont rien a faire ici.
_CODES_PAR_STATUT: Final[dict[int, str]] = {
    400: CODE_INVALID_REQUEST,
    401: CODE_UNAUTHENTICATED,
    403: CODE_FORBIDDEN,
    404: CODE_NOT_FOUND,
    # Methode non servie par la route : une requete mal formee, pas une panne. L'en-tete `Allow`
    # de Starlette est conserve. Pas de code dedie : le statut suffit a distinguer le cas.
    405: CODE_INVALID_REQUEST,
    413: CODE_PAYLOAD_TOO_LARGE,
    422: CODE_VALIDATION_ERROR,
}

_MESSAGE_INTERNE: Final[str] = (
    "Une erreur interne est survenue. L'incident a été journalisé ; réessayez ultérieurement."
)


def _phrase_http(statut: int) -> str | None:
    """La phrase HTTP standard d'un statut (« Not Found »), `None` pour un statut inconnu."""
    try:
        return HTTPStatus(statut).phrase
    except ValueError:
        return None


def _assainir_erreurs_validation(erreurs: list[Any]) -> list[dict[str, Any]]:
    """Ne conserve que `loc`, `type` et `msg` des erreurs Pydantic.

    Les cles `input` et `ctx` sont **jetees** : elles contiennent la valeur saisie, qui peut
    porter des donnees personnelles (email d'un contact HubSpot) ou un secret (jeton colle dans
    le mauvais champ). Renvoyer au client ce qu'il a envoye n'apporte rien et le journaliser
    encore moins (NFR-05, NFR-08).
    """
    assainies: list[dict[str, Any]] = []
    for erreur in erreurs:
        if not isinstance(erreur, dict):  # pragma: no cover - defensif
            continue
        assainies.append(
            {
                # `loc` peut contenir des entiers (index de liste) : JSON-compatible tel quel.
                "loc": list(erreur.get("loc", ())),
                "type": str(erreur.get("type", "unknown")),
                "msg": str(erreur.get("msg", "")),
            }
        )
    return assainies


# Marqueur pose dans le `scope` ASGI quand l'incident a deja ete journalise par le filet interne,
# afin que le handler `Exception` de Starlette ne redouble pas la trace.
CLE_SCOPE_EXCEPTION_JOURNALISEE: Final[str] = "eticdocs.exception_journalisee"


def _journaliser_exception_non_geree(scope: Scope, exc: BaseException) -> None:
    """Ecrit la trace **cote serveur** — jamais dans la reponse (`ARCHITECTURE.md` §3.3)."""
    logger.error(
        "unhandled_exception",
        exc_info=exc,
        extra={
            "path": scope.get("path", ""),
            "method": scope.get("method", ""),
            "exception_type": type(exc).__name__,
        },
    )
    # Relayée ensuite jusqu'au serveur, qui la journalise à son tour (`uvicorn.error`) : le
    # journal des erreurs n'en garde que cette ligne-ci (`journalisee`, comme une
    # `IntegrationError`).
    with contextlib.suppress(AttributeError):
        exc.journalisee = True  # type: ignore[attr-defined]


class FiletExceptionsMiddleware:
    """Convertit toute exception non geree en 500 standard, **depuis l'interieur** de la pile.

    Pourquoi ce filet en plus du handler `Exception` : Starlette installe son
    `ServerErrorMiddleware` tout en dehors de la pile utilisateur. Une reponse 500 produite
    la-bas ne traverse ni CORS, ni le middleware de correlation, ni les en-tetes de securite. Le
    navigateur du front admin voit alors une erreur reseau opaque au lieu du message de l'API
    (l'etat degrade lisible exige par NFR-06), et l'incident est journalise sans son
    `correlation_id` (NFR-08) — precisement le log qu'on veut pouvoir retrouver.

    L'exception est **relayee** apres emission de la reponse : le serveur et `TestClient`
    continuent de la voir, seule la trace n'est pas ecrite deux fois (marqueur de scope).
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        reponse_demarree = False

        async def send_marque(message: Message) -> None:
            nonlocal reponse_demarree
            if message["type"] == "http.response.start":
                reponse_demarree = True
            await send(message)

        try:
            await self.app(scope, receive, send_marque)
        except Exception as exc:
            _journaliser_exception_non_geree(scope, exc)
            scope[CLE_SCOPE_EXCEPTION_JOURNALISEE] = True
            # Si les en-tetes sont deja partis, plus rien ne peut etre emis proprement :
            # on laisse le serveur couper la connexion plutot que d'ecrire un corps incoherent.
            if not reponse_demarree:
                reponse = reponse_erreur(CODE_INTERNAL_ERROR, _MESSAGE_INTERNE, 500)
                await reponse(scope, receive, send)
            raise


# --------------------------------------------------------------------------------------------
# Installation des handlers
# --------------------------------------------------------------------------------------------


def register_exception_handlers(app: FastAPI) -> None:
    """Installe les quatre handlers de `ARCHITECTURE.md` §3.3 sur l'application.

    `main.py` en pose deux autres, pour `IntegrationError` et `DebitDepasseError` : `core` ne
    depend pas de `integrations`, et `core/limitation_debit.py` importe ce module — l'importer
    ici ferait un cycle d'import.
    """

    @app.exception_handler(AppError)
    async def _handler_app_error(request: Request, exc: AppError) -> JSONResponse:
        # Les erreurs serveur (5xx) sont anormales meme quand elles sont « attendues » :
        # un service externe indisponible doit se voir dans les journaux (NFR-06).
        niveau = logging.ERROR if exc.http_status >= 500 else logging.INFO
        contexte: dict[str, Any] = {
            "code": exc.code,
            "http_status": exc.http_status,
            "path": request.url.path,
            "method": request.method,
            HORS_JOURNAL_ERREURS: exc.journalisee,
        }
        if niveau == logging.ERROR:
            # Seule trace au journal des erreurs d'un échec de service externe qui remonte
            # jusqu'ici (le client ne l'y inscrit pas) : son service, sa cause, son diagnostic.
            # `code` porte la cause (`not_found`, `rate_limited`…) : deux causes, deux erreurs.
            contexte.update(
                code=exc.details.get("raison") or exc.code,
                code_api=exc.code,
                service=exc.details.get("service"),
                detail=exc.diagnostic,
            )
        logger.log(niveau, "app_error", extra=contexte)
        return reponse_erreur(exc.code, exc.message, exc.http_status, exc.details)

    @app.exception_handler(RequestValidationError)
    async def _handler_validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = {"errors": _assainir_erreurs_validation(exc.errors())}
        logger.info(
            "validation_error",
            extra={
                "path": request.url.path,
                "method": request.method,
                # Uniquement les emplacements fautifs, jamais les valeurs.
                "champs": [".".join(str(part) for part in e["loc"]) for e in details["errors"]],
            },
        )
        return reponse_erreur(
            CODE_VALIDATION_ERROR,
            "Les données envoyées sont invalides.",
            422,
            details,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _handler_http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _CODES_PAR_STATUT.get(exc.status_code, CODE_INTERNAL_ERROR)
        # `detail` n'est repris que s'il s'agit d'une chaine : les details structures de
        # bibliotheques tierces peuvent contenir des internes qu'on ne veut pas exposer.
        message = exc.detail if isinstance(exc.detail, str) and exc.detail else "Requête refusée."
        # Sans `detail`, Starlette met la phrase HTTP anglaise (« Not Found ») : les écrans
        # affichent le message tel quel, il doit donc être rédigé.
        if message == _phrase_http(exc.status_code):
            message = (
                "La ressource demandée n'existe pas, ou plus, dans ETIC Docs."
                if exc.status_code == 404
                else "Requête refusée."
            )
        if exc.status_code >= 500:
            message = _MESSAGE_INTERNE
            logger.error(
                "http_exception_5xx",
                extra={"http_status": exc.status_code, "path": request.url.path},
            )
        return reponse_erreur(
            code,
            message,
            exc.status_code,
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(Exception)
    async def _handler_filet(request: Request, exc: Exception) -> JSONResponse:
        # Dernier recours : attrape ce qui echappe meme aux middlewares (une exception levee
        # par `SessionMiddleware` lui-meme, par exemple). Le cas courant est deja traite plus tot
        # par `FiletExceptionsMiddleware`, d'ou le marqueur qui evite une trace en double.
        #
        # La reponse reste un `internal_error` nu : exposer le type ou le message d'une exception
        # non prevue revient a publier des internes (SQL, chemins, noms de colonnes).
        if not request.scope.get(CLE_SCOPE_EXCEPTION_JOURNALISEE):
            _journaliser_exception_non_geree(request.scope, exc)
        return reponse_erreur(CODE_INTERNAL_ERROR, _MESSAGE_INTERNE, 500)

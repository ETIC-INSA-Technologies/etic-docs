"""Fabrique de l'application FastAPI — contrat `ARCHITECTURE.md` §7.

`create_app()` assemble le socle : configuration verifiee au demarrage (NFR-02), logs structures
(NFR-08), handlers d'erreur uniformes, middlewares de securite, et le routeur `api_v1` qui porte
tous les endpoints metier. Sonde de vivacite (DEP-01) : `/api/health`, seul chemin, lu par la
supervision comme par la sonde Docker.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Final

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.v1 import api_v1
from app.auth.reponses_carte import ReponseRejouee, RetenueReponsesCarteMiddleware
from app.auth.sso import construire_auth
from app.core.chronometrage import ChronometrageCarteMiddleware
from app.core.config import check_startup_configuration, get_settings
from app.core.errors import (
    CODE_PAYLOAD_TOO_LARGE,
    AppError,
    FiletExceptionsMiddleware,
    register_exception_handlers,
    reponse_erreur,
)
from app.core.limitation_debit import (
    DebitDepasseError,
    LimitationDebitMiddleware,
    reponse_debit_depasse,
)
from app.core.logging import HORS_JOURNAL_ERREURS, CorrelationIdMiddleware, configure_logging
from app.integrations.base import (
    IntegrationError,
    fermer_clients_partages,
    traduire_en_app_error,
)
from app.integrations.ia.base import TAILLE_MAX_PDF_OCTETS
from app.schemas.common import HealthOut
from app.services import (
    analyse_phasage,
    correspondance_hubspot,
    journal_erreurs,
    notifications_slack,
)
from app.services.signature import suivi as suivi_signature

logger = logging.getLogger(__name__)

# Version du contrat d'API. Ecrite ici et non lue depuis les metadonnees du paquet installe :
# la suite de tests et l'export OpenAPI tournent depuis l'arbre source, sans installation.
# A garder alignee avec `[project].version` de `pyproject.toml`.
VERSION_API: Final[str] = "0.1.0"

# Plafonds de taille du corps de requete (413). Le cas general est du JSON d'administration
# (JSON d'etude, parametres, balises) : quelques Ko, 1 Mo laisse deux ordres de grandeur de marge.
# Seules les routes qui recoivent un fichier recoivent davantage, chacune a la mesure du fichier
# qu'elle admet. Un plafond genereux partout ne serait pas un plafond : n'importe quelle route
# JSON accepterait alors 25 Mo a parser en memoire.
TAILLE_MAX_CORPS_OCTETS: Final[int] = 1024 * 1024
#: Import manuel de documents (ADM-02) : les PDF de conventions et de factures d'ETIC restent
#: tres en deca de 25 Mo.
TAILLE_MAX_IMPORT_OCTETS: Final[int] = 25 * 1024 * 1024
#: Marge du corps multipart au-dela du fichier : bornes, en-tetes de parties, champs du
#: formulaire. Quelques Ko en pratique ; 1 Mo ne laisse aucun doute.
MARGE_MULTIPART_OCTETS: Final[int] = 1024 * 1024
#: Routes `(methode, chemin)` qui recoivent un fichier, et la taille du **fichier** admis. Le
#: corps est plafonne a cette taille plus `MARGE_MULTIPART_OCTETS` ; le message, lui, annonce
#: celle du fichier. Chemin exact : `redirect_slashes` renvoie la variante avec slash final sur
#: celle-ci, sans en lire le corps.
# Le depot d'un phasage technique (PHA-01) est plafonne a 20 Mo par le service : son corps l'est
# a la meme mesure, et non au plafond d'import — la route anonyme de la page de depot n'a pas a
# offrir 5 Mo de plus a un inconnu. Les deux routes de depot ont un chemin **statique**,
# l'etude voyageant dans le formulaire (ou dans le jeton) : un chemin parametre ne serait
# jamais reconnu ici et retomberait au plafond du JSON.
ROUTES_IMPORT: Final[dict[tuple[str, str], int]] = {
    ("POST", "/api/v1/documents"): TAILLE_MAX_IMPORT_OCTETS,
    ("POST", "/api/v1/phasage"): TAILLE_MAX_PDF_OCTETS,
    ("POST", "/api/v1/phasage/depot"): TAILLE_MAX_PDF_OCTETS,
}

# HSTS : le Traefik de Dokploy redirige HTTP -> HTTPS mais n'envoie pas cet en-tete (constate en
# production). Pose sans condition : un navigateur l'ignore sur une reponse HTTP, donc sans effet
# en developpement local.
EN_TETE_HSTS: Final[str] = "max-age=31536000; includeSubDomains"

_CHEMINS_DOCUMENTATION: Final[tuple[str, ...]] = ("/docs", "/redoc", "/openapi.json")

DESCRIPTION_API: Final[str] = """
Backend d'**ETIC Docs** — centralisation des documents d'etudes de la Junior-Entreprise ETIC.

- Authentification admin : SSO ETIC Members, session cookie (`AUTH-01`).
- Requetes de la carte HubSpot : signature v3 verifiee avant tout traitement (`AUTH-03`).
- Toute erreur suit l'enveloppe `{"error": {"code", "message", "details"}}` ; le code est une
  chaine machine stable sur laquelle le front branche sa logique.
""".strip()


class LimiteTailleCorpsMiddleware:
    """Refuse les corps de requete au-dela du plafond de la route (413).

    `TAILLE_MAX_CORPS_OCTETS` partout ; sur les `ROUTES_IMPORT`, la taille du fichier admis
    plus la marge du multipart.

    Deux niveaux :

    1. `Content-Length` annonce trop grand -> refus immediat, sans lire un octet ;
    2. corps effectivement trop long (`Transfer-Encoding: chunked`, ou en-tete menteur) ->
       `AppError` levee depuis le `receive` enveloppe. Elle remonte a travers l'ExceptionMiddleware
       de Starlette (le corps est lu **dans** le endpoint) et ressort dans l'enveloppe standard.

    Limite connue et assumee : si un endpoint ne lit jamais le corps, seul le controle (1)
    s'applique. C'est sans consequence, puisque rien n'est alors mis en memoire.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        route = (scope.get("method", ""), scope.get("path", ""))
        taille_fichier = ROUTES_IMPORT.get(route)
        if taille_fichier is None:
            taille_max, taille_annoncee = TAILLE_MAX_CORPS_OCTETS, TAILLE_MAX_CORPS_OCTETS
        else:
            taille_max, taille_annoncee = taille_fichier + MARGE_MULTIPART_OCTETS, taille_fichier

        annoncee = Headers(scope=scope).get("content-length")
        if annoncee is not None and annoncee.isdigit() and int(annoncee) > taille_max:
            reponse = reponse_erreur(
                CODE_PAYLOAD_TOO_LARGE,
                self._message(taille_annoncee),
                413,
                {"taille_max_octets": taille_annoncee},
            )
            await reponse(scope, receive, send)
            return

        recu = 0

        async def receive_limite() -> Message:
            nonlocal recu
            message = await receive()
            if message["type"] == "http.request":
                recu += len(message.get("body", b""))
                if recu > taille_max:
                    raise AppError(
                        CODE_PAYLOAD_TOO_LARGE,
                        self._message(taille_annoncee),
                        413,
                        {"taille_max_octets": taille_annoncee},
                    )
            return message

        await self.app(scope, receive_limite, send)

    @staticmethod
    def _message(taille_max: int) -> str:
        return (
            "Les données envoyées dépassent la taille maximale autorisée "
            f"({taille_max // (1024 * 1024)} Mo)."
        )


class EntetesSecuriteMiddleware:
    """Ajoute les en-tetes de securite a chaque reponse (`ARCHITECTURE.md` §7)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # `/docs` et `/redoc` chargent Swagger UI depuis un CDN : une CSP `default-src 'none'`
        # y afficherait une page blanche. Ces routes n'existent pas en production (§7), donc
        # l'exception ne reduit la surface d'aucun environnement expose.
        avec_csp = scope.get("path", "") not in _CHEMINS_DOCUMENTATION

        async def send_avec_entetes(message: Message) -> None:
            if message["type"] == "http.response.start":
                entetes = MutableHeaders(scope=message)
                entetes.setdefault("Strict-Transport-Security", EN_TETE_HSTS)
                entetes.setdefault("X-Content-Type-Options", "nosniff")
                entetes.setdefault("X-Frame-Options", "DENY")
                entetes.setdefault("Referrer-Policy", "no-referrer")
                if avec_csp:
                    # API JSON : elle ne doit charger, embarquer ni etre embarquee dans rien.
                    entetes.setdefault(
                        "Content-Security-Policy",
                        "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
                    )
            await send(message)

        await self.app(scope, receive, send_avec_entetes)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Cycle de vie : reprises au demarrage, taches de fond, fermeture des clients sortants."""
    # Journaux configures et configuration verifiee par `create_app()`, que `--factory` appelle
    # avant.
    settings = get_settings()

    # ADM-07 : les avertissements et erreurs vont aussi en base, des le demarrage, pour l'admin.
    journal_erreurs.demarrer()

    try:
        logger.info(
            "demarrage",
            extra={
                "app_env": settings.APP_ENV,
                "auth_mode": settings.AUTH_MODE,
                "version": VERSION_API,
                "docs_actives": not settings.est_production,
            },
        )
        # PHA-03 : une analyse de phasage `en_cours` designe une tache de fond d'un processus qui
        # n'existe plus. Elle passe a `echouee`, relancable, plutot que de bloquer son etude
        # derriere une analyse que personne n'achevera (NFR-06).
        interrompues = await run_in_threadpool(analyse_phasage.echouer_les_analyses_interrompues)
        if interrompues:
            logger.error(
                "analyses interrompues par un redemarrage",
                extra={"nombre": interrompues},
            )
        # Noms propres au portail HubSpot (`hubspot.*`) : relus en base et mis en vigueur avant
        # la première requête — le client HubSpot les lit sans session.
        await run_in_threadpool(correspondance_hubspot.charger_au_demarrage)
        # SIG-05 : balayage de secours des dossiers de signature ouverts, qui rattrape un rappel
        # perdu. Aucun quand la signature est desactivee, ni dans la suite de tests (periode
        # nulle).
        balayage = suivi_signature.demarrer_balayage()
    except BaseException:
        # Un demarrage qui echoue est l'incident a ne pas perdre : journalise ici, et ecrit
        # avec ce qui le precede avant que le processus meure (uvicorn le journalise trop tard).
        logger.exception("demarrage en echec")
        journal_erreurs.arreter()
        raise

    try:
        yield
    finally:
        if balayage is not None:
            balayage.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await balayage
        # Pools de connexions sortants : annuaire (`integrations/base.py::client_http_partage`)
        # et SSO d'ETIC Members (`etic_auth`).
        await fermer_clients_partages()
        await app.state.auth.fermer()
        logger.info("arret")
        # Dernier : ce que l'arret a journalise est encore ecrit (bloquant, quelques secondes au
        # plus — le processus se termine, plus rien n'attend la boucle).
        journal_erreurs.arreter()


def create_app() -> FastAPI:
    """Construit l'application ETIC Docs.

    La configuration est verifiee **d'abord** (`check_startup_configuration`, NFR-02) : la
    session de l'admin (`auth/sso.py`) a besoin de ses secrets des la construction, et une
    application qui repond « healthy » avec des sessions forgeables ou sans secret HubSpot est
    le pire mode de panne. L'export OpenAPI (`scripts/export_openapi.py`) pose donc des valeurs
    factices avant d'appeler cette fabrique.
    """
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    check_startup_configuration(settings)
    auth = construire_auth(settings)

    # `/docs`, `/redoc` et `/openapi.json` sont desactives en production (§7). Le contrat d'API
    # reste disponible hors ligne via `scripts/export_openapi.py`.
    docs_actives = not settings.est_production

    app = FastAPI(
        title="ETIC Docs — API",
        description=DESCRIPTION_API,
        version=VERSION_API,
        lifespan=lifespan,
        docs_url="/docs" if docs_actives else None,
        redoc_url="/redoc" if docs_actives else None,
        openapi_url="/openapi.json" if docs_actives else None,
        # Explicite : `/api/v1/etudes/` est redirige vers `/api/v1/etudes`. Les routeurs
        # declarent donc leurs chemins **sans** slash final, uniformement.
        redirect_slashes=True,
    )

    register_exception_handlers(app)
    # Alertes Slack des refus d'accès (INT-13) : un abonnement explicite, pas un effet d'import.
    notifications_slack.abonner()

    @app.exception_handler(DebitDepasseError)
    async def _handler_debit(_: Request, exc: DebitDepasseError) -> JSONResponse:
        """Global de la carte depasse apres signature : meme 429 que le middleware."""
        return reponse_debit_depasse(exc.chemin, exc.attente)

    @app.exception_handler(ReponseRejouee)
    async def _handler_reponse_rejouee(_: Request, exc: ReponseRejouee) -> Response:
        """Rejeu par HubSpot d'une action de la carte en échec : la réponse d'origine."""
        retenue = exc.reponse
        return Response(retenue.corps, retenue.statut, media_type=retenue.type_contenu)

    @app.exception_handler(IntegrationError)
    async def _handler_integration(_: Request, exc: IntegrationError) -> JSONResponse:
        """Filet NFR-06 : une defaillance de tiers sort en `502`, jamais en `500`.

        La traduction est faite au bord par les services qui savent quoi en dire (`liaison.py`
        sait nommer ETIC Members). Ce handler couvre le reste : tout appel sortant ajoute plus
        tard est `502` par defaut, sans que personne ait a y penser. Enregistre ici et non dans
        `core/errors.py` parce que `core` ne depend pas de `integrations` (`ARCHITECTURE.md` §2).
        """
        erreur = traduire_en_app_error(exc)
        logger.log(
            # Un refus rédigé par le client (`exc.refus`) : un réglage à corriger, pas une panne.
            logging.WARNING if exc.refus is not None else logging.ERROR,
            "integration_error_non_traduite",
            extra={
                "service": exc.service,
                "code": exc.code,
                "http_status": erreur.http_status,
                # `message` est une cle reservee de `LogRecord` : le diagnostic part sous `detail`.
                "detail": exc.message,
                "motif_amont": exc.motif,
                HORS_JOURNAL_ERREURS: exc.journalisee,
            },
        )
        return reponse_erreur(erreur.code, erreur.message, erreur.http_status, erreur.details)

    # Middlewares — `add_middleware` empile en tete : le DERNIER ajoute est le PLUS EXTERNE.
    # L'ordre ci-dessous produit donc, de l'exterieur vers l'interieur (§7) :
    #   en-tetes de securite > CORS > correlation > chronometrage de la carte > session >
    #   controle d'origine > limiteur de debit > limite de taille > filet > routeur.
    #
    # La limite de taille est la plus interne des cinq de §7 a dessein : la reponse 413 traverse
    # ainsi CORS et recoit ses en-tetes, sans quoi le navigateur afficherait une erreur reseau
    # opaque au lieu du message de l'API (NFR-06).
    #
    # `FiletExceptionsMiddleware` est ajoute avant tous les autres, donc plus profond qu'eux : il
    # garantit qu'une reponse 500 remonte a travers CORS, correlation et en-tetes de securite
    # (voir sa docstring). Il ne modifie pas l'ordre relatif impose par §7.
    app.add_middleware(FiletExceptionsMiddleware)
    # Autour du filet, pour voir aussi son 500 : la réponse en échec d'une action de la carte,
    # rendue telle quelle quand HubSpot rejoue la requête (`auth/reponses_carte.py`).
    app.add_middleware(RetenueReponsesCarteMiddleware)
    app.add_middleware(LimiteTailleCorpsMiddleware)
    # Limiteur de debit (`core/limitation_debit.py`) : juste a l'interieur de la correlation, pour
    # que le 429 porte son `X-Request-ID` et traverse CORS comme le 413 ci-dessus.
    app.add_middleware(LimitationDebitMiddleware)
    # Session de l'admin (`auth/sso.py`, `etic_auth`) : le controle d'origine des ecritures par
    # cookie (anti-CSRF), puis le cookie de session qui l'enveloppe ; les routes
    # `/api/v1/auth/{login,callback,me,preferences,logout}` et le gestionnaire de ses erreurs.
    # Juste a l'interieur de la correlation : le 403 d'origine porte un `X-Request-ID` et
    # traverse CORS.
    app.state.auth = auth
    auth.installer(app)
    # Chronométrage de la carte (`core/chronometrage.py`) : juste à l'intérieur de la
    # corrélation, pour que son relevé porte l'identifiant de la requête et couvre tout le reste.
    app.add_middleware(ChronometrageCarteMiddleware, seuil_lent_ms=settings.CARTE_SEUIL_LENT_MS)
    app.add_middleware(CorrelationIdMiddleware)
    app.add_middleware(
        CORSMiddleware,
        # Liste explicite, jamais `*` : le cookie de session part avec les requetes autorisees.
        allow_origins=settings.origines_cors,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Accept", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
        max_age=600,
    )
    app.add_middleware(EntetesSecuriteMiddleware)

    # Sous le seul prefixe route vers l'API (EXPLOITATION.md §1) : un seul chemin, que la
    # supervision et la sonde du `Dockerfile` lisent tous deux.
    @app.get(
        "/api/health",
        tags=["sante"],
        summary="Sonde de vivacite",
        response_model=HealthOut,
    )
    def health() -> HealthOut:
        """Repond tant que le processus est vivant (DEP-01).

        Volontairement **sans acces base ni service externe** : une sonde qui echoue parce que
        Postgres redemarre ferait boucler le conteneur au moment precis ou il faut qu'il tienne.
        L'etat des dependances se lit dans les journaux et les erreurs 502 (NFR-06).

        Route publique : ni environnement ni version dans la reponse. Corps compact
        `{"status":"ok"}` : la supervision attend ce mot-cle tel quel (`EXPLOITATION.md` §1).
        """
        return HealthOut(status="ok")

    # Tous les endpoints metier sous `/api/v1` (§7). `api_v1` porte deja son prefixe et
    # l'enveloppe d'erreur de l'OpenAPI (`app/api/v1/__init__.py`).
    app.include_router(api_v1)

    return app

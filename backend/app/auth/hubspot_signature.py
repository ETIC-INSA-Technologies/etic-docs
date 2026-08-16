"""Requêtes signées de la carte HubSpot (AUTH-03, NFR-01).

Toute requête issue de la carte (`hubspot.fetch()` → `/api/v1/carte/*`) est signée par
HubSpot. La vérification a lieu **avant tout traitement métier** et n'a **aucun mode de
contournement** : `AUTH_MODE=mock` ne la désactive pas, ni en développement ni ailleurs
(NFR-01). Une signature absente, altérée, calculée avec un autre secret ou accompagnée d'un
horodatage hors tolérance donne un `401` et rien d'autre.

Ce module est également le **point d'extraction unique** de l'identité HubSpot
(`extraire_identite_hubspot`) — voir le `TODO(Lot 1 — AUTH-03)` plus bas.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import time
from dataclasses import dataclass
from typing import Any, Final

from starlette.requests import Request

from app.core.config import get_settings
from app.core.errors import unauthenticated

logger = logging.getLogger(__name__)

#: En-têtes de la signature v3 HubSpot (comparaison d'en-tête insensible à la casse).
EN_TETE_SIGNATURE_V3: Final = "X-HubSpot-Signature-v3"
EN_TETE_HORODATAGE: Final = "X-HubSpot-Request-Timestamp"

#: Fenêtre anti-rejeu (5 minutes), en secondes.
TOLERANCE_SECONDES: Final = 300


# --------------------------------------------------------------------------------------
# Vérification de la signature
# --------------------------------------------------------------------------------------


def verifier_signature_v3(
    *,
    methode: str,
    uri: str,
    corps: bytes,
    signature: str,
    horodatage: str,
    secret: str,
    tolerance_secondes: int = TOLERANCE_SECONDES,
) -> None:
    """Signature v3 HubSpot : `base64(HMAC-SHA256(secret, methode + uri + corps + horodatage))`.

    Comparaison en **temps constant** (`hmac.compare_digest`). Rejette un horodatage hors
    tolérance (rejeu). Lève `AppError('unauthenticated', 401)` — **avant tout traitement
    métier** (AUTH-03 / NFR-01).

    `horodatage` est l'en-tête `X-HubSpot-Request-Timestamp`, exprimé en **millisecondes**
    depuis l'epoch. Une unité mal interprétée ne peut qu'écarter la requête (un horodatage en
    secondes lu comme des millisecondes paraît vieux de plusieurs décennies) : la fonction
    échoue toujours du côté fermé.
    """
    if not signature or not horodatage:
        raise unauthenticated(
            "Requête HubSpot non signée.",
            raison="signature_absente",
        )

    try:
        horodatage_ms = int(str(horodatage).strip())
    except (TypeError, ValueError):
        raise unauthenticated(
            "Horodatage de signature HubSpot illisible.",
            raison="horodatage_invalide",
        ) from None

    ecart_ms = abs(int(time.time() * 1000) - horodatage_ms)
    if ecart_ms > tolerance_secondes * 1000:
        # Écart symétrique : un horodatage « dans le futur » est tout aussi suspect qu'un
        # horodatage périmé, et la tolérance de 5 min absorbe la dérive d'horloge normale.
        raise unauthenticated(
            "Requête HubSpot expirée.",
            raison="horodatage_hors_tolerance",
        )

    base = (
        methode.upper().encode("utf-8")
        + uri.encode("utf-8")
        + corps
        + str(horodatage).encode("utf-8")
    )
    attendue = base64.b64encode(
        hmac.new(secret.encode("utf-8"), base, hashlib.sha256).digest()
    ).decode("ascii")

    if not hmac.compare_digest(attendue, signature):
        raise unauthenticated(
            "Signature HubSpot invalide.",
            raison="signature_invalide",
        )


def uri_signee(request: Request) -> str:
    """URL absolue telle que HubSpot l'a signée (schéma, hôte, chemin, query string).

    Derrière le reverse proxy du VPS (`ARCHITECTURE.md` §12), l'application voit `http` et
    l'hôte interne : la reconstruction honore `X-Forwarded-Proto` / `X-Forwarded-Host`. Ces
    en-têtes ne sont pas couverts par la signature, mais les falsifier ne peut que **faire
    échouer** la vérification — jamais la faire réussir.
    """
    protocole = _premier(request.headers.get("x-forwarded-proto")) or request.url.scheme
    hote = (
        _premier(request.headers.get("x-forwarded-host"))
        or request.headers.get("host")
        or request.url.netloc
    )
    chemin = request.url.path
    if request.url.query:
        chemin = f"{chemin}?{request.url.query}"
    return f"{protocole}://{hote}{chemin}"


def _premier(valeur: str | None) -> str:
    """Première valeur d'un en-tête potentiellement multi-valué (`a, b`)."""
    if not valeur:
        return ""
    return valeur.split(",")[0].strip()


async def verifier_requete_carte(
    request: Request,
    *,
    secret: str | None = None,
    tolerance_secondes: int = TOLERANCE_SECONDES,
) -> bytes:
    """Vérifie la signature de la requête courante et retourne son corps brut.

    Le corps est lu **une seule fois** ici et rendu à l'appelant : le relire ailleurs le
    verrait vide, et le re-sérialiser changerait les octets signés.
    """
    secret_effectif = secret if secret is not None else get_settings().HUBSPOT_APP_SECRET
    if not secret_effectif:
        # Cas normalement impossible : `check_startup_configuration` refuse le démarrage
        # (NFR-02). On échoue bruyamment plutôt que d'accepter une requête non vérifiée.
        raise RuntimeError(
            "HUBSPOT_APP_SECRET absent : la vérification de signature HubSpot est "
            "obligatoire (AUTH-03, NFR-01)."
        )

    corps = await request.body()
    verifier_signature_v3(
        methode=request.method,
        uri=uri_signee(request),
        corps=corps,
        signature=request.headers.get(EN_TETE_SIGNATURE_V3, ""),
        horodatage=request.headers.get(EN_TETE_HORODATAGE, ""),
        secret=secret_effectif,
        tolerance_secondes=tolerance_secondes,
    )
    return corps


def requete_signee_hubspot(request: Request) -> bool:
    """Vrai si la requête se présente comme une requête signée de la carte.

    Sert uniquement à **aiguiller** vers le chemin carte (`auth.deps.resoudre_principal`) :
    la présence de l'en-tête ne prouve rien, la signature est vérifiée juste après.
    """
    return EN_TETE_SIGNATURE_V3.lower() in request.headers


# --------------------------------------------------------------------------------------
# Identité HubSpot — point d'extraction unique
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class IdentiteHubSpot:
    """Identité portée par une requête signée de la carte."""

    hubspot_user_id: str
    portal_id: str | None = None
    #: E-mail HubSpot de l'utilisateur, utilisé **transitoirement** pour le rapprochement
    #: automatique (AUTH-04) et **jamais persisté** (NFR-05).
    email: str | None = None


#: Noms des paramètres portant l'identité, dans la query string ou le corps JSON.
PARAM_USER_ID: Final = "hubspot_user_id"
PARAM_PORTAL_ID: Final = "hubspot_portal_id"
PARAM_EMAIL: Final = "hubspot_user_email"


def extraire_identite_hubspot(request: Request, *, corps: bytes | None = None) -> IdentiteHubSpot:
    """Extrait `hubspot_user_id` / `portalId` d'une requête signée — **point unique**.

    TODO(Lot 1 — AUTH-03) : **emplacement à confirmer contre la documentation HubSpot en
    début de projet.** L'emplacement exact de l'identité dans une requête `hubspot.fetch()`
    n'est établi par aucune source fiable du dossier ; il n'est donc **pas deviné** ailleurs
    dans le code. Toute la résolution d'identité de la carte passe par cette fonction, afin
    que la confirmation se fasse en **un seul endroit** (`ARCHITECTURE.md` §5.2).

    Lecture retenue en attendant confirmation, et **règle qui la contraint** : l'identité
    n'est lue que de sources **couvertes par la signature v3** — la query string (incluse
    dans l'URI signée) puis le corps JSON (inclus tel quel dans la chaîne signée). Les
    **en-têtes ne sont jamais lus** : à l'exception de l'horodatage, ils ne sont pas couverts
    par la signature et seraient donc falsifiables.

    Aucun repli permissif : identité absente ou illisible ⇒ `401`. Jamais d'anonyme, jamais
    de valeur par défaut.
    """
    valeurs = _valeurs_couvertes(request, corps)

    identifiant = _texte(valeurs.get(PARAM_USER_ID))
    if not identifiant:
        logger.warning(
            "requête de carte signée sans identité HubSpot exploitable",
            extra={"service": "hubspot", "chemin": request.url.path},
        )
        raise unauthenticated(
            "Identité HubSpot absente de la requête signée.",
            raison="identite_hubspot_absente",
        )

    return IdentiteHubSpot(
        hubspot_user_id=identifiant,
        portal_id=_texte(valeurs.get(PARAM_PORTAL_ID)) or None,
        email=_texte(valeurs.get(PARAM_EMAIL)) or None,
    )


def _valeurs_couvertes(request: Request, corps: bytes | None) -> dict[str, Any]:
    """Agrège les sources couvertes par la signature : query string, puis corps JSON."""
    valeurs: dict[str, Any] = dict(request.query_params)
    if corps:
        try:
            charge = json.loads(corps)
        except (ValueError, UnicodeDecodeError):
            charge = None
        if isinstance(charge, dict):
            for cle, valeur in charge.items():
                valeurs.setdefault(cle, valeur)
    return valeurs


def _texte(valeur: Any) -> str:
    if valeur is None or isinstance(valeur, (dict, list, bool)):
        return ""
    return str(valeur).strip()

"""Requêtes signées de la carte HubSpot (AUTH-03, NFR-01).

Toute requête issue de la carte (`hubspot.fetch()` → `/api/v1/carte/*`) est signée par
HubSpot. La vérification a lieu **avant tout traitement métier** et n'a **aucun mode de
contournement** : `AUTH_MODE=mock` ne la désactive pas, ni en développement ni ailleurs
(NFR-01). Une signature absente, altérée, calculée avec un autre secret ou accompagnée d'un
horodatage hors tolérance donne un `401` et rien d'autre.

Ce module est également le **point d'extraction unique** de l'identité HubSpot
(`extraire_identite_hubspot`) : elle n'est lue que des paramètres que **HubSpot lui-même**
ajoute à la query string, seule source à la fois couverte par la signature et non choisie par
l'extension.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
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
#:
#: **Pas de nonce, et c'est un choix réévalué** : rejouer une requête signée dans cette fenêtre
#: est possible. Ce que cela permet, concrètement : rejouer une lecture (sans effet), ou rejouer
#: « Rafraîchir la synchro », qui **réécrit les mêmes données** depuis HubSpot — l'opération est
#: idempotente, elle ne crée rien et ne consomme rien. Le rejeu n'ouvre donc aucun abus que la
#: requête d'origine n'autorisait déjà. Un registre de nonces coûterait un stockage partagé entre
#: workers ; il deviendra nécessaire le jour où la carte portera une action **non idempotente**
#: (envoi en signature, génération de document — Lot 2).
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


#: Caractères que HubSpot **décode** dans l'URI avant de la signer (documentation éditeur
#: « Validating requests », signature v3) — ceux-là et aucun autre : `%20`, `%25` ou `%2B`
#: restent encodés. Clés en majuscules, l'encodage reçu étant comparé après `.upper()`.
_DECODAGE_URI_SIGNEE: Final[dict[str, str]] = {
    "%3A": ":",
    "%2F": "/",
    "%3F": "?",
    "%40": "@",
    "%21": "!",
    "%24": "$",
    "%27": "'",
    "%28": "(",
    "%29": ")",
    "%2A": "*",
    "%2C": ",",
    "%3B": ";",
}
_MOTIF_ENCODAGE: Final = re.compile(r"%[0-9A-Fa-f]{2}")


def decoder_comme_hubspot(texte: str) -> str:
    """Décode dans `texte` les seuls caractères que HubSpot décode avant de signer.

    **Une seule passe** : un `%2540` reste `%2540` (le `%25` n'est pas décodé, et le résultat
    d'un remplacement n'est jamais relu). Insensible à la casse : `%2f` vaut `%2F`.
    """
    return _MOTIF_ENCODAGE.sub(
        lambda m: _DECODAGE_URI_SIGNEE.get(m.group(0).upper(), m.group(0)), texte
    )


def uri_signee(request: Request) -> str:
    """URL absolue telle que HubSpot l'a signée (schéma, hôte, chemin, query string).

    HubSpot signe l'URI **après décodage** de `%3A %2F %3F %40 %21 %24 %27 %28 %29 %2A %2C
    %3B` : la query string reçue — que `hubspot.fetch()` enrichit toujours de
    `userEmail=…%40…` — est donc décodée de la même façon (`decoder_comme_hubspot`). Signer la
    query brute rendait **toutes** les requêtes de la carte invalides. Le chemin, lui, arrive
    déjà décodé par le serveur ASGI.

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
        chemin = f"{chemin}?{decoder_comme_hubspot(request.url.query)}"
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
    #: automatique (AUTH-04), jamais persisté par lui (NFR-05). Seul le liage explicite le
    #: garde, quelques minutes, pour sa page de confirmation (`jetons_liage`, AUTH-05).
    email: str | None = None


#: Noms des paramètres d'identité **tels que HubSpot les ajoute lui-même** à chaque requête
#: `hubspot.fetch()`, dans la query string — donc couverts par la signature v3 (§1.4 de
#: `INTEGRATIONS.md`). Ce ne sont pas des noms choisis par ETIC Docs : les renommer casse
#: l'authentification de la carte.
PARAM_USER_ID: Final = "userId"
PARAM_PORTAL_ID: Final = "portalId"
PARAM_EMAIL: Final = "userEmail"
#: Ajouté par HubSpot lui aussi ; non exploité (l'app est identifiée par son secret).
PARAM_APP_ID: Final = "appId"


def extraire_identite_hubspot(request: Request) -> IdentiteHubSpot:
    """Extrait `userId` / `portalId` / `userEmail` d'une requête signée — **point unique**.

    L'identité est lue **uniquement dans la query string**. C'est HubSpot qui y ajoute
    `userId`, `portalId`, `userEmail` et `appId` à chaque appel `hubspot.fetch()` ; ces
    paramètres sont donc à la fois **couverts par la signature v3** (ils font partie de l'URI
    signée) et **hors de portée de l'extension**, qui ne peut pas les choisir. Confirmé sur
    la documentation éditeur « Fetching data for UI extensions » (consultée le 2026-09-06) et
    par le comportement réel du portail ETIC — voir `INTEGRATIONS.md` §1.4.

    Ni les en-têtes ni le corps JSON ne sont lus : les en-têtes ne sont pas couverts par la
    signature (hormis l'horodatage), et le corps est rédigé par la carte — une valeur que
    l'extension choisit elle-même n'est pas une identité, c'est une suggestion.

    Aucun repli permissif : identité absente ou illisible ⇒ `401`. Jamais d'anonyme, jamais
    de valeur par défaut.
    """
    valeurs = request.query_params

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


def _texte(valeur: Any) -> str:
    if valeur is None or isinstance(valeur, (dict, list, bool)):
        return ""
    return str(valeur).strip()

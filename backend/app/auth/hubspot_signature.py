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
from typing import Final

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
#: est possible. Ce que cela permet, route par route (`api/v1/carte.py`) :
#:
#: - les **lectures** (`GET /carte/contexte`) : sans effet ;
#: - `POST /carte/resynchroniser` : **réécrit les mêmes données** depuis HubSpot — idempotent,
#:   rien n'est créé ni consommé ;
#: - `POST /carte/etudes` : la création échoue au second passage (`409`, unicité de la
#:   transaction en base) — le rejeu ne crée pas de doublon ;
#: - `POST /carte/corriger` : la seule qui **mute l'étude et écrit une entrée d'audit**. Elle
#:   converge pourtant : la carte ne transmet que la transaction, et le serveur **recalcule** la
#:   correction depuis HubSpot à chaque appel. Rejouée, elle refait prendre à l'étude ce que
#:   porte HubSpot — déjà fait — ou répond `conflict` faute de correction à proposer.
#:
#: Le rejeu n'ouvre donc aucun abus que la requête d'origine n'autorisait déjà. Un registre de
#: nonces coûterait un stockage partagé entre workers. Toute nouvelle route mutante de la carte
#: doit être ajoutée à cette liste avec la raison de sa convergence, ou justifier le registre.
#: TODO(Lot 2 — NFR-09) : il devient nécessaire avec les actions **non idempotentes** de la
#: carte (génération, dépôt ou application d'un phasage, rétribution).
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


async def verifier_requete_carte(request: Request) -> None:
    """Vérifie la signature de la requête courante, avec `HUBSPOT_APP_SECRET`.

    Le corps signé est celui que `request.body()` met en cache : le handler qui le relit
    ensuite obtient les mêmes octets, sans re-sérialisation.
    """
    secret = get_settings().HUBSPOT_APP_SECRET
    if not secret:
        # Cas normalement impossible : `check_startup_configuration` refuse le démarrage
        # (NFR-02). On échoue bruyamment plutôt que d'accepter une requête non vérifiée.
        raise RuntimeError(
            "HUBSPOT_APP_SECRET absent : la vérification de signature HubSpot est "
            "obligatoire (AUTH-03, NFR-01)."
        )

    verifier_signature_v3(
        methode=request.method,
        uri=uri_signee(request),
        corps=await request.body(),
        signature=request.headers.get(EN_TETE_SIGNATURE_V3, ""),
        horodatage=request.headers.get(EN_TETE_HORODATAGE, ""),
        secret=secret,
    )


# --------------------------------------------------------------------------------------
# Identité HubSpot — point d'extraction unique
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class IdentiteHubSpot:
    """Identité portée par une requête signée de la carte."""

    hubspot_user_id: str
    #: E-mail HubSpot de l'utilisateur. **Jamais un critère de liaison** (AUTH-04,
    #: `auth/liaison.py`) : il ne sert qu'à la page de confirmation du liage explicite, qui le
    #: garde quelques minutes (`jetons_liage`, AUTH-05), et n'est persisté nulle part ailleurs
    #: (NFR-05).
    email: str | None = None


#: Noms des paramètres d'identité **tels que HubSpot les ajoute lui-même** à chaque requête
#: `hubspot.fetch()`, dans la query string — donc couverts par la signature v3 (§1.4 de
#: `INTEGRATIONS.md`). Ce ne sont pas des noms choisis par ETIC Docs : les renommer casse
#: l'authentification de la carte.
PARAM_USER_ID: Final = "userId"
PARAM_PORTAL_ID: Final = "portalId"
PARAM_EMAIL: Final = "userEmail"


def extraire_identite_hubspot(request: Request) -> IdentiteHubSpot:
    """Extrait `userId` et `userEmail` d'une requête signée — **point unique** —, après avoir
    vérifié qu'elle vient du portail d'ETIC (`portalId` = `HUBSPOT_PORTAL_ID`).

    L'identité est lue **uniquement dans la query string**. C'est HubSpot qui y ajoute
    `userId`, `portalId`, `userEmail` et `appId` à chaque appel `hubspot.fetch()` ; ces
    paramètres sont donc à la fois **couverts par la signature v3** (ils font partie de l'URI
    signée) et **hors de portée de l'extension**, qui ne peut pas les choisir. Confirmé sur
    la documentation éditeur « Fetching data for UI extensions » (consultée le 2026-09-06) et
    par le comportement réel du portail ETIC — voir `INTEGRATIONS.md` §1.4.

    Ni les en-têtes ni le corps JSON ne sont lus : les en-têtes ne sont pas couverts par la
    signature (hormis l'horodatage), et le corps est rédigé par la carte — une valeur que
    l'extension choisit elle-même n'est pas une identité, c'est une suggestion.

    **Portail** : `userId` n'est unique qu'au sein d'un portail HubSpot, alors que
    `liaisons_compte.hubspot_user_id` est unique tout court. Une requête d'un autre portail —
    l'app installée sur une sandbox ou un portail de reprise — pourrait donc porter le `userId`
    d'un utilisateur d'ETIC et hériter de sa liaison : `portalId` absent ou différent ⇒ `401`
    (`raison="portail_inattendu"`), avant toute lecture de l'identité.

    Aucun repli permissif : identité absente ou illisible ⇒ `401`. Jamais d'anonyme, jamais
    de valeur par défaut.
    """
    valeurs = request.query_params

    _verifier_portail(request, _texte(valeurs.get(PARAM_PORTAL_ID)))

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
        email=_texte(valeurs.get(PARAM_EMAIL)) or None,
    )


def _verifier_portail(request: Request, portail: str) -> None:
    """`401` si le `portalId` signé n'est pas celui d'ETIC (`HUBSPOT_PORTAL_ID`)."""
    attendu = get_settings().HUBSPOT_PORTAL_ID
    if not attendu:
        # Même traitement que le secret absent (`verifier_requete_carte`) : exigé hors `dev`
        # par `check_startup_configuration`. On échoue bruyamment plutôt que d'accepter tout
        # portail.
        raise RuntimeError(
            "HUBSPOT_PORTAL_ID absent : le portail des requêtes de la carte doit être vérifié "
            "(AUTH-03)."
        )
    if portail != attendu:
        # Le portail reçu est une donnée HubSpot, pas personnelle : il est journalisé pour
        # qu'une installation sur un second portail se diagnostique sans deviner.
        logger.warning(
            "requête de carte signée venant d'un portail HubSpot inattendu",
            extra={
                "service": "hubspot",
                "chemin": request.url.path,
                "raison": "portail_inattendu",
                "portail": portail or None,
            },
        )
        raise unauthenticated(
            "Requête HubSpot émise depuis un portail non autorisé.",
            raison="portail_inattendu",
        )


def _texte(valeur: str | None) -> str:
    return (valeur or "").strip()

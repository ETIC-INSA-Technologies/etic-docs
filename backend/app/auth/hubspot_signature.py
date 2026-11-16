"""Requêtes signées de la carte HubSpot (AUTH-03, NFR-01, NFR-09).

Toute requête issue de la carte (`hubspot.fetch()` → `/api/v1/carte/*`) est signée par
HubSpot. La vérification a lieu **avant tout traitement métier** et n'a **aucun mode de
contournement** : `AUTH_MODE=mock` ne la désactive pas, ni en développement ni ailleurs
(NFR-01). Une signature absente, altérée, calculée avec un autre secret ou accompagnée d'un
horodatage hors tolérance donne un `401` et rien d'autre.

Ce module est également le **point d'extraction unique** de l'identité HubSpot
(`extraire_identite_hubspot`) : elle n'est lue que des paramètres que **HubSpot lui-même**
ajoute à la query string, couverts par la signature. L'extension pouvant y ajouter les siens,
chacun de ces paramètres doit y figurer **une seule fois**.

Il porte enfin l'**anti-rejeu** des actions non idempotentes de la carte
(`consigner_requete_non_rejouable`, NFR-09) : une requête signée ne déclenche une action
qu'une fois.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.requests import Request

from app.auth import reponses_carte
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.empreinte import empreinte_sha256
from app.core.errors import unauthenticated
from app.models.empreinte_requete_carte import EmpreinteRequeteCarte

logger = logging.getLogger(__name__)

#: En-têtes de la signature v3 HubSpot (comparaison d'en-tête insensible à la casse).
EN_TETE_SIGNATURE_V3: Final = "X-HubSpot-Signature-v3"
EN_TETE_HORODATAGE: Final = "X-HubSpot-Request-Timestamp"

#: Fenêtre de validité de la signature (5 minutes), en secondes. Au-delà, une requête signée est
#: rejetée sur son seul horodatage : c'est la borne au-delà de laquelle le rejeu est impossible,
#: et donc aussi la durée de rétention de `empreintes_requetes_carte` (voir ci-dessous).
TOLERANCE_SECONDES: Final = 300


# --------------------------------------------------------------------------------------
# Vérification de la signature
# --------------------------------------------------------------------------------------


def horodatage_en_ms(horodatage: str) -> int:
    """`X-HubSpot-Request-Timestamp` en millisecondes ; `401` s'il n'est pas un entier.

    **Point unique de lecture de cet en-tête** : la vérification de signature et l'anti-rejeu
    (NFR-09) en tirent la même valeur, au lieu d'en interpréter chacun sa version.
    """
    try:
        return int(str(horodatage).strip())
    except (TypeError, ValueError):
        raise unauthenticated(
            "Horodatage de signature HubSpot illisible.",
            raison="horodatage_invalide",
        ) from None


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

    horodatage_ms = horodatage_en_ms(horodatage)

    ecart_ms = abs(int(time.time() * 1000) - horodatage_ms)
    if ecart_ms >= tolerance_secondes * 1000:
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
# Anti-rejeu des actions non idempotentes de la carte (NFR-09)
# --------------------------------------------------------------------------------------
#
# **Ce qui a changé depuis le Lot 1.** Le socle assumait de n'avoir aucun registre : dans la
# fenêtre de 5 minutes, une requête signée était rejouable, et le raisonnement tenait route par
# route — les lectures sont sans effet, `/carte/resynchroniser` réécrit les mêmes données,
# `/carte/etudes` bute sur l'unicité de la transaction, `/carte/corriger` recalcule sa correction
# depuis HubSpot et converge. Le rejeu n'ouvrait donc aucun abus que la requête d'origine
# n'autorisait déjà, et un registre aurait coûté un stockage partagé entre workers sans rien
# protéger.
#
# Le Lot 2 casse cette propriété : générer un document, déposer ou appliquer un phasage,
# confirmer une rétribution ne convergent pas — rejouées, ces actions produisent un second
# document, une seconde application, une seconde confirmation. L'argument de convergence n'est
# plus tenable action par action, et la tenir à jour à chaque route nouvelle est exactement le
# genre de liste qu'on oublie. D'où la règle, plus simple à respecter que l'ancienne analyse :
# **toute route d'écriture de la carte passe par la garde d'action**, qui consigne l'empreinte de
# la requête signée avant tout traitement (`auth/deps.py::get_principal_carte_action`) ; un
# contrôle structurel le vérifie (`tests/test_auth_carte_signature.py`).
#
# **Ce qui n'a pas changé** : une lecture ne paie rien. `GET /carte/contexte` garde la garde
# simple et n'écrit pas une ligne par affichage de la carte — elle n'en a pas besoin, une lecture
# rejouée ne produisant rien de plus qu'elle-même.


#: Rétention d'une empreinte : **deux** fois la tolérance de la signature après l'horodatage
#: signé. Une seule fois ne suffirait pas : la consignation suit toute la garde de la carte
#: (liaison en base, droits auprès d'ETIC Members, cache froid compris) et s'exécute donc
#: *après* la vérification de signature. Une requête rejouée à `horodatage + tolérance - ε`
#: passerait la signature, puis trouverait l'empreinte d'origine purgée au moment de la
#: consigner. La seconde tolérance couvre toute durée de garde réaliste.
RETENTION_EMPREINTE_SECONDES: Final = 2 * TOLERANCE_SECONDES


def _echeance(horodatage_ms: int) -> datetime:
    """Instant au-delà duquel l'empreinte ne protège plus de rien.

    L'horodatage **signé**, et non l'heure courante : une requête signée « en avance » dans
    la tolérance reste valable jusqu'à `horodatage + tolérance`, soit plus tard que
    `maintenant + tolérance` — une rétention calée sur l'horloge locale rouvrirait cet écart.
    Plus la marge de `RETENTION_EMPREINTE_SECONDES` : la signature est vérifiée avant la
    garde, l'empreinte consignée après.
    """
    return datetime.fromtimestamp(horodatage_ms / 1000, UTC) + timedelta(
        seconds=RETENTION_EMPREINTE_SECONDES
    )


def purger_empreintes_echues(db: Session, maintenant: datetime | None = None) -> None:
    """Supprime les empreintes dont la requête est de toute façon périmée.

    Appelée au début de chaque écriture sur la table — c'est-à-dire à chaque action non
    idempotente de la carte. La table ne contient donc jamais que quelques minutes d'actions,
    et aucun worker ni tâche planifiée n'est nécessaire (hors périmètre du Lot 2).
    """
    db.execute(
        delete(EmpreinteRequeteCarte)
        .where(EmpreinteRequeteCarte.expire_at <= (maintenant or datetime.now(UTC)))
        .execution_options(synchronize_session=False)
    )


def consigner_requete_non_rejouable(request: Request) -> None:
    """Consomme la requête signée courante : `401` si elle l'a déjà été (NFR-09).

    **Appelée après `verifier_requete_carte`, jamais avant.** N'enregistrer que des requêtes
    dont la signature est vérifiée est ce qui empêche un tiers de remplir la table — ou, pire,
    d'y poser d'avance l'empreinte d'une requête légitime pour la faire refuser.

    Ce qui identifie la requête est l'**empreinte SHA-256 de sa signature v3**, et non ses
    composants : la signature est déjà le HMAC de la méthode, de l'URI, du corps et de
    l'horodatage — deux requêtes identiques ont la même, deux requêtes qui diffèrent par un
    octet ne l'ont pas. Son empreinte suffit à la reconnaître, alors la signature elle-même
    n'est pas stockée : même règle que `jetons_liage.nonce_hash` et que les codes SSO d'ETIC
    Members.

    **C'est la base qui tranche** : un `INSERT` sous contrainte d'unicité, sans lecture
    préalable — une lecture serait déjà périmée au moment d'écrire. Deux requêtes identiques
    arrivant en même temps sur deux workers se départagent donc dessus, et une seule passe.

    La ligne est validée dans sa **propre transaction**, comme `jetons_liage` : l'action est
    consommée même si le handler échoue ensuite. La carte n'y perd rien — un nouveau clic est
    une nouvelle requête, signée à un nouvel horodatage — et c'est le sens à donner à une action
    non idempotente dont on ignore si elle a produit son effet.

    **Sauf le rejeu de HubSpot après une panne** : le proxy de `hubspot.fetch()` représente la
    même requête après une réponse 5xx. Elle reçoit alors, sans rien déclencher, la réponse
    d'origine retenue par `auth/reponses_carte.py` — la panne, et non un « déjà pris en
    compte » qui dirait le contraire.
    """
    signature = request.headers.get(EN_TETE_SIGNATURE_V3, "")
    horodatage = request.headers.get(EN_TETE_HORODATAGE, "")
    if not signature or not horodatage:
        # Inatteignable : la signature a été vérifiée juste avant. On échoue bruyamment plutôt
        # que de laisser passer une action non idempotente sans la consigner.
        raise RuntimeError(
            "Requête de carte sans signature au moment de la consigner : l'anti-rejeu des "
            "actions de la carte doit suivre la vérification de signature (NFR-09)."
        )

    empreinte = empreinte_sha256(signature)
    ligne = EmpreinteRequeteCarte(
        empreinte=empreinte,
        expire_at=_echeance(horodatage_en_ms(horodatage)),
    )
    try:
        with SessionLocal.begin() as db:
            purger_empreintes_echues(db)
            db.add(ligne)
    except IntegrityError:
        # Ni empreinte ni signature dans le journal : l'une désigne l'autre, et un journal se
        # lit. Le chemin suffit à diagnostiquer un rejeu.
        retenue = reponses_carte.retenue(empreinte)
        if retenue is not None:
            # La panne d'origine est déjà au journal : ce rejeu-là n'est que le proxy HubSpot.
            logger.info(
                "action de carte rejouée par HubSpot après une panne : réponse d'origine rendue",
                extra={"service": "hubspot", "chemin": request.url.path, "statut": retenue.statut},
            )
            raise reponses_carte.ReponseRejouee(retenue) from None
        logger.warning(
            "action de carte rejouée",
            extra={
                "service": "hubspot",
                "chemin": request.url.path,
                "raison": "requete_deja_traitee",
            },
        )
        raise unauthenticated(
            "Cette action a déjà été prise en compte. Rechargez la carte.",
            raison="requete_deja_traitee",
        ) from None
    setattr(request.state, reponses_carte.CLE_EMPREINTE_ACTION, empreinte)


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
    paramètres sont donc **couverts par la signature v3** (ils font partie de l'URI signée).
    Confirmé sur la documentation éditeur « Fetching data for UI extensions » (consultée le
    2026-09-06) et par le comportement réel du portail ETIC — voir `INTEGRATIONS.md` §1.4.

    **Unicité** : l'extension choisit l'URL qu'elle appelle, query string comprise ; elle peut
    donc y poser son propre `userId=…`, que HubSpot signe avec le reste. Laquelle des deux
    valeurs retenir dépendrait alors de l'ordre où HubSpot ajoute les siennes. Un paramètre
    d'identité présent plus d'une fois ⇒ `401` (`raison="identite_hubspot_ambigue"`), avant la
    garde de portail et avant toute lecture en base : rien n'est écrit.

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
    valeurs = _parametres_identite(request)

    _verifier_portail(request, valeurs[PARAM_PORTAL_ID])

    identifiant = valeurs[PARAM_USER_ID]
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
        email=valeurs[PARAM_EMAIL] or None,
    )


def _parametres_identite(request: Request) -> dict[str, str]:
    """Valeur de chaque paramètre d'identité (`""` s'il est absent) ; `401` dès que l'un d'eux
    figure plus d'une fois dans la query string."""
    lus = {
        nom: request.query_params.getlist(nom)
        for nom in (PARAM_PORTAL_ID, PARAM_USER_ID, PARAM_EMAIL)
    }
    en_double = sorted(nom for nom, occurrences in lus.items() if len(occurrences) > 1)
    if en_double:
        # Les noms seulement : les valeurs sont un identifiant et un e-mail (NFR-05).
        logger.warning(
            "requête de carte signée portant un paramètre d'identité en double",
            extra={
                "service": "hubspot",
                "chemin": request.url.path,
                "raison": "identite_hubspot_ambigue",
                "parametres": en_double,
            },
        )
        raise unauthenticated(
            "Identité HubSpot ambiguë dans la requête signée.",
            raison="identite_hubspot_ambigue",
        )
    return {nom: _texte(next(iter(occurrences), None)) for nom, occurrences in lus.items()}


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

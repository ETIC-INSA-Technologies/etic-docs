"""Limitation de débit en mémoire, fenêtre glissante, sur quelques chemins exposés.

Reprise du `RateLimitMiddleware` d'ETIC Members (`backend/app/main.py`) : même modèle de règle
(plafond par IP + plafond global par chemin), même fenêtre glissante, même lecture de l'IP, même
enveloppe `429 rate_limited` avec `Retry-After` et `details.retry_after_seconds`. Un modèle
divergent entre les deux dépôts serait un bug, pas un choix.

**Décompte tout ou rien** (même règle que `RateLimitMiddleware._admit` d'ETIC Members) : une
requête n'est décomptée que si elle passe tous ses plafonds. Refusée par son plafond d'IP, elle
ne compte pas au global, sans quoi une seule IP saturerait le global et ferait répondre `429` à
tout le monde ; refusée par le global, elle n'use pas le quota de son IP. Il faut donc
`par_chemin / par_ip` sources distinctes pour bloquer un chemin. Et pour la carte, le global ne
compte que les requêtes à signature HubSpot valide (`RegleDebit.global_apres_verification`) : il
se décompte dans `get_principal_carte`, pas ici ; de même pour le rappel de signature, dont seul
un jeton connu compte au global — un jeton inconnu tombe sous un plafond par IP serré
(`decompter_echec`), décompté par la route.

**Hypothèse explicite : un seul processus** (`ARCHITECTURE.md` §12). Les compteurs vivent en
mémoire ; avec `--workers N`, chaque processus a les siens et chaque plafond est multiplié par N.
Compromis assumé : pas de Redis pour une association, et un limiteur imparfait vaut mieux que
l'absence de limiteur. La décision est isolée dans `_verifier` : déplacer les compteurs dans un
stockage partagé ne toucherait qu'elle.

Pas de verrou : la boucle d'événements est mono-thread et `_verifier` ne fait aucun `await`, elle
s'exécute donc atomiquement vis-à-vis des autres requêtes.
"""

from __future__ import annotations

import logging
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Final

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.errors import CODE_RATE_LIMITED, reponse_erreur

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RegleDebit:
    """Plafonds d'un chemin sur une fenêtre glissante.

    `par_ip` protège les utilisateurs les uns des autres ; `par_chemin` est le garde-fou global
    qui protège le **serveur** et les services amont — il tient même quand la clé par IP est
    contournée (IP falsifiée par un voisin du réseau Docker, voir `ip_client`).

    `global_apres_verification` : le middleware n'applique que le plafond par IP, et le global
    n'est décompté qu'une fois la requête vérifiée (`decompter_global`) — signature HubSpot
    pour la carte (`get_principal_carte`), jeton de rappel connu pour la signature
    (`api/v1/signature.py`). Le global protège les services amont, qu'une requête non vérifiée
    n'atteint jamais : la compter ne protégeait rien et laissait un anonyme saturer la route de
    tout le monde.

    `par_ip_echec` : plafond par IP, propre aux requêtes dont la vérification **échoue** (jeton
    inconnu), décompté par la route (`decompter_echec`) — serré, puisqu'un appelant légitime
    n'en fait pas.
    """

    par_ip: int
    par_chemin: int
    fenetre_secondes: float = 60.0
    global_apres_verification: bool = False
    par_ip_echec: int | None = None


# Chemins limités : ce qui est joignable sans compte, ou coûteux en appels amont. Une clé qui se
# termine par `/` couvre tout le sous-arbre, et ses routes partagent **un seul** compteur.
#
# /api/v1/auth/login : anonyme ; chaque appel écrit en session et démarre un aller-retour SSO
#   vers ETIC Members. Mêmes valeurs que
#   `/api/v1/auth/sso/authorize` côté ETIC Members (30/300) : un navigateur légitime n'y passe
#   qu'une poignée de fois par session.
# /api/v1/carte/ : signée par HubSpot, mais chaque requête coûte un appel HubSpot et, cache de
#   droits froid, un `/authz/permissions` — plus deux appels d'annuaire pour un utilisateur non lié.
#   Le plafond est **par IP et non par `hubspot_user_id`** : ce middleware tourne avant la
#   vérification de signature, et un identifiant lu dans une requête non vérifiée serait une clé
#   au choix de l'attaquant. Or ces requêtes sont relayées par `hubspot.fetch` : l'IP vue est
#   celle de la sortie de HubSpot, partagée par tous les utilisateurs de la carte. Le plafond par
#   IP est donc de fait un plafond sur tout le trafic de la carte, d'où des valeurs larges pour
#   l'usage d'une association (60/min = une ouverture par seconde, soutenue). Le global (120/min)
#   s'aligne sur le plafond par IP qu'ETIC Members applique à `/authz/permissions` (120/min) :
#   tout notre trafic en sort depuis la seule IP du VPS, et le dépasser changerait nos 429 en
#   leurs 429, rendus en 502. Il ne compte que les requêtes signées (`global_apres_verification`).
# /api/v1/incoherences/verifier : route d'administration authentifiée, mais qui relit dans
#   HubSpot la transaction de **chaque** étude. C'est un bouton : quelques clics par minute
#   suffisent largement ; au-delà, c'est un double-clic répété ou un script.
REGLES_DEBIT: Final[dict[str, RegleDebit]] = {
    "/api/v1/auth/login": RegleDebit(par_ip=30, par_chemin=300),
    # Entrée du liage de carte (AUTH-05) : anonyme comme `/login`, vers lequel elle renvoie, et
    # elle réclame en base le jeton du lien. Mêmes plafonds, compteurs distincts.
    "/api/v1/auth/liage": RegleDebit(par_ip=30, par_chemin=300),
    "/api/v1/carte/": RegleDebit(par_ip=60, par_chemin=120, global_apres_verification=True),
    "/api/v1/incoherences/verifier": RegleDebit(par_ip=5, par_chemin=10),
    # Page de dépôt du phasage (AUTH-09) : anonyme comme `/auth/login` et `/auth/liage`, et
    # la seule route qui reçoive un fichier sans session ni signature. Le plafond par IP borne les
    # essais d'une source : l'IP est ici celle du navigateur, pas celle d'un relais partagé.
    # Le global, lui, est **propre à la route et large** : le flux légitime est de quelques
    # dépôts par jour, et un global serré (60/min) se saturait avec six IP, sans aucun jeton,
    # rendant `429` à tous les dépôts légitimes. 300/min ne protège plus que le serveur, ce
    # qui est son rôle — chaque requête est par ailleurs plafonnée à 20 Mo de fichier
    # (`main.py::ROUTES_IMPORT`), et un jeton ne se devine pas (256 bits).
    "/api/v1/phasage/depot": RegleDebit(par_ip=10, par_chemin=300),
    # Sa lecture préalable (contexte de l'étude, sans consommer le jeton) : anonyme elle aussi,
    # une fois par ouverture de la page. Mêmes plafonds, compteurs distincts.
    "/api/v1/phasage/depot/contexte": RegleDebit(par_ip=10, par_chemin=300),
    # Rappel du prestataire de signature (SIG-05) : anonyme, un appel par changement d'état d'une
    # demande — quelques-uns par envoi. Un jeton connu, rejoué en rafale, déclencherait une
    # relecture chez le prestataire par appel : le global borne ce qu'il consommerait du quota.
    # Il ne compte que les jetons connus : des jetons au hasard, depuis quelques IP, le
    # saturaient et rendaient `429` aux vrais rappels, que le prestataire abandonne après cinq
    # essais. Un jeton inconnu tombe, lui, sous un plafond par IP serré (`par_ip_echec`).
    # Photo d'un membre lue par Google pendant une génération (GEN-19) : anonyme, une lecture
    # par photo posée — trois au plus par document. Chaque appel coûte une lecture de l'annuaire,
    # dont le global protège le quota ; l'IP vue est celle des serveurs de Google.
    "/api/v1/photos/": RegleDebit(par_ip=30, par_chemin=120),
    "/api/v1/signature/retour/": RegleDebit(
        par_ip=30, par_chemin=120, global_apres_verification=True, par_ip_echec=5
    ),
}

# Au-delà, une source fait tourner sa clé (IP falsifiée) : la table par IP repart de zéro plutôt
# que de grossir sans fin. Les compteurs globaux, eux, sont conservés — ils protègent le serveur.
MAX_CLES_SUIVIES: Final[int] = 10_000

#: Clé d'IP des compteurs globaux (une chaîne vide n'est jamais une IP).
_GLOBAL: Final[str] = ""

MESSAGE_LIMITE: Final[str] = "Trop de requêtes. Réessayez dans quelques instants."

# État global du processus (`ARCHITECTURE.md` §11) : (ip, règle) -> horodatages retenus dans la
# fenêtre. Au niveau du module, et non de l'instance, pour être purgé entre deux tests.
_appels: defaultdict[tuple[str, str], deque[float]] = defaultdict(deque)


def reinitialiser_limitation_debit() -> None:
    """Oublie tous les compteurs (état global — `ARCHITECTURE.md` §11)."""
    _appels.clear()


def regle_du_chemin(chemin: str) -> tuple[str, RegleDebit] | None:
    """(clé de compteur, règle) du chemin : correspondance exacte, sinon sous-arbre le plus long."""
    regle = REGLES_DEBIT.get(chemin)
    if regle is not None:
        return chemin, regle
    prefixes = [cle for cle in REGLES_DEBIT if cle.endswith("/") and chemin.startswith(cle)]
    if not prefixes:
        return None
    cle = max(prefixes, key=len)
    return cle, REGLES_DEBIT[cle]


def _consommer(
    cle: tuple[str, str],
    plafond: int,
    fenetre: float,
    maintenant: float,
    *,
    enregistrer: bool = True,
) -> float | None:
    """Enregistre un appel. Rend le délai d'attente si le plafond est atteint.

    `enregistrer=False` mesure seulement le délai, sans décompter l'appel.
    """
    appels = _appels[cle]
    limite_basse = maintenant - fenetre
    while appels and appels[0] <= limite_basse:
        appels.popleft()
    if len(appels) >= plafond:
        return max(0.0, appels[0] + fenetre - maintenant)
    if enregistrer:
        appels.append(maintenant)
    return None


def _verifier(chemin: str, ip: str) -> float | None:
    """`None` si la requête passe, sinon le nombre de secondes à attendre."""
    trouvee = regle_du_chemin(chemin)
    if trouvee is None:
        return None
    cle, regle = trouvee
    maintenant = time.monotonic()

    if len(_appels) > MAX_CLES_SUIVIES:
        logger.warning("limitation_debit_table_purgee", extra={"cles": len(_appels)})
        globaux = {k: v for k, v in _appels.items() if k[0] == _GLOBAL}
        _appels.clear()
        _appels.update(globaux)

    # Tout ou rien : les plafonds sont lus sans rien enregistrer, et la requête n'est décomptée
    # (dans tous à la fois) que si elle les passe tous. Refusée par son IP, elle n'use pas le
    # global — sinon une seule source ferait répondre `429` à toutes les autres — ; refusée par
    # le global, elle n'use pas son IP. Le plus long des délais est rendu.
    plafonds = [((ip, cle), regle.par_ip)]
    if not regle.global_apres_verification:
        plafonds.append(((_GLOBAL, cle), regle.par_chemin))
    attentes = [
        _consommer(compteur, plafond, regle.fenetre_secondes, maintenant, enregistrer=False)
        for compteur, plafond in plafonds
    ]
    refus = [attente for attente in attentes if attente is not None]
    if refus:
        return max(refus)
    for compteur, _plafond in plafonds:
        _appels[compteur].append(maintenant)
    return None


def decompter_global(chemin: str) -> None:
    """Décompte une requête **vérifiée** dans le global de sa règle (`DebitDepasseError`).

    Pour les règles à `global_apres_verification` seulement (sans effet sur les autres, dont le
    middleware décompte déjà le global) : `get_principal_carte` l'appelle juste après la
    vérification de signature, la route de rappel après avoir reconnu le jeton. Le plafond par
    IP, lui, est déjà passé dans le middleware.
    """
    trouvee = regle_du_chemin(chemin)
    if trouvee is None or not trouvee[1].global_apres_verification:
        return
    cle, regle = trouvee
    attente = _consommer((_GLOBAL, cle), regle.par_chemin, regle.fenetre_secondes, time.monotonic())
    if attente is not None:
        raise DebitDepasseError(chemin, attente)


def decompter_echec(chemin: str, ip: str) -> None:
    """Décompte une requête dont la vérification **échoue** (jeton inconnu) dans le plafond par
    IP `par_ip_echec` de sa règle (`DebitDepasseError`) ; sans effet sans ce plafond. Compteur
    distinct de `par_ip` : une source légitime à la même IP n'en pâtit pas."""
    trouvee = regle_du_chemin(chemin)
    if trouvee is None or trouvee[1].par_ip_echec is None:
        return
    cle, regle = trouvee
    attente = _consommer(
        (ip, f"{cle}#echec"), regle.par_ip_echec, regle.fenetre_secondes, time.monotonic()
    )
    if attente is not None:
        raise DebitDepasseError(chemin, attente)


def ip_client(scope: Scope) -> str:
    """IP de l'appelant, telle que le serveur ASGI la voit.

    `X-Forwarded-For` n'est **pas** lu ici : `uvicorn --proxy-headers` (`backend/Dockerfile`)
    a déjà réécrit `scope["client"]` depuis cet en-tête, que le Traefik de Dokploy écrase à
    l'entrée (`ARCHITECTURE.md` §12). Même lecture qu'ETIC Members. Un voisin du réseau
    Docker qui forgerait l'en-tête choisirait sa clé par IP, mais pas le plafond global.
    """
    client = scope.get("client")
    return client[0] if client else "inconnue"


class DebitDepasseError(Exception):
    """Plafond global dépassé après authentification : rendu par `reponse_debit_depasse`.

    Pas une `AppError` : la réponse porte l'en-tête `Retry-After`, que le handler commun des
    `AppError` n'émet pas. `main.py` lui pose un handler dédié, qui rend la même réponse que le
    middleware.
    """

    def __init__(self, chemin: str, attente: float) -> None:
        super().__init__(chemin)
        self.chemin = chemin
        self.attente = attente


def reponse_debit_depasse(chemin: str, attente: float) -> JSONResponse:
    """La réponse `429 rate_limited` du limiteur — une seule forme, middleware ou dépendance."""
    secondes = max(1, int(attente) + 1)
    # Chemin seul : l'IP est une donnée personnelle, et le chemin suffit à voir l'attaque.
    logger.warning("debit_limite", extra={"path": chemin, "retry_after_seconds": secondes})
    return reponse_erreur(
        CODE_RATE_LIMITED,
        MESSAGE_LIMITE,
        429,
        {"retry_after_seconds": secondes},
        headers={"Retry-After": str(secondes)},
    )


class LimitationDebitMiddleware:
    """Répond `429 rate_limited` au-delà des plafonds de `REGLES_DEBIT` (`ARCHITECTURE.md` §3.3)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        chemin = scope.get("path", "")
        attente = _verifier(chemin, ip_client(scope))
        if attente is None:
            await self.app(scope, receive, send)
            return
        await reponse_debit_depasse(chemin, attente)(scope, receive, send)

"""Lien de dépôt du phasage technique : jeton à usage unique, lié à une étude (AUTH-09).

**Le problème que ce module résout.** Un phasage technique pèse couramment plus d'un mégaoctet,
et `hubspot.fetch()` plafonne chaque requête à 1 Mo (cahier §4.5) : le fichier ne peut pas
transiter par la carte. Il se dépose donc sur une page de `docs.etic-insa.com`, ouverte depuis
la carte — mais cette page n'a ni session admin (l'intervenant qui dépose n'ouvre pas l'admin)
ni signature HubSpot (elle n'est pas servie par la carte). Le lien est sa seule preuve.

**Le mécanisme**, repris de celui, éprouvé, du liage (`auth/liage_carte.py`) :

1. une requête **signée** de la carte (AUTH-03) d'un utilisateur `eticdocs.write` demande un
   lien pour l'étude affichée. Signature puis liaison de compte ont établi l'identité : c'est
   elle qui fixe `membre_id`, jamais le corps de la requête. Une ligne `jetons_depot` enregistre
   l'étude, le membre et l'échéance ; le jeton, lui, ne porte qu'un nonce ;
2. le jeton voyage dans l'URL que l'utilisateur ouvre dans un onglet ;
3. la page de dépôt renvoie le jeton avec le fichier ; `POST /api/v1/phasage/depot` **réclame**
   la ligne — usage unique, garanti par la base — et en tire l'étude et le membre.

**Ce que le jeton porte, et ce qu'il ouvre.** Une étude, un membre, un dépôt. Rien d'autre :
la page ne lit aucune donnée d'étude, ne déclenche aucune autre action, et le jeton d'une étude
présenté pour une autre ne désigne tout simplement pas la bonne ligne — le dépôt est refusé
(401). Il est signé (`itsdangerous`, même secret que la session) pour qu'une valeur forgée dans
la barre d'adresse soit rejetée sans interroger la base, et sa durée de vie est courte : le
temps d'ouvrir l'onglet et de choisir un fichier, pas une session.

**Ce que le jeton n'est pas.** Ni une authentification, ni une autorisation générale : il ne
désigne qu'une ligne créée par une requête déjà authentifiée et déjà autorisée. Le
`Principal` qu'il reconstitue ne porte que `eticdocs.write`, l'origine `carte`, et le membre —
de quoi journaliser le dépôt en son nom (AUTH-09), rien de plus.

**Rien de personnel** (NFR-05) : ni e-mail, ni nom. La page de dépôt n'affiche aucune identité.
Les lignes échues sont purgées à la première écriture suivante sur la table, sans tâche
planifiée — même règle que `jetons_liage`.
"""

from __future__ import annotations

import logging
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from app.auth.deps import Principal
from app.auth.session import secret_session
from app.core.config import get_settings
from app.core.constants import PERMISSION_WRITE
from app.core.db import SessionLocal
from app.core.empreinte import empreinte_sha256
from app.core.errors import unauthenticated
from app.models.jeton_depot import JetonDepot

logger = logging.getLogger(__name__)

#: Sel de signature du jeton de dépôt. Distinct de celui du cookie de session **et** de celui
#: du liage : aucun des trois ne doit pouvoir être lu — ni fabriqué — comme l'un des autres.
SEL_DEPOT: Final = "eticdocs.depot-phasage"

#: Durée de vie du lien : le temps d'ouvrir l'onglet et de choisir un fichier. Au-delà,
#: l'utilisateur en redemande un depuis la carte, qui en émet un à chaque demande.
DUREE_JETON_SECONDES: Final = 15 * 60

#: Entropie du nonce (128 bits) : c'est lui qui désigne la ligne `jetons_depot`.
OCTETS_NONCE: Final = 16

#: Chemin de la page de dépôt sur l'admin. Le backend construit l'URL complète : la carte ne
#: concatène aucune adresse elle-même, elle affiche le lien qu'elle reçoit.
CHEMIN_PAGE_DEPOT: Final = "/phasage/depot"

MESSAGE_JETON_INVALIDE: Final = (
    "Ce lien de dépôt n'est plus valide. Retournez sur la fiche HubSpot et demandez-en un nouveau."
)


@dataclass(frozen=True, slots=True)
class DepotAutorise:
    """Ce qu'un jeton réclamé autorise : un dépôt, pour cette étude, au nom de ce membre."""

    etude_id: int
    membre_id: str

    @property
    def principal(self) -> Principal:
        """Identité du dépôt, pour la journalisation (AUTH-09, NFR-04).

        `eticdocs.write` et rien d'autre : le lien a été émis pour un membre qui le détenait
        (la garde de la carte l'a vérifié), et la page de dépôt n'ouvre aucune action qui en
        demanderait davantage. Reconstituer les droits réels auprès d'ETIC Members ferait
        dépendre un dépôt de la disponibilité du SSO, sans rien autoriser de plus.

        `origine = "carte"` : le lien vient de la carte, et c'est de là que le parcours a
        commencé. Ni e-mail ni nom d'affichage — ils ne sont pas dans la ligne (NFR-05).
        """
        return Principal(
            membre_id=self.membre_id,
            email=None,
            permissions=frozenset({PERMISSION_WRITE}),
            is_superadmin=False,
            origine="carte",
        )


def _maintenant() -> datetime:
    """Horloge du module, dérivée de `time.time()` — celle que lit `itsdangerous`.

    Une seule horloge pour la signature et pour la base : avancer l'une avance l'autre, et un
    jeton ne peut pas être échu pour l'une et valable pour l'autre.
    """
    return datetime.fromtimestamp(time.time(), UTC)


def _serialiseur() -> URLSafeTimedSerializer:
    """Sérialiseur signé avec le secret de session, sous un sel propre au dépôt."""
    return URLSafeTimedSerializer(secret_session(), salt=SEL_DEPOT)


def purger_echus(db: Session, maintenant: datetime | None = None) -> None:
    """Supprime les lignes échues — appelée au début de chaque écriture sur `jetons_depot`."""
    db.execute(
        delete(JetonDepot)
        .where(JetonDepot.expire_at <= (maintenant or _maintenant()))
        .execution_options(synchronize_session=False)
    )


def emettre_jeton(*, etude_id: int, membre_id: str) -> tuple[str, datetime]:
    """Jeton signé pour une étude et un membre **déjà authentifié** (AUTH-03, AUTH-09).

    L'appelant est responsable d'avoir vérifié la signature et la permission : ce module ne
    fait qu'enregistrer ce qu'on lui donne. La ligne est validée **dans sa propre
    transaction**, comme les jetons de liage : le lien rendu à la carte doit désigner une
    ligne qui existe, même si la requête échoue ensuite.

    Rend le jeton et son échéance — la carte affiche jusqu'à quand le lien vaut.
    """
    nonce = secrets.token_urlsafe(OCTETS_NONCE)
    maintenant = _maintenant()
    expire_at = maintenant + timedelta(seconds=DUREE_JETON_SECONDES)
    with SessionLocal.begin() as db:
        purger_echus(db, maintenant)
        db.add(
            JetonDepot(
                nonce_hash=empreinte_sha256(nonce),
                etude_id=etude_id,
                membre_id=membre_id,
                expire_at=expire_at,
            )
        )
    return _serialiseur().dumps({"nonce": nonce}), expire_at


def _lire_nonce(jeton: str) -> str:
    """Nonce d'un jeton authentique et non échu ; sinon `401 unauthenticated`.

    `401` et non `400` : c'est bien une authentification qui manque ou qui ne vaut plus, et
    c'est le code sur lequel la page de dépôt branche son message « demandez un nouveau lien ».
    """
    try:
        charge = _serialiseur().loads(jeton, max_age=DUREE_JETON_SECONDES)
    except SignatureExpired:
        raise unauthenticated(MESSAGE_JETON_INVALIDE, raison="jeton_depot_expire") from None
    except BadSignature:
        logger.warning(
            "jeton de dépôt de phasage rejeté", extra={"service": "hubspot", "raison": "signature"}
        )
        raise unauthenticated(MESSAGE_JETON_INVALIDE, raison="jeton_depot_invalide") from None

    nonce = charge.get("nonce") if isinstance(charge, dict) else None
    if not isinstance(nonce, str) or not nonce:
        raise unauthenticated(MESSAGE_JETON_INVALIDE, raison="jeton_depot_illisible")
    return nonce


def consommer_jeton(jeton: str, *, etude_id: int | None = None) -> DepotAutorise:
    """Vérifie **et réclame** le jeton : rend l'étude et le membre, sinon `401` (AUTH-09).

    **Usage unique, garanti par la base** : un `UPDATE` conditionnel (`consomme_at IS NULL`,
    ligne non échue) qu'une seule transaction voit aboutir — les autres, quel que soit leur
    processus, n'en reçoivent aucune ligne. Rien n'est vérifié en Python avant : une lecture
    préalable serait déjà périmée au moment d'écrire.

    `etude_id`, quand il est fourni, **entre dans la condition** : un lien émis pour une autre
    étude ne désigne alors aucune ligne, et le dépôt est refusé sans rien avoir consommé —
    c'est le refus « présenté pour une autre étude » d'AUTH-09.

    Le jeton est **brûlé dès qu'il est présenté**, avant que le dépôt ne commence : un dépôt
    ensuite refusé (fichier non conforme, HubSpot indisponible) ne le rend pas. C'est le prix
    de l'usage unique tenu par la base — l'utilisateur redemande un lien depuis la carte, où
    son identité est de nouveau établie par la signature.
    """
    nonce = _lire_nonce(jeton)
    maintenant = _maintenant()
    conditions = [
        JetonDepot.nonce_hash == empreinte_sha256(nonce),
        JetonDepot.consomme_at.is_(None),
        JetonDepot.expire_at > maintenant,
    ]
    if etude_id is not None:
        conditions.append(JetonDepot.etude_id == etude_id)

    with SessionLocal.begin() as db:
        purger_echus(db, maintenant)
        ligne = db.execute(
            update(JetonDepot)
            .where(*conditions)
            .values(consomme_at=maintenant)
            .returning(JetonDepot.etude_id, JetonDepot.membre_id)
            .execution_options(synchronize_session=False)
        ).one_or_none()

    if ligne is None:
        # Déjà réclamée, échue, ou présentée pour une autre étude : la signature étant
        # valable, le lien a existé. On ne dit pas laquelle des trois — ce serait donner à un
        # porteur de lien de quoi sonder les identifiants d'étude.
        logger.warning(
            "jeton de dépôt de phasage refusé",
            extra={"service": "hubspot", "raison": "rejeu_ou_etude_autre"},
        )
        raise unauthenticated(MESSAGE_JETON_INVALIDE, raison="jeton_depot_deja_utilise")
    return DepotAutorise(etude_id=ligne.etude_id, membre_id=ligne.membre_id)


def url_depot(jeton: str) -> str:
    """URL de la page de dépôt à ouvrir dans un onglet, jeton compris.

    Construite depuis `ADMIN_BASE_URL`, comme l'URL de liage : la carte n'assemble aucune
    adresse d'ETIC Docs elle-même.
    """
    base = str(get_settings().ADMIN_BASE_URL).rstrip("/")
    return f"{base}{CHEMIN_PAGE_DEPOT}?jeton={jeton}"

"""Jeton à usage unique porté par un lien : mécanique commune du liage et du dépôt.

Deux liens d'ETIC Docs s'ouvrent dans un onglet hors de toute session : celui du **liage de
compte** (`auth/liage_carte.py`, AUTH-05) et celui du **dépôt de phasage**
(`auth/depot_phasage.py`, AUTH-09). Une requête **signée** de la carte (AUTH-03) crée une
ligne qui dit ce que le lien ouvre ; le lien ne porte que le jeton qui la désigne.

**Le jeton est un aléa brut, et seule son empreinte est en base** — même modèle que les codes
SSO à usage unique d'ETIC Members (`models/sso_code.py`, `services/sso.py`) :

- 256 bits (`secrets.token_urlsafe(32)`) : deviner un jeton n'est pas une attaque réaliste,
  et le limiteur de débit borne de toute façon les essais ;
- SHA-256 en base (`nonce_hash`) : une lecture de la table ne donne aucun lien utilisable ;
- ni signature ni échéance dans le jeton : c'est la ligne qui porte l'échéance, et c'est la
  base qui tranche l'usage unique — une seule source de vérité au lieu de deux.

**Usage unique, garanti par la base** : `reclamer` est un `UPDATE … WHERE consomme_at IS NULL
AND expire_at > now RETURNING`, qu'une seule transaction voit aboutir, quel que soit le
nombre de workers, et qu'un redémarrage n'oublie pas. Rien n'est vérifié en Python avant :
une lecture préalable serait déjà périmée au moment d'écrire.

**Purge sans tâche planifiée** : les lignes échues sont supprimées à chaque écriture sur la
table — émission, réclamation, clôture.

Ce que chaque usage choisit : sa table, sa durée de vie, son message, et son erreur —
`400 invalid_request` pour le liage (une page de connexion), `401 unauthenticated` pour le
dépôt, comme l'exige AUTH-09. Les raisons de refus suivent toutes le même motif,
`<prefixe>_<cas>`, sur lequel les pages branchent leur conduite à tenir.
"""

from __future__ import annotations

import logging
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Final

from sqlalchemy import Row, delete, select, update
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.empreinte import empreinte_sha256
from app.core.errors import AppError
from app.core.horloge import en_utc, maintenant
from app.models.jeton_depot import JetonDepot
from app.models.jeton_liage import JetonLiage

logger = logging.getLogger(__name__)

#: Entropie du jeton : 32 octets, soit 43 caractères de l'alphabet URL-safe.
OCTETS_JETON: Final = 32

#: Alphabet URL-safe de `secrets.token_urlsafe`, en classe de caractères.
_ALPHABET: Final = "A-Za-z0-9_-"

#: Forme d'un jeton émis ici. Une valeur d'une autre forme — tronquée en la recopiant, ou
#: inventée — est refusée sans interroger la base. Contrat avec la page de dépôt, qui lit le
#: jeton du lien par la même forme (`MOTIF_JETON_FRAGMENT`, `pages/DepotPhasagePage.tsx`).
_MOTIF_JETON: Final[re.Pattern[str]] = re.compile(rf"[{_ALPHABET}]{{43}}")

#: Caractère hors de l'alphabet du jeton : seul ce qui en sort est journalisé d'un refus.
_HORS_ALPHABET: Final[re.Pattern[str]] = re.compile(rf"[^{_ALPHABET}]")

#: Nombre de caractères hors alphabet journalisés au plus : une query string accolée en compte
#: quelques-uns, une saisie de plusieurs mégaoctets ne remplit pas les journaux.
_CARACTERES_JOURNALISES: Final = 20

#: Cas de refus, suffixés au préfixe de l'usage (`jeton_depot_expire`…).
CAS_ILLISIBLE: Final = "illisible"
CAS_INVALIDE: Final = "invalide"
CAS_EXPIRE: Final = "expire"
CAS_DEJA_UTILISE: Final = "deja_utilise"

ModeleJeton = type[JetonDepot] | type[JetonLiage]


def instant() -> datetime:
    """Horloge du module — point unique que les tests avancent pour échoir un jeton."""
    return maintenant()


@dataclass(frozen=True)
class JetonUsageUnique:
    """Un usage de lien à jeton unique : sa table, sa durée, sa façon de refuser."""

    modele: ModeleJeton
    #: Durée de vie du lien, de son émission à sa réclamation.
    duree_secondes: int
    #: Préfixe des raisons de refus (`jeton_depot`, `jeton_liage`).
    prefixe_raison: str
    #: Message de tout refus : l'utilisateur ne peut qu'en redemander un depuis la carte.
    message: str
    #: Fabrique de l'erreur rendue (`invalid_request` ou `unauthenticated`).
    erreur: Callable[..., AppError]
    #: Libellé du journal de refus (« jeton de dépôt de phasage »…).
    libelle: str

    def refus(self, cas: str) -> AppError:
        """Erreur de refus pour `cas`, raison comprise."""
        return self.erreur(self.message, raison=f"{self.prefixe_raison}_{cas}")

    def purger(self, db: Session, quand: datetime | None = None) -> None:
        """Supprime les lignes échues, dans la transaction de `db`."""
        db.execute(
            delete(self.modele)
            .where(self.modele.expire_at <= (quand or instant()))
            .execution_options(synchronize_session=False)
        )

    def emettre(self, **colonnes: Any) -> str:
        """Crée la ligne de `colonnes` ; rend le jeton qui la désigne.

        L'appelant est responsable d'avoir vérifié la signature et la permission : ce module ne
        fait qu'enregistrer ce qu'on lui donne. La ligne est validée **dans sa propre
        transaction** : le lien rendu à la carte doit désigner une ligne qui existe, même si la
        requête échoue ensuite.
        """
        jeton = secrets.token_urlsafe(OCTETS_JETON)
        quand = instant()
        expire_at = quand + timedelta(seconds=self.duree_secondes)
        with SessionLocal.begin() as db:
            self.purger(db, quand)
            db.add(self.modele(nonce_hash=empreinte_sha256(jeton), expire_at=expire_at, **colonnes))
        return jeton

    def reclamer(
        self,
        db: Session,
        jeton: str,
        *colonnes: Any,
        prolonger_secondes: int | None = None,
    ) -> Row[Any] | None:
        """Réclame la ligne de `jeton` dans la transaction de `db` ; rend `colonnes`, ou `None`.

        **Le seul point qui fait l'usage unique**, et c'est la base qui tranche. Avec
        `prolonger_secondes`, l'échéance est reportée d'autant : la ligne vit alors le temps de
        l'étape suivante (la confirmation d'un liage).
        """
        quand = instant()
        valeurs: dict[str, Any] = {"consomme_at": quand}
        if prolonger_secondes is not None:
            valeurs["expire_at"] = quand + timedelta(seconds=prolonger_secondes)
        return db.execute(
            update(self.modele)
            .where(*self._vivant(jeton, quand))
            .values(**valeurs)
            .returning(*colonnes)
            .execution_options(synchronize_session=False)
        ).one_or_none()

    def consommer(
        self, jeton: str, *colonnes: Any, prolonger_secondes: int | None = None
    ) -> Row[Any]:
        """Vérifie **et réclame** le jeton : rend `colonnes` de sa ligne, sinon le refus.

        Aucun repli : un jeton absent, tronqué, inconnu, échu ou rejoué ne donne pas une
        ligne « probable », il donne une erreur dont la raison dit lequel des cas — sauf
        l'inconnu et l'échu déjà purgé, que rien ne distingue plus.

        Dire « échu » ou « déjà utilisé » ne renseigne que le détenteur d'un jeton qui a
        existé : l'empreinte ne se trouve qu'à partir du jeton lui-même.
        """
        self._exiger_lisible(jeton)
        cas = CAS_INVALIDE
        with SessionLocal.begin() as db:
            ligne = self.reclamer(db, jeton, *colonnes, prolonger_secondes=prolonger_secondes)
            if ligne is None:
                cas = self._cas_du_refus(db, jeton)
            self.purger(db)

        if ligne is None:
            raise self._refus_journalise(cas)
        return ligne

    def lire(self, jeton: str, *colonnes: Any) -> Row[Any]:
        """Vérifie le jeton **sans le réclamer** : rend `colonnes` de sa ligne, sinon le refus.

        Mêmes refus que `consommer` — illisible, inconnu, échu, déjà utilisé —, mais la ligne
        reste utilisable : de quoi préparer l'usage du lien (la page de dépôt pré-remplit son
        formulaire) sans le brûler. Seul `consommer` fait l'usage unique.
        """
        self._exiger_lisible(jeton)
        cas = CAS_INVALIDE
        with SessionLocal() as db:
            ligne = db.execute(
                select(*colonnes).where(*self._vivant(jeton, instant()))
            ).one_or_none()
            if ligne is None:
                cas = self._cas_du_refus(db, jeton)

        if ligne is None:
            raise self._refus_journalise(cas)
        return ligne

    def _vivant(self, jeton: str, quand: datetime) -> tuple[Any, ...]:
        """La ligne de `jeton`, ni réclamée ni échue à `quand` — critère unique de `reclamer` et
        de `lire`, pour qu'un lien lisible soit toujours un lien consommable."""
        return (
            self.modele.nonce_hash == empreinte_sha256(jeton),
            self.modele.consomme_at.is_(None),
            self.modele.expire_at > quand,
        )

    def _exiger_lisible(self, jeton: object) -> None:
        """Refuse un jeton qui n'a pas la forme d'un jeton, en journalisant cette forme."""
        if not isinstance(jeton, str) or not _MOTIF_JETON.fullmatch(jeton):
            self._journaliser_illisible(jeton)
            raise self.refus(CAS_ILLISIBLE)

    def _refus_journalise(self, cas: str) -> AppError:
        """Le refus de `cas`, journalisé."""
        logger.warning(f"{self.libelle} refusé", extra={"service": "hubspot", "raison": cas})
        return self.refus(cas)

    def _journaliser_illisible(self, jeton: object) -> None:
        """Journalise la **forme** d'un jeton illisible — longueur, caractères hors alphabet —,
        jamais sa valeur : de quoi reconnaître ce qu'un intermédiaire a accolé au lien (AUTH-09).
        Les caractères forment une liste bornée (la route est ouverte sans session) : en chaîne,
        le formatter pourrait masquer `?…` comme une query string (`core/logging.py`)."""
        texte = jeton if isinstance(jeton, str) else ""
        hors_alphabet = sorted(set(_HORS_ALPHABET.findall(texte)))
        logger.warning(
            f"{self.libelle} refusé",
            extra={
                "service": "hubspot",
                "raison": CAS_ILLISIBLE,
                "longueur": len(jeton) if isinstance(jeton, str) else None,
                "caracteres_hors_alphabet": hors_alphabet[:_CARACTERES_JOURNALISES],
            },
        )

    def _cas_du_refus(self, db: Session, jeton: str) -> str:
        """Pourquoi la réclamation n'a rien trouvé : déjà utilisé, échu, ou inconnu."""
        existante = db.execute(
            select(self.modele.consomme_at, self.modele.expire_at).where(
                self.modele.nonce_hash == empreinte_sha256(jeton)
            )
        ).one_or_none()
        if existante is None:
            return CAS_INVALIDE
        if existante.consomme_at is not None:
            return CAS_DEJA_UTILISE
        if en_utc(existante.expire_at) <= instant():
            return CAS_EXPIRE
        # Inatteignable hors course : la ligne vient d'être réclamée par une autre requête.
        return CAS_DEJA_UTILISE

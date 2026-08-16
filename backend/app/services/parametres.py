"""Paramètres applicatifs persistés — ADM-04 (`DATABASE.md` §4.8).

Table à clé naturelle, valeur JSON libre : « extensible au fil du développement » (ADM-04)
signifie qu'ajouter un paramètre ne doit demander ni migration ni changement de contrat.

Le critère d'acceptation d'ADM-04 est explicite — « valeur relue après redémarrage de
l'application » : la valeur vit en base, jamais dans un cache mémoire du processus.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import Principal
from app.core.errors import invalid_request, not_found
from app.models import Parametre
from app.services import audit

#: Clés en `snake_case`, éventuellement pointées (`taux.frais_gestion`). Contrainte pour que
#: les clés restent utilisables comme identifiants côté front et lisibles dans l'audit.
_MOTIF_CLE: Final[re.Pattern[str]] = re.compile(r"\A[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*\Z")
_LONGUEUR_MAX_CLE: Final[int] = 80


def _valider_cle(cle: str) -> str:
    if not isinstance(cle, str) or not _MOTIF_CLE.match(cle) or len(cle) > _LONGUEUR_MAX_CLE:
        raise invalid_request(
            f"Clé de paramètre invalide : « {cle} ».",
            cle=cle,
            attendu="minuscules, chiffres et « _ », segments séparés par des points",
        )
    return cle


def lister(db: Session) -> Sequence[Parametre]:
    """Tous les paramètres, triés par clé."""
    return db.execute(select(Parametre).order_by(Parametre.cle)).scalars().all()


def chercher(db: Session, cle: str) -> Parametre | None:
    """Paramètre par clé, ou `None`."""
    return db.get(Parametre, _valider_cle(cle))


def obtenir(db: Session, cle: str) -> Parametre:
    """Paramètre par clé, ou 404 explicite."""
    parametre = chercher(db, cle)
    if parametre is None:
        raise not_found("Paramètre introuvable.", cle=cle)
    return parametre


def valeur(db: Session, cle: str, defaut: Any = None) -> Any:
    """Valeur d'un paramètre, ou `defaut` s'il n'est pas défini.

    Accès de confort pour le code métier : un paramètre absent est un état normal — la page
    Paramètres se remplit au fil du temps — et ne doit pas faire échouer un traitement.
    """
    parametre = chercher(db, cle)
    return defaut if parametre is None else parametre.valeur


def definir(
    db: Session,
    *,
    cle: str,
    valeur: Any,
    principal: Principal,
    request: Any = None,
) -> Parametre:
    """Crée ou met à jour un paramètre, et journalise le changement.

    L'audit conserve l'ancienne et la nouvelle valeur (rédigées par `audit.rediger`) : un
    paramètre modifie le comportement du système, savoir qui l'a changé et depuis quoi est
    ce qui rend un incident diagnosticable.
    """
    _valider_cle(cle)

    parametre = db.get(Parametre, cle)
    ancienne = None if parametre is None else parametre.valeur
    creation = parametre is None

    if parametre is None:
        parametre = Parametre(cle=cle, valeur=valeur, updated_at=datetime.now(UTC))
        db.add(parametre)
    else:
        parametre.valeur = valeur
        parametre.updated_at = datetime.now(UTC)
    db.flush()

    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_PARAMETRE_MODIFICATION,
        cible_type=audit.CIBLE_PARAMETRE,
        cible_id=cle,
        details={"creation": creation, "valeur_avant": ancienne, "valeur_apres": valeur},
        request=request,
    )
    return parametre

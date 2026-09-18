"""Paramètres applicatifs persistés — ADM-04 (`DATABASE.md` §4.8).

Table à clé naturelle, valeur JSON libre : « extensible au fil du développement » (ADM-04)
signifie qu'ajouter un paramètre ne doit demander ni migration ni changement de contrat.

Le critère d'acceptation d'ADM-04 est explicite — « valeur relue après redémarrage de
l'application » : la valeur vit en base, jamais dans un cache mémoire du processus.

Valeur libre **sauf** pour les clés que le code consomme et dont les valeurs admises sont
connues (`_VALIDATEURS`) : celles-là sont validées **à l'écriture** (`422`). Accepter une valeur
que le consommateur ignorera ensuite en silence — « signé » accentué, retombé en « brouillon »
à l'import — c'est laisser croire à un réglage qui n'a aucun effet.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import Principal
from app.core.constants import STATUTS_DOCUMENT
from app.core.db import conflit_si_doublon
from app.core.errors import CODE_VALIDATION_ERROR, AppError, conflict, invalid_request, not_found
from app.models import Parametre
from app.services import audit

#: Statut attribué aux documents importés sans statut explicite (ADM-02, §15.3) — lu par
#: `services/documents.py::statut_import_par_defaut`.
CLE_STATUT_IMPORT: Final[str] = "documents.statut_import_defaut"

#: Seuil de fraîcheur du JSON d'étude, en heures (MET-10) — lu par
#: `services/etudes_json.py::seuil_fraicheur_secondes`, repli sur 24 h s'il est absent.
CLE_SEUIL_FRAICHEUR_HEURES: Final[str] = "seuil.fraicheur_heures"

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


def _valeur_refusee(cle: str, message: str, **details: Any) -> AppError:
    """`422` sur `valeur`, dans la forme des erreurs de validation de corps (`details.errors`)."""
    return AppError(
        CODE_VALIDATION_ERROR,
        message,
        422,
        {
            "errors": [{"loc": ["body", "valeur"], "type": "valeur_non_admise", "msg": message}],
            "cle": cle,
            **details,
        },
    )


def _valider_statut_import(cle: str, valeur: Any) -> None:
    """Un statut du domaine de la base, **tel qu'il est stocké** : `signe`, pas « signé »."""
    if not isinstance(valeur, str) or valeur not in STATUTS_DOCUMENT:
        raise _valeur_refusee(
            cle,
            "Statut inconnu : valeurs admises « " + " », « ".join(STATUTS_DOCUMENT) + " » "
            "(sans accent).",
            valeurs_admises=list(STATUTS_DOCUMENT),
        )


def seuil_heures_valide(valeur: Any) -> bool:
    """Nombre d'heures strictement positif et fini — `True` n'est pas un nombre ici."""
    return (
        isinstance(valeur, (int, float))
        and not isinstance(valeur, bool)
        and math.isfinite(valeur)
        and valeur > 0
    )


def _valider_seuil_fraicheur(cle: str, valeur: Any) -> None:
    if not seuil_heures_valide(valeur):
        raise _valeur_refusee(
            cle, "Le seuil de fraîcheur est un nombre d'heures strictement positif (ex. 24)."
        )


#: Clés consommées par le code, avec la validation de leur valeur. Toute autre clé reste libre
#: (ADM-04 : « extensible au fil du développement »).
_VALIDATEURS: Final[dict[str, Callable[[str, Any], None]]] = {
    CLE_STATUT_IMPORT: _valider_statut_import,
    CLE_SEUIL_FRAICHEUR_HEURES: _valider_seuil_fraicheur,
}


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


def _valider_ecriture(cle: str, valeur: Any) -> None:
    """Clé bien formée (`400`), puis valeur admise pour une clé connue (`422`)."""
    _valider_cle(cle)
    validateur = _VALIDATEURS.get(cle)
    if validateur is not None:
        validateur(cle, valeur)


def _journaliser(
    db: Session,
    principal: Principal,
    *,
    cle: str,
    creation: bool,
    ancienne: Any,
    valeur: Any,
    request: Any,
) -> None:
    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_PARAMETRE_MODIFICATION,
        cible_type=audit.CIBLE_PARAMETRE,
        cible_id=cle,
        details={"creation": creation, "valeur_avant": ancienne, "valeur_apres": valeur},
        request=request,
    )


def creer(
    db: Session,
    *,
    cle: str,
    valeur: Any,
    principal: Principal,
    request: Any = None,
) -> Parametre:
    """Crée un paramètre **qui n'existe pas encore** — `409` sinon, sans rien écraser (ADM-04).

    Pendant strict de `definir` pour l'écran de création : deux administrateurs créant la même
    clé en même temps ne doivent pas s'écraser l'un l'autre. Le contrôle préalable donne un
    message précis ; la clé primaire tranche la course que ce contrôle laisse passer.
    Journalisé comme une écriture de paramètre (`parametre.modification`, `creation: true`).
    """
    _valider_ecriture(cle, valeur)
    if db.get(Parametre, cle) is not None:
        raise conflict("Un paramètre porte déjà cette clé.", cle=cle)

    parametre = Parametre(cle=cle, valeur=valeur, updated_at=datetime.now(UTC))
    db.add(parametre)
    with conflit_si_doublon("Un paramètre porte déjà cette clé.", cle=cle):
        db.flush()

    _journaliser(
        db, principal, cle=cle, creation=True, ancienne=None, valeur=valeur, request=request
    )
    return parametre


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

    Une clé de `_VALIDATEURS` dont la valeur n'est pas admise est refusée en `422` **avant**
    toute écriture : ni ligne, ni entrée d'audit.
    """
    _valider_ecriture(cle, valeur)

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

    _journaliser(
        db,
        principal,
        cle=cle,
        creation=creation,
        ancienne=ancienne,
        valeur=valeur,
        request=request,
    )
    return parametre

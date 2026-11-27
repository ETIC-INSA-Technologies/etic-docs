"""Tri des listes paginées — un seul mécanisme pour tous les explorateurs.

Chaque liste déclare, dans son service, la table `clé de tri → colonnes ORM`. Le routeur
expose ces clés en `Literal` (contrat OpenAPI, d'où le front dérive ses en-têtes triables),
et `ordonner()` traduit la paire `(tri, sens)` en clauses `ORDER BY`.

Deux règles valent pour toutes les listes :

- les valeurs absentes (`NULL`) vont **en fin de liste** quel que soit le sens : un acteur
  système sans identifiant ou une incohérence encore ouverte ne doivent pas s'intercaler en
  tête d'un tri ascendant. La clause `NULLS LAST` n'est posée **que là où un `NULL` peut
  survenir** — colonne nullable, ou colonne d'une table jointe en externe
  (`jointure_externe`) : sur une colonne `NOT NULL`, elle ne change rien au résultat mais
  empêche PostgreSQL de parcourir un index B-tree à rebours (`DESC NULLS LAST` n'est pas
  l'ordre inverse de l'index), et chaque page triait alors toute la table ;
- l'identifiant technique clôt toujours l'ordre, en **départage** : deux lignes de même
  clé (même horodatage, même statut) gardent un rang déterministe d'une page à l'autre,
  sans quoi la pagination saute ou répète des lignes.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import ColumnElement, Select, func, nulls_last, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.expression import UnaryExpression


@dataclass(frozen=True, slots=True)
class _JointureExterne:
    colonne: ColumnElement[Any]


def jointure_externe(colonne: ColumnElement[Any]) -> _JointureExterne:
    """Marque une colonne lue à travers une jointure **externe** : `NULL` possible (sans ligne
    jointe) même si la colonne est `NOT NULL` dans sa table."""
    return _JointureExterne(colonne)


#: Colonnes ORM à trier, dans l'ordre, pour une clé de tri.
Colonnes = Sequence[ColumnElement[Any] | _JointureExterne]


def _clause(colonne: ColumnElement[Any] | _JointureExterne, *, descendant: bool) -> Any:
    nulle_possible = isinstance(colonne, _JointureExterne) or bool(
        getattr(getattr(colonne, "expression", colonne), "nullable", True)
    )
    if isinstance(colonne, _JointureExterne):
        colonne = colonne.colonne
    clause = colonne.desc() if descendant else colonne.asc()
    return nulls_last(clause) if nulle_possible else clause


def ordonner(
    tris: Mapping[str, Colonnes],
    *,
    tri: str,
    sens: str,
    departage: ColumnElement[Any],
) -> list[UnaryExpression[Any]]:
    """Clauses `ORDER BY` pour `tri`/`sens`, départagées par `departage`.

    `tri` est déjà validé par le routeur (`Literal` du contrat) : une clé inconnue ici est une
    incohérence entre le contrat et le service, pas une saisie utilisateur — d'où le `KeyError`
    laissé remonter plutôt qu'un repli silencieux sur un tri par défaut.
    """
    descendant = sens == "desc"
    ordre: list[UnaryExpression[Any]] = [
        _clause(colonne, descendant=descendant) for colonne in tris[tri]
    ]
    ordre.append(departage.desc() if descendant else departage.asc())
    return ordre


def paginer(
    db: Session,
    requete: Select[Any],
    *,
    ordre: Sequence[Any],
    limit: int,
    offset: int,
    affichage: Callable[[Select[Any]], Select[Any]] | None = None,
) -> tuple[Sequence[Any], int]:
    """Une page de `requete` et le nombre total de ses lignes — le chemin de toutes les listes.

    `requete` ne porte que les **filtres**, écrits une fois : le total les compte en
    sous-requête, et la page en dérive. `affichage` ajoute ensuite ce qui ne sert qu'à la page —
    jointure de tri, chargement des relations affichées — sans alourdir le comptage.
    """
    total = db.scalar(select(func.count()).select_from(requete.subquery()))
    page = requete if affichage is None else affichage(requete)
    lignes = db.execute(page.order_by(*ordre).limit(limit).offset(offset)).scalars().all()
    return lignes, int(total or 0)


#: Lettres accentuées et leur lettre de base, rang pour rang, pour `translate()` (fonction de
#: PostgreSQL, déclarée aussi à SQLite par `app.core.db`). `ILIKE` ignore déjà la casse ;
#: l'apostrophe typographique devient droite (« L’Oréal » comme « L'Oréal »).
ACCENTUEES = "àâäáãåçéèêëíìîïñóòôöõúùûüýÿÀÂÄÁÃÅÇÉÈÊËÍÌÎÏÑÓÒÔÖÕÚÙÛÜÝŸ’"
SANS_ACCENT = "aaaaaaceeeeiiiinooooouuuuyyAAAAAACEEEEIIIINOOOOOUUUUYY'"
_SANS_ACCENT = str.maketrans(ACCENTUEES, SANS_ACCENT)


def motif_recherche(texte: str) -> str:
    """Motif `ILIKE` « contient », les jokers de la saisie neutralisés.

    Un membre qui tape `100%` cherche ce texte-là, pas « tout ce qui commence par 100 ».
    À utiliser avec `ilike(motif, escape="\\\\")`.
    """
    echappe = texte.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{echappe}%"


def contient(colonne: ColumnElement[Any], saisie: str) -> ColumnElement[bool]:
    """Vrai si `colonne` contient la saisie, sans tenir compte de la casse ni des accents :
    « oreal » trouve « L'Oréal ». La recherche libre de toutes les listes."""
    motif = motif_recherche(saisie.strip().translate(_SANS_ACCENT))
    sans_accent = func.translate(colonne, ACCENTUEES, SANS_ACCENT)
    return sans_accent.ilike(motif, escape="\\")

"""Tri des listes paginées — un seul mécanisme pour tous les explorateurs.

Chaque liste déclare, dans son service, la table `clé de tri → colonnes ORM`. Le routeur
expose ces clés en `Literal` (contrat OpenAPI, d'où le front dérive ses en-têtes triables),
et `ordonner()` traduit la paire `(tri, sens)` en clauses `ORDER BY`.

Deux règles valent pour toutes les listes :

- les valeurs absentes (`NULL`) vont **en fin de liste** quel que soit le sens : un acteur
  système sans identifiant ou une incohérence encore ouverte ne doivent pas s'intercaler en
  tête d'un tri ascendant ;
- l'identifiant technique clôt toujours l'ordre, en **départage** : deux lignes de même
  clé (même horodatage, même statut) gardent un rang déterministe d'une page à l'autre,
  sans quoi la pagination saute ou répète des lignes.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Literal

from sqlalchemy import ColumnElement, nulls_last
from sqlalchemy.sql.expression import UnaryExpression

#: Sens d'un tri — miroir de `schemas.common.SensTri`.
Sens = Literal["asc", "desc"]

#: Colonnes ORM à trier, dans l'ordre, pour une clé de tri.
Colonnes = Sequence[ColumnElement[Any]]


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
        nulls_last(colonne.desc() if descendant else colonne.asc()) for colonne in tris[tri]
    ]
    ordre.append(departage.desc() if descendant else departage.asc())
    return ordre


def motif_recherche(texte: str, *, prefixe: bool = False) -> str:
    """Motif `ILIKE` « contient » (ou « commence par »), les jokers de la saisie neutralisés.

    Un membre qui tape `100%` cherche ce texte-là, pas « tout ce qui commence par 100 ».
    À utiliser avec `ilike(motif, escape="\\\\")`.
    """
    echappe = texte.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"{echappe}%" if prefixe else f"%{echappe}%"

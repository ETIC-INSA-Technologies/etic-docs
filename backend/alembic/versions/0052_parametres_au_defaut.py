"""Paramètres : un réglage égal à son défaut n'est plus enregistré (ADM-04).

Revision ID: 0052
Revises: 0051
Create Date: 2026-11-08

Un réglage que le code consomme vaut son défaut tant que sa clé n'est pas enregistrée ;
l'enregistrer au défaut, c'est le figer : un défaut changé dans le code ne s'applique plus. Le
seed posait ces défauts, et rétablir un réglage les réécrivait. Désormais `PUT
/parametres/{cle}` supprime la clé quand la valeur est le défaut, et le seed ne les pose plus.

Cette migration met les bases existantes en conformité : chaque clé du registre enregistrée à
sa valeur par défaut est supprimée — ce qui ne change pas la valeur en vigueur. Défauts recopiés
de `services/parametres.py::REGLAGES` tels qu'ils sont à cette révision (une migration n'importe
pas `app.*`, DATABASE.md §8).

`downgrade` : chacune de ces clés est recréée à son défaut là où elle manque, sans toucher une
valeur réglée — ce qui ne change aucune valeur en vigueur. (Le seed d'avant ne posait pas les
deux réglages de signature ; les recréer est sans effet.)
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Final

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0052"
down_revision: str | None = "0051"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
_PARAMETRES = sa.table(
    "parametres",
    sa.column("cle", sa.Text),
    sa.column("valeur", _JSON),
)

#: Défaut de chaque clé du registre qui en a un, à cette révision.
DEFAUTS: Final[dict[str, Any]] = {
    "seuil.fraicheur_heures": 24.0,
    "pourcentage.frais_gestion_defaut": 15.0,
    "pourcentage.eco_participation_defaut": 3.0,
    "pourcentage.acompte_defaut": 30.0,
    "montant.prix_jeh_defaut": 450.0,
    "duree_recette_intermediaire_semaines": 1,
    "duree_recette_finale_semaines": 2,
    "delai_validite_proposition_jours": 30,
    "ia.modele": "claude-sonnet-5-5",
    "ia.effort": "low",
    "signature.validite_jours": 30,
    "signature.rappel_expiration_jours": 5,
}


def au_defaut(cle: str, valeur: Any) -> bool:
    """`valeur` est le défaut de `cle` : 24 et 24.0 le sont tous deux, `True` n'est pas 1."""
    if cle not in DEFAUTS or isinstance(valeur, bool):
        return False
    return bool(valeur == DEFAUTS[cle])


def upgrade() -> None:
    connexion = op.get_bind()
    lignes = connexion.execute(
        sa.select(_PARAMETRES.c.cle, _PARAMETRES.c.valeur).where(
            _PARAMETRES.c.cle.in_(list(DEFAUTS))
        )
    )
    a_supprimer = [cle for cle, valeur in lignes if au_defaut(cle, valeur)]
    if a_supprimer:
        connexion.execute(sa.delete(_PARAMETRES).where(_PARAMETRES.c.cle.in_(a_supprimer)))


def downgrade() -> None:
    connexion = op.get_bind()
    presentes = set(
        connexion.execute(
            sa.select(_PARAMETRES.c.cle).where(_PARAMETRES.c.cle.in_(list(DEFAUTS)))
        ).scalars()
    )
    manquantes = [
        {"cle": cle, "valeur": valeur} for cle, valeur in DEFAUTS.items() if cle not in presentes
    ]
    if manquantes:
        connexion.execute(sa.insert(_PARAMETRES), manquantes)

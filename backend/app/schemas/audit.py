"""Contrat public du journal d'audit (NFR-04) — **lecture seule**.

Aucun schéma d'entrée n'est défini ici, et c'est délibéré : le journal n'est pas modifiable
via l'API (`ARCHITECTURE.md` §10). L'absence de modèle d'écriture rend la règle visible
dans le contrat lui-même, en plus de l'absence d'endpoint et de la restriction
`INSERT`/`SELECT` des droits PostgreSQL (`DATABASE.md` §9).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, computed_field

from app.core import libelles
from app.core.libelles import libelle

ActeurType = Literal["membre", "systeme"]

#: Clés de tri du journal (`?tri=`). Miroir de `services.audit.TRIS` — un test garde les deux
#: alignés. `horodatage` est le tri par défaut, du plus récent au plus ancien.
TriAudit = Literal["horodatage", "acteur_id", "action", "cible_type", "cible_id"]


class ActeurAuditOut(BaseModel):
    """Un auteur présent au journal, choix du filtre par auteur (`GET /audit/acteurs`)."""

    acteur_type: ActeurType
    #: `membre_id` ETIC Members ; `null` pour l'acteur système.
    acteur_id: str | None = None
    #: Nom lu dans l'annuaire (`display_name` : « Prénom Nom », ou le titre d'un compte
    #: fonctionnel) ; `null` pour l'acteur système, ou si l'annuaire ne l'a pas dit.
    acteur_nom: str | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def acteur_type_libelle(self) -> str:
        """Nature de l'auteur telle qu'elle s'affiche (`core/libelles.py`)."""
        return libelle(libelles.ACTEURS_AUDIT, self.acteur_type)


class EvenementAuditOut(BaseModel):
    """Une entrée du journal (`DATABASE.md` §4.7)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    horodatage: datetime
    acteur_type: ActeurType
    #: `membre_id` ETIC Members ; `null` pour une action système. Aucun nom ni email n'est
    #: conservé (NFR-05) : l'identité se résout à la demande auprès d'ETIC Members.
    acteur_id: str | None = None
    #: Nom de l'acteur, lu dans l'annuaire à l'affichage (`services/noms_membres.py`) ;
    #: `null` pour une action système, ou si l'annuaire ne l'a pas dit.
    acteur_nom: str | None = None
    action: str
    cible_type: str
    cible_id: str
    #: Contexte complémentaire, valeurs sensibles déjà rédigées à l'écriture.
    details: dict[str, Any] | None = None
    #: Identifiant de corrélation de la requête d'origine (NFR-08).
    correlation_id: str | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def action_libelle(self) -> str:
        """Action telle qu'elle s'affiche ; hors vocabulaire, l'action brute."""
        return libelle(libelles.ACTIONS_AUDIT, self.action)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def acteur_type_libelle(self) -> str:
        """Nature de l'auteur telle qu'elle s'affiche (`core/libelles.py`)."""
        return libelle(libelles.ACTEURS_AUDIT, self.acteur_type)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def cible_libelle(self) -> str:
        """Type de la cible tel qu'il s'affiche ; hors vocabulaire, le type brut."""
        return libelle(libelles.CIBLES_AUDIT, self.cible_type)

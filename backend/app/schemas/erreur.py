"""Contrat public du journal des erreurs (cahier ADM-07, `DATABASE.md` §4.21)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

from app.core import libelles
from app.core.libelles import libelle

#: Miroirs de `core/constants.py` (`NIVEAUX_ERREUR`, `DOMAINES_ERREUR`, `SERVICES_ERREUR`) — un
#: test garde les trois alignés.
NiveauErreur = Literal["info", "warning", "error", "critical"]
DomaineErreur = Literal[
    "signature",
    "slack",
    "phasage",
    "generation",
    "synchronisation",
    "authentification",
    "api",
    "systeme",
]
ServiceErreur = Literal["hubspot", "google", "slack", "signature", "ia", "etic_members"]

#: Clés de tri (`?tri=`). Miroir de `services.journal_erreurs.TRIS`.
TriErreurs = Literal[
    "derniere_occurrence", "premiere_occurrence", "occurrences", "niveau", "domaine", "service"
]


class ErreurOut(BaseModel):
    """Une erreur du journal et ses occurrences."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    niveau: NiveauErreur
    domaine: DomaineErreur
    service: ServiceErreur | None = None
    code: str | None = None
    #: Logger émetteur et emplacement dans le code (`module:ligne`).
    logger: str
    source: str | None = None
    #: Message, contexte et trace de la dernière occurrence, masqués à l'écriture (NFR-08).
    message: str
    details: dict[str, Any] | None = None
    trace: str | None = None
    correlation_id: str | None = None
    occurrences: int
    premiere_occurrence: datetime
    derniere_occurrence: datetime
    traitee_le: datetime | None = None
    #: `membre_id` ETIC Members de qui l'a marquée traitée.
    traitee_par: str | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def niveau_libelle(self) -> str:
        return libelle(libelles.NIVEAUX_ERREUR, self.niveau)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def domaine_libelle(self) -> str:
        return libelle(libelles.DOMAINES_ERREUR, self.domaine)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def service_libelle(self) -> str | None:
        return None if self.service is None else libelle(libelles.SERVICES_ERREUR, self.service)


class TraitementErreursIn(BaseModel):
    """Erreurs ouvertes à marquer traitées : celles de `ids`, sinon toutes celles des filtres
    (aucun filtre : toutes les erreurs ouvertes)."""

    model_config = ConfigDict(extra="forbid")

    ids: list[int] | None = Field(default=None, min_length=1, max_length=200)
    niveau: NiveauErreur | None = None
    domaine: DomaineErreur | None = None
    service: ServiceErreur | None = None
    recherche: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _ids_ou_filtres(self) -> TraitementErreursIn:
        if self.ids is not None and (self.niveau or self.domaine or self.service or self.recherche):
            raise ValueError("Des erreurs désignées par leur identifiant, ou par des filtres.")
        return self


class TraitementErreursOut(BaseModel):
    #: Nombre d'erreurs marquées traitées par la requête (les déjà traitées ne comptent pas).
    traitees: int

"""Enveloppes transverses du contrat public — `ARCHITECTURE.md` §3.3.

Contient la pagination, l'accuse de reception generique et la **declaration OpenAPI** de
l'enveloppe d'erreur. Cette derniere n'est pas ce qui *produit* les reponses d'erreur (c'est
`app.core.errors`, qui ne depend d'aucun schema pour respecter la separation des couches) : elle
la *decrit*, afin que le front en derive ses types et branche sa logique sur `error.code`.

    /!\\ Les deux representations doivent rester alignees. Un code ajoute dans
    `app.core.errors` sans entree correspondante ici reste invisible du front.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

#: Sens d'un tri de liste (`?tri=…&sens=…`). Les cles de tri, elles, sont propres a chaque
#: liste et declarees dans son schema (`TriEtudes`, `TriAudit`...) : le front en derive les
#: en-tetes de colonne triables, sans rien deviner.
SensTri = Literal["asc", "desc"]

#: Configuration des schemas de sortie qui portent des valeurs par defaut. Un champ a valeur
#: par defaut est toujours serialise : il est donc declare **requis** dans l'OpenAPI, pour que
#: ni l'admin ni la carte n'aient a prevoir l'absence d'un champ qui ne manque jamais.
SORTIE_COMPLETE = ConfigDict(json_schema_serialization_defaults_required=True)


# Syntaxe generique PEP 695 (Python 3.12), supportee par Pydantic v2 : `Paginated[EtudeOut]`
# s'utilise exactement comme avec l'ancienne forme `Generic[T]`.
class Paginated[T](BaseModel):
    """Enveloppe unique de pagination — `{ items, total, limit, offset }`.

    `total` est le nombre total d'elements correspondant au filtre, **avant** decoupage : c'est
    ce dont le front a besoin pour afficher une pagination, et le seul chiffre qu'il ne peut pas
    deduire de la page recue.
    """

    items: list[T]
    total: int = Field(ge=0, description="Nombre total d'elements correspondant au filtre.")
    limit: int = Field(ge=1, description="Taille de page demandee.")
    offset: int = Field(ge=0, description="Index du premier element de la page.")


class OkResponse(BaseModel):
    """Accuse de reception d'une action sans corps de reponse utile.

    Prefere a un `204 No Content` : le front utilise un client HTTP unique qui parse toujours un
    corps JSON (`ARCHITECTURE.md` §8), et une reponse vide y est un cas particulier de plus.
    """

    ok: bool = True


class HealthOut(BaseModel):
    """Reponse de `GET /api/health` (DEP-01).

    Sonde publique : rien d'autre que « vivant ». L'environnement et la version n'y figurent
    pas — ils n'aident qu'a cibler une attaque, et aucune sonde ne les lit.
    """

    status: str = Field(description="`ok` lorsque le processus repond.")


class ErrorBody(BaseModel):
    """Contenu de la cle `error` de toute reponse d'erreur."""

    code: str = Field(
        description=(
            "Code machine stable, en anglais. Le front branche sa logique dessus. "
            "Valeurs : unauthenticated, forbidden, not_found, conflict, validation_error, "
            "invalid_request, payload_too_large, rate_limited, internal_error, "
            "not_implemented, invalid_deal_name, study_number_mismatch, json_schema_invalid, "
            "invalid_status_transition, account_link_required, external_service_unavailable."
        )
    )
    message: str = Field(description="Message destine a l'utilisateur, en francais.")
    details: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Contexte structure exploitable par le front "
            "(`required_permission`, `service`, `errors`...). Toujours present, parfois vide."
        ),
    )


class ErrorEnvelope(BaseModel):
    """Forme unique de toute reponse d'erreur de l'API."""

    error: ErrorBody


def _reponse(description: str) -> dict[str, Any]:
    return {"model": ErrorEnvelope, "description": description}


# Declare une seule fois, sur le routeur `api_v1` (`app/api/v1/__init__.py`) : sans cette
# declaration, l'OpenAPI ne decrit que le cas nominal et le front doit deviner la forme des
# erreurs.
#
# 502 en fait partie : les gardes interrogent ETIC Members a chaque requete, et les routes
# metier HubSpot ou Drive. 400 et 501 n'y figurent pas : propres a quelques routes (requetes
# incoherentes, stubs), ils ne sont pas declares — l'enveloppe, elle, est la meme.
REPONSES_ERREUR: dict[int | str, dict[str, Any]] = {
    401: _reponse("Non authentifie — session absente, expiree ou revoquee (`unauthenticated`)."),
    403: _reponse("Permission insuffisante (`forbidden`, `details.required_permission`)."),
    404: _reponse("Ressource introuvable (`not_found`)."),
    409: _reponse("Conflit d'unicite ou de coherence (`conflict` et codes metier 409)."),
    422: _reponse("Validation echouee (`validation_error`, `details.errors`)."),
    500: _reponse("Erreur interne (`internal_error`)."),
    502: _reponse(
        "Service externe indisponible (`external_service_unavailable`, `details.service`)."
    ),
}

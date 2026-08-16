"""Contrat public de l'authentification (AUTH-01, AUTH-02).

Ce qui n'apparaît **jamais** ici : le jeton ETIC Members, le secret d'application, le
`state` du flux SSO. Ils vivent côté session serveur (`auth/session.py`) et ne franchissent
pas la frontière HTTP (`ARCHITECTURE.md` §5.1).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class MeOut(BaseModel):
    """Identité et droits de la session courante (`GET /api/v1/auth/me`).

    Les permissions sont servies pour que l'interface puisse masquer ce qui n'est pas
    permis. Ce masquage est **cosmétique** : le serveur fait autorité, toujours, via
    `require_permission` (`ARCHITECTURE.md` §5.1).
    """

    membre_id: str
    email: str | None = None
    #: Codes plats (`eticdocs.manage`, `eticdocs.read`). `[]` est un état légitime : tout
    #: membre actif peut se connecter, l'identité ne confère aucun droit en soi.
    permissions: list[str] = Field(default_factory=list)
    #: Un superadministrateur ETIC Members a ses permissions déjà développées dans la
    #: liste ci-dessus — le wildcard `*` n'apparaît jamais.
    is_superadmin: bool = False
    origine: Literal["admin", "carte"]

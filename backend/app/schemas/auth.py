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

    Les permissions sont servies pour que l'interface choisisse entre l'admin et la page de
    profil (AUTH-08). Ce choix est **cosmétique** : le serveur fait autorité, toujours, via
    `require_permission` (`ARCHITECTURE.md` §5.1).
    """

    membre_id: str
    email: str | None = None
    #: Libellé prêt à afficher, tel qu'ETIC Members le calcule et le sert dans l'introspection
    #: (`display_name`, `AUTHENTICATION.md` §3.5) : « Prénom Nom » pour une personne, le
    #: **rôle** pour un compte fonctionnel — qui n'a ni prénom ni nom —, l'e-mail à défaut.
    #: Aucune logique de repli n'est réimplémentée ici, et surtout pas une concaténation de
    #: `first_name` + `last_name`, qui laisserait un compte fonctionnel sans nom.
    #:
    #: `None` sur une requête de **carte**, qui ne passe par aucune introspection : l'interface
    #: retombe alors sur `email`, puis sur `membre_id`. Ce n'est **jamais** une donnée
    #: décisionnelle — rien ne s'y autorise, elle ne sert qu'à l'affichage.
    nom_affichage: str | None = None
    #: Codes plats (`eticdocs.manage`, `eticdocs.write`, `eticdocs.read`), implications
    #: comprises (`manage ⇒ write ⇒ read`). `[]` est un état légitime : tout membre actif peut
    #: se connecter, l'identité ne confère aucun droit en soi.
    permissions: list[str] = Field(default_factory=list)
    #: Un superadministrateur ETIC Members a ses permissions déjà développées dans la
    #: liste ci-dessus — le wildcard `*` n'apparaît jamais.
    is_superadmin: bool = False
    origine: Literal["admin", "carte"]

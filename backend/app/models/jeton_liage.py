"""Table `jetons_liage` — liage de compte en cours depuis la carte HubSpot (DATABASE.md §4.11)."""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, bigint_pk


class JetonLiage(CreatedAtMixin, Base):
    """Un liage de compte demandé par la carte, de l'émission du lien à sa confirmation.

    Ligne créée par la garde de la carte quand une requête **signée** arrive sans liaison
    (c'est la signature qui fixe `hubspot_user_id`), réclamée par `/auth/login?liage=…`,
    supprimée à la confirmation, à l'annulation ou à l'abandon — et, faute de quoi, purgée une
    fois `expire_at` passé, à la première écriture suivante sur cette table
    (`auth/liage_carte.py`).

    **Usage unique garanti par la base** : `/auth/login` réclame la ligne par un `UPDATE …
    WHERE consomme_at IS NULL AND expire_at > now` conditionnel ; une seule requête le voit
    aboutir, quel que soit le nombre de processus, et un redémarrage n'oublie rien.

    **Minimisation (NFR-05)** : l'e-mail HubSpot n'est gardé que pour l'afficher sur la page de
    confirmation, et disparaît avec la ligne — quelques minutes au plus. Il ne voyage ni dans
    le lien, ni dans le cookie : le lien ne porte que le nonce, le cookie que `id`.
    """

    __tablename__ = "jetons_liage"

    id: Mapped[int] = bigint_pk()

    #: SHA-256 (hex) du nonce scellé dans le lien — jamais le nonce lui-même : une lecture de
    #: la table ne donne aucun lien utilisable.
    nonce_hash: Mapped[str] = mapped_column(sa.Text, nullable=False, unique=True)

    #: Identifiant utilisateur HubSpot issu de la requête signée (AUTH-03).
    hubspot_user_id: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: E-mail HubSpot (`userEmail` de la requête signée), affiché sur la page de confirmation.
    #: `NULL` si HubSpot ne l'a pas transmis : la page n'affiche alors que l'identifiant.
    email_hubspot: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

    #: Échéance de la ligne : celle du lien (5 min) tant qu'il n'a pas été ouvert, puis celle
    #: du liage en attente de confirmation, reportée au moment de l'ouverture.
    expire_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, index=True
    )

    #: Ouverture du lien par `/auth/login` — `NULL` tant qu'il n'a pas servi.
    consomme_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        # Ni nonce, ni e-mail : un `repr` finit toujours dans une trace.
        return f"<JetonLiage id={self.id!r} expire_at={self.expire_at!r}>"

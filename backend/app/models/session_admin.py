"""Table `sessions_admin` — session serveur de l'admin web (DATABASE.md §4.10, AUTH-01)."""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, bigint_pk


class SessionAdmin(TimestampMixin, Base):
    """Session ouverte par le SSO ETIC Members : les jetons restent ici, jamais dans le cookie.

    Le cookie `eticdocs_session` ne porte qu'une **clé opaque** de 256 bits ; la base n'en garde
    que l'empreinte SHA-256 (`cle_hash`). Une fuite de la table ne donne donc aucune session
    utilisable, et une déconnexion supprime la ligne : un cookie copié avant la déconnexion ne
    rouvre plus rien.

    Les deux jetons sont **chiffrés au repos** (AES-GCM, clé dérivée de `SESSION_SECRET`,
    `auth/session.py`) : la base est sauvegardée par un service tiers (DATABASE.md §1) et le
    jeton de rafraîchissement vaut, côté ETIC Members, une session de 30 jours.

    **Minimisation (NFR-05)** : ni e-mail, ni nom, ni permission — l'identité et les droits sont
    relus par introspection. La ligne disparaît à la déconnexion ou à l'échéance (`expire_at`).
    """

    __tablename__ = "sessions_admin"

    id: Mapped[int] = bigint_pk()

    #: SHA-256 (hex) de la clé portée par le cookie — jamais la clé elle-même.
    cle_hash: Mapped[str] = mapped_column(sa.Text, nullable=False, unique=True)

    #: Identifiant du membre ETIC Members, tel que rendu par `POST /sso/token`.
    membre_id: Mapped[str] = mapped_column(sa.Text, nullable=False)

    jeton_acces_chiffre: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: Toujours émis par ETIC Members : c'est lui qui prolonge la session au-delà du jeton d'accès.
    jeton_rafraichissement_chiffre: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: Échéance du jeton d'accès (`expires_in`) : déclenche le rafraîchissement proactif.
    acces_expire_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)

    #: Fin **absolue** de la session, jamais prolongée par un rafraîchissement.
    expire_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, index=True
    )

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        # Ni clé, ni jeton : un `repr` finit toujours dans une trace.
        return f"<SessionAdmin id={self.id!r} membre_id={self.membre_id!r}>"

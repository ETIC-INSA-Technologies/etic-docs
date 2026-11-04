"""Table `sessions_admin` — session serveur de l'admin web (DATABASE.md §4.10, AUTH-01)."""

from __future__ import annotations

from etic_auth.sqlalchemy import ColonnesSession

from app.models.base import Base, TimestampMixin


class SessionAdmin(ColonnesSession, TimestampMixin, Base):
    """Session ouverte par le SSO ETIC Members : les jetons restent ici, jamais dans le cookie.

    Colonnes et usage : ceux d'`etic_auth` (`ColonnesSession`, `StockageSQLAlchemy`), qui seul
    lit et écrit cette table (`auth/sso.py`). Le cookie ne porte qu'une **clé opaque** ; la base
    n'en garde que l'empreinte SHA-256 (`cle_hash`) : une fuite de la table ne donne aucune
    session utilisable, et une déconnexion supprime la ligne.

    Les deux jetons sont **chiffrés au repos** (AES-GCM, clé dérivée d'`ENCRYPTION_KEY`) : la
    base est sauvegardée par un service tiers (DATABASE.md §1) et le jeton de rafraîchissement
    vaut, côté ETIC Members, une session de 30 jours.

    **Minimisation (NFR-05)** : ni e-mail, ni nom, ni permission — l'identité et les droits sont
    relus par introspection. La ligne disparaît à la déconnexion ou à l'échéance (`expire_at`).
    """

    __tablename__ = "sessions_admin"

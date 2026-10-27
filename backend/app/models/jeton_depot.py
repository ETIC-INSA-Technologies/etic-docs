"""Table `jetons_depot` — lien de dépôt du phasage technique (DATABASE.md §4.15)."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAtMixin, bigint_pk

if TYPE_CHECKING:
    from app.models.etude import Etude


class JetonDepot(CreatedAtMixin, Base):
    """Un lien de dépôt de phasage demandé depuis la carte HubSpot (AUTH-09).

    Même mécanisme que `jetons_liage` (§4.11), pour le même genre de problème : la page de
    dépôt vit sur `docs.etic-insa.com` et n'a ni session admin, ni signature HubSpot. Le lien
    est donc la seule preuve qu'elle présente, et il doit à lui seul dire **quelle étude** et
    **quel membre** — rien de plus, la page n'ouvrant aucune autre donnée ni action.

    Ligne créée par une requête **signée** de la carte (AUTH-03) d'un utilisateur
    `eticdocs.write` ; c'est la signature, puis la liaison de compte, qui fixent `membre_id`.
    Le lien, lui, ne porte qu'un aléa de 256 bits (`auth/jeton_usage_unique.py`), dont seule
    l'empreinte est ici.

    **Usage unique garanti par la base** : le dépôt réclame la ligne par un `UPDATE … WHERE
    consomme_at IS NULL AND expire_at > now` conditionnel, qu'une seule transaction voit
    aboutir, quel que soit le nombre de workers, et qu'un redémarrage n'oublie pas.

    **Rattaché à l'étude** : c'est la ligne qui fixe l'étude, la page de dépôt n'en désigne
    aucune. Les lignes échues sont purgées à la première écriture suivante sur la
    table, sans tâche planifiée.
    """

    __tablename__ = "jetons_depot"

    id: Mapped[int] = bigint_pk()

    #: SHA-256 (hex) du jeton porté par le lien — jamais le jeton lui-même : une lecture de
    #: la table ne donne aucun lien utilisable.
    nonce_hash: Mapped[str] = mapped_column(sa.Text, nullable=False, unique=True)

    etude_id: Mapped[int] = mapped_column(
        sa.BigInteger().with_variant(sa.Integer, "sqlite"),
        # Nom de la base, antérieur à la convention `fk_<table>_<colonne>`.
        sa.ForeignKey("etudes.id", ondelete="CASCADE", name="fk_jetons_depot_etude_id_etudes"),
        nullable=False,
        index=True,
    )

    #: Membre qui a demandé le lien (`membre_id` d'ETIC Members). Le dépôt est journalisé en
    #: son nom (AUTH-09) : la page n'a aucune autre identité à présenter. Ni e-mail ni nom
    #: (NFR-05) — la page de dépôt n'affiche aucune identité.
    membre_id: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: Échéance du lien — de courte durée : le temps d'ouvrir la page et de choisir un fichier.
    expire_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, index=True
    )

    #: Instant où le lien a servi — `NULL` tant qu'il n'a pas été présenté.
    consomme_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)

    etude: Mapped[Etude] = relationship("Etude")

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        # Ni jeton, ni membre : un `repr` finit toujours dans une trace.
        return f"<JetonDepot id={self.id!r} etude_id={self.etude_id!r}>"

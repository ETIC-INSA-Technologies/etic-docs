"""Table `empreintes_requetes_carte` — anti-rejeu des actions de la carte (DATABASE.md §4.12)."""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, bigint_pk


class EmpreinteRequeteCarte(CreatedAtMixin, Base):
    """Une requête signée de la carte déjà consommée par une action non idempotente (NFR-09).

    Ligne créée — **et validée dans sa propre transaction** — par la garde d'action de la carte
    (`auth/hubspot_signature.py`), juste avant que le handler ne travaille. Une seconde
    présentation de la même requête signée bute sur la contrainte d'unicité et reçoit `401`
    sans avoir rien déclenché.

    **Usage unique garanti par la base** : c'est l'`INSERT` qui tranche, jamais une lecture
    suivie d'une écriture — deux requêtes identiques arrivant en même temps sur deux workers
    se départagent sur `uq_empreintes_requetes_carte_empreinte`, et un redémarrage n'oublie
    rien. Même principe que `jetons_liage` (§4.11) et que les codes SSO d'ETIC Members.

    **Rien de personnel, rien de réutilisable** (NFR-05) : ni identité HubSpot, ni chemin, ni
    corps de requête — seulement l'empreinte d'une signature et son échéance. La table se vide
    d'elle-même : les lignes ne survivent pas à la fenêtre de tolérance de la signature.
    """

    __tablename__ = "empreintes_requetes_carte"

    id: Mapped[int] = bigint_pk()

    #: SHA-256 (hex) de la signature v3 de la requête — jamais la signature elle-même. La
    #: signature étant déjà un HMAC de la méthode, de l'URI, du corps et de l'horodatage, son
    #: empreinte désigne **une** requête signée et une seule, sans rien en restituer.
    empreinte: Mapped[str] = mapped_column(sa.Text, nullable=False, unique=True)

    #: Instant au-delà duquel la ligne ne protège plus de rien : l'horodatage signé plus la
    #: tolérance anti-rejeu, c'est-à-dire le moment où la vérification de signature rejette
    #: déjà la requête d'elle-même. Purgée à la première écriture suivante sur la table.
    expire_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, index=True
    )

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        # Pas l'empreinte : un `repr` finit toujours dans une trace.
        return f"<EmpreinteRequeteCarte id={self.id!r} expire_at={self.expire_at!r}>"

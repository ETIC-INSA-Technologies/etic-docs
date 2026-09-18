"""Table `liaisons_compte` — identité de la carte HubSpot (DATABASE.md §4.6)."""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, bigint_pk, check_in

#: Modes d'établissement d'une liaison (AUTH-04, AUTH-05) : rapprochement automatique par
#: l'annuaire — sur `hubspot_id` ou sur l'e-mail —, ou liage explicite par le SSO. Cette liste
#: n'a pas d'équivalent dans `app.core.constants` (`ARCHITECTURE.md` §3.6) : elle est propre à
#: la persistance des liaisons et n'est partagée avec aucune autre couche.
METHODES_LIAISON: tuple[str, ...] = ("rapprochement_email", "rapprochement_hubspot_id", "sso")


class LiaisonCompte(CreatedAtMixin, Base):
    """Association `hubspot_user_id` ↔ membre ETIC Members (AUTH-04, AUTH-05).

    **Minimisation (NFR-05)** : l'email n'est **pas persisté** ici — il n'est utilisé que
    transitoirement lors du rapprochement (seul `jetons_liage` le garde, quelques minutes, le
    temps d'un liage explicite). Les droits (`eticdocs.manage`, `eticdocs.write`,
    `eticdocs.read`) ne sont pas stockés non plus : ils sont résolus auprès d'ETIC Members,
    unique source de vérité.
    """

    __tablename__ = "liaisons_compte"
    __table_args__ = (sa.CheckConstraint(check_in("methode", METHODES_LIAISON), name="methode"),)

    id: Mapped[int] = bigint_pk()

    #: Identifiant utilisateur HubSpot issu de la requête signée (AUTH-03).
    hubspot_user_id: Mapped[str] = mapped_column(sa.Text, nullable=False, unique=True)

    #: Identifiant du membre côté ETIC Members — un membre ↔ un utilisateur HubSpot.
    membre_id: Mapped[str] = mapped_column(sa.Text, nullable=False, unique=True)

    methode: Mapped[str] = mapped_column(sa.Text, nullable=False)

    #: Dernière requête attribuée via cette liaison. `sort_order` la place après
    #: `created_at` (mixin), dans l'ordre de `DATABASE.md` §4.6.
    derniere_utilisation_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True, sort_order=200
    )

    def __repr__(self) -> str:  # pragma: no cover - confort de débogage
        return f"<LiaisonCompte id={self.id!r} membre_id={self.membre_id!r}>"

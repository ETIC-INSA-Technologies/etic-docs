"""Rétribution des intervenants fixée depuis la carte ou l'admin — GEN-08, ADM-06 (cahier §5.5).

Le taux d'un intervenant est la part du prix du JEH facturé au client qui lui revient. Il se
règle dans la fenêtre « Rétribution » de la section « Gestion intervenants » de la carte, comme
les frais se règlent dans la fenêtre « Frais » (HUB-11) : lecture à l'ouverture, écriture à la
confirmation, chacune précédée d'une resynchronisation (MET-10). Un document qui imprime le taux
(RM, RMAV) ne le règle pas : il le lit, et sa génération est refusée tant qu'il n'est pas fixé
(GEN-04).
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.core.constants import (
    TAUX_RETRIBUTION_USUEL_MAX_POURCENT,
    TAUX_RETRIBUTION_USUEL_MIN_POURCENT,
)
from app.schemas.common import SORTIE_COMPLETE
from app.schemas.etude import IdentifiantTransaction


class TauxRetributionOut(BaseModel):
    """Le taux d'un intervenant dans la fenêtre de rétribution (GEN-08).

    `taux_pourcent` est un entier : la fenêtre se règle **par pas de 1 %** (§5.5, CHA-02), et
    un flottant y ferait entrer des taux que personne n'a saisis. `null` tant qu'aucun taux
    n'a été confirmé pour cet intervenant.
    """

    model_config = SORTIE_COMPLETE

    hubspot_contact_id: str
    taux_pourcent: int | None = None
    #: Total de ses JEH sur l'étude (MET-06) : ce que le taux rétribue. `null` si aucune phase
    #: ne le cite encore.
    nb_jeh: int | None = None
    #: Vrai si le taux sort de l'intervalle usuel : l'écran **avertit sans bloquer** (GEN-08).
    inhabituel: bool = False


class FenetreRetributionOut(BaseModel):
    """La fenêtre de rétribution, pré-remplie (GEN-08) : un contrôle par intervenant de l'étude.

    Servie à l'ouverture de la fenêtre et en réponse à la confirmation. Les seuils sont servis
    plutôt que recopiés dans l'écran — le jour où ils changent, ils changent en un seul endroit.
    """

    model_config = SORTIE_COMPLETE

    etude_id: int
    taux: list[TauxRetributionOut] = Field(default_factory=list)
    seuil_usuel_min_pourcent: int = TAUX_RETRIBUTION_USUEL_MIN_POURCENT
    seuil_usuel_max_pourcent: int = TAUX_RETRIBUTION_USUEL_MAX_POURCENT
    #: Phrase de l'avertissement de GEN-08, à afficher pour chaque taux `inhabituel`.
    message_inhabituel: str = (
        f"Un taux inférieur à {TAUX_RETRIBUTION_USUEL_MIN_POURCENT} % ou supérieur à "
        f"{TAUX_RETRIBUTION_USUEL_MAX_POURCENT} % est inhabituel : vérifiez-le avant de "
        "confirmer."
    )


class TauxRetributionIn(BaseModel):
    """Le taux d'un intervenant, tel que la fenêtre le règle (GEN-08).

    Entier de 0 à 100, par pas de 1 % : c'est le contrôle de la fenêtre, et le JSON d'étude
    reçoit la fraction correspondante (55 → `0.55`). Un taux hors de l'intervalle usuel est
    **accepté** — il est inhabituel, pas invalide.
    """

    model_config = ConfigDict(extra="forbid")

    hubspot_contact_id: str = Field(min_length=1, max_length=128)
    taux_pourcent: int = Field(ge=0, le=100)


class RetributionIn(BaseModel):
    """Confirmation des taux depuis l'admin (GEN-08, ADM-06), l'étude désignée par le chemin."""

    model_config = ConfigDict(extra="forbid")

    #: Les taux modifiés. Un intervenant omis garde le taux enregistré : la fenêtre ne remet
    #: pas à zéro ce qu'elle n'a pas changé.
    taux: list[TauxRetributionIn] = Field(min_length=1)
    confirmation: bool = False

    def couples(self) -> list[tuple[str, int]]:
        """Les taux demandés, `(contact, pourcentage)` (`retribution.confirmer`)."""
        return [(ligne.hubspot_contact_id, ligne.taux_pourcent) for ligne in self.taux]


class RetributionCarteIn(RetributionIn):
    """Confirmation des taux depuis la carte (GEN-08)."""

    hubspot_deal_id: IdentifiantTransaction

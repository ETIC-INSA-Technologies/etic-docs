"""Frais de l'étude fixés depuis la carte — frais de gestion et éco-participation (HUB-11).

Le commercial saisit chaque frais **en pourcentage du prix total signé** (15 %) ou **en
montant** (2 000 €) ; le serveur les traduit en euros et les écrit dans la transaction HubSpot,
avec son montant recalculé (§15.39). Les deux frais sont toujours envoyés ensemble : un
pourcentage se calcule sur un total qui contient l'autre frais.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.etude import IdentifiantTransaction

#: Façons de saisir un frais : en % du prix total signé, ou en euros.
ModeFrais = Literal["pourcentage", "montant"]


class SaisieFraisIn(BaseModel):
    """Un frais saisi : `{"mode": "pourcentage", "valeur": 15}` ou `{"mode": "montant", …}`."""

    model_config = ConfigDict(extra="forbid")

    mode: ModeFrais
    #: Pourcentage (15 pour 15 %, moins de 100) ou montant en euros (positif ou nul).
    valeur: float = Field(ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def _pourcentage_borne(self) -> SaisieFraisIn:
        if self.mode == "pourcentage" and self.valeur >= 100:
            raise ValueError("Un pourcentage de frais est inférieur à 100.")
        return self


class FraisCarteLectureIn(BaseModel):
    """Lecture des frais de l'étude depuis la carte."""

    model_config = ConfigDict(extra="forbid")

    hubspot_deal_id: IdentifiantTransaction


class FraisCarteIn(BaseModel):
    """Frais de l'étude fixés depuis la carte."""

    model_config = ConfigDict(extra="forbid")

    hubspot_deal_id: IdentifiantTransaction
    frais_gestion: SaisieFraisIn
    eco_participation: SaisieFraisIn


class LigneFraisOut(BaseModel):
    """Un frais de l'étude, tel que la transaction HubSpot le porte."""

    #: Montant en euros, `None` tant que la transaction ne le porte pas.
    montant: float | None
    #: Pourcentage par défaut réglé dans les Paramètres, qui pré-remplit la saisie d'un frais
    #: absent — jamais appliqué de lui-même.
    pourcentage_defaut: float


class FraisOut(BaseModel):
    """Frais de l'étude, lus dans la transaction HubSpot après resynchronisation."""

    #: Prix de l'étude sans les frais, base du calcul — `None` s'il n'est pas connu.
    prix_sans_frais: float | None
    #: Montant de la transaction (`amount`), frais compris, que l'enregistrement recalcule.
    montant_transaction: float | None
    frais_gestion: LigneFraisOut
    eco_participation: LigneFraisOut

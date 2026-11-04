"""Frais de l'étude fixés depuis la carte (HUB-11) ou l'admin (ADM-06) — frais de gestion et
éco-participation.

Le commercial fixe la **règle** de chaque frais (§15.39) : **en pourcentage du montant total**
(15 %) ou **en montant** (2 000 €). Le serveur enregistre la règle, traduit en euros et écrit
dans la transaction HubSpot les frais, le montant total sans frais tiré du phasage et le montant
total (§15.39) ; la règle s'applique ensuite d'elle-même à chaque import du phasage. Les deux
frais sont toujours envoyés ensemble : un pourcentage se calcule sur un total qui contient
l'autre frais.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.etude import IdentifiantTransaction
from app.schemas.etude_json import ModeFrais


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


class FraisIn(BaseModel):
    """Frais de l'étude fixés depuis l'admin (ADM-06), l'étude désignée par le chemin."""

    model_config = ConfigDict(extra="forbid")

    frais_gestion: SaisieFraisIn
    eco_participation: SaisieFraisIn

    def saisies(self) -> dict[str, SaisieFraisIn]:
        """Les deux saisies, par champ de règle (`frais.fixer`)."""
        return {"frais_gestion": self.frais_gestion, "eco_participation": self.eco_participation}


class FraisCarteIn(FraisIn):
    """Frais de l'étude fixés depuis la carte."""

    hubspot_deal_id: IdentifiantTransaction


class RegleFraisOut(BaseModel):
    """Règle effective d'un frais (§15.39) : `valeur` est le pourcentage, `None` en montant."""

    mode: ModeFrais
    valeur: float | None
    #: D'où vient la règle : `enregistree` par la fixation des frais, à défaut `hubspot` (le
    #: montant que porte la transaction, gardé tel quel) ou `defaut` (le pourcentage par défaut
    #: des Paramètres).
    provenance: Literal["enregistree", "hubspot", "defaut"]


class LigneFraisOut(BaseModel):
    """Un frais de l'étude, tel que la transaction HubSpot le porte, et sa règle."""

    #: Montant en euros, `None` tant que la transaction ne le porte pas.
    montant: float | None
    #: Pourcentage par défaut réglé dans les Paramètres : la règle d'un frais sans règle
    #: enregistrée que la transaction ne porte pas.
    pourcentage_defaut: float
    #: Règle effective : enregistrée, à défaut déduite de la transaction ou des Paramètres. Elle
    #: pré-remplit la saisie, et s'applique à chaque import du phasage.
    regle: RegleFraisOut


class FraisOut(BaseModel):
    """Frais de l'étude, lus dans la transaction HubSpot après resynchronisation."""

    #: Montant total sans frais, base du calcul — `None` s'il n'est pas connu.
    prix_sans_frais: float | None
    #: Provenance du montant total sans frais : le prix des phases facturées du phasage, ou,
    #: sans phases, la valeur saisie dans HubSpot.
    source_prix_sans_frais: Literal["phasage", "hubspot"]
    #: Montant de la transaction (`amount`), frais compris, que l'enregistrement recalcule.
    montant_transaction: float | None
    #: Vrai si les règles ont été enregistrées par une fixation des frais.
    regles_enregistrees: bool
    frais_gestion: LigneFraisOut
    eco_participation: LigneFraisOut


class MontantsHubSpotOut(BaseModel):
    """Montants que l'application du phasage écrira dans la transaction HubSpot (§15.39)."""

    #: Ce qui change dans HubSpot, rédigé (« Écrit aussi dans HubSpot : … »,
    #: `montants_hubspot.message_montants`) — `None` si rien ne change. La carte l'affiche tel
    #: quel.
    message: str | None

"""Contrat public des incohérences étude ↔ transaction (cahier §5.1.1)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, computed_field

from app.core import libelles

NatureIncoherence = Literal[
    "identifiant_en_double",
    "numero_divergent",
    "type_contradictoire",
    "transaction_introuvable",
    "json_divergent",
    "phasage_incoherent",
    "livrables_a_rattacher",
    "montant_incoherent",
]

#: Actions couvertes par MET-10, qu'une incohérence ouverte peut refuser. Miroir de
#: `services.synchronisation_action.ACTIONS`.
ActionMet10 = Literal[
    "generation_document",
    "analyse_phasage",
    "retribution",
    "import_document",
    "frais_etude",
    "acompte_generation",
    "correction_generation",
    "apercu_generation",
    "type_client_generation",
    "synthese_cc_generation",
    "canal_slack",
]

#: Clés de tri de l'écran des incohérences (`?tri=`). Miroir de `services.incoherences.TRIS`.
TriIncoherences = Literal["detectee_at", "nature", "etude_numero", "hubspot_deal_id", "levee_at"]


class LigneComparaison(BaseModel):
    """Une ligne de l'écart : ce que porte ETIC Docs, ce que porte HubSpot, côte à côte.

    Valeurs rédigées par le serveur (libellés, montants, dates) : l'admin et la carte les
    affichent telles quelles.
    """

    libelle: str
    etic_docs: str
    hubspot: str


class ElementARattacherOut(BaseModel):
    """Un livrable ou un élément client à rattacher à une phase : sa liste, et son rang dans
    cette liste, à partir de 0 — ce que l'éditeur de la correction ouvre seul."""

    type: Literal["livrable", "element_client"]
    rang: int


class IncoherenceOut(BaseModel):
    """Incohérence constatée entre une étude et sa transaction HubSpot.

    `comparaison` montre l'écart, ligne à ligne ; `message` dit, en une phrase, quoi faire.
    Les deux sont rédigés par le serveur.
    """

    id: int
    nature: NatureIncoherence
    hubspot_deal_id: str
    etude_id: int | None = None
    #: Identifiant de l'étude concernée, dénormalisé pour l'affichage.
    etude_numero: str | None = None
    comparaison: list[LigneComparaison]
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    #: Livrables et éléments client rattachés à aucune phase (GEN-16) : la fiche de l'étude
    #: propose « Rattacher aux phases », qui ouvre leur correction. Vide pour toute autre
    #: incohérence.
    a_rattacher: list[ElementARattacherOut]
    detectee_at: datetime
    verifiee_at: datetime
    #: `null` tant que l'incohérence est ouverte.
    levee_at: datetime | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def nature_libelle(self) -> str:
        """Nature telle qu'elle s'affiche (`libelles.libelle_incoherence`)."""
        return libelles.libelle_incoherence(self.nature, self.details)


class VerificationTransactionsOut(BaseModel):
    """Bilan de la vérification de toutes les transactions (`POST /incoherences/verifier`)."""

    etudes_verifiees: int
    #: Études vérifiées dont la transaction est supprimée ou fusionnée — une incohérence
    #: `transaction_introuvable` est ouverte (ou reste ouverte) pour chacune.
    transactions_introuvables: int
    #: Études dont la transaction n'a pas pu être lue : rien n'a été ouvert ni levé pour elles.
    etudes_non_verifiees: int

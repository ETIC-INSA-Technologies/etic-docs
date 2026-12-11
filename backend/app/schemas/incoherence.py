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
    "contenu_incoherent",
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
    "recettes_generation",
    "canal_slack",
]

#: Clés de tri de l'écran des incohérences (`?tri=`). Miroir de `services.incoherences.TRIS`.
#: `priorite` : l'ordre où les traiter, celle qui bloque le plus d'abord (en ordre croissant).
TriIncoherences = Literal[
    "detectee_at", "priorite", "nature", "etude_numero", "hubspot_deal_id", "levee_at"
]


class LigneComparaison(BaseModel):
    """Une ligne de l'écart : ce que porte ETIC Docs, ce que porte HubSpot, côte à côte.

    Valeurs rédigées par le serveur (libellés, montants, dates) : l'admin et la carte les
    affichent telles quelles.
    """

    libelle: str
    etic_docs: str
    hubspot: str


class ElementACorrigerOut(BaseModel):
    """Ce que l'éditeur de la correction du contenu ouvre : une liste, et le rang d'un élément
    dans cette liste, à partir de 0 — `null` : la liste entière, où chaque élément à reprendre
    est signalé."""

    type: Literal["phase", "livrable", "element_client"]
    rang: int | None


class ReparationContenuOut(BaseModel):
    """Correction d'une incohérence dans le contenu de l'étude (GEN-17), sans HubSpot : le
    bouton, son libellé rédigé, et ce qu'il ouvre — sur la carte comme dans l'admin."""

    libelle: str
    elements: list[ElementACorrigerOut]
    #: Numéros des phases dont la répartition des JEH est à reprendre : l'éditeur les ouvre « à
    #: corriger », même quand il ne voit pas l'écart (un intervenant cité deux fois).
    phases: list[int]
    #: Les totaux de HubSpot que les phases doivent atteindre, rédigés (« HubSpot : 12 JEH
    #: facturés et 4 200 € sans frais. ») : l'éditeur les affiche au-dessus des phases quand la
    #: correction reprend HubSpot dans les phases. `null` sinon.
    cible: str | None = None


#: Onglets de la carte d'étude où une correction se fait. L'admin n'a pas les mêmes : il ouvre
#: son onglet de même nom quand il en a un (« documents », « phasage »).
OngletCorrection = Literal["documents", "intervenants", "contenu", "phasage", "tresorerie"]


class DestinationOut(BaseModel):
    """Où se fait une correction que l'écran ne fait pas sur place : le libellé du bouton qui
    y mène, rédigé par le serveur, et l'onglet qu'il ouvre."""

    libelle: str
    onglet: OngletCorrection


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
    #: Contenu incohérent qui se répare dans le contenu — répartition des JEH, éléments
    #: rattachés à aucune phase (GEN-16) : la fiche de l'étude propose son bouton. `null` sinon.
    reparation_contenu: ReparationContenuOut | None
    #: L'onglet où elle se corrige (un document à rattacher : « Documents ») ; `null` sinon.
    destination: DestinationOut | None
    #: La consigne demande de synchroniser : la fiche propose « Synchroniser » sur la ligne.
    resynchronisable: bool
    #: Contacts HubSpot cités dans les phases sans être associés à la transaction, que l'admin
    #: nomme à l'affichage (MET-18). Vide sinon.
    contacts_a_associer: list[str]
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

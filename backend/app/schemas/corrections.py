"""Correction des phases, des livrables et des éléments client — GEN-17, GEN-16, PHA-06 (§5.7).

Un même éditeur sert deux écrans : la fenêtre de génération d'une PC, d'une CE, d'un BC ou d'un
PVF, qui corrige le **JSON d'étude** (`services/generation/correction.py`), et l'aperçu d'une
analyse de phasage prête, qui corrige le **résultat de l'analyse** avant sa confirmation
(`services/analyse_phasage.py::corriger`). Ce module tient la forme qu'ils partagent : ce que le
serveur sert à l'éditeur (`…Out`) et ce que l'éditeur renvoie (`…In`).

**Phases** : dans la fenêtre de génération, corrigées **à leur place** — elle n'en ajoute ni
n'en retire, une phase vient du phasage technique. L'aperçu d'une analyse, lui, en ajoute et en
retire (décision du 2026-10-27) : chaque phase dit alors de quelle phase en place elle
vient (`origine`), et le prix du JEH de chacune s'y corrige (`prix_jeh`, vide pour le prix par
défaut des paramètres, PHA-04) ; la fenêtre de génération ne le corrige pas. Les dates ne se
corrigent nulle part : elles se calculent depuis la signature (MET-06). La répartition des
JEH entre les intervenants (PHA-05) fait partie de la phase : l'éditeur la porte avec elle.

**Livrables** : la liste entière, dans son nouvel ordre ; un livrable ajouté n'a pas
d'identifiant, le serveur l'attribue (MET-20). L'identifiant n'est jamais affiché : l'éditeur le
garde pour le renvoyer, et c'est lui qui fait qu'un livrable renommé ou déplacé reste celui
qu'un PVFR désigne.

**Éléments à fournir par le client** (2026-10-20) : la liste entière, dans son nouvel ordre,
chacun avec les phases où il est nécessaire. Ni identifiant : aucun document ne les désigne.

**Synthèse** : l'aperçu d'une analyse seul la corrige (`CorrectionAnalyseIn`, PHA-10) ; la
fenêtre de génération ne la porte pas.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.schemas.common import SORTIE_COMPLETE
from app.schemas.etude_json import IntervenantPhase
from app.schemas.etude_json.v7 import (
    # Bornes et invariants du JSON d'étude : refusés ici, au bord, plutôt qu'à l'écriture, pour
    # que l'analyse de phasage — dont le schéma d'extraction a les mêmes bornes — refuse la même
    # saisie de la même façon.
    LONGUEUR_MAX_COURTE,
    LONGUEUR_MAX_TEXTE,
    MOTIF_ID_LIVRABLE,
    PrixJeh,
    Synthese,
    TypeClient,
    normaliser_offerte,
    verifier_phase,
)
from app.schemas.extraction_convention_cadre import LONGUEUR_MAX_OBJECTIF, NOMBRE_MAX_OBJECTIFS
from app.schemas.extraction_phasage import vide_en_none

#: Un objectif d'une convention cadre (GEN-20) : une ligne non vide, sans retour à la ligne —
#: chaque objectif est une puce du document, et les lignes du JSON les séparent. Quinze objectifs
#: à cette longueur tiennent dans le champ du JSON (`LONGUEUR_MAX_TEXTE`). Partagé par la fenêtre
#: de génération et la correction de l'aperçu d'une analyse de CC.
ObjectifCc = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=LONGUEUR_MAX_OBJECTIF,
        pattern=r"^[^\r\n]*$",
    ),
]
#: La description d'une convention cadre : un court paragraphe, non vide.
DescriptionCc = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=LONGUEUR_MAX_TEXTE)
]

# --- Ce que l'éditeur reçoit ------------------------------------------------------------


class IntervenantPhaseOut(BaseModel):
    """Un intervenant d'une phase et **ses** JEH sur cette phase (PHA-05)."""

    model_config = ConfigDict(from_attributes=True)

    hubspot_contact_id: str
    nb_jeh: int


class PhaseACorrigerOut(BaseModel):
    """Une phase telle que l'éditeur la pré-remplit (GEN-17)."""

    model_config = ConfigDict(**SORTIE_COMPLETE, from_attributes=True)

    #: Numéro de la phase : affiché, jamais corrigé — la phase se corrige à sa place.
    numero: int
    titre: str
    description: str | None = None
    offerte: bool = False
    optionnelle: bool = False
    nb_jeh: int
    semaine_debut: int | None = None
    semaine_fin: int | None = None
    intervenants: list[IntervenantPhaseOut] = Field(default_factory=list)


class LivrableACorrigerOut(BaseModel):
    """Un livrable tel que l'éditeur le pré-remplit (GEN-17). `id` n'est jamais affiché."""

    model_config = ConfigDict(**SORTIE_COMPLETE, from_attributes=True)

    #: Identifiant du livrable (MET-20), à renvoyer tel quel ; `null` s'il n'en a pas encore.
    id: str | None = None
    nom: str
    format: str | None = None
    fonctionnalites: str | None = None
    utilisation: str | None = None
    ressources: str | None = None
    #: Ce que la junior-entreprise n'assurera pas pour ce livrable, une limite par ligne.
    limites: str | None = None
    #: Numéro de la phase de rattachement (GEN-16) ; `null` : rattaché à aucune.
    phase: int | None = None


class ElementClientACorrigerOut(BaseModel):
    """Un élément à fournir par le client tel que l'éditeur le pré-remplit (GEN-17)."""

    model_config = ConfigDict(**SORTIE_COMPLETE, from_attributes=True)

    nom: str
    format: str | None = None
    fonctionnalites: str | None = None
    utilisation: str | None = None
    ressources: str | None = None
    #: Numéros des phases où l'élément est nécessaire (GEN-16) ; vide : rattaché à aucune.
    phases: list[int] = Field(default_factory=list)


class OptionPhaseOut(BaseModel):
    """Une phase à laquelle rattacher un livrable ou un élément client (GEN-16)."""

    model_config = ConfigDict(from_attributes=True)

    numero: int
    titre: str


class DemandePhasesOut(BaseModel):
    """Corriger les phases (GEN-17) : PC, CE, BC. Pré-remplie depuis le JSON d'étude."""

    model_config = SORTIE_COMPLETE

    sorte: Literal["phases"] = "phases"
    phases: list[PhaseACorrigerOut] = Field(default_factory=list)
    #: Intervenants entre qui répartir les JEH, identifiants seuls (MET-18) : ceux de l'étude,
    #: puis ceux qu'une phase cite encore sans l'être plus. Un seul : il réalise tous les JEH.
    intervenants: list[str] = Field(default_factory=list)


class DemandeLivrablesOut(BaseModel):
    """Corriger les livrables (GEN-17) : PC, CE, BC, PVF. Pré-remplie depuis le JSON d'étude."""

    model_config = SORTIE_COMPLETE

    sorte: Literal["livrables"] = "livrables"
    livrables: list[LivrableACorrigerOut] = Field(default_factory=list)
    #: Phases auxquelles rattacher un livrable, dans leur ordre.
    phases: list[OptionPhaseOut] = Field(default_factory=list)


class DemandeElementsClientOut(BaseModel):
    """Corriger les éléments à fournir par le client (GEN-17) : PC, CE, BC. Pré-remplie depuis
    le JSON d'étude."""

    model_config = SORTIE_COMPLETE

    sorte: Literal["elements_client"] = "elements_client"
    elements_client: list[ElementClientACorrigerOut] = Field(default_factory=list)
    #: Phases auxquelles rattacher un élément, dans leur ordre.
    phases: list[OptionPhaseOut] = Field(default_factory=list)


class PhaseContenuACorrigerOut(PhaseACorrigerOut):
    """Une phase du contenu en vigueur, avec son prix du JEH : l'onglet « Contenu » le corrige
    (la fenêtre de génération, non)."""

    prix_jeh: float | None = None


class CorrectionsContenuOut(BaseModel):
    """Corriger le contenu en vigueur depuis l'onglet « Contenu » de la carte (GEN-17) : les
    trois listes, pré-remplies du JSON d'étude, et les intervenants entre qui répartir les JEH
    — ceux de `DemandePhasesOut`."""

    model_config = SORTIE_COMPLETE

    phases: list[PhaseContenuACorrigerOut] = Field(default_factory=list)
    livrables: list[LivrableACorrigerOut] = Field(default_factory=list)
    elements_client: list[ElementClientACorrigerOut] = Field(default_factory=list)
    intervenants: list[str] = Field(default_factory=list)
    #: Prix du JEH par défaut des Paramètres (ADM-04), en euros entiers : celui d'une phase
    #: ajoutée, ou dont le prix est vidé ; l'éditeur le montre dans un champ vide.
    prix_jeh_defaut: int


# --- Ce que l'éditeur renvoie -----------------------------------------------------------


class PhaseCorrigeeIn(BaseModel):
    """Une phase corrigée, **à sa place** dans la liste (GEN-17) — ou, sur l'aperçu d'une
    analyse et dans l'éditeur complet du Contenu, à sa nouvelle place (PHA-06)."""

    model_config = ConfigDict(extra="forbid")

    #: Numéro de la phase en place que cette entrée corrige. Sur l'aperçu d'une analyse, ou
    #: dans le Contenu avec les livrables et les éléments client, dès qu'une phase le porte,
    #: la liste envoyée remplace celle en place : une phase sans
    #: origine y est ajoutée, une phase en place qu'aucune ne désigne est retirée, et les
    #: phases sont renumérotées dans leur ordre — numéros que les livrables et les éléments
    #: client envoyés avec elles désignent déjà. La fenêtre de génération l'ignore : elle
    #: corrige les phases à leur place.
    origine: int | None = Field(default=None, ge=1)
    titre: str = Field(min_length=1, max_length=LONGUEUR_MAX_COURTE)
    description: str | None = Field(default=None, max_length=LONGUEUR_MAX_TEXTE)
    offerte: bool = False
    optionnelle: bool = False
    #: Nombre de JEH de la phase. `null` sur l'aperçu d'une analyse incomplète seulement : une
    #: phase que le document ne chiffre pas, et que la correction ne chiffre pas encore, y reste
    #: à compléter (PHA-10). La fenêtre de génération le refuse. Une phase offerte est à 0 JEH,
    #: et une phase à 0 est offerte (GEN-16, `normaliser_offerte`) : l'éditeur ne demande pas
    #: les JEH d'une offerte.
    nb_jeh: int | None = Field(ge=0)
    #: Prix du JEH de la phase, en euros, au centime — sur l'aperçu d'une analyse et dans
    #: l'éditeur complet du Contenu (PHA-04). `null` : le prix par défaut des paramètres ;
    #: omis : le prix en place. La fenêtre de génération l'ignore.
    prix_jeh: PrixJeh | None = None
    semaine_debut: int | None = Field(default=None, ge=1)
    semaine_fin: int | None = Field(default=None, ge=1)
    #: Répartition des JEH de la phase (PHA-05). Une somme qui ne tombe pas juste est annoncée
    #: à la génération (MET-17), refusée sur une analyse (PHA-05).
    intervenants: list[IntervenantPhase] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _offerte(cls, donnees: Any) -> Any:
        return normaliser_offerte(donnees)

    @model_validator(mode="after")
    def _coherence(self) -> PhaseCorrigeeIn:
        """Les invariants d'une phase du JSON d'étude, refusés au bord (422 sur le champ)."""
        verifier_phase(
            offerte=self.offerte,
            optionnelle=self.optionnelle,
            nb_jeh=self.nb_jeh,
            semaine_debut=self.semaine_debut,
            semaine_fin=self.semaine_fin,
        )
        return self


class LivrableCorrigeIn(BaseModel):
    """Un livrable corrigé, à sa nouvelle place dans la liste (GEN-17)."""

    model_config = ConfigDict(extra="forbid")

    #: Identifiant servi par l'éditeur, renvoyé tel quel ; absent pour un livrable ajouté —
    #: ETIC Docs l'attribue (MET-20). Un identifiant inconnu est refusé.
    id: str | None = Field(default=None, pattern=MOTIF_ID_LIVRABLE)
    nom: str = Field(min_length=1, max_length=LONGUEUR_MAX_COURTE)
    format: str | None = Field(default=None, max_length=LONGUEUR_MAX_COURTE)
    fonctionnalites: str | None = Field(default=None, max_length=LONGUEUR_MAX_TEXTE)
    utilisation: str | None = Field(default=None, max_length=LONGUEUR_MAX_TEXTE)
    ressources: str | None = Field(default=None, max_length=LONGUEUR_MAX_TEXTE)
    #: Absent ou vide : le livrable n'a pas de limites propres — la liste est remplacée en
    #: entier, une correction qui l'omet les efface.
    limites: str | None = Field(default=None, max_length=LONGUEUR_MAX_TEXTE)
    phase: int | None = Field(default=None, ge=1)


class ElementClientCorrigeIn(BaseModel):
    """Un élément à fournir par le client corrigé, à sa nouvelle place dans la liste (GEN-17).

    Ses phases peuvent être vides : l'élément s'enregistre, et l'incohérence qu'il crée refuse
    la génération jusqu'à son rattachement (GEN-16), comme un livrable sans phase."""

    model_config = ConfigDict(extra="forbid")

    nom: str = Field(min_length=1, max_length=LONGUEUR_MAX_COURTE)
    format: str | None = Field(default=None, max_length=LONGUEUR_MAX_COURTE)
    fonctionnalites: str | None = Field(default=None, max_length=LONGUEUR_MAX_TEXTE)
    utilisation: str | None = Field(default=None, max_length=LONGUEUR_MAX_TEXTE)
    ressources: str | None = Field(default=None, max_length=LONGUEUR_MAX_TEXTE)
    phases: list[Annotated[int, Field(ge=1)]] = Field(default_factory=list)


class ConventionCadreCorrigeeIn(BaseModel):
    """L'aperçu d'une analyse de convention cadre corrigé (§5.6) — envoyé entier : la
    description, vide ou absente si la CC n'en donne pas ; les objectifs, un par entrée et par
    ligne, quinze au plus, aucun compris ; le type de client, `null` s'il n'est pas dit. Ce qui
    est laissé vide garde, à l'application, la valeur de l'étude ; une description ou des
    objectifs que l'étude n'a pas non plus se saisiront à la génération (GEN-20)."""

    model_config = ConfigDict(extra="forbid")

    #: Une description vide ou blanche n'en est pas une : absente.
    description: Annotated[DescriptionCc | None, BeforeValidator(vide_en_none)] = None
    objectifs: list[ObjectifCc] = Field(default_factory=list, max_length=NOMBRE_MAX_OBJECTIFS)
    type_client: TypeClient | None = None


class CorrectionsIn(BaseModel):
    """Ce que l'éditeur renvoie : les phases, les livrables, les éléments à fournir par le
    client, ou plusieurs d'entre eux — une liste omise n'est pas touchée."""

    model_config = ConfigDict(extra="forbid")

    phases: list[PhaseCorrigeeIn] | None = None
    livrables: list[LivrableCorrigeIn] | None = None
    elements_client: list[ElementClientCorrigeIn] | None = None


class SyntheseCorrigeeIn(Synthese):
    """La synthèse corrigée — le bloc `synthese` du JSON d'étude —, dans l'aperçu d'une analyse
    (PHA-10) ou l'onglet « Contenu » (GEN-17) : remplacée en entier, un champ vide ou omis
    l'efface, et reste un manque facultatif."""


class CorrectionsContenuIn(CorrectionsIn):
    """Ce que la correction du contenu d'une étude renvoie (GEN-17, onglet « Contenu » de la
    carte et de l'admin) : les listes de la fenêtre de génération, et la synthèse — omise, elle
    n'est pas touchée ; envoyée, elle remplace le bloc en entier, comme dans l'aperçu d'une
    analyse. La corriger ici ne demande pas de relancer l'analyse."""

    synthese: SyntheseCorrigeeIn | None = None


class CorrectionAnalyseIn(CorrectionsContenuIn):
    """Ce que l'éditeur de l'aperçu d'une analyse renvoie : les listes et la synthèse de la
    correction du contenu — omise, la synthèse n'est pas touchée. Sur une analyse de convention
    cadre, qui n'a ni phase ni liste, `convention_cadre` seule, qui porte sa synthèse (§5.6).
    L'une sur l'analyse de l'autre est refusée (`analyse_phasage.corriger`)."""

    convention_cadre: ConventionCadreCorrigeeIn | None = None

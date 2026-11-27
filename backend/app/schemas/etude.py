"""Contrat public des études et de leur JSON (cahier §5.1, §5.4 — ADM-05).

`ARCHITECTURE.md` §2.1 : `schemas/*` est le contrat public, et c'est de lui que le front
dérive ses types via l'OpenAPI (§8). Un champ renommé ici devient une erreur de compilation
côté front, pas un `undefined` au runtime — d'où le soin apporté aux noms.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, computed_field

from app.core import libelles
from app.core.libelles import libelle
from app.schemas.common import SORTIE_COMPLETE
from app.schemas.corrections import CorrectionsContenuIn, CorrectionsContenuOut
from app.schemas.etude_json import EtudeJsonV7
from app.schemas.incoherence import LigneComparaison, NatureIncoherence

#: Types de contrat (§5.1.1) — miroir de `core.constants.TYPES_CONTRAT`.
TypeContrat = Literal["CE", "CC", "BC"]

#: Clés de tri de la liste des études (`?tri=`). Miroir de `services.etudes.TRIS`.
TriEtudes = Literal["numero", "type_contrat", "hubspot_deal_id", "created_at", "updated_at"]

#: Sorte de correction d'incohérence proposée (§5.1.1, ADM-06) : aligner l'étude sur sa
#: transaction, la rattacher à celle-ci, ou écrire ses montants dans HubSpot. Seul vocabulaire :
#: `services/alignement_hubspot.py` en tire ses constantes `ACTION_*`.
ActionCorrection = Literal[
    "aligner_etude",
    "rattacher_etude",
    "aligner_montants",
    "ecrire_type_hubspot",
    "ecrire_dates_hubspot",
]

#: Identifiant de transaction HubSpot reçu du client — en corps (`TransactionHubSpotIn`) comme
#: en paramètre de requête (`api/v1/carte.py`), borné de la même façon, jamais interprété.
IdentifiantTransaction = Annotated[str, StringConstraints(min_length=1, max_length=128)]


class EtudeOut(BaseModel):
    """Une étude telle qu'exposée par l'API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    #: Identifiant dérivé du nom et du type de contrat de la transaction (§5.1.1) : `3732`,
    #: `4117`, `41171`. Jamais saisi, jamais modifiable (MET-13, MET-15).
    numero: str
    hubspot_deal_id: str
    #: Type de contrat : convention d'étude, convention cadre ou bon de commande (§5.1.1).
    type_contrat: TypeContrat
    #: Nom de la transaction privé de son identifiant, à la dernière resynchronisation.
    titre: str | None = None
    #: Pour un bon de commande, l'étude de sa convention cadre ; `null` sinon.
    convention_cadre_id: int | None = None
    #: Fiche de la transaction dans HubSpot (`services/etudes.py::lien_hubspot`) ; `null` sans
    #: portail configuré.
    lien_hubspot: str | None = None
    created_at: datetime
    updated_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def type_contrat_libelle(self) -> str:
        """Type de contrat tel qu'il s'affiche (`core/libelles.py`)."""
        return libelle(libelles.TYPES_CONTRAT, self.type_contrat)


class EtudeListeOut(EtudeOut):
    """Une ligne de la liste des études : l'étude et ce qui la signale dans la liste."""

    #: Incohérences ouvertes rattachées à l'étude (`GET /incoherences?etude=`) — l'admin
    #: les signale sans ouvrir chaque étude.
    incoherences_ouvertes: int = 0


class TransactionHubSpotIn(BaseModel):
    """Corps des actions qui portent sur une transaction HubSpot : création d'une étude (admin
    et carte), resynchronisation depuis la carte, alignement et rattachement (carte et admin).

    **Seul l'identifiant de transaction est un champ d'entrée.** Ni numéro, ni nom de
    transaction, ni type de contrat : tout est relu dans HubSpot par le serveur (§5.1.1, MET-13).
    Un nom fourni par le client ferait du formulaire une seconde voie d'attribution de
    l'identifiant — l'absence de ces champs dans le contrat, et le refus de tout champ en plus,
    sont la première ligne de défense.
    """

    model_config = ConfigDict(extra="forbid")

    hubspot_deal_id: IdentifiantTransaction


class CorrectionTransactionIn(TransactionHubSpotIn):
    """Corps d'une correction d'incohérence (carte et admin) : la transaction, et la correction
    choisie parmi celles que le serveur propose — il les recalcule, et refuse (`409`) une
    action qu'il ne propose plus."""

    action: ActionCorrection


class CorrectionEtudeOut(BaseModel):
    """Correction d'incohérence proposée pour une étude (§5.1.1, ADM-06) : celle que la carte de
    `hubspot_deal_id` proposerait. L'étude y reprend ce que porte HubSpot, ou HubSpot ce que
    porte l'étude (montants, type de contrat, dates) ; une incohérence peut en proposer une dans
    chaque sens. `POST /etudes/{id}/corriger` les recalcule et applique celle de son `action`.

    `hubspot_deal_id` est la transaction de l'étude, ou, pour un rattachement, celle qui en
    revendique l'identifiant et à laquelle l'étude passerait.
    """

    hubspot_deal_id: str
    action: ActionCorrection
    #: Ce que la correction fera, rédigé par le serveur.
    libelle: str
    #: Ce qu'elle écrira, quand le libellé, court, ne le dit pas (montants et lignes écrits dans
    #: HubSpot).
    detail: str | None = None
    #: Identifiants des incohérences ouvertes qu'elle lève : l'admin place son bouton sur la
    #: première qu'il affiche.
    incoherences_levees: list[int]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def action_libelle(self) -> str:
        """Nom du bouton de la correction (`core/libelles.py`)."""
        return libelle(libelles.ACTIONS_CORRECTION, self.action)


class DocumentCarteIn(BaseModel):
    """Action de la carte sur un document de l'étude : export PDF, signature (base commune).

    La transaction accompagne le document : la carte d'une transaction n'agit que sur les
    documents de **son** étude, et c'est le serveur qui le vérifie.
    """

    model_config = ConfigDict(extra="forbid")

    hubspot_deal_id: IdentifiantTransaction
    document_id: int = Field(ge=1)


class FraicheurOut(BaseModel):
    """Fraîcheur du JSON d'étude (MET-08) — affichée par la carte (HUB-04)."""

    #: Horodatage de la dernière synchronisation HubSpot ; `null` tant qu'aucune n'a eu lieu.
    #: Une édition, une application de phasage ou une confirmation de rétribution ne le font
    #: pas avancer (MET-08).
    sync_at: datetime | None


class VerificationMontantsOut(BaseModel):
    """Vérification des montants impossible (§15.37, §5.1.1) : ce que HubSpot ne renseigne pas
    et qu'un contrôle des montants compare (`coherence_json.montants_non_renseignes`), pour une
    CE ou un BC — une convention cadre n'a pas de montant.

    Un **avertissement**, pas une incohérence : il ne ferme aucune action, et disparaît dès que
    les valeurs sont dans HubSpot — l'application du phasage les y écrit. Établi sur le JSON
    d'étude, reflet de la transaction à la dernière synchronisation."""

    #: « Vérification des montants impossible : frais de gestion et éco-participation non
    #: renseignés dans HubSpot. » — à afficher tel quel.
    message: str


class EtudeJsonOut(BaseModel):
    """JSON d'étude servi par l'API (ADM-05).

    `payload` est typé `EtudeJsonV7` — pas `dict` — pour que le front reçoive la structure
    réelle depuis l'OpenAPI. Corollaire assumé : un payload en base non conforme au schéma
    courant est signalé par un `json_schema_invalid` explicite à la lecture, plutôt que
    d'être servi silencieusement à un front qui ne saurait pas l'afficher (MET-07).
    """

    etude_id: int
    schema_version: int
    payload: EtudeJsonV7
    fraicheur: FraicheurOut
    #: Date de la dernière écriture, quelle qu'en soit la voie. C'est aussi le **jeton de
    #: version** que l'édition renvoie dans `updated_at_lu` : à recopier tel quel, sans
    #: reformatage (les microsecondes comptent).
    updated_at: datetime
    #: Vérification des montants impossible faute de valeur dans HubSpot — `null` si rien ne
    #: manque, et pour une convention cadre. Affichée près des incohérences de l'étude.
    verification_montants: VerificationMontantsOut | None = None
    #: `etudes_json.contexte_manquant`, comme le contexte de la carte : la fiche le signale.
    contexte_manquant: bool = False


class EtudeJsonIn(BaseModel):
    """JSON d'étude soumis par l'admin — simulation d'une édition (ADM-05, MET-17).

    `payload` est délibérément un `dict` **non typé** ici : la validation est faite par
    `schemas/etude_json.valider_payload()`, qui produit `json_schema_invalid` (422) avec des
    détails métier (MET-07). Le typer en `EtudeJsonV7` ferait rejeter la requête par
    FastAPI en `validation_error` générique avant d'atteindre le service, et priverait
    l'utilisateur du message explicite exigé par MET-07.

    Les champs calculés éventuellement présents sont ignorés et recalculés (MET-06), et
    l'identité de l'étude est réécrite par le serveur (MET-13).

    `updated_at_lu` est le **verrou optimiste** de l'édition : le `updated_at` de
    `GET /etudes/{id}/json` sur lequel la saisie a été faite, renvoyé tel quel. Si le JSON a été
    écrit depuis (resynchronisation, application d'un phasage, confirmation de rétribution,
    autre édition), la réponse est `409 conflict` avec `details.raison` à
    `json_modifie_entre_temps`, et rien n'est écrit : l'enregistrement remplace tout le payload,
    il effacerait sinon ce qui vient d'être écrit. `null` (ou absent) n'est admis que pour une
    étude qui n'a pas encore de JSON ; dès qu'elle en a un, il est refusé en `422` sur le champ
    `updated_at_lu` (type `version_lue_requise`).
    """

    model_config = ConfigDict(extra="forbid")

    payload: dict[str, Any]
    updated_at_lu: datetime | None = None


class EtudeJsonEditionIn(EtudeJsonIn):
    """Enregistrement d'une édition du JSON d'étude (ADM-05, MET-17).

    `confirmation` est **obligatoirement vrai** : l'enregistrement est précédé d'une simple
    confirmation, que le serveur exige plutôt que de faire confiance à l'interface. Sans elle,
    rien n'est enregistré et le champ est refusé (`422`, type `confirmation_requise`) sans
    qu'aucune lecture de HubSpot n'ait lieu. L'interface
    obtient d'abord de `POST /etudes/{id}/json/simulation` ce que l'enregistrement créerait,
    l'annonce, puis renvoie le même payload avec `confirmation: true`.
    """

    confirmation: bool = False


class IncoherencePrevue(BaseModel):
    """Incohérence **annoncée** : celle que l'enregistrement d'une édition créerait, annoncée
    avant confirmation (MET-17) ; celle qu'une correction de la fenêtre de génération vient de
    créer (GEN-17) ; celle, ouverte, qui refuse la génération que l'aperçu sert (MET-10).

    Même vocabulaire que les incohérences déjà ouvertes (`IncoherenceOut`), rédigée par le même
    rédacteur (`services/incoherences.py::annonce`) : l'admin et la carte affichent les deux de
    la même façon, et ce qui est annoncé ici est exactement ce qui sera listé.
    """

    nature: NatureIncoherence
    #: Ce qui diverge, côte à côte, et quoi faire pour le corriger — rédigés par le serveur.
    comparaison: list[LigneComparaison]
    message: str
    #: Ce qui a été constaté (champs divergents, contrôles en échec) — de quoi surligner les
    #: blocs concernés dans l'éditeur.
    details: dict[str, Any] = Field(default_factory=dict)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def nature_libelle(self) -> str:
        """Nature telle qu'elle s'affiche (`libelles.libelle_incoherence`)."""
        return libelles.libelle_incoherence(self.nature, self.details)


class SimulationEditionJsonOut(BaseModel):
    """Ce que produirait l'enregistrement d'une édition, sans rien écrire (MET-17, ADM-05)."""

    #: Le payload tel qu'il serait persisté : validé (MET-07) et recalculé (MET-06). L'admin
    #: y lit les champs calculés qu'il obtiendra, sans les recalculer côté navigateur.
    payload: EtudeJsonV7
    #: Les incohérences que l'enregistrement créerait. Vide : rien à annoncer, la confirmation
    #: reste une simple confirmation.
    incoherences_prevues: list[IncoherencePrevue] = Field(default_factory=list)
    #: `["hubspot"]` quand la transaction n'a pas pu être relue : seuls les contrôles internes
    #: du rattachement (GEN-16) ont été joués, et la liste ne veut alors pas dire « toutes ».
    #: L'édition reste possible — c'est précisément quand le CRM est en panne qu'on veut
    #: corriger le JSON.
    sources_indisponibles: list[str] = Field(default_factory=list)


class IntervenantConnu(BaseModel):
    """Un intervenant cité par au moins un JSON d'étude — option du filtre de la liste."""

    hubspot_contact_id: str
    #: Prénom et nom lus dans HubSpot au moment de la requête, jamais stockés ; `null` si le
    #: contact est introuvable ou si HubSpot n'a pas répondu (`sources_indisponibles`).
    nom: str | None = None
    #: Nombre d'études dont il est intervenant.
    nb_etudes: int


class IntervenantsConnus(BaseModel):
    """Intervenants des JSON d'étude, triés par nom (les contacts sans nom en dernier)."""

    items: list[IntervenantConnu]
    #: `["hubspot"]` quand les noms n'ont pas pu être lus : la liste reste servie, par
    #: identifiant, plutôt que d'échouer en bloc.
    sources_indisponibles: list[str] = Field(default_factory=list)


class ClientConnu(BaseModel):
    """Un client du JSON d'une étude, nommé depuis HubSpot — la carte « Personnes »."""

    hubspot_contact_id: str
    #: Prénom et nom lus dans HubSpot au moment de la requête, jamais stockés ; `null` si le
    #: contact est introuvable ou si HubSpot n'a pas répondu (`sources_indisponibles`).
    nom: str | None = None


class ClientsConnus(BaseModel):
    """Clients du JSON d'une étude, dans l'ordre du JSON, sans doublon."""

    items: list[ClientConnu]
    #: `["hubspot"]` quand les noms n'ont pas pu être lus : la liste reste servie, par
    #: identifiant, plutôt que d'échouer.
    sources_indisponibles: list[str] = Field(default_factory=list)


class ContenuCorrigeableOut(BaseModel):
    """Ce que « Corriger le contenu » de la fiche d'étude pré-remplit (GEN-17) : les trois
    listes en vigueur et les intervenants entre qui répartir les JEH ; `null` sans phase à
    corriger (pas de JSON d'étude, aucune phase)."""

    model_config = SORTIE_COMPLETE

    corrections: CorrectionsContenuOut | None = None


class CorrectionContenuIn(CorrectionsContenuIn):
    """Corps de « Corriger le contenu » (GEN-17) : les listes corrigées — formes de la fenêtre
    de génération —, la synthèse, et la confirmation de l'avertissement."""

    confirmation: bool = False


class CorrectionContenuOut(ContenuCorrigeableOut):
    """Les listes relues après la correction, et les incohérences qu'elle a créées (MET-17)."""

    incoherences_creees: list[IncoherencePrevue] = Field(default_factory=list)

"""Contrat public des documents (cahier §8.1, §8.2 — ADM-01, ADM-02, DATA-03)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.core import libelles
from app.core.libelles import libelle
from app.schemas.common import SORTIE_COMPLETE
from app.schemas.signature import SignatureDocumentOut

StatutDocument = Literal["brouillon", "envoye", "signe"]

#: Origine d'un document (GEN-03, ADM-02) — miroir de `constants.ORIGINES_DOCUMENT`.
OrigineDocument = Literal["importe", "genere"]

#: Clés de tri de l'explorateur (`?tri=`). Miroir de `services.documents.TRIS`. `etude_numero`
#: et `type_code` trient sur les libellés affichés, pas sur les clés techniques.
TriDocuments = Literal[
    "nom_fichier", "etude_numero", "type_code", "statut", "created_at", "updated_at"
]


class TypeAvenantOut(BaseModel):
    """Un type d'avenant qu'un document signé peut recevoir (§5.3, §15.14).

    Servi avec chaque document, à l'admin et à la carte (`AvenantsOut`), et avec la suggestion
    d'une régénération (`RegenerationOut.avenant`). La génération se demande avec cet `id` pour
    type et le document pour `document_parent_id`.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    #: Le code tel qu'un humain le lit (§15.29) : `CE AV` pour CEAV.
    code_affiche: str
    libelle: str


class AvenantsOut(BaseModel):
    """Champs d'avenant d'un document servi, **prêts à afficher** (§5.3, §15.14) — communs à
    l'explorateur de l'admin (`DocumentGestionOut`) et à la carte (`DocumentCarteOut`), remplis
    par `services/avenants.py::champs_sortie`. Aucun écran ne recopie de règle d'avenant.

    Sans `model_config` : chaque sortie garde la sienne.
    """

    #: Document d'origine que ce document complète, s'il est un avenant ; `null` sinon — et pour
    #: un document référencé avant que son type ne devienne un type d'avenant. Le parent est un
    #: document de la même étude.
    document_parent_id: int | None = None

    #: Rang de l'avenant parmi ceux de son type au même document d'origine, dans l'ordre de leur
    #: création (§15.27) : 1 pour AVBC1, 2 pour AVBC2 — celui de son nom de fichier. `null` hors
    #: avenant, ou sans parent.
    rang_avenant: int | None = None

    #: Types d'avenant que ce document peut recevoir **par import** : vide s'il n'est pas signé,
    #: s'il est lui-même un avenant, ou si aucun type d'avenant non archivé ne complète son type.
    #: Aucune exigence de template : un avenant importé n'est pas généré.
    types_avenant_acceptes: list[TypeAvenantOut] = Field(default_factory=list)

    #: Types d'avenant **générables** sur ce document — « + → Faire un avenant » : ceux de
    #: `types_avenant_acceptes` que la génération accepte (dotés d'un template, pas des
    #: factures). La génération se demande avec `type_document_id` = leur `id` et
    #: `document_parent_id` = ce document.
    types_avenant_possibles: list[TypeAvenantOut] = Field(default_factory=list)


class LivrableDesigneOut(BaseModel):
    """Le livrable que désigne un **document de livrable** (MET-20, le PVFR), prêt à afficher :
    son numéro L<n> et son nom, lus dans le JSON d'étude au moment de servir.

    L'identifiant n'est servi que pour agir (générer, rattacher) : il ne s'affiche jamais.
    """

    model_config = SORTIE_COMPLETE

    id: str
    #: Numéro du livrable (L1, L2…) : sa position dans le JSON d'étude. `null` quand le livrable
    #: a quitté le JSON — le document est alors orphelin, signalé et non régénérable.
    numero: int | None = None
    #: Nom du livrable ; `null` pour un livrable disparu, ou sans nom.
    nom: str | None = None


class DocumentLivrableIn(BaseModel):
    """Rattachement d'un document de livrable à un autre livrable de son étude (MET-20)."""

    model_config = ConfigDict(extra="forbid")

    livrable_id: str = Field(min_length=1, max_length=64)


class DocumentNomIn(BaseModel):
    """Nouveau nom d'un document, appliqué au fichier du Drive puis à sa référence. L'extension
    d'un fichier importé est ajoutée si le nom ne la porte pas."""

    model_config = ConfigDict(extra="forbid")

    nom: str = Field(min_length=1, max_length=255)


class DocumentGestionOut(AvenantsOut):
    """Un document tel que le sert l'explorateur de l'admin (`eticdocs.manage`, DATA-03) —
    métadonnées seules, jamais de contenu (INT-04).

    Porte les statuts atteignables depuis le statut courant, pour que l'admin ne propose que
    des transitions admissibles **sans recopier** la machine à états : la table reste en un
    seul endroit (`services/statuts_document.py::TRANSITIONS`). Le serveur revérifie de toute
    façon chaque transition à l'écriture (409 `invalid_status_transition`). La carte HubSpot,
    qui ne change pas de statut, a son propre schéma (`schemas/carte.py::DocumentCarteOut`).
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    etude_id: int
    type_document_id: int
    drive_file_id: str
    nom_fichier: str
    #: Le nom que lui donnerait ETIC Docs aujourd'hui (§15.29,
    #: `services/nommage.py::nom_standard`), extension d'un fichier importé comprise : ce que
    #: l'admin propose au renommage (`PATCH /documents/{id}/nom`). `null` pour l'autre document
    #: (cahier §15.59) : son nom standard ne dirait pas ce qu'il est.
    nom_standard: str | None
    statut: StatutDocument
    created_at: datetime
    updated_at: datetime

    #: Lien d'ouverture du fichier sur le Drive partagé (HUB-01, ADM-01). Calculé par
    #: `services/documents.py::lien_drive`, pas stocké : `DATABASE.md` §4.5 ne prévoit
    #: aucune colonne de lien, et le déduire évite un appel Drive par ligne listée.
    lien_drive: str | None = None

    #: Code du type (`CE`, `FA`, …), résolu quand la relation est chargée — confort
    #: d'affichage pour l'explorateur.
    type_code: str | None = None
    #: Le même, tel qu'un humain le lit (§15.29) : `CE AV` pour CEAV.
    type_code_affiche: str | None = None

    #: Identifiant d'étude (MET-13, §5.1.1), dénormalisé comme `type_code`. Les membres
    #: identifient une étude par « 0421 », jamais par sa clé technique : sans ce champ,
    #: l'explorateur (ADM-01) afficherait `#42` ou imposerait une requête par ligne listée.
    etude_numero: str | None = None

    #: Intervenant désigné par le document (MET-16), par son identifiant de contact HubSpot —
    #: renseigné pour les seuls documents d'un type qui a l'intervenant pour cible, nul sinon.
    #: **Jamais de nom** : l'explorateur affiche le nom en le lisant dans HubSpot, comme la
    #: liste des études (`GET /etudes/intervenants`), et ETIC Docs n'en persiste aucun
    #: (MET-18, NFR-05).
    hubspot_contact_id: str | None = None

    #: Livrable désigné par un document de livrable (MET-20, le PVFR), avec son numéro et son
    #: nom ; `null` pour les documents des autres cibles.
    livrable: LivrableDesigneOut | None = None

    #: Ce qui a fait entrer le fichier dans ETIC Docs. L'écran en déduit deux actions : seul un
    #: document `genere` s'exporte en PDF (GEN-05) et se fait remplacer par une régénération
    #: (GEN-06) — un fichier déposé par un membre ne part jamais à la corbeille.
    origine: OrigineDocument

    #: Membre ETIC Members (`membre_id`) qui a importé ou généré le fichier actuel ; `null` pour
    #: un document antérieur dont le journal d'audit ne nommait pas l'auteur.
    cree_par: str | None = None
    #: Son nom tel qu'ETIC Members l'affiche (`display_name`), jamais stocké (NFR-05) : lu dans
    #: l'annuaire pour la liste, pris dans le cache seulement pour la réponse d'une écriture.
    #: `null` sans auteur, ou si l'annuaire ne l'a pas dit.
    cree_par_nom: str | None = None

    #: Identifiant Drive du PDF exporté (GEN-05) ; `null` tant qu'aucun export n'a été demandé.
    pdf_drive_file_id: str | None = None

    #: Lien d'ouverture du PDF exporté, déduit de son identifiant comme `lien_drive` ; `null`
    #: sans PDF. GEN-05 veut que l'admin et la carte proposent « l'ouverture des deux
    #: fichiers » : les deux liens sont donc servis ensemble, sans appel Drive.
    lien_pdf: str | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def statut_libelle(self) -> str:
        """Statut tel qu'il s'affiche (`core/libelles.py`)."""
        return libelle(libelles.STATUTS_DOCUMENT, self.statut)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def origine_libelle(self) -> str:
        """Origine telle qu'elle s'affiche (`core/libelles.py`)."""
        return libelle(libelles.ORIGINES_DOCUMENT, self.origine)

    #: Statuts d'arrivée admissibles **à la main**, triés ; vide pour un état final (`signe`), et
    #: pendant un envoi en signature électronique, que seul le prestataire clôt (SIG-10).
    transitions_possibles: list[StatutDocument]

    #: Pourquoi le document ne se supprime pas (DATA-04) — signé, ou en cours de signature
    #: électronique —, en une phrase à afficher telle quelle ; nul quand il se supprime. Un avenant
    #: ou un RM envoyé se supprime aussi, après une seconde confirmation (§15.38).
    motif_non_supprimable: str | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def supprimable(self) -> bool:
        """Le document se supprime : déduit du motif, pour que les deux ne divergent pas."""
        return self.motif_non_supprimable is None

    #: Signature électronique du document (SIG-09) : dernier envoi, suivi par signataire et
    #: actions possibles. Nul pour un document qui ne s'envoie pas en signature (PC, type libre)
    #: et n'a jamais été envoyé.
    signature: SignatureDocumentOut | None = None


class DocumentStatutIn(BaseModel):
    """Changement de statut d'un document (DATA-03).

    Transitions contrôlées par `services/statuts_document.py` ; une transition non listée
    est rejetée avec `invalid_status_transition` (409).
    """

    model_config = ConfigDict(extra="forbid")

    statut: StatutDocument

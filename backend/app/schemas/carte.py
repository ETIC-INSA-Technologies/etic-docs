"""Contrat public de la carte HubSpot (HUB-01 à HUB-06, cahier §7).

Schémas **propres à la carte**, distincts de ceux de l'admin : ils ne portent que ce que la carte
lit, et `tests/test_contrat_carte.py` le vérifie dans les deux sens — tout champ déclaré par la
carte est servi, tout champ servi est déclaré par la carte. Deux raisons à cette séparation :
chaque ouverture de carte ne transporte que ce qu'elle affiche, et une donnée qu'elle n'affiche
pas — un JSON d'étude non conforme au schéma — ne la fait plus échouer entière.

Les valeurs contrôlées arrivent avec leur libellé (`core/libelles.py`) : la carte n'a aucune table
de traduction à tenir.

Règle structurante : **une transaction sans étude n'est pas une erreur** (HUB-06) — `etude` vaut
`null` et la carte affiche une invitation, pas une erreur rouge.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, computed_field

from app.core import libelles
from app.core.libelles import libelle
from app.schemas.document import StatutDocument
from app.schemas.incoherence import LigneComparaison


class EtudeCarteOut(BaseModel):
    """Étude rattachée à la transaction : la carte n'en affiche que l'identifiant."""

    model_config = ConfigDict(from_attributes=True)

    #: Identifiant dérivé du nom et du type de contrat de la transaction : `3732`, `41171`.
    numero: str


class FraicheurCarteOut(BaseModel):
    """Fraîcheur du JSON d'étude (MET-08), affichée par HUB-04 : date **et** provenance.

    Lue sur les colonnes de la ligne, jamais dans le payload. Le verdict de péremption, que la
    carte n'affiche pas, n'est pas calculé : il coûterait la lecture du seuil paramétré.
    """

    sync_at: datetime
    sync_source_libelle: str


class DocumentCarteOut(BaseModel):
    """Document référencé, tel que la carte l'affiche (HUB-01, HUB-02 ; le fichier vit sur le
    Drive, INT-04)."""

    id: int
    nom_fichier: str
    #: Code du type : `CE`, `FA`… La famille a déjà servi à répartir le document par section.
    type_code: str
    #: Code du statut, lu par la carte pour choisir la couleur de l'étiquette.
    statut: StatutDocument
    #: Lien d'ouverture Drive, déduit de l'identifiant de fichier (`services/documents.py`).
    lien_drive: str

    @computed_field  # type: ignore[prop-decorator]
    @property
    def statut_libelle(self) -> str:
        """Statut tel qu'il s'affiche (`core/libelles.py`)."""
        return libelle(libelles.STATUTS_DOCUMENT, self.statut)


class IntervenantCarteOut(BaseModel):
    """Intervenant tel que la section « Gestion intervenants » l'affiche (HUB-03).

    **Aucun nom, aucune donnée personnelle** (MET-18, NFR-05) : seul l'identifiant de contact
    est servi, le nom vit dans HubSpot au bout du lien de la carte.

    L'entrée vient du bloc Personnes du JSON d'étude (MET-11) ; s'y ajoute, en fin de liste, tout
    contact qu'un document intervenant désigne (MET-16) sans qu'il figure (ou ne figure plus)
    dans le JSON : un document référencé ne doit disparaître d'aucune vue, et la carte n'a pas à
    rapprocher deux listes pour l'afficher.
    """

    hubspot_contact_id: str
    #: JEH de l'intervenant, tous phases confondues (`totaux.jeh_par_intervenant`, MET-06).
    #: `null` tant qu'aucun phasage n'est analysé, ou pour un intervenant qu'aucune phase ne
    #: cite : la carte n'affiche alors **rien**, plutôt qu'un zéro qui se lirait comme une
    #: répartition connue et nulle.
    nb_jeh: int | None
    #: Documents intervenants de cette personne (RM, ARM — MET-16), les plus récents d'abord.
    #: Vide tant qu'elle n'en a aucun.
    documents: list[DocumentCarteOut]


class CarteDocumentsOut(BaseModel):
    """Documents d'**étude** prêts pour les sections de la carte (§7.1).

    Répartis par famille pour que la carte n'ait aucune règle métier à appliquer :
    « Documents d'étude » lit `commerciaux` + `contractuels` + `autres` (HUB-01),
    « Gestion trésorerie » lit `tresorerie` (HUB-02). La famille vient du référentiel des types
    (`DATABASE.md` §4.3), pas d'une heuristique sur le nom de fichier. Listes vides sans étude.

    Les documents de la famille `intervenant` n'y figurent pas : ils s'affichent **sous leur
    intervenant** (HUB-03, MET-16) et sont donc portés par `CarteContexteOut.intervenants`.
    Ils comptent en revanche dans `total`.
    """

    commerciaux: list[DocumentCarteOut]
    contractuels: list[DocumentCarteOut]
    tresorerie: list[DocumentCarteOut]
    autres: list[DocumentCarteOut]
    #: Nombre de documents référencés pour l'étude, **avant** la limite d'affichage, familles
    #: intervenant comprises.
    total: int
    #: Vrai quand la carte ne reçoit qu'une partie des `total` documents — les plus récents,
    #: bornés par `LIMITE_DOCUMENTS_CARTE`. Elle le signale et renvoie vers l'admin plutôt que
    #: de présenter une liste coupée comme complète.
    tronque: bool


class IncoherenceCarteOut(BaseModel):
    """Incohérence ouverte entre l'étude et sa transaction (§5.1.1), telle que le bandeau de la
    carte l'affiche : un titre (la nature), l'écart côte à côte et la conduite à tenir."""

    id: int
    nature_libelle: str
    comparaison: list[LigneComparaison]
    message: str


class CorrectionOut(BaseModel):
    """Correction d'incohérence qu'un utilisateur `eticdocs.write` peut déclencher (§5.1.1).

    L'étude reprend ce que porte HubSpot — elle ne le contredit jamais. `libelle` est le texte
    du bouton, rédigé par le serveur ; `POST /carte/corriger` recalcule la correction et
    l'applique, la carte n'a donc rien d'autre à connaître.
    """

    libelle: str


class CarteContexteOut(BaseModel):
    """Contexte affiché par la carte pour une transaction (HUB-01, HUB-03 à HUB-06).

    Réponse de l'ouverture de la carte **et** de ses écritures (création d'étude,
    resynchronisation, correction) : la carte applique l'état rendu sans relire le contexte.
    """

    #: `null` si la transaction n'est associée à aucune étude ETIC Docs (HUB-06).
    etude: EtudeCarteOut | None

    #: Fraîcheur du JSON d'étude (MET-08), affichée par l'en-tête (HUB-04). `null` si l'étude
    #: n'a pas encore de JSON, ou s'il n'y a pas d'étude : la carte affiche alors « jamais
    #: synchronisé ».
    fraicheur: FraicheurCarteOut | None

    #: Intervenants de la section « Gestion intervenants » (HUB-03), **JEH et documents
    #: compris** : le JSON d'étude donne les personnes et les JEH, la base les documents, et le
    #: serveur les assemble ici pour que la carte n'ait aucun rapprochement à faire. Vide sans
    #: étude, et tant que le JSON ne porte ni intervenant ni document intervenant.
    #:
    #: **Payload non conforme au schéma.** Le payload n'est pas revalidé pour la carte : il est
    #: relu défensivement, et seuls les intervenants qui portent un identifiant de contact
    #: lisible — et les JEH lisibles — sont servis. La carte reste donc entière (documents,
    #: incohérences, fraîcheur) ; la non-conformité se signale et se corrige dans l'admin, qui
    #: valide le payload à chaque lecture (MET-07).
    intervenants: list[IntervenantCarteOut]

    #: Lien profond vers la vue de l'étude dans l'admin (HUB-05). Servi aux seuls comptes
    #: `eticdocs.manage` (AUTH-08) — un `read` ou un `write` n'y verrait que sa page de profil —
    #: et `null` sans étude.
    lien_admin: str | None

    #: Droits ETIC Docs du compte ETIC Members lié (AUTH-06), résolus par
    #: `/authz/permissions`, implications comprises (`manage ⇒ write ⇒ read`). Sert **uniquement**
    #: à masquer côté carte les actions d'écriture (sans `write`) : le serveur fait autorité et
    #: refuse de toute façon (`ARCHITECTURE.md` §5.1). Jamais vide : la route exige déjà
    #: `eticdocs.read`.
    permissions: list[str]

    #: Incohérences **ouvertes** entre ETIC Docs et cette transaction (§5.1.1, MET-15) :
    #: identifiant en double, transaction renommée, type de contrat contradictoire. Tant que la
    #: liste n'est pas vide, la carte affiche un bandeau et désactive ses actions d'écriture ;
    #: la correction se fait dans HubSpot, ou par la `correction` proposée. Une vérification qui
    #: n'a pas pu aboutir ne lève rien.
    incoherences: list[IncoherenceCarteOut]

    #: Correction proposée quand HubSpot est juste et que l'étude doit le suivre : identifiant ou
    #: type de contrat à reprendre, ou étude à rattacher à cette transaction. Servie aux seuls
    #: comptes `eticdocs.write`, qui peuvent l'appliquer ; `null` sinon.
    correction: CorrectionOut | None

    #: Documents d'étude, déjà répartis par section (HUB-01, HUB-02) — ceux des intervenants
    #: sont portés par `intervenants` (HUB-03). Embarqués ici pour que
    #: l'ouverture de la carte tienne en **un seul** aller-retour : chaque appel
    #: `hubspot.fetch()` est relayé par les serveurs de HubSpot et coûte à lui seul une
    #: fraction de seconde, avant même que le backend ne réponde.
    documents: CarteDocumentsOut

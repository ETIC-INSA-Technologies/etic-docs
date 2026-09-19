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


class IntervenantCarteOut(BaseModel):
    """Intervenant du bloc Personnes (MET-11). **Seul l'identifiant de contact est servi** :
    ETIC Docs ne réplique pas les fiches CRM (NFR-05), le nom vit dans HubSpot au bout du lien."""

    hubspot_contact_id: str


class JsonEtudeCarteOut(BaseModel):
    """Ce que la carte lit du JSON d'étude : sa fraîcheur et ses intervenants (HUB-03, HUB-04).

    **Payload non conforme au schéma.** Le payload n'est pas revalidé pour la carte : les
    intervenants sont relus défensivement, et seuls ceux qui portent un identifiant de contact
    lisible sont servis — éventuellement aucun. La carte reste donc entière (documents,
    incohérences, fraîcheur) ; la non-conformité est signalée là où elle se corrige, dans l'admin,
    qui valide le payload à chaque lecture (MET-07).
    """

    fraicheur: FraicheurCarteOut
    intervenants: list[IntervenantCarteOut]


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


class CarteDocumentsOut(BaseModel):
    """Documents d'une étude, prêts pour les sections de la carte (§7.1).

    Répartis par famille pour que la carte n'ait aucune règle métier à appliquer :
    « Documents d'étude » lit `contractuels` + `autres` (HUB-01), « Gestion trésorerie »
    lit `tresorerie` (HUB-02). La famille vient du référentiel des types (`DATABASE.md`
    §4.3), pas d'une heuristique sur le nom de fichier. Listes vides sans étude.
    """

    contractuels: list[DocumentCarteOut]
    tresorerie: list[DocumentCarteOut]
    autres: list[DocumentCarteOut]
    #: Nombre de documents référencés pour l'étude, **avant** la limite d'affichage.
    total: int
    #: Vrai quand les trois listes ne portent qu'une partie des `total` documents : la carte n'en
    #: reçoit qu'un nombre borné, les plus récents. Elle le signale et renvoie vers l'admin plutôt
    #: que de présenter une liste coupée comme complète.
    tronque: bool


class IncoherenceCarteOut(BaseModel):
    """Incohérence ouverte entre l'étude et sa transaction (§5.1.1), telle que le bandeau de la
    carte l'affiche : un titre (la nature) et un message qui dit quoi corriger dans HubSpot."""

    id: int
    nature_libelle: str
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

    #: `null` si l'étude n'a pas encore de JSON, ou s'il n'y a pas d'étude.
    json_etude: JsonEtudeCarteOut | None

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

    #: Documents de l'étude, déjà répartis par section (HUB-01, HUB-02). Embarqués ici pour que
    #: l'ouverture de la carte tienne en **un seul** aller-retour : chaque appel
    #: `hubspot.fetch()` est relayé par les serveurs de HubSpot et coûte à lui seul une
    #: fraction de seconde, avant même que le backend ne réponde.
    documents: CarteDocumentsOut

"""Contrat public de la carte HubSpot (HUB-01 à HUB-06, cahier §7).

Règle structurante de ce module : **une transaction sans étude n'est pas une erreur**
(HUB-06). Tous les champs métier sont donc optionnels et le contrat porte un `message`
d'état vide explicite — la carte affiche une invitation, pas une erreur rouge.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.document import DocumentOut
from app.schemas.etude import EtudeJsonOut, EtudeOut
from app.schemas.incoherence import IncoherenceOut


class CarteDocumentsOut(BaseModel):
    """Documents d'une transaction, prêts pour les sections de la carte (§7.1).

    Répartis par famille pour que la carte n'ait aucune règle métier à appliquer :
    « Documents d'étude » lit `contractuels` + `autres` (HUB-01), « Gestion trésorerie »
    lit `tresorerie` (HUB-02). La famille vient du référentiel des types (`DATABASE.md`
    §4.3), pas d'une heuristique sur le nom de fichier.
    """

    hubspot_deal_id: str
    etude_id: int | None = None
    contractuels: list[DocumentOut] = Field(default_factory=list)
    tresorerie: list[DocumentOut] = Field(default_factory=list)
    autres: list[DocumentOut] = Field(default_factory=list)
    #: Nombre de documents référencés pour l'étude, **avant** la limite d'affichage.
    total: int = 0
    #: Vrai quand les trois listes ne portent qu'une partie des `total` documents : la carte n'en
    #: reçoit qu'un nombre borné, les plus récents. Elle le signale et renvoie vers l'admin plutôt
    #: que de présenter une liste coupée comme complète.
    tronque: bool = False
    message: str | None = None


class CorrectionOut(BaseModel):
    """Correction d'incohérence qu'un utilisateur `eticdocs.write` peut déclencher (§5.1.1).

    L'étude reprend ce que porte HubSpot — elle ne le contredit jamais. `libelle` est le texte
    du bouton, rédigé par le serveur.
    """

    #: `aligner_etude` → `POST /carte/aligner-etude` ;
    #: `rattacher_etude` → `POST /carte/rattacher-etude`.
    action: Literal["aligner_etude", "rattacher_etude"]
    libelle: str


class CarteContexteOut(BaseModel):
    """Contexte affiché par la carte pour une transaction (HUB-01, HUB-03 à HUB-06)."""

    hubspot_deal_id: str

    #: `null` si la transaction n'est associée à aucune étude ETIC Docs (HUB-06).
    etude: EtudeOut | None = None
    #: `null` si l'étude n'a pas encore de JSON, ou s'il n'y a pas d'étude.
    json_etude: EtudeJsonOut | None = None

    #: Lien profond vers la vue de l'étude dans l'admin (HUB-05), `null` sans étude.
    lien_admin: str | None = None

    #: Droits ETIC Docs du compte ETIC Members lié (AUTH-06), résolus par
    #: `/authz/permissions`, implications comprises (`manage ⇒ write ⇒ read`). Sert **uniquement**
    #: à masquer côté carte les actions d'écriture (sans `write`) et le lien vers l'admin (sans
    #: `manage`) : le serveur fait autorité et refuse de toute façon (`ARCHITECTURE.md` §5.1).
    #: Liste vide ⇒ aucune action d'écriture affichée (défaut fermé). Toujours présente : la route
    #: exige déjà `eticdocs.read`, donc une réponse `200` a forcément des droits à décrire.
    permissions: list[str] = Field(default_factory=list)

    #: Incohérences **ouvertes** entre ETIC Docs et cette transaction (§5.1.1, MET-15) :
    #: identifiant en double, transaction renommée, type de contrat contradictoire. Tant que la
    #: liste n'est pas vide, la carte affiche un bandeau et désactive ses actions d'écriture ;
    #: la correction se fait dans HubSpot, ou par la `correction` proposée. Une vérification qui
    #: n'a pas pu aboutir ne lève rien.
    incoherences: list[IncoherenceOut] = Field(default_factory=list)

    #: Correction proposée quand HubSpot est juste et que l'étude doit le suivre : identifiant ou
    #: type de contrat à reprendre, ou étude à rattacher à cette transaction. `null` sinon.
    correction: CorrectionOut | None = None

    #: Documents de la transaction, déjà répartis par section (HUB-01, HUB-02). Embarqués ici
    #: pour que l'ouverture de la carte tienne en **un seul** aller-retour : chaque appel
    #: `hubspot.fetch()` est relayé par les serveurs de HubSpot et coûte à lui seul une
    #: fraction de seconde, avant même que le backend ne réponde. Même contenu que
    #: `GET /carte/documents`, qui reste servi.
    documents: CarteDocumentsOut | None = None

    #: Message d'état vide à afficher tel quel quand `etude` est `null` (HUB-06).
    message: str | None = None


class CarteResynchronisationIn(BaseModel):
    """Déclenchement de « Rafraîchir la synchro » depuis la carte (HUB-04)."""

    hubspot_deal_id: str = Field(min_length=1, max_length=128)


class CarteCreationEtudeIn(BaseModel):
    """Création de l'étude de la transaction affichée, depuis la carte (§5.1.1)."""

    hubspot_deal_id: str = Field(min_length=1, max_length=128)


class CarteCorrectionIn(BaseModel):
    """Correction d'une incohérence depuis la carte : alignement ou rattachement (§5.1.1).

    Seul l'identifiant de transaction est transmis : ce que l'étude adopte est relu dans HubSpot.
    """

    hubspot_deal_id: str = Field(min_length=1, max_length=128)


class CarteLiageOut(BaseModel):
    """Lien de connexion rendu à la carte pour lier le compte (AUTH-05).

    La carte l'ouvre dans un **onglet** : le SSO n'est pas embarquable en iframe (ETIC Members
    sert `frame-ancestors 'none'`, Google refuse d'être framé, et la session ETIC Members vit
    dans un `localStorage` partitionné dans une iframe tierce). L'URL porte le jeton de liage
    à usage unique (`auth/liage_carte.py`) : elle est nominative et périssable, donc
    reconstruite à chaque affichage de l'écran de liage plutôt que mise en dur dans la carte.
    """

    url_liage: str

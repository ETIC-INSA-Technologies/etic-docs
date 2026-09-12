"""Contrat public de la carte HubSpot (HUB-01 à HUB-06, cahier §7).

Règle structurante de ce module : **une transaction sans étude n'est pas une erreur**
(HUB-06). Tous les champs métier sont donc optionnels et le contrat porte un `message`
d'état vide explicite — la carte affiche une invitation, pas une erreur rouge.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.schemas.document import DocumentOut
from app.schemas.etude import EtudeJsonOut, EtudeOut


class EcartNumeroOut(BaseModel):
    """Écart entre le numéro enregistré et celui que désigne le nom actuel (MET-15).

    Présent **uniquement** en cas d'écart : `null` veut dire « aucun écart constaté », et non
    « vérification impossible » — un contrôle qui n'a pas pu aboutir n'affirme rien
    (`services/etudes.py::ecart_numero_transaction`). Signalé, jamais corrigé : renuméroter
    casserait les dossiers Drive et les documents déjà rattachés.
    """

    #: Numéro de l'étude en base — la clé porte le même nom que dans `details` de
    #: `study_number_mismatch` (`services/numero_etude.py`), pour que la carte n'ait qu'une
    #: seule forme à lire.
    numero_en_base: str
    #: Numéro dérivé des 4 premiers caractères du nom actuel de la transaction (MET-13).
    numero_derive: str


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
    #: `/authz/permissions`. Sert **uniquement** à masquer les actions d'écriture côté carte :
    #: le serveur fait autorité et refuse de toute façon (`ARCHITECTURE.md` §5.1). Liste vide
    #: ⇒ aucune action d'écriture affichée (défaut fermé). Toujours présente : la route exige
    #: déjà `eticdocs.read`, donc une réponse `200` a forcément des droits à décrire.
    permissions: list[str] = Field(default_factory=list)

    #: Écart de numéro constaté au moment de la lecture (MET-15), sinon `null`.
    ecart_numero: EcartNumeroOut | None = None

    #: Message d'état vide à afficher tel quel quand `etude` est `null` (HUB-06).
    message: str | None = None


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
    total: int = 0
    message: str | None = None


class CarteResynchronisationIn(BaseModel):
    """Déclenchement de « Rafraîchir la synchro » depuis la carte (HUB-04)."""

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

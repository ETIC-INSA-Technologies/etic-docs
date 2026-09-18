"""JSON d'étude — schéma normatif, **version 1** (MET-06, MET-07, MET-11, cahier §5.4).

Ce module est le schéma **normatif** du JSON d'étude. L'exemple JSON du cahier §5.4.1 est
explicitement *illustratif, non normatif* : en cas d'écart, c'est ce fichier qui fait foi.

Deux règles structurent l'ensemble :

- **MET-06 — les champs calculés ne sont jamais saisis.** `prix_phase`, `prix_total` et
  `nb_jeh_total` sont recalculés à **chaque** validation, donc à chaque écriture. Toute
  valeur fournie par le client est ignorée et remplacée. Le recalcul vit dans un
  `model_validator(mode="after")` : aucun chemin de construction du modèle ne peut le
  contourner, pas même `EtudeJsonV1(...)` appelé directement dans un test.
- **MET-11 — pas de personne anonyme.** `hubspot_contact_id` est obligatoire et non vide
  sur chaque intervenant et chaque client ; c'est lui qui rend possibles les requêtes
  ultérieures vers le CRM, et c'est la seule donnée personnelle conservée (NFR-05).

`extra="forbid"` sur tous les blocs : une clé inconnue est rejetée au lieu d'être
silencieusement perdue à la première réécriture. C'est ce qui rend `json_schema_invalid`
utile — une faute de frappe dans un nom de champ est signalée, pas absorbée.

Les dates sont des chaînes ISO 8601 `AAAA-MM-JJ`. Ce n'est pas un détail de sérialisation :
`DATABASE.md` §5 indexe `(payload->'dates'->>'signature')` et `(payload->'dates'->>'fin_etude')`
en B-tree, et s'appuie sur le fait que l'**ordre lexicographique** de ces chaînes coïncide
avec l'ordre chronologique. Un format local (`01/09/2026`) casserait silencieusement les
filtres par plage.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Annotated, Any, Final, Literal, get_args

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from app.core.constants import SYNC_SOURCES

#: Version de ce schéma. `SCHEMA_VERSION_COURANTE` (paquet) désigne la version *utilisée à
#: l'écriture* ; les deux coïncident tant qu'il n'existe qu'une version.
SCHEMA_VERSION: Final[int] = 1

#: Arrondi monétaire des champs calculés. Les montants sont des `float` — suffisant pour des
#: devis en euros à deux décimales, et directement représentable en JSON (JSONB n'a pas de
#: type décimal exact). L'arrondi systématique évite les `1599.9999999999998` d'accumulation.
DECIMALES_MONTANT: Final[int] = 2

_MOTIF_DATE_ISO: Final[re.Pattern[str]] = re.compile(r"\A\d{4}-\d{2}-\d{2}\Z")
#: Identifiant d'étude, tous types de contrat confondus (§5.1.1) : `3732`, `4117`, `41171`.
_MOTIF_NUMERO_ETUDE: Final[str] = r"^[0-9]{4}(?:[1-9][0-9]*)?$"

_LONGUEUR_MAX_COURTE: Final[int] = 300
_LONGUEUR_MAX_TEXTE: Final[int] = 20_000
_LONGUEUR_MAX_ID_EXTERNE: Final[int] = 128


def _valider_date_iso(valeur: Any) -> Any:
    """N'accepte qu'une date ISO `AAAA-MM-JJ` (chaîne) ou un `datetime.date`.

    Le mode « lax » de Pydantic accepterait un entier (timestamp Unix) ou un `datetime`
    complet ; les deux produiraient un payload dont l'ordre lexicographique ne serait plus
    exploitable par les index d'expression de `DATABASE.md` §5.
    """
    if isinstance(valeur, datetime):
        raise ValueError("date attendue au format AAAA-MM-JJ, sans heure")
    if isinstance(valeur, date):
        return valeur
    if isinstance(valeur, str):
        texte = valeur.strip()
        if not _MOTIF_DATE_ISO.match(texte):
            raise ValueError("date attendue au format ISO 8601 AAAA-MM-JJ")
        return texte
    raise ValueError("date attendue au format ISO 8601 AAAA-MM-JJ")


#: Date ISO 8601 stricte. Sérialisée par `model_dump(mode="json")` en `"2026-09-01"`.
DateISO = Annotated[date, BeforeValidator(_valider_date_iso)]

#: Montant en euros, positif ou nul. Réservé aux champs **saisis** : une valeur négative
#: y est une faute de saisie, qui doit être signalée.
Montant = Annotated[float, Field(ge=0)]


def _ignorer_valeur_fournie(valeur: Any) -> Any:
    """MET-06 : une valeur fournie pour un champ **calculé** est ignorée, pas rejetée.

    « Toute valeur fournie pour un champ calculé est ignorée et remplacée par le recalcul » —
    y compris quand elle n'a pas le bon *type*. Sans ce validateur, un `prix_total: "1600 €"`
    collé depuis un tableur produisait un `422`, là où l'exigence demande de l'écraser sans
    rien dire. Seul un zéro de remplacement transite : le `model_validator(mode="after")`
    écrase la valeur juste après.
    """
    return valeur if isinstance(valeur, (int, float)) and not isinstance(valeur, bool) else 0


#: Montant d'un champ **calculé** (MET-06) : volontairement SANS contrainte de borne, et
#: indifférent au type fourni. Les contraintes de champ Pydantic s'appliquent avant le
#: `model_validator(mode="after")` qui recalcule ; un `ge=0` ici ferait **rejeter** une valeur
#: fournie au lieu de l'ignorer. La borne est garantie par le recalcul lui-même, à partir de
#: champs saisis déjà bornés.
MontantCalcule = Annotated[float, BeforeValidator(_ignorer_valeur_fournie)]

#: Entier d'un champ calculé (MET-06) — même règle que `MontantCalcule`.
EntierCalcule = Annotated[int, BeforeValidator(_ignorer_valeur_fournie)]

#: Provenance de la dernière écriture (MET-08).
SyncSource = Literal["hubspot", "admin"]

if set(get_args(SyncSource)) != set(SYNC_SOURCES):  # pragma: no cover - garde-fou d'import
    raise RuntimeError(
        "MET-08 : SyncSource et core.constants.SYNC_SOURCES ont divergé — le CHECK de "
        "etudes_json.sync_source et le schéma JSON doivent rester alignés."
    )


def arrondir_montant(valeur: float) -> float:
    """Arrondi monétaire commun à tous les champs calculés."""
    return round(float(valeur), DECIMALES_MONTANT)


class _Bloc(BaseModel):
    """Base commune : rejet des clés inconnues, nettoyage des espaces parasites."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# --- Blocs -----------------------------------------------------------------------------


class EtudeRef(_Bloc):
    """Identité de l'étude, recopiée dans le payload pour qu'il soit auto-portant.

    Ces deux champs sont **détenus par le serveur** : le numéro est dérivé du `dealname`
    (MET-13, `services/numero_etude.py`) et l'identifiant de transaction appartient à la
    ligne `etudes`. `services/etudes_json.py` les réécrit depuis la base à chaque écriture ;
    les modifier via l'éditeur JSON n'a donc aucun effet — c'est voulu : le JSON d'étude ne
    doit pas devenir une seconde voie d'attribution du numéro (MET-13).
    """

    numero: str = Field(pattern=_MOTIF_NUMERO_ETUDE)
    hubspot_deal_id: str = Field(min_length=1, max_length=_LONGUEUR_MAX_ID_EXTERNE)
    #: Type de contrat (§5.1.1). Optionnel pour rester lisible sur les JSON écrits avant son
    #: introduction : le serveur le renseigne à chaque écriture, comme les deux champs précédents.
    type_contrat: Literal["CE", "CC", "BC"] | None = None
    #: Nom de la transaction privé de son identifiant (`4123 - BC 3 - Refonte` → `Refonte`).
    #: Détenu par le serveur comme les champs précédents, et optionnel pour la même raison.
    titre: str | None = None


class Synthese(_Bloc):
    """Description courte, objectifs et limites — les deux derniers cadrent le périmètre
    contractuel de l'étude (cahier §5.4.1)."""

    description: str | None = Field(default=None, max_length=_LONGUEUR_MAX_TEXTE)
    objectifs: str | None = Field(default=None, max_length=_LONGUEUR_MAX_TEXTE)
    limites: str | None = Field(default=None, max_length=_LONGUEUR_MAX_TEXTE)


class Dates(_Bloc):
    """Dates de l'étude — indexées côté PostgreSQL (`DATABASE.md` §5).

    **Détenues par HubSpot** (propriétés de transaction `date_signature` et `date_de_fin`) :
    `services/etudes_json.py` les réécrit à chaque resynchronisation et conserve les valeurs
    en place lors d'une édition — elles se corrigent dans HubSpot, pas dans l'éditeur JSON.
    """

    signature: DateISO | None = None
    fin_etude: DateISO | None = None

    @model_validator(mode="after")
    def _coherence(self) -> Dates:
        if self.signature and self.fin_etude and self.fin_etude < self.signature:
            raise ValueError("la date de fin d'étude précède la date de signature")
        return self


class Transaction(_Bloc):
    """Données financières de la transaction HubSpot, en euros (§15.5).

    **Détenues par HubSpot**, comme le bloc `dates` : réécrites à chaque resynchronisation,
    conservées telles quelles lors d'une édition. Distinctes des `totaux`, **calculés** depuis
    les phases (MET-06) : le montant signé et le total du devis peuvent diverger, et c'est
    justement ce qu'il faut pouvoir constater.

    Recopiés sans borne : ils reflètent HubSpot, et une valeur inattendue côté CRM ne doit pas
    bloquer la synchronisation des autres blocs. `None` quand HubSpot n'a pas de valeur —
    une convention cadre n'a pas de montant (§5.1.1).
    """

    #: Montant de la transaction (`amount`) : honoraires, frais de gestion et éco-participation.
    montant: float | None = None
    #: Frais de gestion facturés (`frais_de_gestion`) — un montant, pas le taux de `taux`.
    montant_frais_gestion: float | None = None
    #: Éco-participation facturée (`eco_participation`) — un montant, pas le taux de `taux`.
    montant_eco_participation: float | None = None


class Taux(_Bloc):
    """Taux appliqués à l'étude, exprimés en fraction (0.05 = 5 %).

    TODO(Lot 1 — §15.8) : les valeurs par défaut des taux (frais de gestion,
    éco-participation) et leur lieu de configuration ne sont pas tranchés — page Paramètres
    (ADM-04) ou saisie par étude ; voir CAHIER_DES_CHARGES.md §15. En attendant, les champs
    sont **optionnels et sans défaut** : inventer 5 % ici produirait des devis faux à
    l'insu de leur auteur.
    """

    frais_gestion: float | None = Field(default=None, ge=0, le=1)
    eco_participation: float | None = Field(default=None, ge=0, le=1)


class Phase(_Bloc):
    """Phase de l'étude. `prix_phase` est **calculé** (MET-06)."""

    numero: int = Field(ge=1)
    titre: str = Field(min_length=1, max_length=_LONGUEUR_MAX_COURTE)
    description: str | None = Field(default=None, max_length=_LONGUEUR_MAX_TEXTE)

    #: Journées Étude Homme (glossaire §16), comptées en unités entières.
    nb_jeh: int = Field(ge=0)
    #: Prix unitaire du JEH.
    prix_jeh: Montant = 0.0

    #: CALCULÉ = `nb_jeh × prix_jeh` (MET-06). Toute valeur fournie est ignorée. Présent
    #: dans le schéma parce qu'il est persisté et relu — l'admin l'affiche en lecture seule
    #: (ADM-05) plutôt que de le recalculer côté navigateur.
    prix_phase: MontantCalcule = 0.0

    date_debut: DateISO | None = None
    date_fin: DateISO | None = None

    @model_validator(mode="after")
    def _coherence(self) -> Phase:
        if self.date_debut and self.date_fin and self.date_fin < self.date_debut:
            raise ValueError("la date de fin de phase précède sa date de début")
        return self


class Livrable(_Bloc):
    """Livrable fourni au client (champs texte libres, cahier §5.4.1)."""

    nom: str = Field(min_length=1, max_length=_LONGUEUR_MAX_COURTE)
    fonctionnalites: str | None = Field(default=None, max_length=_LONGUEUR_MAX_TEXTE)
    utilisation: str | None = Field(default=None, max_length=_LONGUEUR_MAX_TEXTE)
    ressources: str | None = Field(default=None, max_length=_LONGUEUR_MAX_TEXTE)
    format: str | None = Field(default=None, max_length=_LONGUEUR_MAX_COURTE)


class ElementClient(Livrable):
    """Élément à fournir **par le client** — prérequis, même forme qu'un livrable.

    Type distinct plutôt qu'un alias : les deux listes ont des sémantiques opposées
    (ce qu'ETIC doit produire / ce que le client doit fournir) et le contrat OpenAPI dont le
    front dérive ses types (§8) doit les nommer séparément.
    """


class Totaux(_Bloc):
    """Totaux **calculés** de l'étude (MET-06). Aucune valeur fournie n'est conservée."""

    #: CALCULÉ = somme des `prix_phase`.
    prix_total: MontantCalcule = 0.0
    #: CALCULÉ = somme des `nb_jeh` des phases.
    nb_jeh_total: EntierCalcule = 0


class Personne(_Bloc):
    """Personne rattachée à l'étude — MET-11, NFR-05.

    **Un seul champ, volontairement.** ETIC Docs ne réplique pas les fiches CRM : nom,
    email et téléphone restent dans HubSpot (`DATABASE.md` §10). L'identifiant de contact
    suffit à afficher la personne (la carte HubSpot lie vers sa fiche, HUB-03) et à
    interroger le CRM au besoin. `extra="forbid"` fait de cette minimisation une contrainte
    exécutable, pas une intention.
    """

    hubspot_contact_id: str = Field(min_length=1, max_length=_LONGUEUR_MAX_ID_EXTERNE)


class Personnes(_Bloc):
    """Bloc Personnes : intervenants et clients (cahier §5.4.5)."""

    intervenants: list[Personne] = Field(default_factory=list)
    clients: list[Personne] = Field(default_factory=list)


class SyncMeta(_Bloc):
    """Métadonnées de fraîcheur (MET-08).

    Obligatoires : un JSON d'étude sans provenance ni horodatage ne permettrait pas
    d'appliquer la règle de fraîcheur avant une action sensible (MET-10, risque 14.4).
    `services/etudes_json.py` les pose ; elles sont dénormalisées dans les colonnes
    `sync_source` / `sync_at` (`DATABASE.md` §4.2).

    Elles datent la **dernière synchronisation HubSpot** : une resynchronisation les pose
    (`source = "hubspot"`), une édition les **conserve**. Seul un JSON créé par l'admin avant
    toute synchronisation porte `source = "admin"` et la date de sa création. La date de la
    dernière écriture, elle, est `etudes_json.updated_at`.
    """

    #: Horodatage de la dernière synchronisation HubSpot (nom conservé pour la compatibilité
    #: des payloads v1 : ce n'est pas la date de la dernière écriture).
    updated_at: datetime
    source: SyncSource


# --- Document complet ------------------------------------------------------------------


class EtudeJsonV1(_Bloc):
    """JSON d'étude, version 1 — source de vérité de suivi de l'étude (cahier §5.4)."""

    schema_version: Literal[1] = SCHEMA_VERSION

    etude: EtudeRef
    synthese: Synthese = Field(default_factory=Synthese)
    transaction: Transaction = Field(default_factory=Transaction)
    dates: Dates = Field(default_factory=Dates)
    taux: Taux = Field(default_factory=Taux)
    phases: list[Phase] = Field(default_factory=list)
    livrables: list[Livrable] = Field(default_factory=list)
    elements_client: list[ElementClient] = Field(default_factory=list)
    totaux: Totaux = Field(default_factory=Totaux)
    personnes: Personnes = Field(default_factory=Personnes)
    sync: SyncMeta

    @model_validator(mode="after")
    def _appliquer_champs_calcules(self) -> EtudeJsonV1:
        """MET-06 : recalcul systématique, quel que soit le chemin de construction."""
        appliquer_calculs(self)
        return self


def appliquer_calculs(modele: EtudeJsonV1) -> None:
    """Recalcule sur place tous les champs calculés (MET-06).

    `prix_phase = nb_jeh × prix_jeh` · `prix_total = Σ prix_phase` ·
    `nb_jeh_total = Σ nb_jeh`.

    L'affectation directe des attributs est sûre ici : `validate_assignment` est désactivé
    (défaut Pydantic v2), donc écrire dans un `model_validator(mode="after")` ne relance pas
    la validation et ne peut pas boucler.
    """
    prix_total = 0.0
    nb_jeh_total = 0

    for phase in modele.phases:
        phase.prix_phase = arrondir_montant(phase.nb_jeh * phase.prix_jeh)
        prix_total += phase.prix_phase
        nb_jeh_total += phase.nb_jeh

    modele.totaux.prix_total = arrondir_montant(prix_total)
    modele.totaux.nb_jeh_total = nb_jeh_total

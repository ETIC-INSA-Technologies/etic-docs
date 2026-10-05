"""JSON d'étude — schéma normatif, **version 3** (MET-06, MET-07, MET-11, cahier §5.4).

Ce module est le schéma **normatif** du JSON d'étude. L'exemple JSON du cahier §5.4.1 est
explicitement *illustratif, non normatif* : en cas d'écart, c'est ce fichier qui fait foi.

La version 3 retire ce que la version 2 gardait pour relire les payloads de la version 1 :
`etude.type_contrat` et `etude.titre` sont **requis** (le titre reste nullable : une transaction
dont le nom ne porte que l'identifiant n'en a pas), et l'horodatage du bloc `sync` s'appelle
`synchronise_le` — l'ancien nom `updated_at` laissait croire à la date de la dernière écriture.
Les payloads en version 2 ont été convertis une fois par la migration `0017` ; plus aucun code
ne les relit.

Depuis la version 2 : les **intervenants de chaque phase** avec leur nombre de JEH, les **JEH
par intervenant** dans les totaux calculés, le **taux de rétribution** de chaque intervenant, le
**total signé sans frais** de la transaction et le bloc **Phasage** ; pas de bloc `taux` — les
frais de gestion et l'éco-participation sont des **montants**, en euros, dans le bloc
Transaction (décision §15.8, amendée le 2026-10-04), un pourcentage n'étant qu'une façon de les
**saisir** ou de les calculer par défaut.

Deux règles structurent l'ensemble :

- **MET-06 — les champs calculés ne sont jamais saisis.** `prix_phase`, `prix_total`,
  `nb_jeh_total` et `jeh_par_intervenant` sont recalculés à **chaque** validation, donc à
  chaque écriture. Toute valeur fournie par le client est ignorée et remplacée. Le recalcul
  vit dans un `model_validator(mode="after")` : aucun chemin de construction du modèle ne peut
  le contourner, pas même `EtudeJsonV3(...)` appelé directement dans un test.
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
from datetime import date, datetime, timedelta
from typing import Annotated, Any, Final, Literal, get_args

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from app.core.constants import SYNC_SOURCES

#: Version de ce schéma — seule déclaration du littéral : `SCHEMA_VERSION_COURANTE` (paquet)
#: la reprend, le paquet ne connaissant qu'une version relisible.
SCHEMA_VERSION: Final[int] = 3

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


def _ignorer_liste_fournie(_valeur: Any) -> list[Any]:
    """MET-06 : une **liste** calculée est reconstruite, quoi qu'ait envoyé l'appelant.

    Même politique que `_ignorer_valeur_fournie`, au cran au-dessus : `jeh_par_intervenant`
    se déduit entièrement des phases. Valider le contenu reçu ne servirait qu'à rejeter (422)
    ce que l'exigence demande d'écraser en silence.
    """
    return []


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


def dates_des_semaines(
    signature: date | None, semaine_debut: int, semaine_fin: int
) -> tuple[date | None, date | None]:
    """Dates d'une phase planifiée en semaines (MET-06, amendé le 2026-10-05).

    La semaine 1 commence le **lundi qui suit la signature** — le jour même si elle tombe un
    lundi ; la phase commence le lundi de sa semaine de début et finit le **vendredi** de sa
    semaine de fin. Sans signature, rien n'est daté : la resynchronisation qui l'apporte
    remplira les dates.
    """
    if signature is None:
        return None, None
    lundi_semaine_1 = signature + timedelta(days=-signature.weekday() % 7)
    debut = lundi_semaine_1 + timedelta(weeks=semaine_debut - 1)
    fin = lundi_semaine_1 + timedelta(weeks=semaine_fin - 1, days=4)
    return debut, fin


class _Bloc(BaseModel):
    """Base commune : rejet des clés inconnues, nettoyage des espaces parasites."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# --- Blocs -----------------------------------------------------------------------------


class EtudeRef(_Bloc):
    """Identité de l'étude, recopiée dans le payload pour qu'il soit auto-portant.

    Ces deux champs sont **détenus par le serveur** : le numéro est dérivé du `dealname`
    (MET-13, `services/numero_etude.py`) et l'identifiant de transaction appartient à la
    ligne `etudes`. `services/etudes_json.py` les réécrit depuis la base à chaque écriture ;
    les modifier via l'éditeur JSON n'a donc aucun effet, **seule exception** à l'édition
    libre de MET-17 — c'est voulu : le JSON d'étude ne doit pas devenir une seconde voie
    d'attribution du numéro (MET-13).
    """

    numero: str = Field(pattern=_MOTIF_NUMERO_ETUDE)
    hubspot_deal_id: str = Field(min_length=1, max_length=_LONGUEUR_MAX_ID_EXTERNE)
    #: Type de contrat (§5.1.1), détenu par le serveur comme les deux champs précédents.
    type_contrat: Literal["CE", "CC", "BC"]
    #: Nom de la transaction privé de son identifiant (`4123 - BC 3 - Refonte` → `Refonte`),
    #: détenu par le serveur. Requis mais nullable : `None` quand le nom ne porte que
    #: l'identifiant, ou tant que l'étude n'a pas été resynchronisée (`etudes.titre`).
    titre: str | None


class Synthese(_Bloc):
    """Description courte, objectifs et limites — les deux derniers cadrent le périmètre
    contractuel de l'étude (cahier §5.4.1)."""

    description: str | None = Field(default=None, max_length=_LONGUEUR_MAX_TEXTE)
    objectifs: str | None = Field(default=None, max_length=_LONGUEUR_MAX_TEXTE)
    limites: str | None = Field(default=None, max_length=_LONGUEUR_MAX_TEXTE)


class Dates(_Bloc):
    """Dates de l'étude — indexées côté PostgreSQL (`DATABASE.md` §5).

    **Détenues par HubSpot** (propriétés de transaction `date_signature` et `date_de_fin`) :
    `services/etudes_json.py` les réécrit à chaque resynchronisation. Un administrateur peut
    les corriger (MET-17), jusqu'à la prochaine resynchronisation, qui reprend HubSpot ;
    l'écart est alors annoncé puis listé en incohérence (§5.1.1).
    """

    signature: DateISO | None = None
    fin_etude: DateISO | None = None

    @model_validator(mode="after")
    def _coherence(self) -> Dates:
        if self.signature and self.fin_etude and self.fin_etude < self.signature:
            raise ValueError("la date de fin d'étude précède la date de signature")
        return self


class Transaction(_Bloc):
    """Données financières de la transaction HubSpot, **en euros** (§5.4.1).

    **Détenues par HubSpot**, comme le bloc `dates` : réécrites à chaque resynchronisation,
    corrigibles par un administrateur d'ici là (MET-17). Distinctes des `totaux`, **calculés**
    depuis les phases (MET-06) : le total signé et le total du devis peuvent diverger, et c'est
    justement ce qu'il faut pouvoir constater.

    Frais de gestion et éco-participation sont des **montants** en euros (décision §15.8,
    amendée le 2026-10-04), **effectifs** : le montant fixé depuis la carte (`frais_saisis`)
    prime, puis la propriété de la transaction ; à défaut, le pourcentage réglé dans les
    Paramètres (ADM-04) s'applique au prix total signé (`coherence_json.montants_frais`).
    Sans prix connu, le champ reste `None` : rien n'est inventé ici, et c'est la génération qui
    refuse une donnée manquante (GEN-04).

    Recopiés sans borne : ils reflètent HubSpot, et une valeur inattendue côté CRM ne doit pas
    bloquer la synchronisation des autres blocs. `None` quand la valeur n'existe nulle part —
    une convention cadre n'a pas de montant (§5.1.1).
    """

    #: Montant de la transaction (`amount`) = total signé sans frais + frais de gestion +
    #: éco-participation (relevé du portail du 2026-09-23, vérifié sur huit transactions).
    montant: float | None = None
    #: Total signé sans les frais (`total_signe_sans_frais`) = nombre de JEH × prix du JEH,
    #: donc **le prix des phases** : c'est à lui, et non à `montant`, que se compare
    #: `totaux.prix_total` (PHA-04, §5.6).
    total_signe_sans_frais: float | None = None
    #: Frais de gestion facturés, en euros — saisie de la carte, `frais_de_gestion`, ou défaut.
    montant_frais_gestion: float | None = None
    #: Éco-participation facturée, en euros — saisie de la carte, `eco_participation`, ou défaut.
    montant_eco_participation: float | None = None


class FraisSaisis(_Bloc):
    """Frais **fixés depuis la carte** pour cette étude, en euros (§5.4.4, décision du 2026-10-04).

    Le commercial les saisit en pourcentage du prix total signé ou en montant ; ETIC Docs les
    traduit en euros **au moment de la saisie** et les fige ici. Ce bloc appartient à ETIC Docs :
    une resynchronisation le conserve, et c'est lui qui prime sur la propriété HubSpot dans le
    bloc `transaction`. `None` : rien n'est fixé, la transaction ou le défaut s'applique.
    """

    montant_frais_gestion: float | None = Field(default=None, ge=0)
    montant_eco_participation: float | None = Field(default=None, ge=0)


class IntervenantPhase(_Bloc):
    """Intervenant d'une phase et **son** nombre de JEH sur cette phase (§5.4.1).

    Écrit par l'application d'une analyse de phasage (PHA-06), qui prend les intervenants parmi
    les contacts « Intervenant.e » de la transaction (PHA-04) — c'est aussi la forme de la
    répartition saisie (PHA-05). Comme partout ailleurs, la personne n'est désignée que par son
    identifiant de contact (MET-11, MET-18).
    """

    hubspot_contact_id: str = Field(min_length=1, max_length=_LONGUEUR_MAX_ID_EXTERNE)
    #: JEH de cet intervenant **sur cette phase** — pas son total, qui est calculé (`totaux`).
    nb_jeh: int = Field(ge=0)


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

    #: Planification en semaines comptées depuis la signature (MET-06, amendé le 2026-10-05) :
    #: ce qu'un phasage écrit, la signature étant inconnue quand il est analysé. Ajout
    #: optionnel de la version 3 — un payload qui ne les porte pas se relit tel quel.
    semaine_debut: int | None = Field(default=None, ge=1)
    semaine_fin: int | None = Field(default=None, ge=1)

    #: CALCULÉES quand la phase est planifiée en semaines (`dates_des_semaines`) : vides tant
    #: que la signature est inconnue. Saisies sinon — par le phasage ou un administrateur.
    date_debut: DateISO | None = None
    date_fin: DateISO | None = None

    #: Intervenants de la phase et leurs JEH (§5.4.1). Vide tant qu'aucune analyse de phasage
    #: n'a été appliquée : la répartition n'est **pas** déduite de `nb_jeh`, qui ne dit pas
    #: qui fait quoi.
    intervenants: list[IntervenantPhase] = Field(default_factory=list)

    @property
    def planifiee_en_semaines(self) -> bool:
        return self.semaine_debut is not None

    @model_validator(mode="after")
    def _coherence(self) -> Phase:
        if (self.semaine_debut is None) != (self.semaine_fin is None):
            raise ValueError("une phase planifiée en semaines porte sa semaine de début et de fin")
        if self.planifiee_en_semaines:
            if self.semaine_fin < self.semaine_debut:  # type: ignore[operator]
                raise ValueError("la semaine de fin de phase précède sa semaine de début")
        elif self.date_debut and self.date_fin and self.date_fin < self.date_debut:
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


class JehIntervenant(_Bloc):
    """JEH **calculés** d'un intervenant, toutes phases confondues (MET-06, §5.4.1).

    Construit par `appliquer_calculs` seul : aucun appelant ne fournit ces objets, et la
    liste qui les porte remplace ce qu'on lui donne.
    """

    hubspot_contact_id: str = Field(min_length=1, max_length=_LONGUEUR_MAX_ID_EXTERNE)
    nb_jeh: int = Field(ge=0)


#: Liste **calculée** (MET-06) : son contenu est reconstruit à chaque validation, ce qui est
#: fourni est ignoré — y compris quand ce n'est pas une liste.
JehParIntervenant = Annotated[list[JehIntervenant], BeforeValidator(_ignorer_liste_fournie)]


class Totaux(_Bloc):
    """Totaux **calculés** de l'étude (MET-06). Aucune valeur fournie n'est conservée."""

    #: CALCULÉ = somme des `prix_phase`.
    prix_total: MontantCalcule = 0.0
    #: CALCULÉ = somme des `nb_jeh` des phases.
    nb_jeh_total: EntierCalcule = 0
    #: CALCULÉ = pour chaque intervenant cité par une phase, la somme de ses JEH sur toutes
    #: les phases. Ordre de première apparition dans les phases : le JSON persisté ne doit
    #: pas changer d'une écriture à l'autre sans que rien n'ait changé.
    jeh_par_intervenant: JehParIntervenant = Field(default_factory=list)


class Personne(_Bloc):
    """Personne rattachée à l'étude — MET-11, NFR-05.

    **Un seul champ, volontairement.** ETIC Docs ne réplique pas les fiches CRM : nom,
    email et téléphone restent dans HubSpot (`DATABASE.md` §10). L'identifiant de contact
    suffit à afficher la personne (la carte HubSpot lie vers sa fiche, HUB-03) et à
    interroger le CRM au besoin. `extra="forbid"` fait de cette minimisation une contrainte
    exécutable, pas une intention.
    """

    hubspot_contact_id: str = Field(min_length=1, max_length=_LONGUEUR_MAX_ID_EXTERNE)


class Intervenant(Personne):
    """Intervenant de l'étude et son **taux de rétribution** (§5.4.1, §5.4.5).

    Le taux est le pourcentage du prix du JEH facturé au client qui revient à l'intervenant,
    exprimé en fraction (0.55 = 55 %). Il est **fixé à la génération de la proposition
    commerciale** (GEN-08) : `None` tant qu'il ne l'a pas été, et un document qui en dépend
    est alors refusé (GEN-04) plutôt que rempli d'une valeur inventée.

    Seule donnée personnelle admise à côté de l'identifiant de contact (MET-18) : c'est une
    donnée contractuelle d'ETIC Docs, pas une copie de fiche CRM.
    """

    taux_retribution: float | None = Field(default=None, ge=0, le=1)


class Personnes(_Bloc):
    """Bloc Personnes : intervenants et clients (cahier §5.4.5)."""

    intervenants: list[Intervenant] = Field(default_factory=list)
    clients: list[Personne] = Field(default_factory=list)


class Phasage(_Bloc):
    """Analyse de phasage appliquée au JSON (§5.4.1, PHA-06).

    Trace **quelle** analyse a produit les blocs de provenance phasage : sans elle, une
    synthèse ou des phases venues d'un PDF ne se rattachent à rien. Les trois champs sont
    posés ensemble par l'application d'une analyse confirmée, et restent nuls tant qu'aucune
    ne l'a été.
    """

    #: Identifiant de l'analyse appliquée (table des analyses de phasage, Lot 2).
    analyse_id: str | None = Field(default=None, max_length=_LONGUEUR_MAX_ID_EXTERNE)
    applique_le: datetime | None = None
    #: Fichier source de l'analyse — le phasage technique déposé (PHA-01), désigné par son
    #: identifiant Drive ou son nom de fichier.
    fichier: str | None = Field(default=None, max_length=_LONGUEUR_MAX_COURTE)


class SyncMeta(_Bloc):
    """Métadonnées de fraîcheur (MET-08).

    Obligatoires : un JSON d'étude sans provenance ni horodatage ne permettrait pas
    d'en afficher la fraîcheur (HUB-04, ADM-05, risque 14.4).
    `services/etudes_json.py` les pose ; elles sont dénormalisées dans les colonnes
    `sync_source` / `sync_at` (`DATABASE.md` §4.2).

    Elles datent la **dernière synchronisation HubSpot** : une resynchronisation les pose
    (`source = "hubspot"`), une édition les **conserve**. Seul un JSON créé par l'admin avant
    toute synchronisation porte `source = "admin"` et la date de sa création. La date de la
    dernière écriture, elle, est `etudes_json.updated_at`.
    """

    #: Horodatage de la dernière synchronisation HubSpot — pas de la dernière écriture.
    synchronise_le: datetime
    source: SyncSource


# --- Document complet ------------------------------------------------------------------


class EtudeJsonV3(_Bloc):
    """JSON d'étude, version 3 — source de vérité de suivi de l'étude (cahier §5.4)."""

    schema_version: Literal[3] = SCHEMA_VERSION

    etude: EtudeRef
    synthese: Synthese = Field(default_factory=Synthese)
    transaction: Transaction = Field(default_factory=Transaction)
    frais_saisis: FraisSaisis = Field(default_factory=FraisSaisis)
    dates: Dates = Field(default_factory=Dates)
    phases: list[Phase] = Field(default_factory=list)
    livrables: list[Livrable] = Field(default_factory=list)
    elements_client: list[ElementClient] = Field(default_factory=list)
    totaux: Totaux = Field(default_factory=Totaux)
    personnes: Personnes = Field(default_factory=Personnes)
    phasage: Phasage = Field(default_factory=Phasage)
    sync: SyncMeta

    @model_validator(mode="after")
    def _appliquer_champs_calcules(self) -> EtudeJsonV3:
        """MET-06 : recalcul systématique, quel que soit le chemin de construction."""
        appliquer_calculs(self)
        return self


def appliquer_calculs(modele: EtudeJsonV3) -> None:
    """Recalcule sur place tous les champs calculés (MET-06).

    `prix_phase = nb_jeh × prix_jeh` · `prix_total = Σ prix_phase` ·
    `nb_jeh_total = Σ nb_jeh` · `jeh_par_intervenant = Σ des JEH de chacun sur les phases` ·
    dates d'une phase planifiée en semaines, depuis `dates.signature` (`dates_des_semaines`).

    Les JEH par intervenant se déduisent des **intervenants des phases**, jamais du bloc
    Personnes : une personne associée à la transaction sans phase n'a pas de JEH, et l'y
    faire figurer à zéro laisserait croire que la répartition est connue.

    L'affectation directe des attributs est sûre ici : `validate_assignment` est désactivé
    (défaut Pydantic v2), donc écrire dans un `model_validator(mode="after")` ne relance pas
    la validation et ne peut pas boucler.
    """
    prix_total = 0.0
    nb_jeh_total = 0
    #: `dict` et non `Counter` : l'ordre d'insertion est celui de la première apparition, et
    #: c'est lui qui rend le payload persisté stable d'une écriture à l'autre.
    jeh_par_intervenant: dict[str, int] = {}

    for phase in modele.phases:
        if phase.planifiee_en_semaines:
            phase.date_debut, phase.date_fin = dates_des_semaines(
                modele.dates.signature,
                phase.semaine_debut,  # type: ignore[arg-type]
                phase.semaine_fin,  # type: ignore[arg-type]
            )
        phase.prix_phase = arrondir_montant(phase.nb_jeh * phase.prix_jeh)
        prix_total += phase.prix_phase
        nb_jeh_total += phase.nb_jeh
        for intervenant in phase.intervenants:
            identifiant = intervenant.hubspot_contact_id
            jeh_par_intervenant[identifiant] = (
                jeh_par_intervenant.get(identifiant, 0) + intervenant.nb_jeh
            )

    modele.totaux.prix_total = arrondir_montant(prix_total)
    modele.totaux.nb_jeh_total = nb_jeh_total
    modele.totaux.jeh_par_intervenant = [
        JehIntervenant(hubspot_contact_id=identifiant, nb_jeh=nb_jeh)
        for identifiant, nb_jeh in jeh_par_intervenant.items()
    ]

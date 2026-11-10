"""JSON d'étude — schéma normatif, **version 7** (MET-06, MET-07, MET-11, cahier §5.4).

Ce module est le schéma **normatif** du JSON d'étude. L'exemple JSON du cahier §5.4.1 est
explicitement *illustratif, non normatif* : en cas d'écart, c'est ce fichier qui fait foi.

La version 7 rend le **prix du JEH** d'une phase facultatif : vide, il n'est pas connu — une
ligne de transaction sans prix, une édition —, et 0 veut dire 0 (GEN-16). La version 6 posait
0 par défaut, si bien qu'un prix inconnu et un prix nul se confondaient. La migration 0051
convertit les payloads de la version 6 : leurs prix à 0, ambigus, deviennent vides.

La version 6 renomme `transaction.total_signe_sans_frais` en `montant_total_sans_frais`, le nom
de la propriété sur le portail d'ETIC. La migration 0043 convertit les payloads de la version 5.

La version 5 retire le bloc `frais_saisis` : les frais fixés depuis la carte sont écrits dans la
transaction HubSpot, seul stockage des montants de l'étude, et le bloc `transaction` n'en est
plus que le reflet (cahier §15.39). La migration 0041 convertit les payloads de la version 4.

La version 4 rend le bloc `sync` **facultatif** : il est absent tant qu'aucune synchronisation
HubSpot n'a eu lieu, et ne porte plus que `synchronise_le`. La v3 le rendait obligatoire, si bien
qu'un JSON créé par l'admin avant toute synchronisation portait `source = "admin"` et une fausse
date de synchronisation (celle de sa création). Seule une lecture de HubSpot posant désormais le
bloc, `source` n'avait plus qu'une valeur : il disparaît. Aucun payload des versions 1 à 3 ne
subsiste : la base a été remise à zéro depuis (cahier §15.19).

Ajouts facultatifs du 2026-10-19, restés dans la version 4 (règle du paquet) : phases
**offertes** et **optionnelles**, **phase de rattachement** d'un livrable (GEN-16), **identifiant**
de livrable (MET-20), total des **JEH facturés** et bloc **acompte** (GEN-18). Les éléments à
fournir par le client ne prennent pas d'identifiant : ils ne dérivent plus de `Livrable`. Ajouts
facultatifs du 2026-10-20 : les **phases** d'un élément à fournir par le client (GEN-16), le
**type de client** (GEN-14). Ajouts facultatifs restés dans la version 5 : le bloc
**regles_frais** (§15.39), qui ne porte aucun montant, le **nombre de JEH** de la transaction
au reflet `transaction` (`nombre_de_jeh`), le reflet des **lignes** de la transaction et la
**ligne** de chaque phase (`hubspot_line_item_id`, §15.41). Ajouts facultatifs restés dans la
version 7 : la **durée de la garantie** au reflet `transaction` (`garantie_mois`, PHA-09), et
la source `CC` du bloc `phasage` (l'analyse d'une convention cadre, §5.6) — une valeur de plus,
qu'aucun payload déjà écrit ne porte.
Deux invariants de liste s'y ajoutent — numéros de phase et identifiants de livrable uniques — :
un resserrement, admis sans nouvelle version parce que la base est remise à zéro au déploiement
des types de référence (§15.19).

Depuis la version 3 : `etude.type_contrat` et `etude.titre` sont **requis** (le titre reste
nullable : une transaction dont le nom ne porte que l'identifiant n'en a pas), et l'horodatage
du bloc `sync` s'appelle `synchronise_le`.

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
  le contourner, pas même `EtudeJsonV7(...)` appelé directement dans un test.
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
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import Annotated, Any, Final, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

from app.core.constants import PRIX_JEH_MAXIMUM

#: Version de ce schéma — seule déclaration du littéral : `SCHEMA_VERSION_COURANTE` (paquet)
#: la reprend, le paquet ne connaissant qu'une version relisible.
SCHEMA_VERSION: Final[int] = 7

#: Arrondi monétaire des champs calculés. Les montants sont des `float` — suffisant pour des
#: devis en euros à deux décimales, et directement représentable en JSON (JSONB n'a pas de
#: type décimal exact). L'arrondi systématique évite les `1599.9999999999998` d'accumulation.
DECIMALES_MONTANT: Final[int] = 2

_MOTIF_DATE_ISO: Final[re.Pattern[str]] = re.compile(r"\A\d{4}-\d{2}-\d{2}\Z")
#: Identifiant d'étude, tous types de contrat confondus (§5.1.1) : `3732`, `4117`, `41171`.
_MOTIF_NUMERO_ETUDE: Final[str] = r"^[0-9]{4}(?:[1-9][0-9]*)?$"

#: Bornes des textes du JSON d'étude, que reprennent les saisies refusées en amont : correction
#: de la génération (`schemas/corrections.py`) et extraction du phasage.
LONGUEUR_MAX_COURTE: Final[int] = 300
LONGUEUR_MAX_TEXTE: Final[int] = 20_000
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

    description: str | None = Field(default=None, max_length=LONGUEUR_MAX_TEXTE)
    objectifs: str | None = Field(default=None, max_length=LONGUEUR_MAX_TEXTE)
    limites: str | None = Field(default=None, max_length=LONGUEUR_MAX_TEXTE)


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

    Frais de gestion et éco-participation sont des **montants** en euros, lus dans la
    transaction comme le reste (§15.39) : ETIC Docs les écrit dans HubSpot selon leur règle
    (`regles_frais`, §15.39), à l'import du phasage et à leur fixation. Une propriété vide laisse
    le champ à `None` : rien n'est inventé ici, et c'est la génération qui refuse une donnée
    manquante (GEN-04).

    Recopiés sans borne : ils reflètent HubSpot, et une valeur inattendue côté CRM ne doit pas
    bloquer la synchronisation des autres blocs. `None` quand la valeur n'existe nulle part —
    une convention cadre n'a pas de montant (§5.1.1).
    """

    #: Montant de la transaction (`amount`) = montant total sans frais + frais de gestion +
    #: éco-participation (relevé du portail du 2026-09-23, vérifié sur huit transactions).
    montant: float | None = None
    #: Montant total sans frais (`montant_total_sans_frais`) = **le prix des phases facturées**,
    #: qu'y écrit l'application du phasage (§15.39) : c'est à lui, et non à `montant`, que se
    #: compare `totaux.prix_total` (PHA-04, §5.6).
    montant_total_sans_frais: float | None = None
    #: Frais de gestion facturés, en euros (`frais_de_gestion`).
    montant_frais_gestion: float | None = None
    #: Éco-participation facturée, en euros (`eco_participation`).
    montant_eco_participation: float | None = None
    #: Nombre de JEH vendus (`nombre_de_jeh`), que l'application du phasage écrit avec le montant
    #: total sans frais (§15.39) : reflété pour que ce qui annonce une écriture des montants
    #: sache, sans appel à HubSpot, si les JEH changent. Facultatif : absent d'un JSON écrit
    #: avant son ajout, jusqu'à la resynchronisation suivante.
    nombre_de_jeh: float | None = None
    #: Durée de la garantie, en mois (`garantie`), qu'écrit l'analyse d'un document qui la donne
    #: (PHA-09) : reflétée pour que l'aperçu sache, sans appel à HubSpot, si elle change.
    #: Facultative, comme le nombre de JEH.
    garantie_mois: float | None = None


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
    titre: str = Field(min_length=1, max_length=LONGUEUR_MAX_COURTE)
    description: str | None = Field(default=None, max_length=LONGUEUR_MAX_TEXTE)

    #: Journées Étude Homme (glossaire §16), comptées en unités entières.
    nb_jeh: int = Field(ge=0)
    #: Prix unitaire du JEH ; `None` : pas connu (une ligne de transaction sans prix), jamais
    #: confondu avec un prix nul.
    prix_jeh: Montant | None = None

    #: CALCULÉ = `nb_jeh × prix_jeh` (MET-06) ; 0 pour une phase à 0 JEH, quel que soit son
    #: prix ; `None` si le prix n'est pas connu. Toute valeur fournie est ignorée. Présent
    #: dans le schéma parce qu'il est persisté et relu — l'admin l'affiche en lecture seule
    #: (ADM-05) plutôt que de le recalculer côté navigateur.
    prix_phase: MontantCalcule | None = None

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

    #: Phase **offerte** (GEN-16, §15.17) : réalisée et comptée dans les JEH, les JEH par
    #: intervenant et la rétribution, mais facturée 0 € — son prix n'entre pas dans le prix
    #: total, et le budget l'affiche « OFFERT ». Son `prix_phase` reste calculé.
    offerte: bool = False
    #: Phase **optionnelle** (GEN-16, §15.17) : proposée en plus de la prestation de base, elle
    #: n'entre dans aucun total. Une phase n'est jamais offerte et optionnelle à la fois.
    optionnelle: bool = False

    #: Ligne de la transaction qui **stocke** la phase (§15.41) : numéro, titre, description,
    #: offerte, JEH, prix du JEH et semaines en sont le reflet (`services/lignes_hubspot.py`).
    #: `None` : phase optionnelle (une ligne serait facturée), ou phase pas encore écrite dans
    #: HubSpot — une incohérence tant qu'elle est vendue.
    hubspot_line_item_id: str | None = Field(
        default=None, min_length=1, max_length=_LONGUEUR_MAX_ID_EXTERNE
    )

    @property
    def planifiee_en_semaines(self) -> bool:
        return self.semaine_debut is not None

    @property
    def facturee(self) -> bool:
        """Phase facturée ordinaire : ni offerte ni optionnelle (GEN-16). C'est sur elles seules
        que portent le prix total et la cohérence avec la transaction (PHA-04)."""
        return not (self.offerte or self.optionnelle)

    @property
    def a_zero(self) -> bool:
        """Phase **à 0** : 0 JEH, ou un prix du JEH nul (GEN-16). « 0 = offert » : les documents
        l'impriment comme une offerte, et elle n'est pas rétribuée."""
        return self.prix_phase == 0

    @property
    def imprimee_offerte(self) -> bool:
        """Les documents l'impriment « OFFERT » : marquée offerte, ou à 0 (GEN-16)."""
        return self.offerte or self.a_zero

    @property
    def gratuite(self) -> bool:
        """Phase **facturée** à 0 (GEN-16) : son enregistrement s'accompagne d'un avertissement qui
        propose de la marquer offerte (`schemas/phasage.py::avertissement_phases_gratuites`).
        Une optionnelle à 0 n'en reçoit pas : elle ne peut pas être aussi offerte."""
        return self.a_zero and self.facturee

    @property
    def retribuee(self) -> bool:
        """Ses JEH sont rétribués (GEN-08, GEN-16) : facturée, et pas à 0 — une phase offerte, ou
        imprimée comme telle, ne l'est pas. Ce sont eux que comptent les JEH par intervenant."""
        return self.facturee and not self.a_zero

    @model_validator(mode="after")
    def _coherence(self) -> Phase:
        verifier_phase(
            offerte=self.offerte,
            optionnelle=self.optionnelle,
            semaine_debut=self.semaine_debut,
            semaine_fin=self.semaine_fin,
        )
        self.intervenants = intervenants_ecrits(self.nb_jeh, self.intervenants)
        if self.planifiee_en_semaines:
            return self
        if self.date_debut and self.date_fin and self.date_fin < self.date_debut:
            raise ValueError("la date de fin de phase précède sa date de début")
        return self


def sans_intervenant_a_zero(intervenants: Sequence[IntervenantPhase]) -> list[IntervenantPhase]:
    """Les intervenants d'une phase qui y réalisent des JEH : un intervenant à 0 n'y travaille
    pas."""
    return [jeh for jeh in intervenants if jeh.nb_jeh > 0]


def repartition_juste(nb_jeh: int, intervenants: Sequence[IntervenantPhase]) -> bool:
    """La répartition des JEH d'une phase tombe juste (PHA-05, MET-17) : aucun intervenant cité
    deux fois, et la somme de leurs JEH égale ceux de la phase. **Le** prédicat, lu par
    `intervenants_ecrits` et par le refus d'une saisie (`phasage_resultat.erreurs_repartition`).
    """
    identifiants = [jeh.hubspot_contact_id for jeh in intervenants]
    sans_doublon = len(set(identifiants)) == len(identifiants)
    return sans_doublon and sum(jeh.nb_jeh for jeh in intervenants) == nb_jeh


def intervenants_ecrits(
    nb_jeh: int, intervenants: Sequence[IntervenantPhase]
) -> list[IntervenantPhase]:
    """Les intervenants d'une phase tels que le JSON d'étude les écrit (décision du
    2026-10-21) : sans intervenant à 0 JEH — l'éditeur de la génération et la saisie de la
    répartition les citent, pour dire « rien sur cette phase » —, quel que soit le chemin
    d'écriture, édition du JSON comprise.

    Le retrait ne vaut que pour une répartition **juste** (`repartition_juste`, le prédicat
    même du refus d'une saisie — l'alignement des deux est garanti par ce partage) : il ne
    change alors rien à ce que contrôle `repartition_jeh_phase` (MET-17). Une répartition fausse
    reste telle qu'écrite, pour que ce contrôle la signale : `[{C, 5}, {C, 0}]` y reste un
    doublon, et `[{A, 0}]` sur une phase de 5 JEH une somme fausse, au lieu d'une liste vidée
    que le contrôle ne lirait plus.
    """
    if repartition_juste(nb_jeh, intervenants):
        return sans_intervenant_a_zero(intervenants)
    return list(intervenants)


def verifier_phase(
    *, offerte: bool, optionnelle: bool, semaine_debut: int | None, semaine_fin: int | None
) -> None:
    """Les invariants d'une phase qui ne tiennent pas à ses dates : jamais offerte et optionnelle
    à la fois, semaines de début et de fin données ensemble, dans l'ordre. Lus par `Phase` et par
    la correction de la génération (`schemas/corrections.py`), qui les refuse au bord.

    Raises:
        ValueError: un invariant n'est pas tenu (422 sur le champ, sous Pydantic).
    """
    if offerte and optionnelle:
        raise ValueError("une phase ne peut pas être à la fois offerte et optionnelle")
    if (semaine_debut is None) != (semaine_fin is None):
        raise ValueError("une phase planifiée en semaines porte sa semaine de début et de fin")
    if semaine_debut is not None and semaine_fin is not None and semaine_fin < semaine_debut:
        raise ValueError("la semaine de fin de phase précède sa semaine de début")


class _Element(_Bloc):
    """Champs texte communs à un livrable et à un élément à fournir par le client (§5.4.1)."""

    nom: str = Field(min_length=1, max_length=LONGUEUR_MAX_COURTE)
    fonctionnalites: str | None = Field(default=None, max_length=LONGUEUR_MAX_TEXTE)
    utilisation: str | None = Field(default=None, max_length=LONGUEUR_MAX_TEXTE)
    ressources: str | None = Field(default=None, max_length=LONGUEUR_MAX_TEXTE)
    format: str | None = Field(default=None, max_length=LONGUEUR_MAX_COURTE)


#: Forme d'un identifiant de livrable (MET-20) : celle que `services/etudes_json.py` attribue.
MOTIF_ID_LIVRABLE: Final[str] = r"^[0-9a-f]{8}$"


class Livrable(_Element):
    """Livrable fourni au client (champs texte libres, cahier §5.4.1).

    `id` (MET-20) désigne le livrable pour un document de livrable (le PVFR) : il ne change ni
    au renommage ni au déplacement. Il est **attribué à l'écriture** par
    `services/etudes_json.py`, jamais ici : la validation tourne aussi à chaque lecture, et une
    fabrique en attribuerait un nouveau à chaque fois. `None` jusqu'à la première écriture
    d'un livrable ; jamais affiché.
    """

    id: str | None = Field(default=None, pattern=MOTIF_ID_LIVRABLE)
    #: Numéro de la phase qui produit le livrable (GEN-16) : il fixe les recettes et les jalons
    #: de l'échéancier. `None`, ou un numéro qu'aucune phase ne porte, est un livrable **sans
    #: phase** : incohérence bloquante du JSON
    #: (`services/coherence_json.py::controles_rattachement_en_echec`), pas un refus d'écriture.
    phase: int | None = Field(default=None, ge=1)


class ElementClient(_Element):
    """Élément à fournir **par le client** — prérequis, mêmes champs texte qu'un livrable.

    Type distinct plutôt qu'un alias : les deux listes ont des sémantiques opposées
    (ce qu'ETIC doit produire / ce que le client doit fournir) et le contrat OpenAPI dont le
    front dérive ses types (§8) doit les nommer séparément. Un élément client n'est désigné par
    aucun document : il n'a pas d'identifiant.
    """

    #: Numéros des phases pendant lesquelles l'élément est nécessaire (GEN-16, 2026-10-20) — au
    #: moins une. Vide, ou un numéro qu'aucune phase ne porte, est une incohérence bloquante du
    #: JSON (`services/coherence_json.py::controles_rattachement_en_echec`), pas un refus
    #: d'écriture : un JSON enregistré avant ce champ reste lisible.
    phases: list[Annotated[int, Field(ge=1)]] = Field(default_factory=list)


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

    #: CALCULÉ = somme des `prix_phase` des phases **facturées** (ni offertes ni optionnelles,
    #: GEN-16) ; `None` si l'une n'a pas de prix connu.
    prix_total: MontantCalcule | None = 0.0
    #: CALCULÉ = somme des `nb_jeh` des phases réalisées : facturées et offertes, pas les
    #: optionnelles (GEN-16).
    nb_jeh_total: EntierCalcule = 0
    #: CALCULÉ = somme des `nb_jeh` des seules phases **facturées** : ce que la transaction
    #: vend, donc ce que la cohérence lui compare (PHA-04, GEN-16).
    nb_jeh_factures: EntierCalcule = 0
    #: CALCULÉ = pour chaque intervenant cité par une phase **rétribuée** (`Phase.retribuee`),
    #: la somme de ses JEH sur ces phases — ceux que la rétribution paie : une phase offerte, ou
    #: à 0, ne l'est pas (GEN-16) ; absent si elle est nulle. Ordre de première apparition
    #: dans les phases : le JSON persisté ne doit pas changer d'une écriture à l'autre sans que
    #: rien n'ait changé.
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
    exprimé en fraction (0.55 = 55 %). Il est **fixé dans la fenêtre « Rétribution » de la
    carte** (GEN-08) : `None` tant qu'il ne l'a pas été, et un document qui l'imprime est alors
    refusé (GEN-04) plutôt que rempli d'une valeur inventée.

    Seule donnée personnelle admise à côté de l'identifiant de contact (MET-18) : c'est une
    donnée contractuelle d'ETIC Docs, pas une copie de fiche CRM.
    """

    taux_retribution: float | None = Field(default=None, ge=0, le=1)


class Personnes(_Bloc):
    """Bloc Personnes : intervenants et clients (cahier §5.4.5)."""

    intervenants: list[Intervenant] = Field(default_factory=list)
    clients: list[Personne] = Field(default_factory=list)


class LigneTransaction(_Bloc):
    """**Reflet** d'une ligne de la transaction HubSpot (§15.41) : réécrit tel quel à chaque
    resynchronisation, jamais édité dans l'admin (MET-17). Les phases y désignent leur ligne
    (`Phase.hubspot_line_item_id`) ; ce que la ligne dit d'une phase, et ce qu'est une ligne
    (phase, frais, autre), appartient à `services/lignes_hubspot.py`.

    Recopié sans borne, comme le bloc `transaction` : une valeur inattendue dans le CRM ne doit
    pas bloquer la synchronisation des autres blocs. Un champ vide dans HubSpot vaut `None`.
    """

    id: str = Field(min_length=1, max_length=_LONGUEUR_MAX_ID_EXTERNE)
    #: Nom de la ligne (`name`) : le titre d'une phase, « Frais de gestion » pour un frais.
    nom: str | None = None
    description: str | None = None
    #: Quantité (`quantity`) : les JEH d'une phase.
    quantite: float | None = None
    #: Prix unitaire (`price`) : le prix du JEH d'une phase, le montant d'un frais.
    prix: float | None = None
    #: Remise en pourcentage (`hs_discount_percentage`) : 100 pour une phase offerte.
    remise: float | None = None
    #: Coût unitaire (`hs_cost_of_goods_sold`) : vide sur toute ligne qu'ETIC Docs écrit.
    cout: float | None = None
    #: Montant de la ligne, remise déduite (`amount`), calculé par HubSpot.
    montant: float | None = None
    #: Numéro de la phase (`numero_de_phase`) : 0 pour un frais.
    numero_phase: int | None = None
    #: Semaine de début de la phase, comptée depuis la signature (`semaine_de_debut`).
    semaine_debut: int | None = None
    #: Durée de la phase en semaines (`semaines`).
    semaines: int | None = None
    #: Rang de la ligne (`hs_position_on_quote`).
    rang: int | None = None
    #: Création de la ligne dans HubSpot (`createdate`) : une ligne de phase antérieure à
    #: l'application du phasage est une ligne héritée (§15.41).
    cree_le: datetime | None = None


#: Source d'une analyse (PHA-08) : les valeurs de `core/constants.SOURCES_ANALYSE`.
SourceAnalyse = Literal["phasage", "PC", "CE", "CC", "BC"]


class Phasage(_Bloc):
    """Analyse de phasage appliquée au JSON (§5.4.1, PHA-06).

    Trace **quelle** analyse a produit les blocs de provenance phasage : sans elle, une
    synthèse ou des phases venues d'un PDF ne se rattachent à rien. Les champs sont posés
    ensemble par l'application d'une analyse confirmée, et restent nuls tant qu'aucune ne l'a
    été.
    """

    #: Identifiant de l'analyse appliquée (table des analyses de phasage, Lot 2).
    analyse_id: str | None = Field(default=None, max_length=_LONGUEUR_MAX_ID_EXTERNE)
    applique_le: datetime | None = None
    #: Fichier source de l'analyse — le phasage technique déposé (PHA-01), désigné par son
    #: identifiant Drive ou son nom de fichier.
    fichier: str | None = Field(default=None, max_length=LONGUEUR_MAX_COURTE)
    #: Source de l'analyse appliquée (PHA-08) : le phasage technique, ou la PC, la CE, la CC ou
    #: le BC lus — `core/constants.SOURCES_ANALYSE`. Nulle avant la première application qui la
    #: pose.
    source: SourceAnalyse | None = None


#: Plage **unique** d'un pourcentage d'acompte (GEN-18, décision du 2026-10-21) : de 1 % à
#: 99 % inclus, au centième, que l'acompte soit actif ou non, pour le bloc `acompte`, la
#: fenêtre d'acompte et le pourcentage par défaut des Paramètres (ADM-04). Sous 1 %, l'acompte
#: d'une CE « 2 factures » s'arrondirait à quelques centimes, voire à 0,00 €.
POURCENTAGE_ACOMPTE_MINIMUM: Final[float] = 1.0
POURCENTAGE_ACOMPTE_MAXIMUM: Final[float] = 99.0
#: Message du refus, le même pour l'admin, la carte et les Paramètres.
MESSAGE_PLAGE_ACOMPTE: Final[str] = "De 1 % à 99 %, au centième."
#: Raisons d'un refus (`details.errors[0].type`) : hors de la plage, ou plus fin que le centième.
TYPE_POURCENTAGE_HORS_PLAGE: Final[str] = "pourcentage_hors_plage"
TYPE_POURCENTAGE_AU_CENTIEME: Final[str] = "pourcentage_au_centieme"


def au_centieme(pourcentage: float) -> bool:
    """Vrai si le pourcentage ne va pas plus loin que le centième (30,25 %)."""
    return round(pourcentage, 2) == pourcentage


def pourcentage_acompte_admis(pourcentage: float) -> bool:
    """Vrai si le pourcentage tient dans la plage de l'acompte, au centième."""
    return (
        POURCENTAGE_ACOMPTE_MINIMUM <= pourcentage <= POURCENTAGE_ACOMPTE_MAXIMUM
        and au_centieme(pourcentage)
    )


def _verifier_pourcentage_acompte(pourcentage: float) -> float:
    if not POURCENTAGE_ACOMPTE_MINIMUM <= pourcentage <= POURCENTAGE_ACOMPTE_MAXIMUM:
        raise PydanticCustomError(TYPE_POURCENTAGE_HORS_PLAGE, MESSAGE_PLAGE_ACOMPTE)
    if not au_centieme(pourcentage):
        raise PydanticCustomError(TYPE_POURCENTAGE_AU_CENTIEME, MESSAGE_PLAGE_ACOMPTE)
    return pourcentage


#: Pourcentage d'acompte : part du montant total hors taxe de l'étude, frais compris (30 pour
#: 30 %), dans la plage unique. Le type du bloc `acompte` et des entrées de la fenêtre.
PourcentageAcompte = Annotated[
    float,
    AfterValidator(_verifier_pourcentage_acompte),
    Field(
        json_schema_extra={
            "minimum": POURCENTAGE_ACOMPTE_MINIMUM,
            "maximum": POURCENTAGE_ACOMPTE_MAXIMUM,
        }
    ),
]


def prix_jeh_admis(prix: float) -> bool:
    """Vrai si le prix du JEH est strictement positif, au plus `PRIX_JEH_MAXIMUM`, au centime :
    un prix nul ferait des phases gratuites sans le dire (une phase offerte se marque offerte,
    GEN-16), un prix au-delà du maximum est une faute de frappe."""
    return 0 < prix <= PRIX_JEH_MAXIMUM and au_centieme(prix)


def _verifier_prix_jeh_au_centime(prix: float) -> float:
    """Un prix s'écrit au centime : une décimale de plus serait arrondie sans le dire."""
    if not au_centieme(prix):
        raise ValueError("Le prix du JEH s'écrit au centime.")
    return prix


#: Prix du JEH saisi, en euros, au centime : celui d'une phase corrigée dans l'aperçu d'une
#: analyse (PHA-04). 0 est admis — une phase gratuite, imprimée « OFFERT » (GEN-16) — ; le prix
#: par défaut des Paramètres, lui, reste strictement positif (`prix_jeh_admis`, ADM-04).
PrixJeh = Annotated[
    float, Field(ge=0, le=PRIX_JEH_MAXIMUM), AfterValidator(_verifier_prix_jeh_au_centime)
]


class Acompte(_Bloc):
    """Acompte d'une PC, CE ou BC (GEN-18) : le dernier choix confirmé dans la fenêtre
    d'acompte de leur génération, seule provenance du bloc (§5.4) — un seul bloc pour les
    trois : un choix fait à la PC pré-remplit la CE, et inversement (§15.25).

    `pourcentage` est conservé même quand l'acompte est désactivé, pour pré-remplir la fenêtre
    suivante avec le dernier choix ; actif ou non, il tient dans la même plage.
    """

    actif: bool
    pourcentage: PourcentageAcompte


#: Façons de fixer un frais (HUB-11, §15.39) : en % du montant total, ou en euros.
ModeFrais = Literal["pourcentage", "montant"]


class RegleFrais(_Bloc):
    """Règle d'un frais de l'étude (§15.39) — **jamais un montant** : HubSpot seul les porte.

    `pourcentage` : le frais vaut `valeur` % du montant total, frais compris
    (`coherence_json.montants_frais`), recalculé à chaque écriture des montants ; `montant` :
    le frais est celui de la transaction HubSpot, tel quel — aucune valeur n'est gardée ici.
    """

    mode: ModeFrais
    #: Pourcentage (15 pour 15 %), requis en mode `pourcentage`, absent en mode `montant`.
    valeur: float | None = Field(default=None, ge=0, lt=100, allow_inf_nan=False)

    @model_validator(mode="after")
    def _valeur_selon_mode(self) -> RegleFrais:
        if (self.mode == "pourcentage") != (self.valeur is not None):
            raise ValueError("un pourcentage porte sa valeur, un montant n'en porte pas")
        return self


class ReglesFrais(_Bloc):
    """Règles des deux frais (§15.39), écrites par la seule fixation des frais (HUB-11)."""

    frais_gestion: RegleFrais
    eco_participation: RegleFrais


#: Type de client d'une étude (GEN-14) : les valeurs de `core/constants.TYPES_CLIENT`.
TypeClient = Literal["particulier", "entreprise"]


class SyncMeta(_Bloc):
    """Métadonnées de fraîcheur (MET-08) : la date de la dernière synchronisation HubSpot.

    Le bloc n'existe qu'**après** une synchronisation : seule une lecture de HubSpot le pose
    (`services/etudes_json.py`), une édition, une application de phasage ou une confirmation de
    rétribution le **conservent** tel quel — ou conservent son absence. Il est dénormalisé dans
    la colonne `sync_at`, nulle tant qu'il est absent (`DATABASE.md` §4.2). La date de la
    dernière écriture, elle, est `etudes_json.updated_at`.
    """

    #: Horodatage de la dernière synchronisation HubSpot — pas de la dernière écriture.
    synchronise_le: datetime


# --- Document complet ------------------------------------------------------------------


class EtudeJsonV7(_Bloc):
    """JSON d'étude, version 7 — source de vérité de suivi de l'étude (cahier §5.4)."""

    schema_version: Literal[7] = SCHEMA_VERSION

    etude: EtudeRef
    synthese: Synthese = Field(default_factory=Synthese)
    transaction: Transaction = Field(default_factory=Transaction)
    dates: Dates = Field(default_factory=Dates)
    phases: list[Phase] = Field(default_factory=list)
    #: Reflet des lignes de la transaction (§15.41), vide tant qu'elle n'en a pas.
    lignes: list[LigneTransaction] = Field(default_factory=list)
    livrables: list[Livrable] = Field(default_factory=list)
    elements_client: list[ElementClient] = Field(default_factory=list)
    totaux: Totaux = Field(default_factory=Totaux)
    personnes: Personnes = Field(default_factory=Personnes)
    phasage: Phasage = Field(default_factory=Phasage)
    #: Acompte choisi à la génération de la PC, CE ou BC (GEN-18) ; `None` tant qu'aucun choix
    #: n'a été confirmé.
    acompte: Acompte | None = None
    #: Règles des frais fixées dans l'onglet Trésorerie (§15.39) ; `None` tant qu'aucune n'a été
    #: enregistrée — la règle effective se déduit alors de la transaction
    #: (`montants_hubspot.regles_effectives`).
    regles_frais: ReglesFrais | None = None
    #: Type de client choisi dans la fenêtre de génération (GEN-14) ; `None` tant qu'aucun choix
    #: n'est enregistré — il se déduit alors de l'entreprise associée (`services/type_client`).
    type_client: TypeClient | None = None
    #: Absent tant qu'aucune synchronisation HubSpot n'a eu lieu (MET-08). `payload_normalise`
    #: omet la clé plutôt que d'écrire `null`.
    sync: SyncMeta | None = None

    @property
    def phases_realisees(self) -> bool:
        """Vrai si une phase au moins est réalisée — facturée ou offerte, pas optionnelle : les
        totaux disent alors un vrai montant, 0 compris (GEN-16). Sinon, rien n'est vendu, et un
        total à 0 n'est pas renseigné."""
        return any(not phase.optionnelle for phase in self.phases)

    @model_validator(mode="after")
    def _appliquer_champs_calcules(self) -> EtudeJsonV7:
        """Invariants des listes, puis MET-06 : recalcul systématique, quel que soit le chemin
        de construction."""
        _refuser_doublons(
            [phase.numero for phase in self.phases], "deux phases portent le même numéro"
        )
        _refuser_doublons(
            [livrable.id for livrable in self.livrables if livrable.id is not None],
            "deux livrables portent le même identifiant",
        )
        _refuser_doublons(
            [phase.hubspot_line_item_id for phase in self.phases if phase.hubspot_line_item_id],
            "deux phases désignent la même ligne de la transaction",
        )
        appliquer_calculs(self)
        return self


def _refuser_doublons(valeurs: list[Any], message: str) -> None:
    """Refuse une liste dont une valeur revient (MET-07) : un numéro de phase désigne une seule
    phase (rattachement d'un livrable, GEN-16), un identifiant un seul livrable (MET-20)."""
    if len(set(valeurs)) != len(valeurs):
        raise ValueError(message)


def _prix_phase(nb_jeh: int, prix_jeh: float | None) -> float | None:
    """`nb_jeh × prix_jeh` (MET-06) : 0 à 0 JEH, quel que soit le prix ; vide si le prix n'est
    pas connu."""
    if nb_jeh == 0:
        return 0.0
    if prix_jeh is None:
        return None
    return arrondir_montant(nb_jeh * prix_jeh)


def appliquer_calculs(modele: EtudeJsonV7) -> None:
    """Recalcule sur place tous les champs calculés (MET-06).

    `prix_phase = nb_jeh × prix_jeh` · `prix_total = Σ prix_phase` des phases facturées ·
    `nb_jeh_total = Σ nb_jeh` des phases réalisées · `nb_jeh_factures = Σ nb_jeh` des phases
    facturées · `jeh_par_intervenant = Σ des JEH de chacun sur les phases rétribuées`
    (`Phase.retribuee`) · dates d'une phase planifiée en semaines, depuis `dates.signature`
    (`dates_des_semaines`).

    Prix inconnu (`prix_jeh` vide) : `prix_phase` vide, sauf à 0 JEH, où la phase vaut 0 quel
    que soit son prix ; `prix_total` vide dès qu'une phase facturée n'a pas de prix.

    Offertes et optionnelles (GEN-16, §15.17) : une phase **optionnelle** n'entre dans aucun
    total — elle n'est que proposée ; une phase **offerte** est réalisée, donc comptée dans les
    JEH réalisés, mais facturée 0 € : son prix n'entre pas dans `prix_total`, et ses JEH ne
    sont pas rétribués — ils n'entrent pas dans les JEH par intervenant. Une phase facturée à 0
    (0 = offert) ne l'est pas non plus. Le `prix_phase` de
    l'une et de l'autre reste calculé.

    Les JEH par intervenant se déduisent des **intervenants des phases**, jamais du bloc
    Personnes : une personne associée à la transaction sans phase n'a pas de JEH, et l'y
    faire figurer à zéro laisserait croire que la répartition est connue. Pour la même raison,
    un intervenant n'y figure que s'il a des JEH : cité à 0 seulement — une répartition fausse
    est écrite telle qu'envoyée, zéros compris (`intervenants_ecrits`) —, il n'y est pas.

    L'affectation directe des attributs est sûre ici : `validate_assignment` est désactivé
    (défaut Pydantic v2), donc écrire dans un `model_validator(mode="after")` ne relance pas
    la validation et ne peut pas boucler.
    """
    prix_total: float | None = 0.0
    nb_jeh_total = 0
    nb_jeh_factures = 0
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
        phase.prix_phase = _prix_phase(phase.nb_jeh, phase.prix_jeh)
        if phase.optionnelle:
            continue
        nb_jeh_total += phase.nb_jeh
        if not phase.facturee:
            continue
        if prix_total is not None:
            prix_total = None if phase.prix_phase is None else prix_total + phase.prix_phase
        nb_jeh_factures += phase.nb_jeh
        if not phase.retribuee:
            continue
        for intervenant in phase.intervenants:
            identifiant = intervenant.hubspot_contact_id
            jeh_par_intervenant[identifiant] = (
                jeh_par_intervenant.get(identifiant, 0) + intervenant.nb_jeh
            )

    modele.totaux.prix_total = None if prix_total is None else arrondir_montant(prix_total)
    modele.totaux.nb_jeh_total = nb_jeh_total
    modele.totaux.nb_jeh_factures = nb_jeh_factures
    modele.totaux.jeh_par_intervenant = [
        JehIntervenant(hubspot_contact_id=identifiant, nb_jeh=nb_jeh)
        for identifiant, nb_jeh in jeh_par_intervenant.items()
        if nb_jeh > 0
    ]

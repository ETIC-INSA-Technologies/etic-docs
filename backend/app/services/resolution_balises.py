"""Résolution balise → valeur — GEN-02 (cahier §5.5), configurée par ADM-03 (§8.3).

Une balise s'écrit `{{cle}}` dans un template Google Docs ou Slides. Le référentiel des types
de documents associe à chaque balise sa **source** — un chemin dans le contexte d'étude
(GEN-01) ou dans le contexte intervenant (GEN-07) — et son **format** de rendu. Ce module est
le **service unique** qui traduit ce couple en texte prêt à remplacer, et il est **pur** :
aucune session de base, aucun appel réseau, aucune horloge. Il reçoit un contexte déjà agrégé
et rend un résultat ; c'est ce qui le rend testable exigence par exigence et rejouable à
l'identique.

Il rend aussi le service inverse, celui dont ADM-03 a besoin : dire si une source **désigne
quelque chose**, pour la refuser à l'enregistrement plutôt qu'à la génération, quand le
template est déjà copié sur le Drive.

------------------------------------------------------------------------------------------
La grammaire des chemins
------------------------------------------------------------------------------------------

Une source n'est pas un chemin d'attributs Python : c'est un chemin d'un **catalogue**
explicite, rédigé pour un membre de l'association qui configure une balise, et chaque entrée
y porte son libellé, ses formats admis et sa provenance. Cinq formes, et elles seules :

- **un champ simple** — `dates.signature`, `client.nom`, `intervenant.code_postal` ;
- **une liste entière** — `phases`, `livrables`, `elements_client` ;
- **un élément de liste** — `phases[1].titre` : l'index est **positionnel et commence à 1**
  (`phases[1]` est la première phase du document, quel que soit son numéro) ;
- **un champ de tous les éléments** — `phases[].titre` : la liste des titres de phases ;
- **une propriété du portail HubSpot** — `hubspot.<provenance>.<nom interne>` (§15.15) : la
  transaction, son entreprise, le client, le signataire, le payeur ou l'intervenant du document.
  Celle-là n'est pas au catalogue : le portail de chaque Junior-Entreprise a les siennes, et
  l'admin les choisit dans la liste que le portail sert. Ses valeurs sont lues à la génération,
  sous leur nom du portail (`ProprietesPortail`).

Un catalogue plutôt qu'une réflexion sur les modèles Pydantic, pour trois raisons : l'écran
de configuration peut en faire une liste déroulante avec des libellés lisibles ; une source
fautive est rejetée à l'enregistrement, avec la liste de ce qui existe ; et rien du contexte
n'est exposé par accident — un chemin qui n'est pas au catalogue n'existe pas, fût-il valide
en Python.

------------------------------------------------------------------------------------------
Les formats
------------------------------------------------------------------------------------------

Les sept formats, et rien d'autre : `texte`, `montant`, `montant_court` (le budget),
`montant_lettres` (GEN-18), `date`, `liste`, `siret`. Chaque
entrée du catalogue déclare ceux qu'elle **admet** et celui qu'elle prend par défaut : un
format qui ne convient pas à la source (une date sur une liste de phases) est refusé à
l'enregistrement, comme une source inconnue.

Ce qu'ils rendent est ce qu'un document contractuel attend, jamais une représentation
technique : `1 800,00 €` et non `1800.0`, `15 décembre 2026` et non `2026-12-15`, et **rien
du tout** quand la donnée manque — un `None`, un `[]` ou un horodatage ISO dans une
convention signée serait pire qu'un document non généré.

------------------------------------------------------------------------------------------
Les listes, sans boucle dans le template
------------------------------------------------------------------------------------------

Un template Google Docs n'a pas de boucle : `{{phases}}` est un emplacement unique, qui doit
produire quelque chose. Une liste est donc rendue en **une ligne par élément, séparées par
des sauts de ligne**, sans tiret ni puce ajoutés. C'est volontaire : le remplacement de texte
de l'API Google scinde la ligne en autant de paragraphes, qui **héritent du style du
paragraphe** où la balise était posée. Un `{{phases}}` placé dans une liste à puces du
template donne donc une liste à puces ; préfixer les lignes d'un tiret en produirait deux.

Chaque ligne d'une liste entière est composée par le catalogue (« Phase 1 — Étude de
l'existant : 4 JEH, 1 600,00 € ») ; une projection (`phases[].titre`) rend une ligne par
valeur, chacune dans le format du champ projeté.

------------------------------------------------------------------------------------------
Ce que la génération refusera (GEN-04)
------------------------------------------------------------------------------------------

Une balise non résoluble ne produit pas un booléen : elle produit une `DonneeManquante`, qui
porte la balise, sa source, le **libellé** de la donnée, son **origine** et une phrase disant
**où la corriger** — propriété HubSpot, phasage technique, fenêtre de rétribution, annuaire,
ou configuration du type de document. C'est cette liste que la génération montre à
l'utilisateur avant de ne rien générer.

Est manquante une donnée absente, mais aussi une chaîne vide (HubSpot rend une propriété non
renseignée en chaîne vide, pas en `null`), une liste vide, un rôle que **personne** ne tient
sur la transaction — et un rôle que **plusieurs** contacts tiennent, cas où choisir le
premier enverrait une convention au mauvais destinataire. Pour le signataire, la fenêtre de
génération fait choisir (`demandes.DemandeSignataire`) : le contexte n'en garde alors qu'un.

La phrase qui dit où corriger vient de la provenance (`libelles.ACTIONS_ORIGINE_DONNEE`) : ce
module ne nomme aucun écran, aucune section de la carte.

------------------------------------------------------------------------------------------
Les balises d'élément (GEN-09)
------------------------------------------------------------------------------------------

Un rendu de la génération composée (tableau à lignes répétées, diapositive répétée, grille)
reproduit un modèle pour chaque élément d'une liste ; ce modèle porte des **balises
d'élément**, `{{phase.titre}}`, `{{livrable.format}}`, qui ne sont pas des balises du
référentiel. Leur grammaire est `<élément>.<champ>` : l'élément est le singulier d'une liste
du catalogue (`LISTES_PAR_ELEMENT`), le champ l'un de ceux que la liste déclare
(`COLLECTIONS[liste].champs`, ceux-là mêmes que sert `phases[2].titre`), rendu dans son
format par défaut. Voir la section « Balises d'élément », en fin de module, et son contrat
`ElementsResolus` que l'exécuteur des rendus consomme.
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from functools import lru_cache
from types import MappingProxyType
from typing import Any, Final, Protocol

from app.core import libelles, natures, references
from app.core.constants import (
    FORMAT_BALISE_DATE,
    FORMAT_BALISE_LISTE,
    FORMAT_BALISE_MONTANT,
    FORMAT_BALISE_MONTANT_COURT,
    FORMAT_BALISE_MONTANT_LETTRES,
    FORMAT_BALISE_SIRET,
    FORMAT_BALISE_TEXTE,
    MOTIF_NOM_PROPRIETE_HUBSPOT,
    OBJETS_HUBSPOT_PAR_PROVENANCE,
    ORIGINE_DONNEE_ACOMPTE,
    ORIGINE_DONNEE_ANNUAIRE,
    ORIGINE_DONNEE_CONFIGURATION,
    ORIGINE_DONNEE_HUBSPOT,
    ORIGINE_DONNEE_PHASAGE,
    ORIGINE_DONNEE_RETRIBUTION,
    ORIGINE_DONNEE_SYNTHESE_CC,
    PROPRIETE_CHEF_PROJET,
    PROPRIETE_CIVILITE_CONTACT,
    PROPRIETE_RESPONSABLE_SUIVI,
    PROVENANCE_ANNUAIRE,
    PROVENANCE_AVENANT,
    PROVENANCE_CLIENT,
    PROVENANCE_CONTACTS_ETIC,
    PROVENANCE_ENTREPRISE,
    PROVENANCE_ETUDE,
    PROVENANCE_INTERVENANT,
    PROVENANCE_LIVRABLE,
    PROVENANCE_PAYEUR,
    PROVENANCE_PHASAGE,
    PROVENANCE_SIGNATAIRE,
    PROVENANCE_TRANSACTION,
    TYPES_AVEC_PHASAGE,
)
from app.core.horloge import date_a_paris
from app.core.libelles import libelle
from app.core.nombres import lire_nombre
from app.core.taux import en_pourcent
from app.core.typographie import (
    INSECABLE,
    au_centime,
    date_longue,
    entre_guillemets,
    enumeration,
    jeh_avec_unite,
    montant_document,
    montant_ecran,
    montant_en_lettres,
    nom_de_famille,
    nombre_francais,
    pourcentage_francais,
)
from app.integrations.base import SERVICE_ANNUAIRE, SERVICE_HUBSPOT
from app.schemas.contexte import ContactHubSpot, ContexteEtude, ContexteIntervenant, Officier
from app.schemas.etude_json import ElementClient, EtudeJsonV7, Livrable, Phase
from app.schemas.incoherence import DestinationOut
from app.services import roles_hubspot, type_client
from app.services.acompte import MontantsAcompte, MontantsEtude, SansMontants, montants_etude
from app.services.acompte import montants as montants_acompte
from app.services.rendus.echeancier import (  # pur : pas de cycle
    PhaseEcheancier,
    duree_etude,
    phase_finale,
)
from app.services.rendus.elements import ElementManquantError  # sans dépendance : pas de cycle

# --------------------------------------------------------------------------------------
# Écriture d'une balise dans un template
# --------------------------------------------------------------------------------------

#: Une balise dans le texte d'un template : `{{cle}}`, espaces tolérés **sans saut de ligne**.
#: Sert à l'orchestration de la génération pour relever les balises **réellement présentes**
#: dans le template. Les paragraphes du texte relevé sont joints par des `\n`
#: (`integrations/docs_slides.texte`) et `replaceAllText` ne franchit pas une fin de
#: paragraphe : un `{{` resté seul en fin de paragraphe n'est donc pas une balise, ni pour le
#: relevé des clés ni pour celui des formes — les deux lisent ce seul motif.
MOTIF_BALISE: Final[re.Pattern[str]] = re.compile(r"\{\{[^\S\n]*([^{}\n]+?)[^\S\n]*\}\}")


def marqueur(cle: str) -> str:
    """Balise telle qu'elle s'écrit dans un template : `{{cle}}`."""
    return f"{{{{{cle}}}}}"


#: Glissé entre deux accolades d'une valeur (U+2060, WORD JOINER) : invisible, sans largeur ni
#: coupure de ligne, il fait de `{{` deux accolades qui ne forment plus une balise.
SEPARATEUR_ACCOLADES: Final[str] = "⁠"
_ACCOLADES_DOUBLEES: Final[re.Pattern[str]] = re.compile(r"([{}])(?=\1)")


def neutraliser_balises(texte: str) -> str:
    """Le texte d'une **valeur**, ses accolades doubles neutralisées (S2).

    Une valeur venue de HubSpot, du JSON d'étude ou du phasage peut contenir `{{…}}` : un
    livrable nommé `Rapport {{numero}}`. Insérée telle quelle, elle serait réécrite par le
    remplacement des balises qui suit (`replaceAllText`), ou resterait en clair, une balise
    inconnue dans une pièce contractuelle, sans que le contrôle des balises non remplacées la
    voie. Un `SEPARATEUR_ACCOLADES` entre deux accolades qui se suivent la rend inerte : le
    document imprime ce que l'utilisateur a saisi, à l'identique pour l'œil, et ni le relevé
    (`MOTIF_BALISE`) ni la recherche de Google ne la prennent plus pour une balise.

    Appliqué en **un seul** point, la fin de la résolution d'une balise (`_resoudre_une`) :
    balises ordinaires, propriétés du portail et champs d'élément des rendus y passent tous.
    """
    return _ACCOLADES_DOUBLEES.sub(rf"\1{SEPARATEUR_ACCOLADES}", texte)


def cles_du_texte(texte: str) -> list[str]:
    """Clés des balises présentes dans un texte, dans l'ordre, sans doublon."""
    return list(dict.fromkeys(trouve.group(1) for trouve in MOTIF_BALISE.finditer(texte)))


def formes_du_texte(texte: str) -> dict[str, tuple[str, ...]]:
    """Balises du texte : clé → formes **littérales** sous lesquelles elle y est écrite.

    Toutes les formes, la canonique `{{cle}}` comprise. Deux usages, par la génération :

    - le **remplacement** vise chaque forme telle qu'elle est écrite : `MOTIF_BALISE` tolère
      les espaces (`{{ numero_etude }}`), `replaceAllText` non, qui cherche une chaîne
      littérale ;
    - le **contrôle** après remplacement : une forme relevée ici que Google n'a remplacée
      nulle part est restée en clair dans le document — typiquement une balise coupée en deux
      par une mise en forme, que le relevé recolle et que le remplacement ne trouve pas.
    """
    formes: dict[str, list[str]] = {}
    for trouve in MOTIF_BALISE.finditer(texte):
        liste = formes.setdefault(trouve.group(1), [])
        if trouve.group(0) not in liste:
            liste.append(trouve.group(0))
    return {cle: tuple(liste) for cle, liste in formes.items()}


# --------------------------------------------------------------------------------------
# Contrat de sortie
# --------------------------------------------------------------------------------------


class DefinitionBalise(Protocol):
    """Ce que la résolution lit d'une balise : sa clé, sa source, son format.

    Un `Protocol` plutôt que le modèle `Balise` : le service reste pur et se teste sans
    base, et l'orchestration lui passe les lignes du référentiel telles quelles.
    """

    @property
    def cle(self) -> str: ...

    @property
    def source(self) -> str | None: ...

    @property
    def format(self) -> str: ...


@dataclass(frozen=True, slots=True)
class ElementConcerne:
    """L'élément de liste à qui un champ manque : le champ sans rang (« Livrable - utilisation »)
    et l'élément par son nom (« Code source »), ou par son rang s'il n'en a pas. `index` : sa
    place dans la liste — une composition relève les manques dans son propre ordre."""

    champ: str
    index: int
    designation: str


@dataclass(frozen=True, slots=True)
class DonneeManquante:
    """Une donnée qu'une balise attendait et que le contexte ne porte pas (GEN-04).

    Assez pour dire à l'utilisateur **quoi** manque et **où** le corriger : `libelle` nomme
    la donnée en français, `origine_libelle` nomme sa provenance, `message` est la phrase
    d'action. `source` est nulle quand la balise n'a pas de source configurée.
    """

    cle: str
    source: str | None
    libelle: str
    origine: str
    message: str
    #: L'onglet où la corriger, posé par l'absence qui rédige son propre message
    #: (`_Absence.ou_corriger`) ; sinon déduit de la phrase d'action générique.
    ou_corriger: DestinationOut | None = None
    #: L'élément de liste à qui elle manque ; `None` pour toute autre donnée. C'est par lui que
    #: `regrouper_manquantes` réunit en une entrée le même champ de plusieurs éléments.
    element: ElementConcerne | None = None

    @property
    def origine_libelle(self) -> str:
        """Provenance telle qu'elle s'affiche."""
        return libelle(libelles.ORIGINES_DONNEE, self.origine)

    @property
    def destination(self) -> DestinationOut | None:
        """L'onglet de la carte où elle se corrige, et le bouton qui y mène ; `None` quand elle
        se corrige dans la fenêtre même (une liste, l'acompte) ou hors de l'étude (HubSpot,
        l'annuaire, la configuration)."""
        return self.ou_corriger or _DESTINATIONS.get(self.message)


@dataclass(frozen=True, slots=True)
class Resolution:
    """Ce que la génération reçoit : les remplacements faits, ce qui manque, et de quoi résoudre
    les balises d'élément des rendus.

    `valeurs` et `manquantes` sont disjoints : une balise est résolue ou manquante, jamais
    remplacée par une valeur de repli. `complete` est le feu vert de GEN-04.

    `vue` : ce dans quoi les balises ont été résolues (contexte d'étude, intervenant, avenant,
    propriétés du portail). Les rendus en tirent leurs éléments (`fournisseur`) sans relire le
    contexte ; `None` pour une résolution construite à la main.
    """

    valeurs: dict[str, str] = field(default_factory=dict)
    manquantes: tuple[DonneeManquante, ...] = ()
    vue: _Vue | None = None
    #: Balises de photo résolues (GEN-19) : clé → identifiant ETIC Members du membre. Hors de
    #: `valeurs`, qui ne porte que du texte à imprimer : une photo se pose à la place d'une image.
    photos: dict[str, str] = field(default_factory=dict)
    #: Photos que le template attend et dont le membre n'a pas de photo sur sa fiche (GEN-19) :
    #: ni valeur ni manque — la génération les tolère sur confirmation (`sans_photo`) et garde
    #: l'image du template.
    photos_absentes: tuple[DonneeManquante, ...] = ()

    @property
    def complete(self) -> bool:
        """Aucune donnée manquante : la génération peut produire le document."""
        return not self.manquantes

    def remplacements(self) -> dict[str, str]:
        """Remplacements prêts pour l'API Google : `{{cle}}` → texte."""
        return {marqueur(cle): valeur for cle, valeur in self.valeurs.items()}

    def avec_manquantes(self, *manquantes: DonneeManquante) -> Resolution:
        """La même résolution, des données manquantes en plus — la vue comprise : reconstruire
        une `Resolution` champ par champ la perdrait sans bruit."""
        return dataclasses.replace(self, manquantes=(*self.manquantes, *manquantes))

    def fournisseur(self) -> ElementsResolus:
        """Les éléments des listes, pour l'exécuteur des rendus (GEN-09)."""
        if self.vue is None:
            raise ValueError("Cette résolution n'a pas de vue : aucun élément à fournir.")
        return ElementsResolus(self.vue)

    def fournisseur_tolerant(self) -> ElementsTolerants:
        """Les éléments des listes pour une génération forcée (`ElementsTolerants`)."""
        if self.vue is None:
            raise ValueError("Cette résolution n'a pas de vue : aucun élément à fournir.")
        return ElementsTolerants(self.vue)


# --------------------------------------------------------------------------------------
# Absences — pourquoi une donnée n'est pas là
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Absence:
    """Retour d'un extracteur qui sait **pourquoi** la donnée manque.

    Un extracteur rend `None` quand la donnée est simplement absente — l'origine de l'entrée
    du catalogue suffit alors à composer le message. Il rend une `_Absence` quand la raison
    est particulière : rôle tenu par personne, rôle tenu par plusieurs, source externe
    indisponible.
    """

    origine: str
    message: str
    #: L'onglet de la carte que son message désigne, s'il en désigne un.
    ou_corriger: DestinationOut | None = None


#: Les boutons des absences qui rédigent leur propre message (`_Absence.ou_corriger`).
_OUVRIR_ANALYSE: Final = DestinationOut(libelle="Ouvrir l'analyse", onglet="phasage")
_FIXER_FRAIS: Final = DestinationOut(libelle="Fixer les frais", onglet="tresorerie")
_CORRIGER_CONTENU: Final = DestinationOut(libelle="Corriger le contenu", onglet="contenu")


_HUBSPOT_INDISPONIBLE: Final[str] = (
    "HubSpot n'a pas répondu : réessayez dans un instant, puis relancez la génération."
)
_ANNUAIRE_INDISPONIBLE: Final[str] = (
    "L'annuaire ETIC n'a pas répondu : réessayez dans un instant, puis relancez la génération."
)


# --------------------------------------------------------------------------------------
# Formats de rendu
# --------------------------------------------------------------------------------------

#: Formats de date acceptés en entrée d'une propriété HubSpot **texte** (`date_of_birth` en
#: est une sur ce portail) : l'ISO du JSON d'étude et la forme française saisie à la main.
_FORMATS_DATE_LUS: Final[tuple[str, ...]] = ("%Y-%m-%d", "%d/%m/%Y")

#: Nombre minimal de chiffres d'un horodatage HubSpot en millisecondes (10¹⁰ ms : avril 1970).
_CHIFFRES_MIN_MILLISECONDES: Final[int] = 11

#: Prix d'une phase **offerte** tel que le budget l'imprime (GEN-16), dans tout format de
#: montant, en lettres compris : réalisée, la phase est facturée 0 €.
LIBELLE_OFFERT: Final[str] = "OFFERT"


@dataclass(frozen=True, slots=True)
class _Mention:
    """Un montant qu'un mot remplace : imprimé tel quel dans tout format de montant, là où un
    nombre serait mis en forme (`_rendre_montant`, `_rendre_montant_lettres`)."""

    texte: str


_PRIX_OFFERT: Final[_Mention] = _Mention(LIBELLE_OFFERT)

#: Une donnée **sans objet**, pas manquante : la référence du dernier avenant d'une étude qui
#: n'en a pas, le numéro de l'avenant précédent d'un premier avenant. Elle s'imprime vide, et
#: ne s'emploie que dans un bloc que la donnée « Oui / Non » correspondante garde ou retire
#: (`etude.avenant_signe`, `avenant.a_un_precedent`) : une balise d'un bloc retiré est résolue
#: quand même, et manquante, elle refuserait la génération que le bloc devait permettre.
_SANS_OBJET: Final[_Mention] = _Mention("")

#: Les trois cases du budget d'une phase **offerte** — coût par JEH, nombre de JEH, montant —
#: telles que les commerciaux les écrivent (§15.26). Pas une donnée manquante (GEN-04).
#: L'estimation et `prix_phase` gardent « OFFERT » : des conditions de template en dépendent.
LIBELLE_OFFERTE: Final[str] = "OFFERTE"
_CASE_OFFERTE: Final[_Mention] = _Mention(LIBELLE_OFFERTE)

#: Valeurs d'une donnée « Oui / Non », qu'une condition interroge (`{{#if acompte.actif is
#: Oui}}`) : le catalogue des conditions reste celui de `rendus/conditions.py`.
OUI: Final[str] = "Oui"
NON: Final[str] = "Non"


def _oui_non(vrai: bool) -> str:
    return OUI if vrai else NON


def _rendre_texte(valeur: Any) -> str | None:
    """Rend une valeur en texte brut, sans jamais laisser passer une forme technique.

    `None` rend `None`, pas `"None"` : c'est ce qui fait qu'une description de phase absente
    devient une donnée manquante au lieu d'imprimer le mot dans une convention. Une `_Mention`
    s'imprime telle quelle — `_SANS_OBJET`, le vide voulu, compris.
    """
    if isinstance(valeur, _Mention):
        return valeur.texte
    if valeur is None:
        return None
    if isinstance(valeur, bool):  # pragma: no cover - aucune entrée du catalogue n'est booléenne
        return None
    if isinstance(valeur, (date, datetime)):
        return _rendre_date(valeur)
    if isinstance(valeur, int):
        return str(valeur)
    if isinstance(valeur, float):
        return nombre_francais(valeur, decimales=2)
    texte = str(valeur).strip()
    return texte or None


def _rendre_montant(valeur: Any) -> str | None:
    """Montant en euros d'un document : `1 800,00 €`, centimes toujours écrits
    (`core/typographie.montant_document`). Une valeur non numérique est manquante.

    L'écran qui compare ce prix à HubSpot l'écrit au même centime (`montant_ecran`). Une
    propriété numérique du portail arrive en **chaîne** (`"1800.5"`) : elle est lue comme un
    nombre (`core/nombres.lire_nombre`), et toute autre chaîne reste manquante. Une `_Mention`
    s'imprime telle quelle.
    """
    return _rendre_montant_avec(valeur, montant_document)


def _rendre_montant_court(valeur: Any) -> str | None:
    """Montant en euros du budget : `3 000 €`, `1 234,50 €` — centimes écrits seulement s'il y
    en a (`montant_ecran`). Mêmes valeurs lues que `montant` ; une `_Mention` telle quelle."""
    return _rendre_montant_avec(valeur, montant_ecran)


def _rendre_montant_avec(valeur: Any, mise_en_forme: Callable[[float], str]) -> str | None:
    """Lecture commune des formats de montant : une `_Mention` telle quelle, un nombre (ou une
    chaîne numérique du portail) mis en forme, toute autre valeur manquante."""
    if isinstance(valeur, _Mention):
        return valeur.texte
    nombre = lire_nombre(valeur)
    return None if nombre is None else mise_en_forme(nombre)


#: Chiffres d'un SIRET : SIREN (9) puis NIC (5).
_CHIFFRES_SIRET: Final[int] = 14


def _rendre_siret(valeur: Any) -> str | None:
    """SIRET groupé 3-3-3-5 (`495 104 085 00016`) quand la valeur compte 14 chiffres, espaces
    retirés ; toute autre valeur telle quelle (`_rendre_texte`) : ni refusée ni corrigée."""
    texte = _rendre_texte(valeur)
    if texte is None:
        return None
    chiffres = "".join(texte.split())
    if len(chiffres) != _CHIFFRES_SIRET or not chiffres.isdigit():
        return texte
    groupes = (chiffres[:3], chiffres[3:6], chiffres[6:9], chiffres[9:])
    return INSECABLE.join(groupes)


def _rendre_montant_lettres(valeur: Any) -> str | None:
    """Montant en euros en toutes lettres (GEN-18) : `3900` → `trois mille neuf cents euros`.

    Mêmes valeurs lues que `montant` ; un montant négatif ou hors de portée de
    `montant_en_lettres` est manquant, comme une valeur illisible : jamais un texte approximatif
    dans un document contractuel. Une `_Mention` s'imprime telle quelle, comme en chiffres.
    """
    if isinstance(valeur, _Mention):
        return valeur.texte
    nombre = lire_nombre(valeur)
    if nombre is None:
        return None
    try:
        return montant_en_lettres(nombre)
    except ValueError:
        return None


def _rendre_date(valeur: Any) -> str | None:
    """Date en français : `15 décembre 2026`, `1er septembre 2026` au premier du mois.

    Accepte une date du JSON d'étude et, pour une propriété HubSpot texte, les formes
    `AAAA-MM-JJ` et `JJ/MM/AAAA`. Toute autre saisie est **manquante** plutôt que recopiée :
    une date illisible imprimée telle quelle dans une convention est un défaut contractuel.
    """
    jour = _convertir_en_date(valeur)
    return None if jour is None else date_longue(jour)


def _convertir_en_date(valeur: Any) -> date | None:
    """Date d'une valeur du contexte ou d'une propriété du portail, ou `None` si illisible.

    HubSpot sert une propriété **date** en `AAAA-MM-JJ`, une **date et heure** en ISO 8601
    (`2026-12-15T09:30:00.000Z`) ou, selon l'API, en millisecondes depuis l'époque : les trois
    sont lues, en UTC — la date d'un document est celle que HubSpot affiche à minuit UTC.

    Des millisecondes s'écrivent en 11 chiffres au moins (toute date depuis 1973) : une chaîne
    plus courte n'en est pas une. « 15121990 », date saisie sans séparateur dans une propriété
    texte, reste illisible — donc manquante — plutôt que d'imprimer le 1er janvier 1970.
    """
    if isinstance(valeur, datetime):
        return valeur.date()
    if isinstance(valeur, date):
        return valeur
    if not isinstance(valeur, str):
        return None
    texte = valeur.strip()
    for format_ in _FORMATS_DATE_LUS:
        try:
            return datetime.strptime(texte, format_).date()
        except ValueError:
            continue
    if texte.isdigit() and len(texte) >= _CHIFFRES_MIN_MILLISECONDES:
        try:
            return datetime.fromtimestamp(int(texte) / 1000, tz=UTC).date()
        except (OverflowError, OSError, ValueError):
            return None
    try:
        horodatage = datetime.fromisoformat(texte.replace("Z", "+00:00"))
    except ValueError:
        return None
    if horodatage.tzinfo is not None:
        horodatage = horodatage.astimezone(UTC)
    return horodatage.date()


def _rendre_liste(valeurs: Any) -> str | None:
    """Une ligne par élément, sans puce ajoutée — le paragraphe du template porte le style.

    Une liste vide est **manquante** : un `{{phases}}` sur une étude sans phase doit refuser
    la génération, pas laisser un blanc au milieu d'une convention. Une liste dont **un seul**
    élément n'a pas la valeur attendue l'est aussi : rendre les autres donnerait une liste plus
    courte que la réalité, ce qu'aucun relecteur ne verrait.

    Une `_Mention` s'imprime telle quelle : les livrables d'une phase qui n'en a pas sont une
    liste vide **voulue** (`_AUCUN_LIVRABLE`), pas manquante.
    """
    if isinstance(valeurs, _Mention):
        return valeurs.texte
    if not isinstance(valeurs, list) or not valeurs:
        return None
    if any(not ligne for ligne in valeurs):
        return None
    return "\n".join(valeurs)


_RENDUS: Final[dict[str, Callable[[Any], str | None]]] = {
    FORMAT_BALISE_TEXTE: _rendre_texte,
    FORMAT_BALISE_MONTANT: _rendre_montant,
    FORMAT_BALISE_MONTANT_COURT: _rendre_montant_court,
    FORMAT_BALISE_MONTANT_LETTRES: _rendre_montant_lettres,
    FORMAT_BALISE_DATE: _rendre_date,
    FORMAT_BALISE_LISTE: _rendre_liste,
    FORMAT_BALISE_SIRET: _rendre_siret,
}


def _pourcentage(fraction: float | None) -> str | None:
    """`0.55` → `55 %`. Un taux est une fraction en base, un pourcentage sur un document
    (`core/taux.py`, la conversion que partagent la fenêtre et le journal)."""
    if fraction is None:
        return None
    return pourcentage_francais(en_pourcent(fraction))


# --------------------------------------------------------------------------------------
# Le catalogue des sources
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ContexteAvenant:
    """Ce qu'un **avenant** lit de son document d'origine (§5.3, §15.14) : son rang et ce qui
    désigne le document complété. Construit par la génération, depuis la base.
    """

    #: Rang de l'avenant parmi ceux de **sa nature** au même document d'origine (§15.27) : 1
    #: pour le premier CEAV d'une CE, même après une rupture.
    numero: int
    code_origine: str
    type_origine: str
    fichier_origine: str
    #: `documents.signe_le` du document d'origine (§15.16).
    date_origine: date | None
    #: Référence du document d'origine (§15.29) : `3732/CE`, `3732/RM2`.
    reference_origine: str | None = None
    #: Référence de l'avenant précédent **de sa nature** (`3732/CE/AV1` pour le CEAV n° 2) ;
    #: `None` pour un premier avenant et pour une rupture, unique.
    reference_precedente: str | None = None


@dataclass(frozen=True, slots=True)
class ModificationSignee:
    """Le dernier avenant ou le dernier bon de commande rectificatif **signé** au document
    d'origine de l'étude (§15.27) : son rang dans sa nature et sa référence. Construit par
    `avenants.modifications_signees`."""

    numero: int
    #: `3732/CE/AV1`, `3985/CC/AV1`, `3985/BC1/AV1`, `3985/BC1/RE1` (§15.29).
    reference: str


@dataclass(frozen=True, slots=True)
class ContexteGeneration:
    """Ce que la génération lit **en base** pour les balises, hors du contexte d'étude : les
    paramètres (ADM-04) et la chaîne des documents d'origine (§15.14, §15.27). Construit par
    `contexte_etude.lire_contexte_generation`. Les paramètres n'ont pas de défaut ici : il n'est
    écrit qu'au registre des paramètres (`parametres.REGLAGES`)."""

    duree_recette_intermediaire_semaines: int
    duree_recette_finale_semaines: int
    delai_validite_proposition_jours: int
    #: Dernier avenant (CEAV, CCAV, BCAV) signé au document d'origine de l'étude, après le
    #: dernier bon de commande rectificatif signé ; `None` s'il n'y en a aucun.
    dernier_avenant: ModificationSignee | None = None
    #: Dernier bon de commande rectificatif signé au document d'origine, `None` s'il n'y en a
    #: aucun.
    dernier_rectificatif: ModificationSignee | None = None
    #: Référence du document généré (`3732/RM2/AV1`, §15.29), pour son en-tête ; `None` hors
    #: d'une génération.
    reference_document: str | None = None
    #: Numéro de l'intervenant du document (§15.29) — celui de son RM —, `None` s'il n'en a pas.
    numero_intervenant: int | None = None
    #: Identifiants des livrables qu'un PVFR envoyé en signature ou signé valide (§15.29) : leur
    #: pièce de validation est ce PVFR, celle des autres le PVF.
    livrables_avec_pvfr: frozenset[str] = frozenset()
    #: L'échéancier du document généré dessine-t-il les lignes de recette (GEN-13) ? Faux
    #: seulement si son template en porte un et que l'étude a choisi « sans »
    #: (`generation/preparation`) : la durée de l'étude s'arrête alors à la dernière phase.
    recettes_echeancier: bool = True


@dataclass(frozen=True, slots=True)
class ContexteLivrable:
    """Un livrable du JSON d'étude et ce que sa place dans l'étude lui donne : son numéro L<n>
    (sa position dans la liste), la fin de sa phase. Construit par
    `livrables_numerotes`, seule numérotation des livrables ; c'est aussi le livrable que désigne
    un **document de livrable** (MET-20, le PVFR, `documents.verifier_livrable`)."""

    numero: int
    livrable: Livrable
    #: Semaine de fin de la phase qui le produit (GEN-16), `None` sans phase ou sans semaines.
    semaine_livraison: int | None = None
    #: Livrable **final** : rattaché à la dernière phase non optionnelle (`phase_finale`).
    final: bool = False


@dataclass(frozen=True, slots=True)
class ProprietesPortail:
    """Propriétés du portail HubSpot que les balises désignent (`hubspot.<provenance>.<nom>`),
    lues **sous leur nom du portail**, à la génération seulement (§15.15).

    Hors de `ContexteEtude` : ces valeurs sont celles que l'admin a choisi d'imprimer — l'adresse
    d'un intervenant, une propriété sensible — et ne doivent vivre que dans le document produit
    (NFR-05, MET-18). Construites par
    `contexte_etude.proprietes_portail`, vivent le temps de la génération.

    `options` : pour une propriété à **liste de choix**, valeur interne → libellé, par objet
    HubSpot (`deals`, `companies`, `contacts`) puis par propriété. Le document imprime le libellé
    (« Madame »), jamais la valeur interne (« mme »).
    """

    transaction: Mapping[str, Any] = field(default_factory=dict)
    entreprise: Mapping[str, Any] = field(default_factory=dict)
    #: Par identifiant de contact : le client, le signataire et le payeur, désignés par leur rôle
    #: sur la transaction (`_contact`), et l'intervenant du document (GEN-07).
    contacts: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    options: Mapping[str, Mapping[str, Mapping[str, str]]] = field(default_factory=dict)


# --- Contacts ETIC (GEN-19) : types partagés avec leur lecture --------------------------

#: Les deux contacts ETIC d'une étude, désignés sur la transaction (GEN-19).
CONTACT_ETIC_CHEF_PROJET: Final[str] = "chef_projet"
CONTACT_ETIC_RESPONSABLE_SUIVI: Final[str] = "responsable_suivi"

#: Propriété de transaction (nom canonique) qui désigne chaque contact ETIC.
PROPRIETES_CONTACTS_ETIC: Final[Mapping[str, str]] = MappingProxyType(
    {
        CONTACT_ETIC_CHEF_PROJET: PROPRIETE_CHEF_PROJET,
        CONTACT_ETIC_RESPONSABLE_SUIVI: PROPRIETE_RESPONSABLE_SUIVI,
    }
)

#: Pourquoi un contact ETIC n'a pas pu être lu — de quoi dire où le corriger.
MOTIF_PROPRIETE_VIDE: Final[str] = "propriete_vide"
MOTIF_PROPRIETAIRE_INCONNU: Final[str] = "proprietaire_inconnu"
MOTIF_UTILISATEUR_INACTIF: Final[str] = "utilisateur_inactif"
MOTIF_SANS_MEMBRE: Final[str] = "sans_membre"
MOTIF_HUBSPOT_REFUSE: Final[str] = "hubspot_refuse"
MOTIF_ANNUAIRE_REFUSE: Final[str] = "annuaire_refuse"
MOTIF_ANNUAIRE_INDISPONIBLE: Final[str] = "annuaire_indisponible"


@dataclass(frozen=True, slots=True)
class MembreEtic:
    """Un contact ETIC lu dans l'annuaire ETIC Members : chaque champ vide vaut `None`."""

    prenom: str | None = None
    nom: str | None = None
    nom_affiche: str | None = None
    #: `gender` de l'annuaire, `male` ou `female` : la civilité du membre.
    genre: str | None = None
    poste: str | None = None
    email: str | None = None
    telephone: str | None = None
    #: Identifiant ETIC Members : la photo se lit par lui (`integrations/annuaire.photo`).
    id: str | None = None
    #: `has_photo` de l'annuaire, lu seulement quand une balise de photo est employée.
    a_photo: bool | None = None


@dataclass(frozen=True, slots=True)
class ContactsEtic:
    """Les contacts ETIC que les balises d'un type emploient (GEN-19), lus à la génération.

    Hors de `ContexteEtude`, comme `ProprietesPortail` : e-mail et téléphone d'un membre ne
    vivent que dans le document produit. Construits par
    `contexte_etude.lire_contacts_etic`, jamais persistés ni journalisés (NFR-05, MET-18).

    Un rôle est dans `membres` (lu) ou dans `manques` (motif `MOTIF_*`), jamais dans les deux ;
    absent des deux, il n'a pas été lu.
    """

    membres: Mapping[str, MembreEtic] = field(default_factory=dict)
    manques: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class _Vue:
    """Ce dans quoi un chemin est résolu : le contexte d'étude et, s'il y a lieu, l'intervenant,
    le document d'origine d'un avenant et les propriétés du portail lues pour les balises."""

    contexte: ContexteEtude
    generation: ContexteGeneration
    intervenant: ContexteIntervenant | None = None
    avenant: ContexteAvenant | None = None
    portail: ProprietesPortail = field(default_factory=ProprietesPortail)
    livrable: ContexteLivrable | None = None
    contacts_etic: ContactsEtic = field(default_factory=ContactsEtic)

    @property
    def payload(self) -> EtudeJsonV7:
        """JSON d'étude validé du contexte."""
        return self.contexte.json_etude.payload


@dataclass(frozen=True, slots=True)
class _Champ:
    """Une donnée atomique du catalogue."""

    libelle: str
    origine: str
    extraire: Callable[[Any], Any]
    format_defaut: str = FORMAT_BALISE_TEXTE
    formats_admis: tuple[str, ...] = (FORMAT_BALISE_TEXTE,)


@dataclass(frozen=True, slots=True)
class _Collection:
    """Une liste du catalogue : rendue entière, par élément, ou projetée champ par champ.

    `element` : le nom de l'élément dans une balise d'élément (`phase` pour `phases`), ou
    `None` si aucun rendu ne compose cette liste.
    """

    libelle: str
    origine: str
    extraire: Callable[[_Vue], Sequence[Any] | _Absence]
    ligne: Callable[[Any], str | None]
    champs: dict[str, _Champ]
    element: str | None = None


def sans_vide(*morceaux: Any) -> str | None:
    """Assemble des morceaux non vides séparés d'une espace, ou `None` s'il n'en reste rien."""
    textes = [str(morceau).strip() for morceau in morceaux if morceau is not None]
    assemble = " ".join(texte for texte in textes if texte)
    return assemble or None


def prenom_nom(prenom: Any, nom: Any) -> str | None:
    """« Alexis BUSILLET » : le prénom tel quel, le nom de famille en majuscules."""
    return sans_vide(prenom, nom_de_famille(nom))


def _en_nom_de_famille(lecture: Callable[[Any], Any]) -> Callable[[Any], Any]:
    """La même lecture, imprimée comme un nom de famille ; une absence passe telle quelle."""
    return lambda source: nom_de_famille(lecture(source))


# --- Contacts de la transaction, par rôle métier ---------------------------------------


def _contact(vue: _Vue, role: str) -> Any:
    """Le contact **unique** qui tient ce rôle sur la transaction, ou pourquoi il n'y en a pas.

    Zéro et plusieurs sont deux refus distincts. Retenir le premier d'une liste enverrait une
    convention d'étude à un contact qui n'en est pas le signataire — un incident contractuel,
    pas un défaut d'affichage.

    La branche « HubSpot indisponible » n'est pas atteinte par la génération, qui lève `502`
    dès que HubSpot manque au contexte (`generation.preparer`). Elle est gardée **à dessein** :
    ce module est pur et ne présume pas de son appelant, et sans elle un contexte partiel
    ferait dire « associez le contact dans HubSpot » d'un contact simplement non lu.
    """
    if SERVICE_HUBSPOT in vue.contexte.sources_indisponibles:
        return _Absence(ORIGINE_DONNEE_HUBSPOT, _HUBSPOT_INDISPONIBLE)
    # Plusieurs signataires : la fenêtre de génération fait choisir celui qui signe
    # (`demandes.DemandeSignataire`), et le contexte ne garde que lui.
    consigne = CONSIGNE_CHOISIR_SIGNATAIRE if role == roles_hubspot.ROLE_SIGNATAIRE else None
    trouve = contact_unique(vue.contexte.contacts, role, si_plusieurs=consigne)
    return _Absence(ORIGINE_DONNEE_HUBSPOT, trouve) if isinstance(trouve, str) else trouve


#: Ce que dit la génération quand plusieurs contacts portent le libellé « Signataire » et
#: qu'aucun n'est choisi.
CONSIGNE_CHOISIR_SIGNATAIRE: Final[str] = "choisissez celui qui signe ce document."
#: Ce que dit l'envoi en signature d'un document sans signataire retenu, quand plusieurs
#: contacts portent le libellé.
CONSIGNE_REGENERER_SIGNATAIRE: Final[str] = "régénérez le document pour choisir celui qui signe."


def contact_unique(
    contacts: Iterable[ContactHubSpot], role: str, *, si_plusieurs: str | None = None
) -> ContactHubSpot | str:
    """**La** règle « un contact et un seul » d'un rôle métier sur la transaction : le contact, ou
    le message qui dit quoi corriger — partagée par la génération (`_contact`) et l'envoi en
    signature (`services/signature/envoi.py`), qui l'adresse au même contact.

    `si_plusieurs` : la consigne quand plusieurs contacts portent le libellé, à la place de
    « n'en gardez qu'un dans HubSpot » — le signataire, que la génération fait choisir."""
    # Le libellé que HubSpot affiche (« Signataire »), pas le mot de l'interface : c'est lui
    # que l'utilisateur cherche dans la liste des associations.
    role_libelle = roles_hubspot.libelle_hubspot(role)
    trouves = [contact for contact in contacts if contact.role_metier == role]
    if not trouves:
        return (
            f"Aucun contact associé à la transaction ne porte le libellé "
            f"« {role_libelle} » : associez-le dans HubSpot."
        )
    if len(trouves) > 1:
        return (
            f"Plusieurs contacts associés à la transaction portent le libellé "
            f"« {role_libelle} » : {si_plusieurs or "n'en gardez qu'un dans HubSpot."}"
        )
    return trouves[0]


def candidats_signataire(contacts: Iterable[ContactHubSpot]) -> tuple[ContactHubSpot, ...]:
    """Les contacts qui portent le libellé « Signataire », un par identifiant, dans l'ordre
    de HubSpot."""
    vus: dict[str, ContactHubSpot] = {}
    for contact in contacts:
        if contact.role_metier == roles_hubspot.ROLE_SIGNATAIRE:
            vus.setdefault(contact.hubspot_contact_id, contact)
    return tuple(vus.values())


def avec_le_signataire(
    contacts: Iterable[ContactHubSpot], signataire_contact_id: str
) -> list[ContactHubSpot]:
    """Les contacts de la transaction, le rôle « Signataire » réduit au contact retenu : les
    autres rôles des contacts écartés restent."""
    return [
        contact
        for contact in contacts
        if contact.role_metier != roles_hubspot.ROLE_SIGNATAIRE
        or contact.hubspot_contact_id == signataire_contact_id
    ]


def _propriete_contact(role: str, propriete: str) -> Callable[[_Vue], Any]:
    def extraire(vue: _Vue) -> Any:
        contact = _contact(vue, role)
        return contact if isinstance(contact, _Absence) else contact.proprietes.get(propriete)

    return extraire


def _nom_complet_contact(role: str) -> Callable[[_Vue], Any]:
    def extraire(vue: _Vue) -> Any:
        contact = _contact(vue, role)
        if isinstance(contact, _Absence):
            return contact
        return prenom_nom(contact.proprietes.get("firstname"), contact.proprietes.get("lastname"))

    return extraire


def _champs_contact(role: str) -> dict[str, _Champ]:
    """Les champs d'un contact destinataire — ceux que le socle lit déjà (NFR-05)."""
    role_libelle = libelle(libelles.ROLES_METIER, role)
    formes = {
        "prenom": ("Prénom", _propriete_contact(role, "firstname")),
        "nom": ("Nom", _en_nom_de_famille(_propriete_contact(role, "lastname"))),
        "nom_complet": ("Prénom et nom", _nom_complet_contact(role)),
        "email": ("E-mail", _propriete_contact(role, "email")),
        "telephone": ("Téléphone", _propriete_contact(role, "phone")),
        "fonction": ("Fonction", _propriete_contact(role, "jobtitle")),
    }
    return {
        f"{role}.{nom}": _Champ(
            libelle=f"{role_libelle} - {intitule.lower()}",
            origine=ORIGINE_DONNEE_HUBSPOT,
            extraire=extraire,
        )
        for nom, (intitule, extraire) in formes.items()
    }


# --- Officiers de l'annuaire -----------------------------------------------------------


def _nom_complet_membre(membre: MembreEtic) -> str | None:
    """Prénom et NOM dès que la fiche les a : le nom affiché, choisi librement dans ETIC
    Members, ne sait pas où est le nom de famille ; il ne sert qu'à défaut."""
    complet = prenom_nom(membre.prenom, membre.nom)
    if membre.prenom and membre.nom:
        return complet
    return membre.nom_affiche or complet


#: Les champs d'un membre de l'annuaire, officier ou contact ETIC : intitulé, lecture sur un
#: `MembreEtic`, et l'article qui le nomme dans un message de manque (contacts ETIC).
_CHAMPS_MEMBRE: Final[Mapping[str, tuple[str, Callable[[MembreEtic], str | None], str]]] = (
    MappingProxyType(
        {
            "prenom": ("Prénom", lambda m: m.prenom, "Le prénom"),
            "nom": ("Nom", lambda m: nom_de_famille(m.nom), "Le nom"),
            "nom_complet": ("Prénom et nom", _nom_complet_membre, "Le nom"),
            "poste": ("Intitulé du poste", lambda m: m.poste, "Le poste"),
        }
    )
)

#: Nom du champ de photo d'un membre (`contacts.<rôle>.photo`, `president.photo`, GEN-19).
CHAMP_PHOTO: Final[str] = "photo"


def _photo(membre: MembreEtic) -> str | None:
    """La valeur d'une balise de photo : l'identifiant du membre, par lequel la génération lit
    sa photo et la pose (`generation/photos.py`) — jamais imprimée comme texte."""
    return membre.id if membre.a_photo else None


#: … et ceux qu'un contact ETIC a en plus : ses coordonnées et sa photo (GEN-19).
_COORDONNEES_MEMBRE: Final[Mapping[str, tuple[str, Callable[[MembreEtic], str | None], str]]] = (
    MappingProxyType(
        {
            "email": ("E-mail", lambda m: m.email, "L'e-mail"),
            "telephone": ("Téléphone", lambda m: m.telephone, "Le téléphone"),
            CHAMP_PHOTO: ("Photo", _photo, "La photo"),
        }
    )
)


def _membre_de_l_officier(officier: Officier) -> MembreEtic:
    """Un officier lu comme un membre : les champs de `_CHAMPS_MEMBRE`, sans coordonnées."""
    return MembreEtic(
        prenom=officier.prenom,
        nom=officier.nom,
        nom_affiche=officier.nom_affiche,
        genre=officier.genre,
        poste=None if officier.poste is None else officier.poste.libelle,
    )


def _officier(vue: _Vue, siege: str) -> Any:
    """Le titulaire du siège, `None` s'il est vacant, ou l'annuaire indisponible."""
    if SERVICE_ANNUAIRE in vue.contexte.sources_indisponibles:
        return _Absence(ORIGINE_DONNEE_ANNUAIRE, _ANNUAIRE_INDISPONIBLE)
    return getattr(vue.contexte.officiers, siege)


def _champs_officier(siege: str, intitule: str) -> dict[str, _Champ]:
    def champ(lecture: Callable[[MembreEtic], str | None]) -> Callable[[_Vue], Any]:
        def extraire(vue: _Vue) -> Any:
            trouve = _officier(vue, siege)
            if isinstance(trouve, _Absence) or trouve is None:
                return trouve
            return lecture(_membre_de_l_officier(trouve))

        return extraire

    return {
        f"{siege}.{nom}": _Champ(
            libelle=f"{intitule} - {libelle_champ.lower()}",
            origine=ORIGINE_DONNEE_ANNUAIRE,
            extraire=champ(lecture),
        )
        for nom, (libelle_champ, lecture, _article) in _CHAMPS_MEMBRE.items()
    }


# --- Contacts ETIC (GEN-19) --------------------------------------------------------------
#
# `contacts.<rôle>.<champ>` : le chef de projet et le responsable suivi d'étude, désignés sur la
# transaction par une propriété qui pointe vers un utilisateur du portail, lus dans l'annuaire
# ETIC Members. Chaque manque rend une `_Absence` qui dit où corriger — jamais `None`, dont le
# message par défaut de l'annuaire (« ce poste n'est pas pourvu ») serait faux ici.

#: Racine des chemins de contacts ETIC.
RACINE_CONTACTS_ETIC: Final[str] = "contacts"

#: Intitulé de chaque contact ETIC, tel que le portail d'ETIC nomme sa propriété.
INTITULES_CONTACT_ETIC: Final[Mapping[str, str]] = MappingProxyType(
    {
        CONTACT_ETIC_CHEF_PROJET: "Chef de projet",
        CONTACT_ETIC_RESPONSABLE_SUIVI: "Responsable suivi d'étude",
    }
)

_REESSAYER: Final[str] = "puis relancez la génération."

#: L'annuaire refuse le scope contact ou photo (`403`) : un réglage d'ETIC Members, pas une
#: panne.
_ANNUAIRE_REFUSE: Final[str] = (
    "ETIC Members refuse à ETIC Docs la lecture des coordonnées ou de la photo des membres : "
    "prévenez un administrateur d'ETIC Docs."
)


def _absence_contact_etic(role: str, motif: str) -> _Absence:
    """Pourquoi le contact ETIC `role` n'a pas pu être lu, et où le corriger."""
    intitule = INTITULES_CONTACT_ETIC[role].lower()
    propriete = libelle(libelles.PROPRIETES_HUBSPOT, PROPRIETES_CONTACTS_ETIC[role])
    designe = f"Le {intitule} choisi sur la transaction (champ « {propriete} »)"
    messages: dict[str, tuple[str, str]] = {
        MOTIF_PROPRIETE_VIDE: (
            ORIGINE_DONNEE_HUBSPOT,
            f"Aucun {intitule} n'est choisi sur la transaction (champ « {propriete} ») : "
            f"choisissez-le dans HubSpot, {_REESSAYER}",
        ),
        MOTIF_PROPRIETAIRE_INCONNU: (
            ORIGINE_DONNEE_HUBSPOT,
            f"{designe} n'est plus un utilisateur de HubSpot : choisissez-en un autre, "
            f"{_REESSAYER}",
        ),
        MOTIF_UTILISATEUR_INACTIF: (
            ORIGINE_DONNEE_HUBSPOT,
            f"{designe} a un compte HubSpot désactivé : choisissez-en un autre, {_REESSAYER}",
        ),
        MOTIF_SANS_MEMBRE: (
            ORIGINE_DONNEE_ANNUAIRE,
            f"{designe} n'est rattaché à aucun membre d'ETIC Members : qu'il ouvre la carte "
            f"ETIC Docs dans HubSpot et lie son compte, {_REESSAYER}",
        ),
        MOTIF_HUBSPOT_REFUSE: (
            ORIGINE_DONNEE_HUBSPOT,
            "HubSpot refuse à ETIC Docs la lecture des utilisateurs du portail : prévenez un "
            "administrateur d'ETIC Docs.",
        ),
        MOTIF_ANNUAIRE_REFUSE: (ORIGINE_DONNEE_ANNUAIRE, _ANNUAIRE_REFUSE),
    }
    origine, message = messages.get(motif, (ORIGINE_DONNEE_ANNUAIRE, _ANNUAIRE_INDISPONIBLE))
    return _Absence(origine, message)


def _membre_contact_etic(vue: _Vue, role: str) -> MembreEtic | _Absence:
    """Le contact ETIC `role` lu dans l'annuaire, ou pourquoi il ne l'a pas été."""
    contacts = vue.contacts_etic
    trouve = contacts.membres.get(role)
    if trouve is not None:
        return trouve
    return _absence_contact_etic(role, contacts.manques.get(role, ""))


def _designation_membre(membre: MembreEtic, intitule: str) -> str:
    """Comment un message de manque nomme un membre : « de Léa Martin (chef de projet) », à
    défaut de nom affiché « du chef de projet »."""
    if membre.nom_affiche:
        return f"de {membre.nom_affiche} ({intitule.lower()})"
    return f"du {intitule.lower()}"


def _champs_fiche_membre(
    prefixe: str,
    intitule: str,
    formes: Mapping[str, tuple[str, Callable[[MembreEtic], str | None], str]],
    membre: Callable[[_Vue], MembreEtic | _Absence | None],
    designation: Callable[[MembreEtic], str],
) -> dict[str, _Champ]:
    """Les champs `<prefixe>.<nom>` lus sur la fiche ETIC Members d'un membre : `membre` le
    trouve (ou rend son absence) ; un champ vide sur la fiche est une donnée manquante qui
    nomme le membre par `designation`."""

    def champ(lecture: Callable[[MembreEtic], str | None], article: str) -> Callable[[_Vue], Any]:
        def extraire(vue: _Vue) -> Any:
            trouve = membre(vue)
            if trouve is None or isinstance(trouve, _Absence):
                return trouve
            valeur = lecture(trouve)
            if valeur:
                return valeur
            return _Absence(
                ORIGINE_DONNEE_ANNUAIRE,
                f"{article} {designation(trouve)} n'est pas renseigné sur sa fiche ETIC Members : "
                f"complétez-la, {_REESSAYER}",
            )

        return extraire

    return {
        f"{prefixe}.{nom}": _Champ(
            libelle=f"{intitule} - {libelle_champ.lower()}",
            origine=ORIGINE_DONNEE_ANNUAIRE,
            extraire=champ(lecture, article),
        )
        for nom, (libelle_champ, lecture, article) in formes.items()
    }


def _champs_contact_etic(role: str) -> dict[str, _Champ]:
    """Les champs d'un contact ETIC : nom, poste, e-mail, téléphone et photo de sa fiche ETIC
    Members (GEN-19)."""
    intitule = INTITULES_CONTACT_ETIC[role]
    return _champs_fiche_membre(
        f"{RACINE_CONTACTS_ETIC}.{role}",
        intitule,
        {**_CHAMPS_MEMBRE, **_COORDONNEES_MEMBRE},
        lambda vue: _membre_contact_etic(vue, role),
        lambda trouve: _designation_membre(trouve, intitule),
    )


# --- Coordonnées du président (décision du 2026-10-20) ----------------------------------
#
# `president.email`, `president.telephone` et `president.photo` : les coordonnées et la photo du
# président en poste, lues dans l'annuaire avec les scopes des contacts ETIC (GEN-19), à la
# génération et seulement quand une balise les emploie (`contacts_etic_requis`). Elles voyagent
# dans `ContactsEtic`, sous la clé `COORDONNEES_PRESIDENT`, et jamais dans le contexte d'étude,
# qu'une route sert.

#: Clé de `ContactsEtic` qui porte le président lu avec ses coordonnées.
COORDONNEES_PRESIDENT: Final[str] = "president"
#: Motif d'un président que l'annuaire ne sert pas : le siège est vacant.
MOTIF_POSTE_VACANT: Final[str] = "poste_vacant"


def _president_avec_coordonnees(vue: _Vue) -> MembreEtic | _Absence | None:
    """Le président lu avec ses coordonnées, `None` si le siège est vacant (le message de
    l'annuaire : « ce poste n'est pas pourvu »), ou pourquoi l'annuaire ne l'a pas servi."""
    if SERVICE_ANNUAIRE in vue.contexte.sources_indisponibles:
        return _Absence(ORIGINE_DONNEE_ANNUAIRE, _ANNUAIRE_INDISPONIBLE)
    membre = vue.contacts_etic.membres.get(COORDONNEES_PRESIDENT)
    if membre is not None:
        return membre
    motif = vue.contacts_etic.manques.get(COORDONNEES_PRESIDENT, "")
    if motif == MOTIF_POSTE_VACANT:
        return None
    if motif == MOTIF_ANNUAIRE_REFUSE:
        return _Absence(ORIGINE_DONNEE_ANNUAIRE, _ANNUAIRE_REFUSE)
    return _Absence(ORIGINE_DONNEE_ANNUAIRE, _ANNUAIRE_INDISPONIBLE)


def _champs_coordonnees_president() -> dict[str, _Champ]:
    return _champs_fiche_membre(
        "president",
        "Président",
        _COORDONNEES_MEMBRE,
        _president_avec_coordonnees,
        lambda _membre: "du président",
    )


# --- Blocs du JSON d'étude -------------------------------------------------------------


def _bloc(nom_bloc: str, champ: str) -> Callable[[_Vue], Any]:
    def extraire(vue: _Vue) -> Any:
        return getattr(getattr(vue.payload, nom_bloc), champ)

    return extraire


#: Sources de la synthèse qu'une convention cadre reçoit de sa fenêtre de génération (GEN-20).
SOURCES_SYNTHESE_CC: Final[frozenset[str]] = frozenset(
    {"synthese.description", "synthese.objectifs"}
)


def _synthese(champ: str, *, saisi_pour_cc: bool = True) -> Callable[[_Vue], Any]:
    """Un champ de la synthèse. Une convention cadre n'a pas de phasage (§5.6) : sa synthèse se
    saisit dans la fenêtre de génération (GEN-20), et c'est là que renvoie sa donnée manquante
    — pour les champs que cette fenêtre saisit (`saisi_pour_cc`)."""
    lire = _bloc("synthese", champ)

    def extraire(vue: _Vue) -> Any:
        valeur = lire(vue)
        if (
            valeur is None
            and saisi_pour_cc
            and vue.contexte.etude.type_contrat not in TYPES_AVEC_PHASAGE
        ):
            return _Absence(
                ORIGINE_DONNEE_SYNTHESE_CC,
                libelles.ACTIONS_ORIGINE_DONNEE[ORIGINE_DONNEE_SYNTHESE_CC],
            )
        if valeur is None and not vue.payload.phases:
            # Pas encore de phasage : l'onglet « Contenu » ne corrige rien, une analyse seule
            # remplit la synthèse.
            return _Absence(ORIGINE_DONNEE_PHASAGE, libelles.ACTIONS_ORIGINE_DONNEE["phasage"])
        return valeur

    return extraire


def _total(champ: str) -> Callable[[_Vue], Any]:
    """Un total du phasage, **non renseigné** sans phase réalisée (GEN-04) : le schéma y pose 0,
    qu'un document ne doit pas imprimer comme un montant. Avec des phases réalisées, sa valeur,
    0 compris — des phases toutes gratuites (GEN-16) —, vide si un prix n'est pas connu."""

    def extraire(vue: _Vue) -> Any:
        payload = vue.payload
        return getattr(payload.totaux, champ) if payload.phases_realisees else None

    return extraire


def _absence_entreprise(vue: _Vue) -> _Absence | None:
    """Pourquoi l'entreprise de la transaction manque, ou `None` si elle est là.

    Même défense que `_contact` pour HubSpot indisponible : inatteignable depuis la génération,
    gardée parce que ce module est pur et qu'une entreprise non lue n'est pas une entreprise
    absente.
    """
    if SERVICE_HUBSPOT in vue.contexte.sources_indisponibles:
        return _Absence(ORIGINE_DONNEE_HUBSPOT, _HUBSPOT_INDISPONIBLE)
    if vue.contexte.entreprise is None:
        return _Absence(
            ORIGINE_DONNEE_HUBSPOT,
            "Aucune entreprise n'est associée à la transaction : associez-la dans HubSpot.",
        )
    return None


def _entreprise(propriete: str) -> Callable[[_Vue], Any]:
    def extraire(vue: _Vue) -> Any:
        absence = _absence_entreprise(vue)
        if absence is not None or vue.contexte.entreprise is None:
            return absence
        return vue.contexte.entreprise.proprietes.get(propriete)

    return extraire


#: Une balise d'intervenant hors d'un document intervenant (GEN-07) : refusée à l'enregistrement
#: (`services/types_document.py`), gardée ici pour un contexte construit à la main.
_HORS_DOCUMENT_INTERVENANT: Final[_Absence] = _Absence(
    ORIGINE_DONNEE_CONFIGURATION,
    "Cette balise ne peut être remplie que sur un document intervenant : retirez-la de ce type "
    "de document.",
)


def _intervenant(lecture: Callable[[ContexteIntervenant], Any]) -> Callable[[_Vue], Any]:
    def extraire(vue: _Vue) -> Any:
        if vue.intervenant is None:
            return _HORS_DOCUMENT_INTERVENANT
        return lecture(vue.intervenant)

    return extraire


def _avenant(lecture: Callable[[ContexteAvenant], Any]) -> Callable[[_Vue], Any]:
    def extraire(vue: _Vue) -> Any:
        if vue.avenant is None:
            return _Absence(
                ORIGINE_DONNEE_CONFIGURATION,
                "Cette balise ne peut être remplie que sur un avenant : retirez-la de ce type "
                "de document.",
            )
        return lecture(vue.avenant)

    return extraire


#: Formats d'un montant : au centime, sans centimes nuls (le budget), en lettres.
_FORMATS_MONTANT: Final[tuple[str, ...]] = (
    FORMAT_BALISE_MONTANT,
    FORMAT_BALISE_MONTANT_COURT,
    FORMAT_BALISE_MONTANT_LETTRES,
)


def _montant_champ(
    libelle_champ: str,
    origine: str,
    extraire: Callable[[Any], Any],
    *,
    format_defaut: str = FORMAT_BALISE_MONTANT,
) -> _Champ:
    """Un montant. Une case du budget prend `montant_court` par défaut (« 3 000 € ») : c'est
    le format qu'une balise d'élément, qui n'en choisit pas, imprime."""
    return _Champ(
        libelle=libelle_champ,
        origine=origine,
        extraire=extraire,
        format_defaut=format_defaut,
        formats_admis=_FORMATS_MONTANT,
    )


def _date_champ(libelle_champ: str, origine: str, extraire: Callable[[_Vue], Any]) -> _Champ:
    return _Champ(
        libelle=libelle_champ,
        origine=origine,
        extraire=extraire,
        format_defaut=FORMAT_BALISE_DATE,
        formats_admis=(FORMAT_BALISE_DATE,),
    )


# --- Acompte et solde d'une PC, CE ou BC (GEN-18) ----------------------------------------

#: Le choix est enregistré, mais la base du calcul — le total HT de l'étude, frais compris —
#: n'est pas connue (`services/acompte.py::total_ht`).
_ACOMPTE_SANS_TOTAL: Final[_Absence] = _Absence(
    ORIGINE_DONNEE_HUBSPOT,
    "Le montant total de l'étude n'est pas connu : appliquez l'analyse d'un document depuis "
    "l'onglet « Analyse » de la carte (ETIC Docs écrit alors les montants dans HubSpot), ou "
    "fixez les frais dans son onglet « Trésorerie », puis relancez la génération.",
    _OUVRIR_ANALYSE,
)

#: Un solde sans JEH facturé : l'étude n'a pas encore de phases, et l'acompte est désactivé.
_SOLDE_SANS_JEH: Final[_Absence] = _Absence(
    ORIGINE_DONNEE_PHASAGE, libelles.ACTIONS_ORIGINE_DONNEE["phasage"]
)

#: Pourquoi l'acompte enregistré n'a pas de montants (`services/acompte.py::SansMontants`), et
#: où le corriger.
_ACOMPTE_SANS_MONTANTS: Final[Mapping[SansMontants, _Absence]] = MappingProxyType(
    {
        SansMontants.SANS_TOTAL: _ACOMPTE_SANS_TOTAL,
        SansMontants.SANS_JEH: _Absence(
            ORIGINE_DONNEE_PHASAGE,
            "L'acompte se compose des frais et d'un nombre entier de JEH facturés, et l'étude "
            "n'en a pas assez pour en laisser au solde : complétez ses phases depuis l'onglet "
            "« Analyse » de la carte, ou désactivez l'acompte, puis relancez la génération.",
            _OUVRIR_ANALYSE,
        ),
        SansMontants.DEMESURE: _Absence(
            ORIGINE_DONNEE_PHASAGE,
            "L'étude compte trop de JEH pour que son acompte soit composé : corrigez ses phases "
            "depuis l'onglet « Analyse » de la carte, ou désactivez l'acompte, puis relancez la "
            "génération.",
            _OUVRIR_ANALYSE,
        ),
    }
)

#: Un montant que la transaction ne porte pas (§15.39) : ETIC Docs les y écrit à l'import du
#: phasage et à la fixation des frais — la consigne y renvoie, plutôt qu'à une saisie dans
#: HubSpot.
_MONTANT_ABSENT: Final[_Absence] = _Absence(
    ORIGINE_DONNEE_HUBSPOT,
    "Ce montant n'est pas encore dans la transaction : appliquez l'analyse d'un document depuis "
    "l'onglet « Analyse » de la carte, qui écrit les montants dans HubSpot, puis relancez la "
    "génération.",
    _OUVRIR_ANALYSE,
)

#: Un frais que la transaction ne porte pas (§15.39).
_FRAIS_ABSENT: Final[_Absence] = _Absence(
    ORIGINE_DONNEE_HUBSPOT,
    "Ce frais n'est pas renseigné dans la transaction : fixez-le dans l'onglet « Trésorerie » "
    "de la carte, ou appliquez l'analyse d'un document (ETIC Docs l'écrit alors dans HubSpot), "
    "puis relancez la génération.",
    _FIXER_FRAIS,
)


def _montant_transaction(champ: str, absence: _Absence) -> Callable[[_Vue], Any]:
    """Un montant du bloc `transaction`, ou la consigne qui dit comment le faire écrire."""
    lire = _bloc("transaction", champ)

    def extraire(vue: _Vue) -> Any:
        valeur = lire(vue)
        return absence if valeur is None else valeur

    return extraire


def _acompte(lecture: Callable[[MontantsAcompte], Any]) -> Callable[[_Vue], Any]:
    """Lit un montant de l'acompte enregistré, ou son pourcentage **réel** : le choix n'en
    porte que la cible (`services/acompte.py`).

    Sans choix enregistré, la donnée manque (origine `acompte`, la fenêtre de génération) : un
    document contractuel n'imprime pas un pourcentage qu'on n'a pas confirmé.
    """

    def extraire(vue: _Vue) -> Any:
        choix = vue.payload.acompte
        if choix is None:
            return None
        calcul = montants_acompte(vue.payload, actif=choix.actif, pourcentage=choix.pourcentage)
        if isinstance(calcul, SansMontants):
            return _ACOMPTE_SANS_MONTANTS[calcul]
        return lecture(calcul)

    return extraire


def _montant_acompte(libelle_champ: str, lecture: Callable[[MontantsAcompte], float]) -> _Champ:
    return _montant_champ(libelle_champ, ORIGINE_DONNEE_ACOMPTE, _acompte(lecture))


#: Le type de client de l'étude (GEN-14), « Particulier » ou « Entreprise » : ce que
#: `{{#if type_client is Particulier}}` interroge. Jamais manquant : enregistré dans la
#: fenêtre de génération, sinon déduit de l'entreprise associée (`services/type_client`).
SOURCE_TYPE_CLIENT: Final[str] = "etude.type_client"


def _type_client(vue: _Vue) -> str:
    associee = vue.contexte.entreprise is not None
    return type_client.libelle(type_client.retenu(vue.payload, entreprise_associee=associee))


def _acompte_actif(vue: _Vue) -> Any:
    """« Oui » si l'acompte enregistré est actif, « Non » sinon ; sans choix, manquant. Ce que
    `{{#if acompte.actif is Oui}}` interroge pour retirer les paragraphes d'un acompte que la
    PC ou la CE ne demande pas (décision du 2026-10-20)."""
    choix = vue.payload.acompte
    return None if choix is None else _oui_non(choix.actif)


def _nombre_factures(vue: _Vue) -> Any:
    """« 2 factures » avec un acompte actif (l'acompte, puis le solde), « 1 facture » sans ;
    sans choix, manquant. Le nom suit le nombre : un template Slides ne conditionne pas un mot
    (modalités de paiement d'une PC, §15.25)."""
    choix = vue.payload.acompte
    if choix is None:
        return None
    return "2 factures" if choix.actif else "1 facture"


#: Acompte et solde (GEN-18), calculés par `services/acompte.py` sur le choix enregistré.
_CHAMPS_ACOMPTE: Final[dict[str, _Champ]] = {
    "acompte.actif": _Champ(
        "Acompte - demandé (Oui / Non)", ORIGINE_DONNEE_ACOMPTE, _acompte_actif
    ),
    "acompte.pourcentage": _Champ(
        "Acompte - pourcentage",
        ORIGINE_DONNEE_ACOMPTE,
        _acompte(lambda calcul: pourcentage_francais(calcul.pourcentage_reel)),
    ),
    "acompte.nombre_factures": _Champ(
        "Acompte - nombre de factures (« 2 factures », « 1 facture »)",
        ORIGINE_DONNEE_ACOMPTE,
        _nombre_factures,
    ),
    # Les JEH que l'acompte et le solde facturent (« correspondant à la réalisation de N JEH »).
    "acompte.nb_jeh": _Champ(
        "Acompte - nombre de JEH", ORIGINE_DONNEE_ACOMPTE, _acompte(lambda m: m.nb_jeh_acompte)
    ),
    "solde.nb_jeh": _Champ(
        "Solde - nombre de JEH",
        ORIGINE_DONNEE_ACOMPTE,
        _acompte(lambda m: m.nb_jeh_solde or _SOLDE_SANS_JEH),
    ),
    "acompte.montant_ht": _montant_acompte("Acompte - montant HT", lambda m: m.acompte_ht),
    "acompte.montant_ttc": _montant_acompte("Acompte - montant TTC", lambda m: m.acompte_ttc),
    "solde.pourcentage": _Champ(
        "Solde - pourcentage (100 % sans acompte)",
        ORIGINE_DONNEE_ACOMPTE,
        _acompte(lambda calcul: pourcentage_francais(round(100 - calcul.pourcentage_reel, 2))),
    ),
    "solde.montant_ht": _montant_acompte("Solde - montant HT", lambda m: m.solde_ht),
    "solde.montant_ttc": _montant_acompte("Solde - montant TTC", lambda m: m.solde_ttc),
}


# --- Montants, validité et avenants de l'étude (décision du 2026-10-20) -------------------


def _montant_etude(lecture: Callable[[MontantsEtude], float]) -> Callable[[_Vue], Any]:
    """Un montant de l'étude, frais compris (`acompte.montants_etude`) : TVA à 20 %, sur la base
    de l'acompte ; manquant si cette base n'est pas connue."""

    def extraire(vue: _Vue) -> Any:
        calcul = montants_etude(vue.payload)
        return _ACOMPTE_SANS_TOTAL if calcul is None else lecture(calcul)

    return extraire


def _duree_etude_semaines(vue: _Vue) -> int | None:
    """Durée de l'étude en semaines, calculée comme l'échéancier (`echeancier.duree_etude`) :
    fin de la dernière phase non optionnelle, recette comprise, depuis la signature. Les durées
    de recette sont celles des paramètres (ADM-04) ; un échéancier sans recettes
    (`ContexteGeneration.recettes_echeancier`) n'en compte aucune.

    Manquante sans phase non optionnelle, ou si l'une d'elles n'est pas planifiée en semaines :
    une durée qui l'ignorerait serait fausse. Les phases optionnelles n'y comptent pas : elles
    ne sont pas lues, semaines ou non (`phase_finale` est la même sans elles)."""
    payload = vue.payload
    phases = []
    for phase in payload.phases:
        if phase.optionnelle:
            continue
        if phase.semaine_debut is None or phase.semaine_fin is None:
            return None
        phases.append(PhaseEcheancier(phase.numero, phase.semaine_debut, phase.semaine_fin))
    if not phases:
        return None
    return duree_etude(
        phases,
        (livrable.phase for livrable in payload.livrables if livrable.phase is not None),
        duree_recette_intermediaire=vue.generation.duree_recette_intermediaire_semaines,
        duree_recette_finale=vue.generation.duree_recette_finale_semaines,
        avec_recettes=vue.generation.recettes_echeancier,
    )


def _nombre_de_phases(vue: _Vue) -> int | None:
    """Phases réalisées, offertes comprises : une optionnelle n'entre dans aucun total (GEN-16).
    Non renseigné sans phase réalisée, comme les totaux (`_total`)."""
    payload = vue.payload
    if not payload.phases_realisees:
        return None
    return sum(1 for phase in payload.phases if not phase.optionnelle)


def _nombre_de_livrables(vue: _Vue) -> int | None:
    """Livrables des phases réalisées : celui d'une phase optionnelle n'est livré que si elle est
    commandée. Non renseigné sans phase réalisée."""
    payload = vue.payload
    if not payload.phases_realisees:
        return None
    optionnelles = {phase.numero for phase in payload.phases if phase.optionnelle}
    return sum(1 for livrable in payload.livrables if livrable.phase not in optionnelles)


def _semaine_livraison_finale(vue: _Vue) -> int | None:
    """Semaine de remise du livrable final : la fin de la dernière phase non optionnelle
    (`phase_finale`), qu'un livrable y soit rattaché ou non. Manquante sans phase non
    optionnelle, ou si elle n'est pas planifiée en semaines."""
    phases = vue.payload.phases
    finale = phase_finale(phases)
    return next((phase.semaine_fin for phase in phases if phase.numero == finale), None)


def _nb_jeh_total_avec_unite(vue: _Vue) -> str | None:
    """Le nombre total de JEH avec son unité, pour le budget : « 12 JEH »."""
    total = _total("nb_jeh_total")(vue)
    return None if total is None else jeh_avec_unite(total)


def _date_validite_proposition(vue: _Vue) -> date:
    """Date de génération **à Paris** plus le délai de validité réglé (ADM-04) : générée à
    0 h 30 le 1er janvier, une proposition court depuis le 1er janvier, pas depuis le 31
    décembre d'UTC."""
    jours = vue.generation.delai_validite_proposition_jours
    return date_a_paris(vue.contexte.genere_le) + timedelta(days=jours)


def _derniere_modification(
    choisir: Callable[[ContexteGeneration], ModificationSignee | None],
    lecture: Callable[[ModificationSignee], Any],
) -> Callable[[_Vue], Any]:
    """Une donnée du dernier avenant ou du dernier bon de commande rectificatif signé
    (§15.27) ; `_SANS_OBJET` s'il n'y en a pas."""

    def extraire(vue: _Vue) -> Any:
        modification = choisir(vue.generation)
        return _SANS_OBJET if modification is None else lecture(modification)

    return extraire


def _reference_etude(vue: _Vue) -> str:
    """L'étude dans une référence (§15.29) : `3732`, `3985/BC1`."""
    etude = vue.contexte.etude
    return references.reference_etude(etude.numero, etude.type_contrat)


def _reference_contrat(vue: _Vue) -> str:
    """Référence du contrat de l'étude (§15.29) : `3732/CE`, `3985/CC`, `3985/BC1`."""
    etude = vue.contexte.etude
    return references.reference_contrat(etude.numero, etude.type_contrat)


def _reference_convention_cadre(vue: _Vue) -> Any:
    """Référence de la convention-cadre de l'étude (§15.29) : `3985/CC` pour la CC et pour ses
    BC (`39851`) ; absente sous une CE, qui n'a pas de CC.

    Exigée seulement d'un template qui la porte (`resoudre`) : un type dont le template BC la
    cite, et pas le template CE, se génère sous une CE. Portée par le template d'une étude CE,
    elle refuse : le message dit où la retirer."""
    etude = vue.contexte.etude
    reference = references.reference_convention_cadre(etude.numero, etude.type_contrat)
    if reference is not None:
        return reference
    return _Absence(
        ORIGINE_DONNEE_CONFIGURATION,
        "Cette étude n'est ni une convention-cadre ni un bon de commande : elle n'a pas de "
        "convention-cadre à citer. Retirez cette balise du template retenu pour les "
        "conventions d'étude, ou donnez à ce type un template propre aux bons de commande.",
    )


def _contrat_en_vigueur(vue: _Vue) -> tuple[str, str]:
    """La désignation et la référence du contrat en vigueur : le dernier bon de commande
    rectificatif signé, qui remplace le BC (§15.27), sinon le contrat de l'étude."""
    rectificatif = vue.generation.dernier_rectificatif
    if rectificatif is not None:
        return libelles.DESIGNATION_RECTIFICATIF, rectificatif.reference
    designation = libelles.DESIGNATIONS_CONTRAT[vue.contexte.etude.type_contrat]
    return designation, _reference_contrat(vue)


#: Une donnée du document **généré** — sa référence —, lue hors d'une génération.
_HORS_GENERATION: Final[_Absence] = _Absence(
    ORIGINE_DONNEE_CONFIGURATION,
    "Cette balise ne se remplit qu'à la génération d'un document.",
)


def _reference_document(vue: _Vue) -> Any:
    reference = vue.generation.reference_document
    return _HORS_GENERATION if reference is None else reference


#: Un intervenant qui n'a pas encore de RM n'a pas de numéro (§15.29).
_SANS_NUMERO_INTERVENANT: Final[_Absence] = _Absence(
    ORIGINE_DONNEE_CONFIGURATION,
    "Cet intervenant n'a pas encore de récapitulatif de mission, qui lui donne son numéro : "
    "générez ou importez d'abord son RM.",
)


def _du_document_intervenant(lecture: Callable[[_Vue, int], Any]) -> Callable[[_Vue], Any]:
    """Une donnée tirée du numéro de l'intervenant du document (§15.29), lu en base à la
    génération : sur un document intervenant seulement, manquante tant qu'il n'a pas de RM."""

    def extraire(vue: _Vue) -> Any:
        if vue.intervenant is None:
            return _HORS_DOCUMENT_INTERVENANT
        numero = vue.generation.numero_intervenant
        return _SANS_NUMERO_INTERVENANT if numero is None else lecture(vue, numero)

    return extraire


_CHAMPS_ETUDE_CALCULES: Final[dict[str, _Champ]] = {
    "etude.montant_ht": _montant_champ(
        "Montant total HT, frais compris",
        ORIGINE_DONNEE_HUBSPOT,
        _montant_etude(lambda m: m.total_ht),
    ),
    "etude.montant_tva": _montant_champ(
        "TVA (20 %) du montant total",
        ORIGINE_DONNEE_HUBSPOT,
        _montant_etude(lambda m: m.tva),
    ),
    "etude.montant_ttc": _montant_champ(
        "Montant total TTC",
        ORIGINE_DONNEE_HUBSPOT,
        _montant_etude(lambda m: m.total_ttc),
    ),
    "etude.date_validite_proposition": _date_champ(
        "Date de validité de la proposition",
        ORIGINE_DONNEE_CONFIGURATION,
        _date_validite_proposition,
    ),
    # Références (§15.29) : un chemin du numéro d'étude au document (`core/references.py`).
    "etude.reference": _Champ(
        "Référence du contrat (3732/CE, 3985/BC1)",
        ORIGINE_DONNEE_HUBSPOT,
        _reference_contrat,
    ),
    "etude.reference_cc": _Champ(
        "Référence de la convention-cadre (3985/CC)",
        ORIGINE_DONNEE_HUBSPOT,
        _reference_convention_cadre,
    ),
    "document.reference": _Champ(
        "Référence du document généré (3732/RM2/AV1)",
        ORIGINE_DONNEE_CONFIGURATION,
        _reference_document,
    ),
    # Chaîne des documents d'origine (§15.14, §15.27) : ce qui a modifié le document du contrat.
    # Les ruptures n'y comptent pas.
    "etude.avenant_signe": _Champ(
        "Avenant signé au contrat (Oui / Non)",
        ORIGINE_DONNEE_CONFIGURATION,
        lambda vue: _oui_non(vue.generation.dernier_avenant is not None),
    ),
    "etude.dernier_avenant.numero": _Champ(
        "Dernier avenant signé - numéro",
        ORIGINE_DONNEE_CONFIGURATION,
        _derniere_modification(lambda g: g.dernier_avenant, lambda m: m.numero),
    ),
    "etude.dernier_avenant.reference": _Champ(
        "Dernier avenant signé - référence",
        ORIGINE_DONNEE_CONFIGURATION,
        _derniere_modification(lambda g: g.dernier_avenant, lambda m: m.reference),
    ),
    "etude.rectificatif_signe": _Champ(
        "Bon de commande rectificatif signé (Oui / Non)",
        ORIGINE_DONNEE_CONFIGURATION,
        lambda vue: _oui_non(vue.generation.dernier_rectificatif is not None),
    ),
    "etude.dernier_rectificatif.numero": _Champ(
        "Dernier bon de commande rectificatif signé - numéro",
        ORIGINE_DONNEE_CONFIGURATION,
        _derniere_modification(lambda g: g.dernier_rectificatif, lambda m: m.numero),
    ),
    "etude.dernier_rectificatif.reference": _Champ(
        "Dernier bon de commande rectificatif signé - référence",
        ORIGINE_DONNEE_CONFIGURATION,
        _derniere_modification(lambda g: g.dernier_rectificatif, lambda m: m.reference),
    ),
    "etude.contrat_en_vigueur.reference": _Champ(
        "Contrat en vigueur - référence",
        ORIGINE_DONNEE_CONFIGURATION,
        lambda vue: _contrat_en_vigueur(vue)[1],
    ),
    "etude.contrat_en_vigueur.designation": _Champ(
        "Contrat en vigueur - désignation",
        ORIGINE_DONNEE_CONFIGURATION,
        lambda vue: " ".join(_contrat_en_vigueur(vue)),
    ),
}


#: Champs simples du catalogue, par chemin. L'ordre est celui de l'écran de configuration :
#: l'étude, son argent, ses dates, ce que dit le phasage, les personnes, puis l'intervenant.
CHAMPS: Final[dict[str, _Champ]] = {
    "etude.numero": _Champ(
        "Numéro de l'étude", ORIGINE_DONNEE_HUBSPOT, lambda vue: vue.contexte.etude.numero
    ),
    "etude.titre": _Champ(
        "Titre de l'étude", ORIGINE_DONNEE_HUBSPOT, lambda vue: vue.contexte.etude.titre
    ),
    "etude.type_contrat": _Champ(
        "Type de contrat",
        ORIGINE_DONNEE_HUBSPOT,
        lambda vue: libelle(libelles.TYPES_CONTRAT, vue.contexte.etude.type_contrat),
    ),
    "transaction.montant": _montant_champ(
        libelles.CHAMPS_JSON_ETUDE["transaction.montant"],
        ORIGINE_DONNEE_HUBSPOT,
        _montant_transaction("montant", _MONTANT_ABSENT),
    ),
    "transaction.montant_total_sans_frais": _montant_champ(
        libelles.CHAMPS_JSON_ETUDE["transaction.montant_total_sans_frais"],
        ORIGINE_DONNEE_HUBSPOT,
        _montant_transaction("montant_total_sans_frais", _MONTANT_ABSENT),
    ),
    "transaction.montant_frais_gestion": _montant_champ(
        libelles.CHAMPS_JSON_ETUDE["transaction.montant_frais_gestion"],
        ORIGINE_DONNEE_HUBSPOT,
        _montant_transaction("montant_frais_gestion", _FRAIS_ABSENT),
    ),
    "transaction.montant_eco_participation": _montant_champ(
        libelles.CHAMPS_JSON_ETUDE["transaction.montant_eco_participation"],
        ORIGINE_DONNEE_HUBSPOT,
        _montant_transaction("montant_eco_participation", _FRAIS_ABSENT),
    ),
    "dates.signature": _date_champ(
        libelles.CHAMPS_JSON_ETUDE["dates.signature"],
        ORIGINE_DONNEE_HUBSPOT,
        _bloc("dates", "signature"),
    ),
    "dates.fin_etude": _date_champ(
        libelles.CHAMPS_JSON_ETUDE["dates.fin_etude"],
        ORIGINE_DONNEE_HUBSPOT,
        _bloc("dates", "fin_etude"),
    ),
    "etude.duree_semaines": _Champ(
        "Durée de l'étude en semaines, recettes de l'échéancier comprises",
        ORIGINE_DONNEE_PHASAGE,
        _duree_etude_semaines,
    ),
    "etude.recettes_echeancier": _Champ(
        "Lignes de recette dans l'échéancier (Oui / Non)",
        ORIGINE_DONNEE_CONFIGURATION,
        lambda vue: _oui_non(vue.generation.recettes_echeancier),
    ),
    "etude.semaine_livraison_finale": _Champ(
        "Semaine de remise du livrable final, depuis la signature",
        ORIGINE_DONNEE_PHASAGE,
        _semaine_livraison_finale,
    ),
    "etude.nb_phases": _Champ(
        "Nombre de phases (hors options)", ORIGINE_DONNEE_PHASAGE, _nombre_de_phases
    ),
    "etude.nb_livrables": _Champ(
        "Nombre de livrables (hors options)", ORIGINE_DONNEE_PHASAGE, _nombre_de_livrables
    ),
    "synthese.description": _Champ(
        "Description de l'étude", ORIGINE_DONNEE_PHASAGE, _synthese("description")
    ),
    "synthese.objectifs": _Champ(
        "Objectifs de l'étude", ORIGINE_DONNEE_PHASAGE, _synthese("objectifs")
    ),
    "synthese.limites": _Champ(
        "Limites de l'étude", ORIGINE_DONNEE_PHASAGE, _synthese("limites", saisi_pour_cc=False)
    ),
    "totaux.prix_total": _montant_champ(
        "Prix total des phases", ORIGINE_DONNEE_PHASAGE, _total("prix_total")
    ),
    "totaux.nb_jeh_total": _Champ(
        "Nombre total de JEH", ORIGINE_DONNEE_PHASAGE, _total("nb_jeh_total")
    ),
    "totaux.nb_jeh_total_budget": _Champ(
        "Nombre total de JEH au budget (« 12 JEH »)",
        ORIGINE_DONNEE_PHASAGE,
        _nb_jeh_total_avec_unite,
    ),
    # Les JEH des phases facturées, ni offertes ni optionnelles : ceux que l'acompte et le solde
    # d'une CE ou d'un BC se partagent (`acompte.nb_jeh`, `solde.nb_jeh`).
    "totaux.nb_jeh_factures": _Champ(
        "Nombre de JEH facturés",
        ORIGINE_DONNEE_PHASAGE,
        _total("nb_jeh_factures"),
    ),
    **_CHAMPS_ACOMPTE,
    **_CHAMPS_ETUDE_CALCULES,
    SOURCE_TYPE_CLIENT: _Champ(
        "Type de client (Particulier / Entreprise)", ORIGINE_DONNEE_HUBSPOT, _type_client
    ),
    "entreprise.nom": _Champ(
        "Entreprise - raison sociale", ORIGINE_DONNEE_HUBSPOT, _entreprise("name")
    ),
    "entreprise.adresse": _Champ(
        "Entreprise - adresse", ORIGINE_DONNEE_HUBSPOT, _entreprise("address")
    ),
    "entreprise.code_postal": _Champ(
        "Entreprise - code postal", ORIGINE_DONNEE_HUBSPOT, _entreprise("zip")
    ),
    "entreprise.ville": _Champ("Entreprise - ville", ORIGINE_DONNEE_HUBSPOT, _entreprise("city")),
    "entreprise.pays": _Champ("Entreprise - pays", ORIGINE_DONNEE_HUBSPOT, _entreprise("country")),
    "intervenant.prenom": _Champ(
        "Intervenant - prénom",
        ORIGINE_DONNEE_HUBSPOT,
        _intervenant(lambda personne: personne.prenom),
    ),
    "intervenant.nom": _Champ(
        "Intervenant - nom",
        ORIGINE_DONNEE_HUBSPOT,
        _intervenant(lambda personne: nom_de_famille(personne.nom)),
    ),
    "intervenant.nom_complet": _Champ(
        "Intervenant - prénom et nom",
        ORIGINE_DONNEE_HUBSPOT,
        _intervenant(lambda personne: prenom_nom(personne.prenom, personne.nom)),
    ),
    "intervenant.email": _Champ(
        "Intervenant - e-mail",
        ORIGINE_DONNEE_HUBSPOT,
        _intervenant(lambda personne: personne.email),
    ),
    "intervenant.adresse": _Champ(
        "Intervenant - adresse",
        ORIGINE_DONNEE_HUBSPOT,
        _intervenant(lambda personne: personne.adresse),
    ),
    "intervenant.code_postal": _Champ(
        "Intervenant - code postal",
        ORIGINE_DONNEE_HUBSPOT,
        _intervenant(lambda personne: personne.code_postal),
    ),
    # Propriété **texte** du portail, pas une date HubSpot : `texte` par défaut, pour recopier
    # ce qui est saisi ; le format `date` reste admis là où le portail est tenu à l'ISO.
    "intervenant.date_naissance": _Champ(
        "Intervenant - date de naissance",
        ORIGINE_DONNEE_HUBSPOT,
        _intervenant(lambda personne: personne.date_naissance),
        formats_admis=(FORMAT_BALISE_TEXTE, FORMAT_BALISE_DATE),
    ),
    "intervenant.nationalite": _Champ(
        "Intervenant - nationalité",
        ORIGINE_DONNEE_HUBSPOT,
        _intervenant(lambda personne: personne.nationalite),
    ),
    "intervenant.numero_securite_sociale": _Champ(
        "Intervenant - numéro de sécurité sociale",
        ORIGINE_DONNEE_HUBSPOT,
        _intervenant(lambda personne: personne.numero_securite_sociale),
    ),
    "intervenant.nb_jeh": _Champ(
        "Intervenant - nombre de JEH",
        ORIGINE_DONNEE_PHASAGE,
        _intervenant(lambda personne: personne.nb_jeh or _INTERVENANT_SANS_JEH),
    ),
    "intervenant.taux_retribution": _Champ(
        "Intervenant - taux de rétribution",
        ORIGINE_DONNEE_RETRIBUTION,
        _intervenant(lambda personne: _pourcentage(personne.taux_retribution)),
    ),
    # Rétribution brute (GEN-08) : la somme de celle de ses phases (`intervenant.phases`).
    "intervenant.retribution": _montant_champ(
        "Intervenant - rétribution brute totale",
        ORIGINE_DONNEE_RETRIBUTION,
        lambda vue: _retribution_totale(vue),
    ),
    # Numéro d'intervenant (§15.29) : le rang de son premier RM dans l'étude, `{NUMINTER}` des
    # anciens templates ; et la référence de son RM, qu'un RMAV cite.
    "intervenant.numero": _Champ(
        "Intervenant - numéro (rang de son premier RM)",
        ORIGINE_DONNEE_CONFIGURATION,
        _du_document_intervenant(lambda _, numero: numero),
    ),
    "intervenant.reference_rm": _Champ(
        "Intervenant - référence de son RM (3732/RM2)",
        ORIGINE_DONNEE_CONFIGURATION,
        _du_document_intervenant(
            lambda vue, numero: references.reference_rm(_reference_etude(vue), numero)
        ),
    ),
    # Avenant (§15.14) : son rang et le document qu'il complète, lus en base à la génération.
    "avenant.numero": _Champ(
        "Avenant - numéro", ORIGINE_DONNEE_CONFIGURATION, _avenant(lambda av: av.numero)
    ),
    # Rang de l'avenant qu'il remplace : vide pour un premier avenant (`_SANS_OBJET`), que
    # `{{#if avenant.a_un_precedent is Oui}}` sait écarter.
    "avenant.numero_precedent": _Champ(
        "Avenant - numéro de l'avenant précédent",
        ORIGINE_DONNEE_CONFIGURATION,
        _avenant(lambda av: av.numero - 1 if av.numero > 1 else _SANS_OBJET),
    ),
    "avenant.a_un_precedent": _Champ(
        "Avenant - a un avenant précédent (Oui / Non)",
        ORIGINE_DONNEE_CONFIGURATION,
        _avenant(lambda av: _oui_non(av.numero > 1)),
    ),
    # Références (§15.29) : le document complété, et l'avenant précédent de la même nature —
    # vide pour un premier avenant, comme son numéro.
    "avenant.reference_origine": _Champ(
        "Avenant - référence du document complété (3732/CE, 3732/RM2)",
        ORIGINE_DONNEE_CONFIGURATION,
        _avenant(lambda av: av.reference_origine),
    ),
    "avenant.reference_precedente": _Champ(
        "Avenant - référence de l'avenant précédent (3732/CE/AV1)",
        ORIGINE_DONNEE_CONFIGURATION,
        _avenant(lambda av: av.reference_precedente or _SANS_OBJET),
    ),
    "avenant.code_origine": _Champ(
        "Avenant - code du document complété",
        ORIGINE_DONNEE_CONFIGURATION,
        _avenant(lambda av: av.code_origine),
    ),
    "avenant.type_origine": _Champ(
        "Avenant - type du document complété",
        ORIGINE_DONNEE_CONFIGURATION,
        _avenant(lambda av: av.type_origine),
    ),
    "avenant.fichier_origine": _Champ(
        "Avenant - nom du document complété",
        ORIGINE_DONNEE_CONFIGURATION,
        _avenant(lambda av: av.fichier_origine),
    ),
    "avenant.date_origine": _date_champ(
        "Avenant - date de signature du document complété",
        ORIGINE_DONNEE_CONFIGURATION,
        _avenant(lambda av: av.date_origine),
    ),
    **_champs_contact(roles_hubspot.ROLE_CLIENT),
    **_champs_contact(roles_hubspot.ROLE_SIGNATAIRE),
    **_champs_contact(roles_hubspot.ROLE_PAYEUR),
    **_champs_officier("president", "Président"),
    **_champs_coordonnees_president(),
    **_champs_officier("secretaire_general", "Secrétaire général"),
    **_champs_officier("tresorier", "Trésorier"),
    **_champs_contact_etic(CONTACT_ETIC_CHEF_PROJET),
    **_champs_contact_etic(CONTACT_ETIC_RESPONSABLE_SUIVI),
}


# --- Collections -----------------------------------------------------------------------


def _ligne_phase(lue: _PhaseLue) -> str | None:
    """Ligne d'une phase, ou `None` si son prix n'est pas connu.

    Une ligne sans prix rendrait la liste incomplète sans que personne le voie : la liste
    entière devient manquante (`_rendre_liste`), et la génération dit où corriger. Une phase
    offerte y porte « OFFERT » (`_prix_phase`).
    """
    phase = lue.phase
    prix = _rendre_montant(_prix_phase(phase))
    if prix is None:
        return None
    # « 0 JEH, OFFERT » serait un défaut : une phase à 0 JEH ne dit que son prix.
    jeh = f"{phase.nb_jeh}{INSECABLE}JEH, " if phase.nb_jeh else ""
    return f"Phase {phase.numero} - {phase.titre} : {jeh}{prix}"


def _ligne_livrable(livrable: Any) -> str | None:
    format_ = (livrable.format or "").strip()
    return f"{livrable.nom} ({format_})" if format_ else str(livrable.nom)


def _ligne_phase_intervenant(lue: _PhaseLue) -> str | None:
    """Ligne d'une phase de l'intervenant désigné : **ses** JEH, pas ceux de la phase."""
    phase = lue.phase
    return f"Phase {phase.numero} - {phase.titre} : {lue.jeh_intervenant}{INSECABLE}JEH"


def _champs_livrable(intitule: str) -> dict[str, _Champ]:
    """Champs d'un livrable ou d'un élément à fournir : mêmes noms, même origine (le phasage).

    Les deux collections que cette fabrique sert viennent du phasage technique, et elles seules :
    d'où l'origine en dur plutôt qu'en paramètre — un paramètre toujours passé avec la même
    valeur laisse croire qu'une autre est possible.

    Le format est **facultatif** : le document le précise rarement, et jamais pour ce que le
    client fournit (un accès, des identifiants). Absent, il s'imprime vide (`_SANS_FORMAT`).
    """
    formes = {
        "nom": "nom",
        "fonctionnalites": "fonctionnalités",
        "utilisation": "utilisation",
        "ressources": "ressources",
        "format": "format",
    }
    return {
        nom: _Champ(
            f"{intitule} - {libelle_champ}",
            ORIGINE_DONNEE_PHASAGE,
            _format_ou_vide if nom == "format" else _lecture(nom),
        )
        for nom, libelle_champ in formes.items()
    }


#: Le format d'un livrable ou d'un élément à fournir qui n'en a pas : vide, pas manquant.
_SANS_FORMAT: Final[_Mention] = _Mention("")


def _format_ou_vide(element: Any) -> Any:
    return (element.format or "").strip() or _SANS_FORMAT


def _lecture(attribut: str) -> Callable[[Any], Any]:
    """Lecture d'un attribut d'un **élément** de collection (pas d'une `_Vue`)."""
    return lambda element: getattr(element, attribut)


def _prix_phase(phase: Phase) -> Any:
    """Prix d'une phase tel que le budget l'imprime (GEN-16) : « OFFERT » pour une phase
    offerte ; sinon son prix, vide — non renseigné — si son prix du JEH n'est pas connu.

    Une phase optionnelle garde son prix : proposée à ce prix, elle sort seulement des totaux.
    """
    return _PRIX_OFFERT if phase.offerte else phase.prix_phase


# --- Livrables (GEN-09, MET-20) ----------------------------------------------------------
#
# **Un seul jeu de champs `livrable`**, lu de deux façons : dans le modèle d'un rendu, sur
# chaque élément de `livrables` tour à tour (balise d'élément `livrable.nom`) ; ailleurs, sur le
# livrable que désigne un document de livrable (balise du référentiel de source `livrable.nom`,
# section « Livrable désigné »). Les deux lisent un `ContexteLivrable` : le livrable du JSON et
# son numéro L<n>, sa position dans la liste — qu'un livrable seul ne connaît pas.


def livrables_numerotes(modele: EtudeJsonV7) -> list[ContexteLivrable]:
    """Les livrables du JSON d'étude, chacun avec son numéro L<n> : sa position dans la liste,
    à partir de 1 (MET-20). La seule numérotation des livrables : la résolution, la fenêtre de
    génération et la désignation d'un livrable la partagent.

    Chacun porte aussi ce que sa place lui donne : la semaine de fin de sa phase et s'il est
    **final** (rattaché à la dernière phase non optionnelle, `phase_finale`), qui fixe la durée
    de sa recette. Sa pièce de validation, elle, dépend des PVFR de l'étude (`_piece_validation`).
    """
    fins = {phase.numero: phase.semaine_fin for phase in modele.phases}
    finale = phase_finale(modele.phases)
    return [
        ContexteLivrable(
            numero=numero,
            livrable=livrable,
            semaine_livraison=None if livrable.phase is None else fins.get(livrable.phase),
            final=livrable.phase is not None and livrable.phase == finale,
        )
        for numero, livrable in enumerate(modele.livrables, start=1)
    ]


def _repere(numerote: ContexteLivrable) -> str:
    """Repère court d'un livrable, son numéro dans la liste : « L3 » (MET-20)."""
    return f"L{numerote.numero}"


def _duree_recette(numerote: ContexteLivrable, vue: _Vue) -> int:
    """Durée de la recette du livrable, en semaines : celle d'un livrable final ou celle d'un
    livrable intermédiaire, réglées dans les paramètres (ADM-04, décision du 2026-10-20)."""
    generation = vue.generation
    if numerote.final:
        return generation.duree_recette_finale_semaines
    return generation.duree_recette_intermediaire_semaines


@dataclass(frozen=True, slots=True)
class _LivrableLu:
    """Un livrable tel que ses champs le lisent : le `ContexteLivrable`, lu dans la vue de la
    génération, qui donne la durée de sa recette et sa pièce de validation. `designe` : le
    livrable que désigne le document généré (un PVFR, MET-20)."""

    numerote: ContexteLivrable
    vue: _Vue
    designe: bool = False

    @property
    def duree_recette(self) -> int:
        return _duree_recette(self.numerote, self.vue)

    @property
    def piece_validation(self) -> str:
        """Pièce qui valide le livrable (§15.29) : son PVFR s'il en a un envoyé en signature ou
        signé (`3732/PVFR2`, `3985/BC1/PVFR2` sous un BC), le PVF sinon (`3732/PVF`). Le livrable
        que désigne le PVFR généré a ce PVFR même pour pièce, avant son envoi."""
        identifiant = self.numerote.livrable.id
        pvfr = self.designe or (
            identifiant is not None and identifiant in self.vue.generation.livrables_avec_pvfr
        )
        return references.piece_validation(
            _reference_etude(self.vue), self.numerote.numero, pvfr=pvfr
        )


def _livrable_lu(numerote: ContexteLivrable, vue: _Vue, *, designe: bool = False) -> _LivrableLu:
    return _LivrableLu(numerote=numerote, vue=vue, designe=designe)


def _livrables_numerotes(vue: _Vue) -> list[_LivrableLu]:
    """`livrables_numerotes` du JSON d'étude de la vue, lus (`_LivrableLu`)."""
    return [_livrable_lu(numerote, vue) for numerote in livrables_numerotes(vue.payload)]


def _du_livrable(lecture: Callable[[Any], Any]) -> Callable[[_LivrableLu], Any]:
    """Une lecture de livrable, appliquée au livrable d'un `_LivrableLu`."""
    return lambda lu: lecture(lu.numerote.livrable)


#: Un livrable sans limites propres : liste vide **voulue**, pas manquante.
_SANS_LIMITES: Final[_Mention] = _Mention("")


def _limites_du_livrable(livrable: Livrable) -> Any:
    """Les limites du livrable, une par ligne non blanche ; `_SANS_LIMITES` s'il n'en a pas."""
    lignes = [ligne.strip() for ligne in (livrable.limites or "").splitlines()]
    return [ligne for ligne in lignes if ligne] or _SANS_LIMITES


#: Champs d'un livrable, élément de `livrables` ou livrable désigné.
_CHAMPS_LIVRABLE: Final[dict[str, _Champ]] = {
    "numero": _Champ(
        "Livrable - numéro (1, 2…)", ORIGINE_DONNEE_PHASAGE, lambda lu: lu.numerote.numero
    ),
    "repere": _Champ(
        "Livrable - repère (L1, L2…)", ORIGINE_DONNEE_PHASAGE, lambda lu: _repere(lu.numerote)
    ),
    **{
        nom: dataclasses.replace(champ, extraire=_du_livrable(champ.extraire))
        for nom, champ in _champs_livrable("Livrable").items()
    },
    # Limites propres au livrable, une par ligne — un élément client n'en a pas. Liste, comme
    # `phase.livrables` : vide, elle s'imprime vide, et `{{#if livrable.limites not empty}}`
    # retire la puce « Limites » d'un livrable qui n'en a pas.
    "limites": _Champ(
        "Livrable - limites (ce qui n'est pas assuré), une par ligne",
        ORIGINE_DONNEE_PHASAGE,
        _du_livrable(_limites_du_livrable),
        format_defaut=FORMAT_BALISE_LISTE,
        formats_admis=(FORMAT_BALISE_LISTE,),
    ),
    # Numéro de la phase qui produit le livrable (GEN-16) — un élément client n'en a pas.
    "phase": _Champ("Livrable - phase", ORIGINE_DONNEE_PHASAGE, _du_livrable(_lecture("phase"))),
    # Décision du 2026-10-20 : livraison à la fin de sa phase, recette selon qu'il est final.
    "semaine_livraison": _Champ(
        "Livrable - semaine de livraison",
        ORIGINE_DONNEE_PHASAGE,
        lambda lu: lu.numerote.semaine_livraison,
    ),
    "duree_recette": _Champ(
        "Livrable - durée de recette, en semaines",
        ORIGINE_DONNEE_CONFIGURATION,
        lambda lu: lu.duree_recette,
    ),
    "piece_validation": _Champ(
        "Livrable - pièce de validation (…/PVFR<n>, …/PVF)",
        ORIGINE_DONNEE_CONFIGURATION,
        lambda lu: lu.piece_validation,
    ),
}


# --- Éléments à fournir par le client (GEN-16) ------------------------------------------


@dataclass(frozen=True, slots=True)
class _ElementClientEtude:
    """Un élément à fournir par le client, et la première des phases de l'étude où il est
    nécessaire — la première dans l'ordre des phases parmi celles qu'il cite (GEN-16) ; `None`
    s'il n'en cite aucune que l'étude porte, incohérence que MET-10 refuse avant."""

    element: ElementClient
    premiere_phase: Phase | None


def _elements_client(vue: _Vue) -> list[_ElementClientEtude]:
    """Les éléments à fournir par le client, chacun avec sa première phase."""
    payload = vue.payload
    return [
        _ElementClientEtude(
            element=element,
            premiere_phase=next(
                (phase for phase in payload.phases if phase.numero in element.phases), None
            ),
        )
        for element in payload.elements_client
    ]


def _de_la_premiere_phase(attribut: str) -> Callable[[_ElementClientEtude], Any]:
    return lambda lu: None if lu.premiere_phase is None else getattr(lu.premiere_phase, attribut)


#: Une phase planifiée en semaines n'a de dates qu'une fois la signature connue (MET-06) : ce
#: qui manque alors est la date de signature, dans HubSpot — pas le phasage (GEN-04).
_SANS_SIGNATURE: Final[_Absence] = _Absence(
    ORIGINE_DONNEE_HUBSPOT,
    "Les dates des phases se comptent depuis la signature de l'étude, qui n'est pas connue : "
    "renseignez la date de signature dans HubSpot, puis relancez la génération.",
)


def _date_de_phase(attribut: str) -> Callable[[Phase], Any]:
    """Une date d'une phase (`date_debut`, `date_fin`) ; `_SANS_SIGNATURE` pour une phase
    planifiée en semaines dont la date n'a pu être calculée."""

    def lire(phase: Phase) -> Any:
        valeur = getattr(phase, attribut)
        if valeur is None and phase.planifiee_en_semaines:
            return _SANS_SIGNATURE
        return valeur

    return lire


#: Champs d'un élément à fournir : ceux d'un livrable, et sa livraison — calculée, jamais
#: stockée : le premier jour de sa première phase, ou sa semaine de début avant la signature.
_CHAMPS_ELEMENT_CLIENT: Final[dict[str, _Champ]] = {
    **{
        nom: dataclasses.replace(champ, extraire=lambda lu, lire=champ.extraire: lire(lu.element))
        for nom, champ in _champs_livrable("Élément à fournir").items()
    },
    "date_livraison": _date_champ(
        "Élément à fournir - date de livraison",
        ORIGINE_DONNEE_PHASAGE,
        lambda lu: (
            None if lu.premiere_phase is None else _date_de_phase("date_debut")(lu.premiere_phase)
        ),
    ),
    "semaine_livraison": _Champ(
        "Élément à fournir - semaine de livraison",
        ORIGINE_DONNEE_PHASAGE,
        _de_la_premiere_phase("semaine_debut"),
    ),
    # « 2 jours avant le début de la phase {{element_client.premiere_phase}} ».
    "premiere_phase": _Champ(
        "Élément à fournir - numéro de sa première phase",
        ORIGINE_DONNEE_PHASAGE,
        _de_la_premiere_phase("numero"),
    ),
}


# --- Intervenants de l'étude -----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _IntervenantEtude:
    """Un intervenant de l'étude, élément de la liste `intervenants` (GEN-09).

    Pas le contexte intervenant (GEN-07) : seules les propriétés que le socle lit sur chaque
    contact de la transaction (`PROPRIETES_CONTACT` : nom, e-mail, téléphone) — jamais
    l'adresse ni le numéro de sécurité sociale, que seul un document intervenant lit, pour sa
    seule personne (NFR-05, MET-18).
    """

    #: Propriétés du contact « Intervenant.e » de la transaction ; `None` si HubSpot n'associe
    #: plus ce contact à la transaction — ses champs d'identité sont alors manquants.
    proprietes: Mapping[str, Any] | None
    nb_jeh: int


def _intervenants_etude(vue: _Vue) -> list[_IntervenantEtude] | _Absence:
    """Les intervenants du bloc Personnes, dans son ordre (celui de HubSpot), avec leur identité
    lue sur la transaction et leurs JEH calculés (MET-06)."""
    payload = vue.payload
    if SERVICE_HUBSPOT in vue.contexte.sources_indisponibles:
        return _Absence(ORIGINE_DONNEE_HUBSPOT, _HUBSPOT_INDISPONIBLE)
    identites = {
        contact.hubspot_contact_id: contact.proprietes
        for contact in vue.contexte.contacts
        if contact.role_metier == roles_hubspot.ROLE_INTERVENANT
    }
    jeh = {ligne.hubspot_contact_id: ligne.nb_jeh for ligne in payload.totaux.jeh_par_intervenant}
    return [
        _IntervenantEtude(
            proprietes=identites.get(personne.hubspot_contact_id),
            nb_jeh=jeh.get(personne.hubspot_contact_id, 0),
        )
        for personne in payload.personnes.intervenants
    ]


def _identite(propriete: str) -> Callable[[_IntervenantEtude], Any]:
    return lambda personne: (personne.proprietes or {}).get(propriete)


def _nom_complet_intervenant(personne: _IntervenantEtude) -> str | None:
    proprietes = personne.proprietes or {}
    return prenom_nom(proprietes.get("firstname"), proprietes.get("lastname"))


#: Un intervenant de l'étude sans JEH sur aucune phase : un contrat n'imprime pas « 0 JEH », la
#: génération est refusée, mais pour cette raison-là plutôt qu'avec la phrase générique de
#: l'analyse — sans nommer la personne (NFR-05) : le message peut être journalisé.
_INTERVENANT_SANS_JEH: Final[_Absence] = _Absence(
    ORIGINE_DONNEE_PHASAGE,
    "Un intervenant de l'étude n'a de JEH sur aucune phase : rattachez-le à une phase (sans "
    "phase, déposez d'abord le document qui les décrit) ou retirez-le des intervenants, puis "
    "relancez la génération.",
    _CORRIGER_CONTENU,
)


def _champs_intervenant_etude() -> dict[str, _Champ]:
    """Champs d'un intervenant de l'étude : les noms de ceux de l'intervenant désigné
    (`intervenant.prenom`…), là où les deux se recouvrent."""
    identite = {
        "prenom": ("prénom", _identite("firstname")),
        "nom": ("nom", _en_nom_de_famille(_identite("lastname"))),
        "nom_complet": ("prénom et nom", _nom_complet_intervenant),
        "email": ("e-mail", _identite("email")),
        "telephone": ("téléphone", _identite("phone")),
    }
    champs = {
        nom: _Champ(f"Intervenant de l'étude - {intitule}", ORIGINE_DONNEE_HUBSPOT, lecture)
        for nom, (intitule, lecture) in identite.items()
    }
    champs["nb_jeh"] = _Champ(
        "Intervenant de l'étude - nombre de JEH",
        ORIGINE_DONNEE_PHASAGE,
        lambda personne: personne.nb_jeh or _INTERVENANT_SANS_JEH,
    )
    # Pas de taux de rétribution : la liste se lit sur tout type, une PC ou une CE comprises,
    # et un document client n'affiche jamais la part du JEH qui revient à l'intervenant
    # (GEN-08). Le taux reste une donnée de l'intervenant désigné (`intervenant.*`).
    return champs


# --- Phases de l'étude et de l'intervenant désigné ----------------------------------------
#
# Un élément de `phases` est une phase du JSON d'étude avec les livrables qui lui sont rattachés
# (`phase.livrables`) ; un élément de `intervenant.phases`, la même phase, pour l'intervenant
# désigné d'un RM ou d'un RMAV : **ses** JEH sur la phase (`jeh_intervenant`) et sa rétribution
# (`retribution`). Les deux listes sont calculées à chaque résolution depuis le JSON, jamais
# stockées (décision du 2026-10-20) ; leurs champs communs sont les mêmes (`_champs_phase`).


@dataclass(frozen=True, slots=True)
class _PhaseLue:
    phase: Phase
    #: Les livrables rattachés à la phase (GEN-16), dans l'ordre de la liste.
    livrables: tuple[_LivrableLu, ...]
    #: JEH de l'intervenant désigné sur la phase ; `None` hors de `intervenant.phases`.
    jeh_intervenant: int | None = None
    #: Taux de rétribution de l'intervenant désigné (GEN-08) ; `None` s'il n'est pas fixé.
    taux_retribution: float | None = None


def _phases_lues(vue: _Vue) -> list[_PhaseLue]:
    """Les phases du JSON d'étude, chacune avec ses livrables."""
    livrables = _livrables_numerotes(vue)
    return [
        _PhaseLue(
            phase=phase,
            livrables=tuple(lu for lu in livrables if lu.numerote.livrable.phase == phase.numero),
        )
        for phase in vue.payload.phases
    ]


def _phases_intervenant(vue: _Vue) -> list[_PhaseLue] | _Absence:
    """Les phases où figure l'intervenant désigné, dans l'ordre du JSON, avec ses JEH sur chacune.

    Les seules phases **facturées** (`Phase.facturee`) : une optionnelle, proposée sans être
    commandée, n'entre pas dans ses JEH, et une offerte n'a pas d'intervenant
    (`totaux.jeh_par_intervenant`, GEN-16) — la liste et le total d'un RM disent la même chose.
    """
    if vue.intervenant is None:
        return _HORS_DOCUMENT_INTERVENANT
    lues = _phases_lues(vue)
    contact = vue.intervenant.hubspot_contact_id
    retenues: list[_PhaseLue] = []
    for lue in lues:
        jeh = sum(
            participation.nb_jeh
            for participation in lue.phase.intervenants
            if participation.hubspot_contact_id == contact
        )
        if jeh and lue.phase.facturee:
            retenues.append(
                dataclasses.replace(
                    lue, jeh_intervenant=jeh, taux_retribution=vue.intervenant.taux_retribution
                )
            )
    return retenues


def _duree_semaines(phase: Phase) -> int | None:
    """Durée d'une phase planifiée en semaines : semaine de fin − semaine de début + 1."""
    if phase.semaine_debut is None or phase.semaine_fin is None:
        return None
    return phase.semaine_fin - phase.semaine_debut + 1


def _duree(phase: Phase) -> str | None:
    """Durée d'une phase avec son unité accordée : « 1 semaine », « 2 semaines » (§15.26)."""
    semaines = _duree_semaines(phase)
    if semaines is None:
        return None
    return f"{semaines}{INSECABLE}semaine{'' if semaines == 1 else 's'}"


def _estimation(phase: Phase) -> Any:
    """Estimation d'une phase sur sa diapositive (GEN-12, §15.26) : « N JEH » (« JEH »
    invariable), « OFFERT » pour une phase offerte : « 0 JEH » sur un document serait un
    défaut."""
    if phase.offerte:
        return _PRIX_OFFERT
    return jeh_avec_unite(phase.nb_jeh)


def _du_budget(lecture: Callable[[Phase], Any]) -> Callable[[Phase], Any]:
    """Une case du budget (§15.26) : « OFFERTE » pour une phase offerte, sinon la valeur de la
    phase."""
    return lambda phase: _CASE_OFFERTE if phase.offerte else lecture(phase)


def _nb_jeh_avec_unite(phase: Phase) -> str | None:
    """« 12 JEH », « 1 JEH » (« JEH » invariable) ; `None` — manquant — sans nombre connu."""
    return None if phase.nb_jeh is None else jeh_avec_unite(phase.nb_jeh)


#: Les livrables d'une phase qui n'en a pas : une liste **vide**, pas manquante (décision du
#: 2026-10-20, §15.28) — la plupart des phases ne livrent rien. Elle s'imprime vide ; le template
#: écrit ce qui en dépend dans un bloc `{{#if phase.livrables not empty}}`, évalué pour chaque
#: phase (`rendus/conditions.py`).
_AUCUN_LIVRABLE: Final[_Mention] = _Mention("")


def _livrables_de_la_phase(lue: _PhaseLue) -> Any:
    """Une ligne par livrable rattaché à la phase, comme la liste `livrables` ; vide pour une
    phase qui n'en a pas (`_AUCUN_LIVRABLE`). Le nombre de ses livrables, lui, se lit par
    `nombre_dans_element` : c'est ce que compte `{{#if phase.livrables count 1}}`."""
    if not lue.livrables:
        return _AUCUN_LIVRABLE
    return [_ligne_livrable(lu.numerote.livrable) for lu in lue.livrables]


def _sans_livrable(lue: _PhaseLue) -> _Absence:
    """Une phase sans livrable, pour un champ qui en nomme : la phrase de recette n'a pas de
    sens sans eux. Hors du bloc qui la garde, la balise refuse la génération (GEN-04)."""
    return _Absence(
        ORIGINE_DONNEE_PHASAGE,
        f"Aucun livrable n'est rattaché à la phase {lue.phase.numero} : rattachez-en un dans la "
        "fenêtre de génération, ou posez la balise dans un bloc « {{#if phase.livrables not "
        "empty}} » du template.",
    )


def _noms_des_livrables(lue: _PhaseLue) -> Any:
    """Les noms des livrables de la phase, entre guillemets, en une phrase : « "Rapport" et
    "Code source" ». La phrase de recette d'une diapositive de phase les cite (§15.28)."""
    if not lue.livrables:
        return _sans_livrable(lue)
    return enumeration(
        [entre_guillemets(str(lu.numerote.livrable.nom).strip()) for lu in lue.livrables]
    )


def _reperes_des_livrables(lue: _PhaseLue) -> Any:
    """Le repère de chaque livrable de la phase, son numéro L<n> dans la liste des livrables
    (MET-20), entre guillemets : « "Livrable L2" et "Livrable L3" »."""
    if not lue.livrables:
        return _sans_livrable(lue)
    return enumeration(
        [entre_guillemets(f"Livrable {_repere(lu.numerote)}") for lu in lue.livrables]
    )


def _reperes_courts_des_livrables(lue: _PhaseLue) -> Any:
    """Les repères des livrables de la phase, joints par « , » (« L3, L4 ») : une case de
    tableau. Vide pour une phase sans livrable (`_AUCUN_LIVRABLE`), qui ne refuse rien."""
    if not lue.livrables:
        return _AUCUN_LIVRABLE
    return ", ".join(_repere(lu.numerote) for lu in lue.livrables)


def _de_la_phase(lecture: Callable[[Phase], Any]) -> Callable[[_PhaseLue], Any]:
    return lambda lue: lecture(lue.phase)


def _champs_phase(intitule: str) -> dict[str, _Champ]:
    """Champs d'une phase, élément de `phases` ou de `intervenant.phases` : `intitule` les nomme
    (« Phase », « Phase de l'intervenant »)."""

    def champ(nom: str, lecture: Callable[[Phase], Any]) -> _Champ:
        return _Champ(f"{intitule} - {nom}", ORIGINE_DONNEE_PHASAGE, _de_la_phase(lecture))

    def date_(nom: str, attribut: str) -> _Champ:
        return _date_champ(
            f"{intitule} - {nom}", ORIGINE_DONNEE_PHASAGE, _de_la_phase(_date_de_phase(attribut))
        )

    return {
        "numero": champ("numéro", _lecture("numero")),
        "titre": champ("titre", _lecture("titre")),
        "description": champ("description", _lecture("description")),
        "nb_jeh": champ("nombre de JEH", _lecture("nb_jeh")),
        "prix_jeh": _montant_champ(
            f"{intitule} - prix du JEH",
            ORIGINE_DONNEE_PHASAGE,
            _de_la_phase(_lecture("prix_jeh")),
        ),
        "prix_phase": _montant_champ(
            f"{intitule} - prix", ORIGINE_DONNEE_PHASAGE, _de_la_phase(_prix_phase)
        ),
        # Une phase offerte (§15.26) : « OFFERT » pour estimation, « OFFERTE » dans les trois
        # cases du budget, dont les montants n'écrivent pas de centimes nuls. `nb_jeh`,
        # `prix_jeh` et `prix_phase` restent les valeurs au centime, qu'un RM imprime.
        "estimation": champ("estimation (« 3 JEH », « OFFERT »)", _estimation),
        "nb_jeh_budget": champ(
            "nombre de JEH au budget (« 12 JEH », « OFFERTE »)",
            _du_budget(_nb_jeh_avec_unite),
        ),
        "prix_jeh_budget": _montant_champ(
            f"{intitule} - prix du JEH au budget (« 370 € », « OFFERTE »)",
            ORIGINE_DONNEE_PHASAGE,
            _de_la_phase(_du_budget(_lecture("prix_jeh"))),
            format_defaut=FORMAT_BALISE_MONTANT_COURT,
        ),
        "prix_phase_budget": _montant_champ(
            f"{intitule} - prix au budget (« 3 000 € », « OFFERTE »)",
            ORIGINE_DONNEE_PHASAGE,
            _de_la_phase(_du_budget(_lecture("prix_phase"))),
            format_defaut=FORMAT_BALISE_MONTANT_COURT,
        ),
        # Semaines comptées depuis la signature : l'échéancier d'une proposition commerciale,
        # quand la signature — donc les dates — n'est pas encore connue.
        "semaine_debut": champ("semaine de début", _lecture("semaine_debut")),
        "semaine_fin": champ("semaine de fin", _lecture("semaine_fin")),
        "duree_semaines": champ("durée en semaines", _duree_semaines),
        "duree": champ("durée (« 1 semaine », « 2 semaines »)", _duree),
        "date_debut": date_("date de début", "date_debut"),
        "date_fin": date_("date de fin", "date_fin"),
        "livrables": _Champ(
            f"{intitule} - livrables rattachés",
            ORIGINE_DONNEE_PHASAGE,
            _livrables_de_la_phase,
            format_defaut=FORMAT_BALISE_LISTE,
            formats_admis=(FORMAT_BALISE_LISTE,),
        ),
        # La phrase de recette d'une diapositive de phase (§15.28), dans le bloc qui la garde.
        "livrables_noms": _Champ(
            f'{intitule} - noms de ses livrables (« "A" et "B" »)',
            ORIGINE_DONNEE_PHASAGE,
            _noms_des_livrables,
        ),
        "livrables_reperes": _Champ(
            f'{intitule} - repères de ses livrables (« "Livrable L2" et "Livrable L3" »)',
            ORIGINE_DONNEE_PHASAGE,
            _reperes_des_livrables,
        ),
        "livrables_reperes_courts": _Champ(
            f"{intitule} - repères de ses livrables (« L3, L4 », vide sans livrable)",
            ORIGINE_DONNEE_PHASAGE,
            _reperes_courts_des_livrables,
        ),
    }


def _retribution_decimale(lue: _PhaseLue) -> Decimal | _Absence | None:
    """Rétribution brute de l'intervenant sur la phase : taux × prix du JEH × ses JEH (GEN-08),
    au centime. Une phase offerte n'est pas rétribuée : elle n'est pas parmi les phases de
    l'intervenant (`_phases_intervenant`). Sans taux, `None` (le message de la fenêtre
    « Rétribution ») ; sans prix du JEH connu, le phasage."""
    if lue.taux_retribution is None:
        return None
    prix = lue.phase.prix_jeh
    if prix is None:
        return _Absence(
            ORIGINE_DONNEE_PHASAGE,
            f"Le prix du JEH de la phase {lue.phase.numero} n'est pas renseigné : il vient de "
            "l'analyse d'un document - appliquez une analyse qui le renseigne, ou corrigez-le "
            "dans le JSON d'étude.",
            _OUVRIR_ANALYSE,
        )
    # Au centime, la moitié vers le haut (`typographie.au_centime`) : le montant s'imprime au
    # même centime en chiffres et en lettres.
    brute = Decimal(str(lue.taux_retribution)) * Decimal(str(prix)) * (lue.jeh_intervenant or 0)
    return au_centime(brute)


def _retribution_phase(lue: _PhaseLue) -> Any:
    montant = _retribution_decimale(lue)
    return float(montant) if isinstance(montant, Decimal) else montant


def _retribution_totale(vue: _Vue) -> Any:
    """Rétribution brute totale de l'intervenant désigné : la somme de celle de ses phases, au
    centime près de chacune — le total est celui des lignes qu'un RM imprimerait."""
    phases = _phases_intervenant(vue)
    if isinstance(phases, _Absence):
        return phases
    if not phases:
        return _Absence(ORIGINE_DONNEE_PHASAGE, libelles.ACTIONS_ORIGINE_DONNEE["phasage"])
    total = Decimal(0)
    for lue in phases:
        montant = _retribution_decimale(lue)
        if not isinstance(montant, Decimal):
            return montant
        total += montant
    return float(total)


def _champs_phase_intervenant() -> dict[str, _Champ]:
    """Champs d'une phase de l'intervenant désigné : ceux d'une phase de l'étude, et **ses** JEH
    sur la phase et sa rétribution brute. `nb_jeh` reste celui de la phase, tous intervenants :
    son libellé le dit, pour qu'un tableau des JEH d'un RM prenne `jeh_intervenant`."""
    champs = _champs_phase("Phase de l'intervenant")
    return {
        **champs,
        "nb_jeh": dataclasses.replace(
            champs["nb_jeh"], libelle="Phase de l'intervenant - JEH de la phase, tous intervenants"
        ),
        "jeh_intervenant": _Champ(
            "Phase de l'intervenant - ses JEH",
            ORIGINE_DONNEE_PHASAGE,
            lambda lue: lue.jeh_intervenant,
        ),
        "retribution": _montant_champ(
            "Phase de l'intervenant - sa rétribution brute",
            ORIGINE_DONNEE_RETRIBUTION,
            _retribution_phase,
        ),
    }


#: Collections du catalogue, par racine de chemin. Aucune racine ne porte le nom d'un champ
#: simple : c'est ce qui rend l'analyse d'un chemin sans ambiguïté.
COLLECTIONS: Final[dict[str, _Collection]] = {
    "phases": _Collection(
        libelle="Phases de l'étude",
        origine=ORIGINE_DONNEE_PHASAGE,
        extraire=_phases_lues,
        ligne=_ligne_phase,
        champs=_champs_phase("Phase"),
        element="phase",
    ),
    "livrables": _Collection(
        libelle="Livrables fournis au client",
        origine=ORIGINE_DONNEE_PHASAGE,
        extraire=_livrables_numerotes,
        ligne=lambda lu: _ligne_livrable(lu.numerote.livrable),
        champs=_CHAMPS_LIVRABLE,
        element="livrable",
    ),
    "elements_client": _Collection(
        libelle="Éléments à fournir par le client",
        origine=ORIGINE_DONNEE_PHASAGE,
        extraire=_elements_client,
        ligne=lambda lu: _ligne_livrable(lu.element),
        champs=_CHAMPS_ELEMENT_CLIENT,
        element="element_client",
    ),
    # L'équipe de l'étude, pour les rendus d'une PC ou d'une CE. Ses intervenants viennent du
    # libellé « Intervenant.e » des contacts de la transaction : une liste vide se corrige
    # dans HubSpot.
    "intervenants": _Collection(
        libelle="Intervenants de l'étude",
        origine=ORIGINE_DONNEE_HUBSPOT,
        extraire=_intervenants_etude,
        ligne=_nom_complet_intervenant,
        champs=_champs_intervenant_etude(),
        element="intervenant",
    ),
    # Les phases de l'intervenant désigné d'un RM ou d'un RMAV, composables comme `phases` : la
    # ligne modèle d'un tableau des phases du RM écrit `{{phase_intervenant.titre}}`.
    "intervenant.phases": _Collection(
        libelle="Intervenant - ses phases",
        origine=ORIGINE_DONNEE_PHASAGE,
        extraire=_phases_intervenant,
        ligne=_ligne_phase_intervenant,
        champs=_champs_phase_intervenant(),
        element="phase_intervenant",
    ),
}


# --- Livrable désigné (MET-20) -----------------------------------------------------------
#
# `livrable.<champ>` lit le livrable que désigne un document de livrable (le PVFR) : les champs
# d'un élément de `livrables` (`_CHAMPS_LIVRABLE`), mêmes noms et même lecture, appliqués à ce
# livrable-là. Refusées à l'enregistrement sur un type qui n'a pas le livrable pour cible
# (`types_document.cles_hors_livrable`).

#: Une balise de livrable hors d'un document de livrable : refusée à l'enregistrement, gardée
#: ici pour un contexte construit à la main.
_HORS_DOCUMENT_LIVRABLE: Final[_Absence] = _Absence(
    ORIGINE_DONNEE_CONFIGURATION,
    "Cette balise ne peut être remplie que sur un document qui désigne un livrable : retirez-la "
    "de ce type de document.",
)


def _livrable(lecture: Callable[[_LivrableLu], Any]) -> Callable[[_Vue], Any]:
    def extraire(vue: _Vue) -> Any:
        if vue.livrable is None:
            return _HORS_DOCUMENT_LIVRABLE
        return lecture(_livrable_lu(vue.livrable, vue, designe=True))

    return extraire


def _champ_livrable_designe(champ: _Champ) -> _Champ:
    """Un champ d'élément de `livrables`, lu sur le livrable désigné."""
    return dataclasses.replace(
        champ,
        libelle=champ.libelle.replace("Livrable", "Livrable désigné", 1),
        extraire=_livrable(champ.extraire),
    )


CHAMPS.update(
    {f"livrable.{nom}": _champ_livrable_designe(champ) for nom, champ in _CHAMPS_LIVRABLE.items()}
)


# --- Civilité des personnes (décision du 2026-10-20) ---------------------------------------
#
# `<personne>.civilite` (« M. », « Mme ») et `<personne>.civilite_longue` (« Monsieur »,
# « Madame »), pour chaque personne du catalogue : à la place du « M. » écrit en dur dans un
# template. Un contact HubSpot la tient de la liste de choix « Civilité contact »
# (`PROPRIETE_CIVILITE_CONTACT`, lue avec ses autres propriétés), un membre d'ETIC du `gender`
# de sa fiche ETIC Members. Vide ou hors des valeurs connues, elle manque (GEN-04) : jamais de
# civilité par défaut dans un contrat.

_MASCULIN: Final[str] = "masculin"
_FEMININ: Final[str] = "feminin"

#: Option de « Civilité contact » (valeur ou libellé, sans casse ni point final) → genre. Le
#: portail d'ETIC sert `M.` (Monsieur) et `Mme.` (Madame).
_GENRE_PAR_CIVILITE_CONTACT: Final[Mapping[str, str]] = MappingProxyType(
    {"m": _MASCULIN, "monsieur": _MASCULIN, "mme": _FEMININ, "madame": _FEMININ}
)

#: `gender` de l'annuaire ETIC Members (`DIRECTORY_API.md`) → genre.
_GENRE_PAR_GENDER: Final[Mapping[str, str]] = MappingProxyType(
    {"male": _MASCULIN, "female": _FEMININ}
)

#: Les deux balises de civilité : nom du champ, intitulé, et ce qu'elles impriment par genre.
_FORMES_CIVILITE: Final[Mapping[str, tuple[str, Mapping[str, str]]]] = MappingProxyType(
    {
        "civilite": ("civilité", {_MASCULIN: "M.", _FEMININ: "Mme"}),
        "civilite_longue": (
            "civilité en toutes lettres",
            {_MASCULIN: "Monsieur", _FEMININ: "Madame"},
        ),
    }
)

#: Titre de chaque siège du bureau, par genre (`<siège>.titre`).
_TITRES_SIEGE: Final[Mapping[str, Mapping[str, str]]] = MappingProxyType(
    {
        "president": {_MASCULIN: "Président", _FEMININ: "Présidente"},
        "secretaire_general": {_MASCULIN: "Secrétaire général", _FEMININ: "Secrétaire générale"},
        "tresorier": {_MASCULIN: "Trésorier", _FEMININ: "Trésorière"},
    }
)

#: Sièges du bureau et leur intitulé, comme `_champs_officier` les nomme dans `CHAMPS`.
_SIEGES_CIVILITE: Final[Mapping[str, str]] = MappingProxyType(
    {siege: titres[_MASCULIN] for siege, titres in _TITRES_SIEGE.items()}
)

#: Comment un message de manque désigne chaque contact de la transaction.
_DESIGNATION_CONTACT: Final[Mapping[str, str]] = MappingProxyType(
    {
        roles_hubspot.ROLE_CLIENT: "du client",
        roles_hubspot.ROLE_SIGNATAIRE: "du signataire",
        roles_hubspot.ROLE_PAYEUR: "du payeur",
        roles_hubspot.ROLE_INTERVENANT: "de l'intervenant",
    }
)


def _genre_civilite_contact(proprietes: Mapping[str, Any], designation: str) -> str | _Absence:
    """Le genre que dit « Civilité contact », ou ce qui manque et où le choisir dans HubSpot."""
    brute = proprietes.get(PROPRIETE_CIVILITE_CONTACT)
    texte = brute.strip() if isinstance(brute, str) else ""
    genre = _GENRE_PAR_CIVILITE_CONTACT.get(texte.rstrip(".").strip().lower())
    if genre is not None:
        return genre
    nom = sans_vide(proprietes.get("firstname"), proprietes.get("lastname"))
    qui = f"{designation}, {nom}," if nom else designation
    propriete = libelle(libelles.PROPRIETES_HUBSPOT, PROPRIETE_CIVILITE_CONTACT)
    etat = f"vaut « {texte} », ni Monsieur ni Madame" if texte else "n'est pas renseignée"
    return _Absence(
        ORIGINE_DONNEE_HUBSPOT,
        f"La civilité {qui} {etat} : choisissez-la dans « {propriete} » sur sa fiche contact "
        f"dans HubSpot, {_REESSAYER}",
    )


def _genre_membre(membre: MembreEtic, intitule: str) -> str | _Absence:
    """Le genre d'un membre d'ETIC, ou ce qui manque sur sa fiche ETIC Members."""
    genre = _GENRE_PAR_GENDER.get((membre.genre or "").strip().lower())
    if genre is not None:
        return genre
    return _Absence(
        ORIGINE_DONNEE_ANNUAIRE,
        f"La civilité {_designation_membre(membre, intitule)} n'est pas renseignée sur sa fiche "
        f"ETIC Members : complétez-la, {_REESSAYER}",
    )


def _selon_genre(
    genre: Callable[[Any], str | _Absence | None], rendus: Mapping[str, str]
) -> Callable[[Any], Any]:
    """Ce que `rendus` imprime pour le genre que lit `genre`, ou son `None` ou son `_Absence`."""

    def extraire(source: Any) -> Any:
        trouve = genre(source)
        return rendus[trouve] if isinstance(trouve, str) else trouve

    return extraire


def _champs_civilite(
    intitule: str, origine: str, genre: Callable[[Any], str | _Absence | None]
) -> dict[str, _Champ]:
    """Les deux champs de civilité d'une personne, par nom de champ, sur `genre` : son genre,
    `None` (personne absente, message de l'origine) ou une `_Absence`."""
    return {
        nom: _Champ(f"{intitule} - {intitule_forme}", origine, _selon_genre(genre, rendus))
        for nom, (intitule_forme, rendus) in _FORMES_CIVILITE.items()
    }


def _civilite_contact(role: str) -> Callable[[_Vue], str | _Absence]:
    def genre(vue: _Vue) -> str | _Absence:
        contact = _contact(vue, role)
        if isinstance(contact, _Absence):
            return contact
        return _genre_civilite_contact(contact.proprietes, _DESIGNATION_CONTACT[role])

    return genre


def _civilite_officier(siege: str, intitule: str) -> Callable[[_Vue], str | _Absence | None]:
    def genre(vue: _Vue) -> str | _Absence | None:
        trouve = _officier(vue, siege)
        if isinstance(trouve, _Absence) or trouve is None:
            return trouve
        return _genre_membre(_membre_de_l_officier(trouve), intitule)

    return genre


def _civilite_contact_etic(role: str) -> Callable[[_Vue], str | _Absence]:
    def genre(vue: _Vue) -> str | _Absence:
        trouve = _membre_contact_etic(vue, role)
        if isinstance(trouve, _Absence):
            return trouve
        return _genre_membre(trouve, INTITULES_CONTACT_ETIC[role])

    return genre


def _civilite_intervenant(personne: ContexteIntervenant) -> str | _Absence:
    proprietes = {
        PROPRIETE_CIVILITE_CONTACT: personne.civilite,
        "firstname": personne.prenom,
        "lastname": personne.nom,
    }
    return _genre_civilite_contact(proprietes, _DESIGNATION_CONTACT[roles_hubspot.ROLE_INTERVENANT])


def _civilite_intervenant_etude(personne: _IntervenantEtude) -> str | _Absence | None:
    if personne.proprietes is None:
        return None
    return _genre_civilite_contact(
        personne.proprietes, _DESIGNATION_CONTACT[roles_hubspot.ROLE_INTERVENANT]
    )


#: Chaque personne qui a une civilité : préfixe de ses clés, intitulé, origine, lecture du genre.
_PERSONNES_CIVILITE: Final[tuple[tuple[str, str, str, Callable[[_Vue], Any]], ...]] = (
    *(
        (
            role,
            libelle(libelles.ROLES_METIER, role),
            ORIGINE_DONNEE_HUBSPOT,
            _civilite_contact(role),
        )
        for role in (
            roles_hubspot.ROLE_CLIENT,
            roles_hubspot.ROLE_SIGNATAIRE,
            roles_hubspot.ROLE_PAYEUR,
        )
    ),
    ("intervenant", "Intervenant", ORIGINE_DONNEE_HUBSPOT, _intervenant(_civilite_intervenant)),
    *(
        (siege, intitule, ORIGINE_DONNEE_ANNUAIRE, _civilite_officier(siege, intitule))
        for siege, intitule in _SIEGES_CIVILITE.items()
    ),
    *(
        (
            f"{RACINE_CONTACTS_ETIC}.{role}",
            intitule,
            ORIGINE_DONNEE_ANNUAIRE,
            _civilite_contact_etic(role),
        )
        for role, intitule in INTITULES_CONTACT_ETIC.items()
    ),
)

CHAMPS.update(
    {
        f"{prefixe}.{nom}": champ
        for prefixe, intitule, origine, genre in _PERSONNES_CIVILITE
        for nom, champ in _champs_civilite(intitule, origine, genre).items()
    }
)

COLLECTIONS["intervenants"].champs.update(
    _champs_civilite("Intervenant de l'étude", ORIGINE_DONNEE_HUBSPOT, _civilite_intervenant_etude)
)

# Accords en genre : plutôt qu'un mot accordé en dur, une balise qui suit la civilité. Le titre
# d'un dirigeant (« Président », « Présidente »), et l'équipe de l'étude dans une phrase
# (« M. Paul ROY et Mme Léa MARTIN »). Même genre, mêmes refus que les balises de civilité.

CHAMPS.update(
    {
        f"{siege}.titre": _Champ(
            f"{intitule} - titre accordé",
            ORIGINE_DONNEE_ANNUAIRE,
            _selon_genre(_civilite_officier(siege, intitule), _TITRES_SIEGE[siege]),
        )
        for siege, intitule in _SIEGES_CIVILITE.items()
    }
)

_SANS_INTERVENANT: Final[_Absence] = _Absence(
    ORIGINE_DONNEE_HUBSPOT,
    "L'étude n'a aucun intervenant : associez leurs contacts à la transaction dans HubSpot avec "
    f"le libellé « {libelle(libelles.ROLES_METIER, roles_hubspot.ROLE_INTERVENANT)} », "
    f"{_REESSAYER}",
)

#: Un intervenant du JSON dont le contact n'est plus associé à la transaction, ou sans nom.
_INTERVENANT_SANS_IDENTITE: Final[_Absence] = _Absence(
    ORIGINE_DONNEE_HUBSPOT,
    "Un intervenant de l'étude n'a pas de prénom et nom sur sa fiche contact, ou son contact "
    f"n'est plus associé à la transaction dans HubSpot : complétez-le, {_REESSAYER}",
)


def _intervenants_civilite_nom(vue: _Vue) -> Any:
    """Les intervenants de l'étude en une phrase, chacun précédé de sa civilité : « M. Paul ROY
    et Mme Léa MARTIN ». Un seul sans civilité ou sans nom refuse le tout, comme une liste."""
    personnes = _intervenants_etude(vue)
    if isinstance(personnes, _Absence):
        return personnes
    if not personnes:
        return _SANS_INTERVENANT
    civilite = COLLECTIONS["intervenants"].champs["civilite"].extraire
    lus = [(civilite(personne), _nom_complet_intervenant(personne)) for personne in personnes]
    # Comme une projection : une absence qui dit pourquoi l'emporte, où qu'elle soit.
    absence = next((courte for courte, _nom in lus if isinstance(courte, _Absence)), None)
    if absence is not None:
        return absence
    if any(not isinstance(courte, str) or not nom for courte, nom in lus):
        return _INTERVENANT_SANS_IDENTITE
    return enumeration([f"{courte} {nom}" for courte, nom in lus])


CHAMPS["etude.intervenants_civilite_nom"] = _Champ(
    "Intervenants de l'étude - civilité et nom, en une phrase",
    ORIGINE_DONNEE_HUBSPOT,
    _intervenants_civilite_nom,
)


def _verifier_le_catalogue() -> None:
    """Garde-fou d'import : aucune racine de collection ne peut être aussi un champ simple.

    Les deux tables sont interrogées l'une après l'autre par l'analyse d'un chemin ; un nom
    partagé rendrait `phases` ambigu et ferait dépendre le rendu de l'ordre des tests.
    """
    partages = sorted(set(COLLECTIONS) & set(CHAMPS))
    if partages:  # pragma: no cover - garde-fou d'import
        raise RuntimeError(
            f"Catalogue des balises : {partages} désigne à la fois un champ et une collection."
        )


_verifier_le_catalogue()


# --------------------------------------------------------------------------------------
# Propriétés du portail HubSpot (§15.15)
# --------------------------------------------------------------------------------------

#: Préfixe d'une source qui désigne une propriété du portail : `hubspot.<provenance>.<nom>`,
#: `<nom>` étant le **nom interne** de la propriété sur le portail, tel que l'admin l'a choisi
#: dans la liste servie par `GET /balises/proprietes-hubspot/{provenance}`. Aucune racine du
#: catalogue ne commence ainsi.
PREFIXE_HUBSPOT: Final[str] = "hubspot."

#: Rôle métier du contact que désigne une provenance de contact — le client, le signataire, le
#: payeur de la transaction. L'intervenant n'y est pas : c'est celui du document (GEN-07).
ROLE_PAR_PROVENANCE: Final[dict[str, str]] = {
    PROVENANCE_CLIENT: roles_hubspot.ROLE_CLIENT,
    PROVENANCE_SIGNATAIRE: roles_hubspot.ROLE_SIGNATAIRE,
    PROVENANCE_PAYEUR: roles_hubspot.ROLE_PAYEUR,
}

#: Formats admis par une propriété du portail : sa valeur est un texte, un nombre ou une date ;
#: jamais une liste (une propriété à choix multiples s'imprime en une ligne, valeurs séparées
#: par des virgules). `siret` : le portail porte le SIRET d'une entreprise sous le nom que
#: chaque Junior lui a donné, et c'est la balise qui dit de le grouper.
FORMATS_PROPRIETE: Final[tuple[str, ...]] = (
    FORMAT_BALISE_TEXTE,
    FORMAT_BALISE_MONTANT,
    FORMAT_BALISE_MONTANT_COURT,
    FORMAT_BALISE_MONTANT_LETTRES,
    FORMAT_BALISE_DATE,
    FORMAT_BALISE_SIRET,
)


@dataclass(frozen=True, slots=True)
class ProprieteDesignee:
    """Une source `hubspot.<provenance>.<nom>` décomposée."""

    provenance: str
    nom: str

    @property
    def objet(self) -> str:
        """Objet HubSpot qui porte la propriété (`deals`, `companies`, `contacts`)."""
        return OBJETS_HUBSPOT_PAR_PROVENANCE[self.provenance]


@lru_cache(maxsize=1024)
def propriete_designee(source: str) -> ProprieteDesignee | None:
    """La propriété du portail que désigne `source`, ou `None` si elle n'en désigne pas."""
    if not source.startswith(PREFIXE_HUBSPOT):
        return None
    provenance, _, nom = source[len(PREFIXE_HUBSPOT) :].partition(".")
    if provenance not in OBJETS_HUBSPOT_PAR_PROVENANCE or not nom_propriete_valide(nom):
        return None
    return ProprieteDesignee(provenance=provenance, nom=nom)


def nom_propriete_valide(nom: str) -> bool:
    """`nom` a-t-il la forme d'un nom interne de propriété HubSpot ?"""
    return MOTIF_NOM_PROPRIETE_HUBSPOT.match(nom) is not None


def _libelle_option(valeur: Any, options: Mapping[str, str]) -> Any:
    """Valeur d'une propriété à liste de choix → son libellé ; choix multiples (`a;b`) → `A, B`.

    Une valeur que les options ne connaissent pas (option supprimée depuis) est rendue telle
    quelle : c'est ce que HubSpot affiche lui aussi.
    """
    if not options or not isinstance(valeur, str) or not valeur.strip():
        return valeur
    return ", ".join(options.get(morceau, morceau) for morceau in valeur.split(";") if morceau)


def _lire_propriete(designee: ProprieteDesignee) -> Callable[[_Vue], Any]:
    """Lecture d'une propriété du portail, par sa provenance — ou pourquoi elle manque."""

    def proprietes(vue: _Vue) -> Any:
        portail = vue.portail
        if designee.provenance == PROVENANCE_TRANSACTION:
            if SERVICE_HUBSPOT in vue.contexte.sources_indisponibles:
                return _Absence(ORIGINE_DONNEE_HUBSPOT, _HUBSPOT_INDISPONIBLE)
            return portail.transaction
        if designee.provenance == PROVENANCE_ENTREPRISE:
            return _absence_entreprise(vue) or portail.entreprise
        if designee.provenance == PROVENANCE_INTERVENANT:
            if vue.intervenant is None:
                return _HORS_DOCUMENT_INTERVENANT
            return portail.contacts.get(vue.intervenant.hubspot_contact_id, {})
        contact = _contact(vue, ROLE_PAR_PROVENANCE[designee.provenance])
        if isinstance(contact, _Absence):
            return contact
        return portail.contacts.get(contact.hubspot_contact_id, {})

    def extraire(vue: _Vue) -> Any:
        trouvees = proprietes(vue)
        if isinstance(trouvees, _Absence):
            return trouvees
        options = vue.portail.options.get(designee.objet, {}).get(designee.nom, {})
        return _libelle_option(trouvees.get(designee.nom), options)

    return extraire


def _analyser_propriete(source: str) -> _CheminAnalyse | None:
    designee = propriete_designee(source)
    if designee is None:
        return None
    return _CheminAnalyse(
        libelle=(
            f"{libelle(libelles.PROVENANCES_BALISE, designee.provenance)} - propriété HubSpot "
            f"« {designee.nom} »"
        ),
        origine=ORIGINE_DONNEE_HUBSPOT,
        formats_admis=FORMATS_PROPRIETE,
        format_defaut=FORMAT_BALISE_TEXTE,
        lire=_lire_propriete(designee),
    )


def proprietes_requises(balises: Iterable[DefinitionBalise]) -> dict[str, set[str]]:
    """Propriétés du portail que ces balises lisent, par provenance — ce que la génération doit
    demander à HubSpot, et rien de plus (NFR-05)."""
    requises: dict[str, set[str]] = {}
    for balise in balises:
        designee = propriete_designee((balise.source or "").strip())
        if designee is not None:
            requises.setdefault(designee.provenance, set()).add(designee.nom)
    return requises


def contacts_etic_requis(balises: Iterable[DefinitionBalise]) -> set[str]:
    """Contacts ETIC (`CONTACT_ETIC_*`) que ces balises emploient — ceux que la génération lit
    dans HubSpot puis dans l'annuaire, et aucun autre (GEN-19, NFR-05) —, et
    `COORDONNEES_PRESIDENT` si elles impriment l'e-mail, le téléphone ou la photo du
    président."""
    prefixe = f"{RACINE_CONTACTS_ETIC}."
    coordonnees = {f"{COORDONNEES_PRESIDENT}.{nom}" for nom in _COORDONNEES_MEMBRE}
    requis: set[str] = set()
    for balise in balises:
        source = (balise.source or "").strip()
        if source in coordonnees:
            requis.add(COORDONNEES_PRESIDENT)
        elif source.startswith(prefixe):
            role = source[len(prefixe) :].partition(".")[0]
            if role in PROPRIETES_CONTACTS_ETIC:
                requis.add(role)
    return requis


#: Les sources de photo : ces balises ne s'impriment pas, elles désignent l'image du template à
#: remplacer par la photo du membre (texte alternatif de l'image, `generation/photos.py`).
SOURCES_PHOTO: Final[frozenset[str]] = frozenset(
    {f"{RACINE_CONTACTS_ETIC}.{role}.{CHAMP_PHOTO}" for role in PROPRIETES_CONTACTS_ETIC}
    | {f"{COORDONNEES_PRESIDENT}.{CHAMP_PHOTO}"}
)


def est_source_photo(source: str | None) -> bool:
    """La source désigne-t-elle la photo d'un membre (`SOURCES_PHOTO`) ?"""
    return (source or "").strip() in SOURCES_PHOTO


def proprietaire_photo(source: str) -> str:
    """La clé de `ContactsEtic` d'une source de photo : un rôle, ou `COORDONNEES_PRESIDENT`."""
    return source.strip().removesuffix(f".{CHAMP_PHOTO}").removeprefix(f"{RACINE_CONTACTS_ETIC}.")


def titulaire_photo(source: str) -> str:
    """Qui une source de photo désigne, pour un message : « chef de projet », « président »."""
    return INTITULES_CONTACT_ETIC.get(proprietaire_photo(source), "Président").lower()


def _sans_photo(vue: _Vue, manquante: DonneeManquante) -> bool:
    """Le membre d'une source de photo a été lu, et sa fiche n'a pas de photo : un manque que
    la génération tolère sur confirmation, en gardant l'image du template (GEN-19). Un défaut
    de configuration de la balise (format) reste un manque."""
    if manquante.source not in SOURCES_PHOTO or manquante.origine != ORIGINE_DONNEE_ANNUAIRE:
        return False
    membre = vue.contacts_etic.membres.get(proprietaire_photo(manquante.source))
    return membre is not None and not membre.a_photo


#: Provenance de chaque racine du catalogue (`etude.numero` → `etude`) : l'écran range les
#: sources par provenance, comme l'admin pense une balise — « d'où vient l'information ? ».
_PROVENANCE_PAR_RACINE: Final[dict[str, str]] = {
    "etude": PROVENANCE_ETUDE,
    # La référence du document généré (§15.29) : une donnée de l'étude, rangée avec elle.
    "document": PROVENANCE_ETUDE,
    "transaction": PROVENANCE_TRANSACTION,
    "dates": PROVENANCE_TRANSACTION,
    "synthese": PROVENANCE_PHASAGE,
    "totaux": PROVENANCE_PHASAGE,
    # Choix de la fenêtre d'acompte (GEN-18), écrit dans le JSON d'étude.
    "acompte": PROVENANCE_ETUDE,
    "solde": PROVENANCE_ETUDE,
    "phases": PROVENANCE_PHASAGE,
    "livrables": PROVENANCE_PHASAGE,
    "elements_client": PROVENANCE_PHASAGE,
    # L'équipe de l'étude, pas l'intervenant d'un document : `intervenant` ferait refuser la
    # liste sur tout type qui n'a pas l'intervenant pour cible (`source_intervenant`).
    "intervenants": PROVENANCE_ETUDE,
    "entreprise": PROVENANCE_ENTREPRISE,
    "intervenant": PROVENANCE_INTERVENANT,
    "avenant": PROVENANCE_AVENANT,
    "livrable": PROVENANCE_LIVRABLE,
    roles_hubspot.ROLE_CLIENT: PROVENANCE_CLIENT,
    roles_hubspot.ROLE_SIGNATAIRE: PROVENANCE_SIGNATAIRE,
    roles_hubspot.ROLE_PAYEUR: PROVENANCE_PAYEUR,
    "president": PROVENANCE_ANNUAIRE,
    "secretaire_general": PROVENANCE_ANNUAIRE,
    "tresorier": PROVENANCE_ANNUAIRE,
    RACINE_CONTACTS_ETIC: PROVENANCE_CONTACTS_ETIC,
}


def _racine(chemin: str) -> str:
    """Racine d'un chemin de source : ce qui précède son premier `.` ou `[`."""
    return re.split(r"[.\[]", chemin.strip(), maxsplit=1)[0]


def provenance(source: str) -> str | None:
    """Provenance d'une source — catalogue ou propriété du portail —, `None` si elle n'en a pas."""
    designee = propriete_designee(source)
    if designee is not None:
        return designee.provenance
    return _PROVENANCE_PAR_RACINE.get(_racine(source))


def _verifier_les_provenances() -> None:
    """Garde-fou d'import : chaque racine du catalogue a une provenance, aucune ne commence par
    le préfixe des propriétés du portail."""
    racines = {_racine(chemin) for chemin in [*CHAMPS, *COLLECTIONS]}
    sans = sorted(racines - set(_PROVENANCE_PAR_RACINE))
    if sans or any(chemin.startswith(PREFIXE_HUBSPOT) for chemin in [*CHAMPS, *COLLECTIONS]):
        raise RuntimeError(  # pragma: no cover - garde-fou d'import
            f"Catalogue des balises : racines sans provenance ou réservées : {sans}."
        )


_verifier_les_provenances()


# --------------------------------------------------------------------------------------
# Analyse d'un chemin
# --------------------------------------------------------------------------------------

#: `phases`, `phases[2]`, `phases[].titre`, `phases[2].titre`, `dates.signature`.
_MOTIF_CHEMIN: Final[re.Pattern[str]] = re.compile(
    r"\A(?P<racine>[a-z][a-z0-9_.]*?)(?:\[(?P<index>\d*)\])?(?:\.(?P<champ>[a-z][a-z0-9_]*))?\Z"
)


@dataclass(frozen=True, slots=True)
class FormeChemin:
    """La forme d'une source, sans rien savoir du catalogue : `livrables[2].phase` →
    racine `livrables`, index `"2"`, champ `phase`."""

    racine: str
    #: `None` sans crochets, `""` pour `[]` (chaque élément), le rang sinon (`"2"`, à partir de 1).
    index: str | None
    champ: str | None


def analyser_chemin(source: str) -> FormeChemin | None:
    """La forme d'une source (`_MOTIF_CHEMIN`), espaces autour ignorés ; `None` si elle n'a pas
    celle d'un chemin du catalogue. Ne dit pas si le chemin désigne une donnée (`_analyser`)."""
    trouve = _MOTIF_CHEMIN.match(source.strip())
    if trouve is None:
        return None
    return FormeChemin(racine=trouve["racine"], index=trouve["index"], champ=trouve["champ"])


@dataclass(frozen=True, slots=True)
class _CheminAnalyse:
    """Un chemin reconnu : ce qu'il désigne et avec quels formats il peut être rendu."""

    libelle: str
    origine: str
    formats_admis: tuple[str, ...]
    format_defaut: str
    lire: Callable[[_Vue], Any]


#: Chemins analysés gardés en mémoire. Une analyse ne dépend que de la chaîne et du catalogue,
#: figé à l'import : la mettre en cache ne change aucun résultat, et évite de reparser chaque
#: source à chaque balise de chaque génération, et chaque champ de chaque élément d'un rendu.
#: Borné : l'écran des balises (ADM-03) y passe des chaînes libres.
_TAILLE_CACHE_ANALYSE: Final[int] = 2048


def _analyser(chemin: str) -> _CheminAnalyse | None:
    """Traduit une source en accès typé, ou `None` si elle ne désigne rien du catalogue."""
    return _analyser_normalise(chemin.strip())


@lru_cache(maxsize=_TAILLE_CACHE_ANALYSE)
def _analyser_normalise(chemin: str) -> _CheminAnalyse | None:
    """`_analyser` d'un chemin sans espaces autour — la clé du cache."""
    if chemin.startswith(PREFIXE_HUBSPOT):
        return _analyser_propriete(chemin)
    forme = analyser_chemin(chemin)
    if forme is None:
        return None
    racine, index, champ = forme.racine, forme.index, forme.champ

    if index is None and champ is not None:
        # Champ simple (`dates.signature`) : la racine et le champ forment le chemin complet.
        entree = CHAMPS.get(f"{racine}.{champ}")
        if entree is not None:
            return _depuis_champ(entree, entree.extraire)
        # `intervenant.phases` : une collection dont la racine porte un point.
        return _analyser_collection(f"{racine}.{champ}", index=None, champ=None)
    return _analyser_collection(racine, index=index, champ=champ)


def _depuis_champ(entree: _Champ, lire: Callable[[_Vue], Any]) -> _CheminAnalyse:
    return _CheminAnalyse(
        libelle=entree.libelle,
        origine=entree.origine,
        formats_admis=entree.formats_admis,
        format_defaut=entree.format_defaut,
        lire=lire,
    )


def _analyser_collection(
    racine: str, *, index: str | None, champ: str | None
) -> _CheminAnalyse | None:
    collection = COLLECTIONS.get(racine)
    if collection is None:
        return None

    if index is None:
        # Liste entière : `phases`. Rendue ligne par ligne, format `liste` obligatoire.
        def lire_tout(vue: _Vue) -> Any:
            valeurs = collection.extraire(vue)
            if isinstance(valeurs, _Absence):
                return valeurs
            return [collection.ligne(element) for element in valeurs]

        return _CheminAnalyse(
            libelle=collection.libelle,
            origine=collection.origine,
            formats_admis=(FORMAT_BALISE_LISTE,),
            format_defaut=FORMAT_BALISE_LISTE,
            lire=lire_tout,
        )

    if index == "":
        # Projection : `phases[].titre`, la liste d'un champ de tous les éléments. Chaque
        # valeur est rendue dans le format du champ projeté, puis les lignes sont assemblées.
        if champ is None:
            return None
        entree = collection.champs.get(champ)
        if entree is None:
            return None
        rendu = _RENDUS[entree.format_defaut]

        def lire_projection(vue: _Vue) -> Any:
            valeurs = collection.extraire(vue)
            if isinstance(valeurs, _Absence):
                return valeurs
            extraites = [entree.extraire(element) for element in valeurs]
            # Un champ qui sait pourquoi il manque (une civilité) le dit pour toute la liste.
            absence = next((v for v in extraites if isinstance(v, _Absence)), None)
            return absence or [rendu(valeur) for valeur in extraites]

        return _CheminAnalyse(
            libelle=entree.libelle,
            origine=entree.origine,
            formats_admis=(FORMAT_BALISE_LISTE,),
            format_defaut=FORMAT_BALISE_LISTE,
            lire=lire_projection,
        )

    # Élément désigné : `phases[1]` ou `phases[1].titre`. **Positionnel, à partir de 1** :
    # `phases[1]` est la première phase du document, quel que soit son numéro.
    rang = int(index)
    if rang < 1:
        return None
    entree = collection.champs.get(champ) if champ is not None else None
    if champ is not None and entree is None:
        return None

    def lire_element(vue: _Vue) -> Any:
        valeurs = collection.extraire(vue)
        if isinstance(valeurs, _Absence):
            return valeurs
        if rang > len(valeurs):
            return None
        element = valeurs[rang - 1]
        return collection.ligne(element) if entree is None else entree.extraire(element)

    position = f" n°{INSECABLE}{rang}"
    if entree is None:
        return _CheminAnalyse(
            libelle=f"{collection.libelle}{position}",
            origine=collection.origine,
            formats_admis=(FORMAT_BALISE_TEXTE,),
            format_defaut=FORMAT_BALISE_TEXTE,
            lire=lire_element,
        )
    return _CheminAnalyse(
        libelle=f"{entree.libelle}{position}",
        origine=entree.origine,
        formats_admis=entree.formats_admis,
        format_defaut=entree.format_defaut,
        lire=lire_element,
    )


# --------------------------------------------------------------------------------------
# API publique — configuration (ADM-03)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SourceCatalogue:
    """Une donnée préparée par ETIC Docs, proposée à la configuration d'une balise (ADM-03).

    Les propriétés du portail n'y figurent pas : elles se lisent sur le portail lui-même
    (`GET /balises/proprietes-hubspot/{provenance}`)."""

    chemin: str
    libelle: str
    origine: str
    #: D'où vient l'information (`core/constants.PROVENANCES_BALISE`) : l'écran range par là.
    provenance: str
    format_defaut: str
    formats_admis: tuple[str, ...]
    #: La source désigne une **liste** : son rendu occupe autant de lignes qu'il y a d'éléments.
    liste: bool
    #: La source n'existe que sur un **document intervenant** (GEN-07).
    intervenant: bool
    #: Chemin indexable : `phases[1].titre` désigne alors un élément précis.
    indexable: bool
    #: Formats admis par **un élément** de la source indexée (`phases[2].prix_phase` →
    #: `montant`), vide si la source n'est pas indexable. L'écran en a besoin dès qu'un rang
    #: est saisi : la liste entière n'admet que `liste`, un élément jamais.
    formats_admis_element: tuple[str, ...] = ()
    #: Format par défaut d'un élément de la source indexée, `None` si elle n'est pas indexable.
    format_defaut_element: str | None = None

    @property
    def origine_libelle(self) -> str:
        return libelle(libelles.ORIGINES_DONNEE, self.origine)


def _provenance_catalogue(chemin: str) -> str:
    """Provenance d'un chemin du catalogue — toujours connue (`_verifier_les_provenances`)."""
    trouvee = provenance(chemin)
    assert trouvee is not None
    return trouvee


def catalogue() -> list[SourceCatalogue]:
    """Sources proposables dans l'écran de configuration, dans l'ordre du catalogue.

    Les chemins indexés (`phases[1].titre`) ne sont pas énumérés — il y en a une infinité :
    la collection y figure une fois, marquée `indexable`, et l'écran demande le rang.
    """
    proposees: list[SourceCatalogue] = []
    for chemin, entree in CHAMPS.items():
        proposees.append(
            SourceCatalogue(
                chemin=chemin,
                libelle=entree.libelle,
                origine=entree.origine,
                provenance=_provenance_catalogue(chemin),
                format_defaut=entree.format_defaut,
                formats_admis=entree.formats_admis,
                liste=False,
                intervenant=source_intervenant(chemin),
                indexable=False,
            )
        )
    for racine, collection in COLLECTIONS.items():
        proposees.append(
            SourceCatalogue(
                chemin=racine,
                libelle=collection.libelle,
                origine=collection.origine,
                provenance=_provenance_catalogue(racine),
                format_defaut=FORMAT_BALISE_LISTE,
                formats_admis=(FORMAT_BALISE_LISTE,),
                liste=True,
                intervenant=source_intervenant(racine),
                indexable=True,
                # `phases[2]` : la ligne composée de l'élément, rendue en texte.
                formats_admis_element=(FORMAT_BALISE_TEXTE,),
                format_defaut_element=FORMAT_BALISE_TEXTE,
            )
        )
        for nom, entree in collection.champs.items():
            proposees.append(
                SourceCatalogue(
                    chemin=f"{racine}[].{nom}",
                    libelle=entree.libelle,
                    origine=entree.origine,
                    provenance=_provenance_catalogue(racine),
                    format_defaut=FORMAT_BALISE_LISTE,
                    formats_admis=(FORMAT_BALISE_LISTE,),
                    liste=True,
                    intervenant=source_intervenant(racine),
                    indexable=True,
                    formats_admis_element=entree.formats_admis,
                    format_defaut_element=entree.format_defaut,
                )
            )
    return proposees


def source_connue(source: str) -> bool:
    """La source désigne-t-elle un chemin du contexte ? (ADM-03)"""
    return _analyser(source) is not None


def source_intervenant(source: str) -> bool:
    """La source ne se remplit que sur un **document intervenant** (GEN-07)."""
    return provenance(source) == PROVENANCE_INTERVENANT


def source_avenant(source: str) -> bool:
    """La source ne se remplit que sur un **avenant** : elle lit son document d'origine."""
    return provenance(source) == PROVENANCE_AVENANT


def source_livrable(source: str) -> bool:
    """La source ne se remplit que sur un **document de livrable** (MET-20) : elle lit le
    livrable qu'il désigne."""
    return provenance(source) == PROVENANCE_LIVRABLE


def libelle_source(source: str) -> str | None:
    """Libellé lisible de la donnée que désigne la source, `None` si elle ne désigne rien."""
    analyse = _analyser(source)
    return None if analyse is None else analyse.libelle


def formats_admis(source: str) -> tuple[str, ...]:
    """Formats que cette source admet, vide si elle ne désigne rien."""
    analyse = _analyser(source)
    return () if analyse is None else analyse.formats_admis


# --------------------------------------------------------------------------------------
# API publique — résolution (GEN-02)
# --------------------------------------------------------------------------------------


#: Listes de l'analyse qui se corrigent aussi sans nouvelle analyse.
_LISTES_CORRIGEABLES: Final = frozenset(
    {natures.LISTE_PHASES, natures.LISTE_LIVRABLES, natures.LISTE_ELEMENTS_CLIENT}
)


#: Champs d'une phase que la correction ignore : son prix, et ses formes du budget
#: (`prix_jeh_budget`), reconnues à leur suffixe.
_PRIX_DE_PHASE: Final = frozenset({"prix_jeh", "prix_phase"})


def _se_corrige_sans_analyse(source: str) -> bool:
    """Vrai pour ce que la correction modifie dans les listes — le livrable désigné d'un PVFR
    (MET-20) compris —, sauf la liste des phases entière (la correction ne crée pas de phase)
    et le prix d'une phase (elle l'ignore)."""
    chemin = source.strip()
    champ = chemin.rsplit(".", 1)[-1].removesuffix("_budget")
    if chemin == natures.LISTE_PHASES or champ in _PRIX_DE_PHASE:
        return False
    return _racine(chemin) in _LISTES_CORRIGEABLES or source_livrable(chemin)


#: Le bloc de la synthèse d'une PC, d'une CE ou d'un BC : il se corrige dans l'onglet
#: « Contenu », pas dans la fenêtre de génération.
_SYNTHESE: Final = "synthese"


#: Le bouton qui mène là où une donnée manquante se corrige, et l'onglet de la carte qu'il
#: ouvre, d'après la phrase d'action : lu dans le message même, le bouton ne peut pas le
#: contredire. Une liste se corrige dans la fenêtre même (« Corriger ») : pas de bouton.
_DESTINATIONS: Final[Mapping[str, DestinationOut]] = MappingProxyType(
    {
        libelles.ACTIONS_ORIGINE_DONNEE[ORIGINE_DONNEE_PHASAGE]: _OUVRIR_ANALYSE,
        libelles.ACTION_SYNTHESE_CORRIGEABLE: DestinationOut(
            libelle="Corriger la synthèse", onglet="contenu"
        ),
        libelles.ACTIONS_ORIGINE_DONNEE[ORIGINE_DONNEE_RETRIBUTION]: DestinationOut(
            libelle="Régler les taux", onglet="intervenants"
        ),
    }
)


def _action(origine: str, source: str | None) -> str:
    """Où corriger une donnée manquante : la phrase de sa provenance, sauf pour ce qui se
    corrige aussi sans nouvelle analyse (`_se_corrige_sans_analyse`, la synthèse)."""
    if origine == ORIGINE_DONNEE_PHASAGE and source is not None:
        if _se_corrige_sans_analyse(source):
            return libelles.ACTION_LISTE_CORRIGEABLE
        if _racine(source.strip()) == _SYNTHESE:
            return libelles.ACTION_SYNTHESE_CORRIGEABLE
    return libelles.ACTIONS_ORIGINE_DONNEE[origine]


def _manquante(
    cle: str,
    source: str | None,
    libelle_donnee: str,
    origine: str,
    message: str | None = None,
    ou_corriger: DestinationOut | None = None,
) -> DonneeManquante:
    return DonneeManquante(
        cle=cle,
        source=source,
        libelle=libelle_donnee,
        origine=origine,
        message=message or _action(origine, source),
        ou_corriger=ou_corriger,
    )


def _resoudre_une(vue: _Vue, definition: DefinitionBalise) -> str | DonneeManquante:
    """Une balise : son texte de remplacement, ou ce qui manque et où le corriger."""
    cle = definition.cle
    source = (definition.source or "").strip()
    if not source:
        return _manquante(
            cle,
            None,
            f"Balise « {cle} »",
            ORIGINE_DONNEE_CONFIGURATION,
            "Cette balise n'a pas de source : indiquez, dans les balises, la donnée qu'elle "
            "doit afficher.",
        )

    analyse = _analyser(source)
    if analyse is None:
        return _manquante(
            cle,
            source,
            f"Balise « {cle} »",
            ORIGINE_DONNEE_CONFIGURATION,
            f"La source « {source} » ne désigne aucune donnée connue : corrigez-la dans les "
            "balises.",
        )

    format_ = definition.format if definition.format in analyse.formats_admis else None
    if format_ is None:
        return _manquante(
            cle,
            source,
            analyse.libelle,
            ORIGINE_DONNEE_CONFIGURATION,
            f"Le format choisi ne convient pas à « {analyse.libelle} » : corrigez-le dans les "
            "balises.",
        )

    valeur = analyse.lire(vue)
    if isinstance(valeur, _Absence):
        return _manquante(
            cle, source, analyse.libelle, valeur.origine, valeur.message, valeur.ou_corriger
        )

    rendu = None if valeur is None else _RENDUS[format_](valeur)
    if rendu is None:
        # Absence simple : l'origine de l'entrée dit déjà où corriger. Une **indisponibilité**
        # de source externe, elle, remonte en `_Absence` depuis l'extracteur qui lit en direct
        # (`_contact`, `_entreprise`, les officiers) : c'est le seul endroit qui la connaisse.
        # La généraliser ici ferait dire « HubSpot n'a pas répondu » d'un montant simplement
        # non renseigné, que le JSON d'étude porte de toute façon en base (NFR-06).
        return _manquante(cle, source, analyse.libelle, analyse.origine)
    return neutraliser_balises(rendu)


def resoudre(
    contexte: ContexteEtude,
    balises: Iterable[DefinitionBalise],
    *,
    generation: ContexteGeneration,
    intervenant: ContexteIntervenant | None = None,
    avenant: ContexteAvenant | None = None,
    portail: ProprietesPortail | None = None,
    cles_template: Sequence[str] | None = None,
    livrable: ContexteLivrable | None = None,
    contacts_etic: ContactsEtic | None = None,
) -> Resolution:
    """Résout toutes les balises d'un type de document (GEN-02).

    `generation` : ce que la génération a lu en base pour les balises — paramètres (ADM-04) et
    dernier avenant signé (§15.14). Toujours passé : ce module ne connaît le défaut d'aucun
    paramètre.

    **Pure** : pas de session, pas d'appel réseau, pas d'horloge. Le contexte d'étude
    (GEN-01), pour un document intervenant le contexte intervenant (GEN-07), les propriétés
    du portail que les balises désignent (`proprietes_requises`) et les contacts ETIC qu'elles
    emploient (`contacts_etic_requis`, GEN-19) sont lus avant l'appel ; ce qui sort ne dépend
    que d'eux.

    `cles_template` — les clés relevées dans le template **retenu** pour l'étude
    (`types_document.template_pour`), données des conditions `is` comprises : une clé que le
    référentiel ne définit pas est une **donnée manquante** de plus, et non un `{{…}}` laissé
    dans un document contractuel.

    **Seules les balises que porte ce template sont exigées.** Les balises d'un type valent pour
    tous ses templates, un par type de contrat (§15.19) : `etude.reference_cc`, déclarée sur le
    PVF pour son template BC, n'a pas à refuser le PVF d'une étude CE, dont le template ne la
    porte pas — au même titre qu'une balise portée seulement par un bloc retiré (GEN-14). Les
    autres balises déclarées sont résolues quand même : une valeur trouvée sert encore la forme
    canonique, que le remplacement porte jusqu'aux notes du présentateur d'un Slides
    (`generation.ecriture._remplacements`) ; une donnée manquante n'y refuse rien. Omis
    (`None`), tout le référentiel est exigé.

    Le résultat ne porte **aucune valeur de repli** : une balise est résolue ou manquante.
    C'est ce qui rend GEN-04 exécutable — `complete` est le feu vert de la génération.
    """
    vue = _Vue(
        contexte=contexte,
        intervenant=intervenant,
        avenant=avenant,
        portail=portail or ProprietesPortail(),
        livrable=livrable,
        contacts_etic=contacts_etic or ContactsEtic(),
        generation=generation,
    )
    valeurs: dict[str, str] = {}
    manquantes: list[DonneeManquante] = []
    photos: dict[str, str] = {}
    photos_absentes: list[DonneeManquante] = []
    definies: set[str] = set()
    exigees = None if cles_template is None else frozenset(cles_template)

    for definition in balises:
        definies.add(definition.cle)
        resultat = _resoudre_une(vue, definition)
        if not isinstance(resultat, DonneeManquante):
            if est_source_photo(definition.source):
                photos[definition.cle] = resultat
            else:
                valeurs[definition.cle] = resultat
        elif exigees is not None and definition.cle not in exigees:
            continue
        elif _sans_photo(vue, resultat):
            photos_absentes.append(resultat)
        else:
            manquantes.append(resultat)

    for cle in cles_template or ():
        if cle in definies:
            continue
        definies.add(cle)
        manquantes.append(
            _manquante(
                cle,
                None,
                f"Balise « {cle} »",
                ORIGINE_DONNEE_CONFIGURATION,
                f"Le template porte la balise « {cle} », que ce type de document n'emploie "
                "pas : ajoutez-la à ses balises, ou retirez-la du template.",
            )
        )

    return Resolution(
        valeurs=valeurs,
        manquantes=tuple(manquantes),
        vue=vue,
        photos=photos,
        photos_absentes=tuple(photos_absentes),
    )


# --------------------------------------------------------------------------------------
# Balises d'élément (GEN-09) — le contrat de l'exécuteur des rendus
# --------------------------------------------------------------------------------------
#
# Un rendu reproduit un modèle (ligne de tableau, diapositive, carte) pour chaque élément d'une
# liste ; le modèle porte des balises d'élément, `{{phase.titre}}`. Grammaire :
# `<élément>.<champ>`, l'élément étant le singulier d'une liste (`LISTES_PAR_ELEMENT`), le champ
# l'un de ceux qu'elle déclare (`COLLECTIONS[liste].champs`) — les mêmes que sert la source
# indexée `phases[2].titre`, et dont le livrable désigné d'un PVFR (`livrable.<champ>`) reprend
# les extracteurs.
#
# **Le sens d'une balise d'élément dépend de sa place.** Dans le modèle d'un rendu, c'est le
# champ de l'élément courant ; ailleurs, c'est une clé ordinaire, cherchée dans le référentiel
# comme toute autre. `{{intervenant.nom}}` désigne donc, dans la ligne modèle d'un tableau des
# intervenants, chaque intervenant de l'étude tour à tour, et dans le corps d'un récapitulatif
# de mission, la balise du référentiel — qui y lit, d'ordinaire, l'intervenant du document.
# C'est l'exécuteur des rendus qui sait où il se trouve ; ce module ne fait que résoudre.
#
# Un champ d'élément est rendu dans le **format par défaut** de son entrée du catalogue
# (`prix_phase` en montant, `date_debut` en date), et son texte est exactement celui de la
# source indexée équivalente : un élément sans valeur requise est la même donnée manquante
# (GEN-04), au même libellé (« Phase - titre n° 2 ») et avec la même phrase d'action.
#
# Les index sont **à partir de 0**, comme toute séquence Python ; le rang affiché dans une
# donnée manquante, lui, commence à 1.

#: Liste que compose chaque élément : `phase` → `phases`. Dérivée du catalogue, donc sans
#: seconde déclaration à tenir à jour.
LISTES_PAR_ELEMENT: Final[Mapping[str, str]] = MappingProxyType(
    {
        collection.element: racine
        for racine, collection in COLLECTIONS.items()
        if collection.element is not None
    }
)

#: `phase.titre` : un élément et un champ, en minuscules, sans espaces.
_MOTIF_BALISE_ELEMENT: Final[re.Pattern[str]] = re.compile(
    r"\A(?P<element>[a-z][a-z0-9_]*)\.(?P<champ>[a-z][a-z0-9_]*)\Z"
)


@dataclass(frozen=True, slots=True)
class _DefinitionElement:
    """Une balise d'élément vue comme une définition du référentiel (`DefinitionBalise`)."""

    cle: str
    source: str
    format: str


def _decouper_balise_element(cle: str) -> tuple[str, str] | None:
    """`phase.couleur` → `("phases", "couleur")` : la forme `<élément>.<champ>` d'un élément
    connu, **champ non vérifié** ; `None` sinon."""
    trouve = _MOTIF_BALISE_ELEMENT.match(cle.strip())
    if trouve is None:
        return None
    liste = LISTES_PAR_ELEMENT.get(trouve["element"])
    return None if liste is None else (liste, trouve["champ"])


def analyser_balise_element(cle: str) -> tuple[str, str] | None:
    """`phase.titre` → `("phases", "titre")` ; `None` si la clé n'est pas une balise d'élément.

    Une clé dont l'élément ou le champ n'est pas au catalogue n'en est pas une : `phase.couleur`
    reste une clé ordinaire, que le référentiel connaît ou que la résolution signale.
    """
    decoupee = _decouper_balise_element(cle)
    if decoupee is None or decoupee[1] not in COLLECTIONS[decoupee[0]].champs:
        return None
    return decoupee


def liste_nommee(cle: str) -> str | None:
    """La liste dont la clé nomme l'élément (`phase.couleur` → `"phases"`), que son champ soit
    au catalogue ou non ; `None` si la clé n'a pas la forme d'une balise d'élément.

    Ce qu'un contrôle de template demande pour **nommer** un champ inconnu dans le modèle d'un
    rendu, là où `analyser_balise_element` le tient pour une clé ordinaire.
    """
    decoupee = _decouper_balise_element(cle)
    return None if decoupee is None else decoupee[0]


def _collection_element(nom_liste: str) -> _Collection:
    """La collection d'une liste que composent les rendus — `KeyError` sinon : un nom de liste
    vient du catalogue des rendus, pas d'une saisie, et un nom inconnu est une faute du code."""
    collection = COLLECTIONS.get(nom_liste)
    if collection is None or collection.element is None:
        raise KeyError(f"« {nom_liste} » n'est pas une liste que composent les rendus.")
    return collection


def champs_element(nom_liste: str) -> frozenset[str]:
    """Champs qu'une balise d'élément de cette liste peut nommer."""
    return frozenset(_collection_element(nom_liste).champs)


def champs_liste_element(nom_liste: str) -> frozenset[str]:
    """Champs d'un élément qui sont eux-mêmes une liste (`phase.livrables`) : ceux qu'une
    condition de liste interroge pour chaque élément (`{{#if phase.livrables count 1}}`)."""
    return frozenset(
        nom
        for nom, entree in _collection_element(nom_liste).champs.items()
        if entree.format_defaut == FORMAT_BALISE_LISTE
    )


def nombre_dans_element(nom_liste: str, index: int, champ: str, vue: _Vue) -> int | DonneeManquante:
    """Nombre d'éléments du champ liste `champ` de l'élément `index` (à partir de 0) — `0`
    pour une liste vide voulue (`_AUCUN_LIVRABLE`) —, ou pourquoi il ne se lit pas.

    `KeyError` pour un champ qui n'est pas une liste de cet élément (`champs_liste_element`),
    `IndexError` hors de `[0, elements(…))` : des fautes du code, comme pour `texte_element`.
    """
    collection = _collection_element(nom_liste)
    if champ not in champs_liste_element(nom_liste):
        raise KeyError(f"« {champ} » n'est pas une liste des éléments de « {nom_liste} ».")
    nombre = elements(nom_liste, vue)
    if isinstance(nombre, DonneeManquante):
        return nombre
    if not 0 <= index < nombre:
        raise IndexError(f"« {nom_liste} » n'a pas d'élément d'index {index} ({nombre}).")
    entree = collection.champs[champ]
    valeur = entree.extraire(collection.extraire(vue)[index])
    if isinstance(valeur, _Absence):
        return _manquante(
            f"{collection.element}.{champ}",
            f"{nom_liste}[{index + 1}].{champ}",
            entree.libelle,
            valeur.origine,
            valeur.message,
            valeur.ou_corriger,
        )
    return len(valeur) if isinstance(valeur, list) else 0


def manquante_liste_vide(nom_liste: str) -> DonneeManquante:
    """Ce que dit une liste vide qu'aucun bloc conditionnel n'encadre (GEN-04, GEN-14) — la
    donnée manquante de la source `phases` sur une étude sans phase, mot pour mot."""
    collection = _collection_element(nom_liste)
    return _manquante(nom_liste, nom_liste, collection.libelle, collection.origine)


def elements(nom_liste: str, vue: _Vue) -> int | DonneeManquante:
    """Nombre d'éléments de la liste, `0` si elle est vide, ou pourquoi elle est illisible.

    Vide n'est pas illisible : une liste vide est facultative sous un bloc conditionnel
    (GEN-14), et c'est l'exécuteur qui sait si elle l'est (`manquante_liste_vide` sinon). Une
    liste illisible — HubSpot indisponible, liste d'intervenant hors d'un document intervenant —
    est toujours manquante.
    """
    collection = _collection_element(nom_liste)
    valeurs = collection.extraire(vue)
    if isinstance(valeurs, _Absence):
        return _manquante(
            nom_liste,
            nom_liste,
            collection.libelle,
            valeurs.origine,
            valeurs.message,
            valeurs.ou_corriger,
        )
    return len(valeurs)


def texte_element(nom_liste: str, index: int, champ: str, vue: _Vue) -> str | DonneeManquante:
    """Texte final d'un champ de l'élément `index` (à partir de 0), ou la donnée manquante.

    Résolu comme la source indexée `<liste>[index + 1].<champ>` dans le format par défaut du
    champ : mêmes textes, mêmes manques. La donnée manquante porte la balise d'élément pour clé
    (`phase.titre`). Un champ que la liste ne déclare pas lève `KeyError`, un index hors de
    `[0, elements(…))` `IndexError` : l'appelant énumère d'abord, et ce sont des fautes du code,
    pas des données à corriger.
    """
    collection = _collection_element(nom_liste)
    entree = collection.champs.get(champ)
    if entree is None:
        raise KeyError(f"La liste « {nom_liste} » n'a pas de champ « {champ} ».")
    nombre = elements(nom_liste, vue)
    if isinstance(nombre, DonneeManquante):
        return nombre
    if not 0 <= index < nombre:
        raise IndexError(f"« {nom_liste} » n'a pas d'élément d'index {index} ({nombre}).")
    definition = _DefinitionElement(
        cle=f"{collection.element}.{champ}",
        source=f"{nom_liste}[{index + 1}].{champ}",
        format=entree.format_defaut,
    )
    resultat = _resoudre_une(vue, definition)
    if isinstance(resultat, DonneeManquante):
        concerne = ElementConcerne(entree.libelle, index, _designation(collection, index, vue))
        return dataclasses.replace(resultat, element=concerne)
    return resultat


#: Champs qui nomment un élément, selon sa liste : le premier que la liste déclare.
_CHAMPS_DE_NOM: Final[tuple[str, ...]] = ("nom_complet", "titre", "nom")


def _designation(collection: _Collection, index: int, vue: _Vue) -> str:
    """« Code source » entre guillemets, ou « n° 2 » pour un élément sans nom."""
    champ = next((collection.champs[c] for c in _CHAMPS_DE_NOM if c in collection.champs), None)
    valeurs = collection.extraire(vue)
    if champ is not None and not isinstance(valeurs, _Absence):
        nom = champ.extraire(valeurs[index])
        if isinstance(nom, str) and nom.strip():
            return f"« {nom.strip()} »"
    return f"n°{INSECABLE}{index + 1}"


def regrouper_manquantes(manquantes: Iterable[DonneeManquante]) -> list[DonneeManquante]:
    """Les données manquantes telles qu'elles s'affichent : le même champ qui manque à plusieurs
    éléments d'une liste n'y fait qu'**une** entrée, qui les nomme tous et dit ce que le champ
    attend (`libelles.EXPLICATIONS_ELEMENT`). Les autres données, et l'ordre, sont inchangés.

    Deux éléments dont la phrase d'action diffère restent séparés : ils ne se corrigent pas au
    même endroit.
    """
    groupes: dict[tuple[Any, ...], list[DonneeManquante]] = {}
    for rang, manquante in enumerate(manquantes):
        cle = (
            (rang,)
            if manquante.element is None
            else (manquante.cle, manquante.origine, manquante.message)
        )
        groupes.setdefault(cle, []).append(manquante)
    return [_entree_du_groupe(groupe) for groupe in groupes.values()]


def _entree_du_groupe(groupe: Sequence[DonneeManquante]) -> DonneeManquante:
    premiere = groupe[0]
    if premiere.element is None:
        return premiere
    concernes = sorted((m.element for m in groupe if m.element is not None), key=lambda e: e.index)
    noms = ", ".join(element.designation for element in concernes)
    phrases = (
        libelles.EXPLICATIONS_ELEMENT.get(premiere.cle),
        f"Manque pour : {noms}.",
        premiere.message,
    )
    return dataclasses.replace(
        premiere,
        libelle=premiere.element.champ,
        message=" ".join(phrase for phrase in phrases if phrase),
        # Lue dans la phrase d'action générique, que le message du groupe ne porte plus seule.
        ou_corriger=premiere.destination,
    )


@dataclass(frozen=True, slots=True)
class ElementsResolus:
    """Les éléments des listes d'une génération, tels que l'exécuteur des rendus les lit.

    Implémente le protocole `FournisseurElements` des rendus : `nombre(liste)`,
    `texte(liste, index, champ)` et `nombre_champ(liste, index, champ)` (le nombre d'éléments
    d'un champ liste, `phase.livrables`), qui lèvent `ElementManquantError` au lieu de rendre une
    `DonneeManquante`. Construit par `Resolution.fournisseur()` sur la vue de la résolution :
    les éléments sont lus dans le contexte déjà agrégé, sans appel réseau.
    """

    vue: _Vue

    def nombre(self, liste: str) -> int:
        resultat = elements(liste, self.vue)
        if isinstance(resultat, DonneeManquante):
            raise ElementManquantError(resultat)
        return resultat

    def texte(self, liste: str, index: int, champ: str) -> str:
        resultat = texte_element(liste, index, champ, self.vue)
        if isinstance(resultat, DonneeManquante):
            raise ElementManquantError(resultat)
        return resultat

    def nombre_champ(self, liste: str, index: int, champ: str) -> int:
        resultat = nombre_dans_element(liste, index, champ, self.vue)
        if isinstance(resultat, DonneeManquante):
            raise ElementManquantError(resultat)
        return resultat

    def liste_vide(self, liste: str) -> None:
        raise ElementManquantError(manquante_liste_vide(liste))

    @property
    def tolerant(self) -> bool:
        return False

    def optionnel(self, liste: str, index: int) -> bool:
        """Une phase optionnelle (GEN-16) ; aucun élément d'une autre liste ne l'est. Lu dans
        la même vue que `texte`, après `nombre`."""
        if liste != "phases":
            return False
        return bool(self.vue.payload.phases[index].optionnelle)


@dataclass(frozen=True, slots=True)
class ElementsTolerants(ElementsResolus):
    """Les éléments d'une génération **forcée** : ce qui manque est relevé au lieu de refuser.

    - `texte` rend la balise d'élément elle-même (`{{phase.titre}}`) : elle reste en clair. Une
      condition `is` par élément sur ce champ se décide donc sur la balise (fausse, en
      pratique) au lieu d'être indécidable ; la donnée n'en est pas moins relevée ;
    - `nombre` rend `0` pour une liste illisible ; la composition tolérante laisse alors le
      modèle (ligne, diapositive, carte) tel quel, comme pour une liste obligatoire vide
      (`liste_vide`, relevée elle aussi) ;
    - `nombre_champ` lève toujours : il ne sert qu'aux conditions, et la décision tolérante
      garde le bloc d'une condition qui ne se décide pas.

    `manquantes` : ce qui a été relevé, sans doublon, dans l'ordre de la composition.
    """

    manquantes: dict[tuple[str, str | None], DonneeManquante] = field(default_factory=dict)

    def _relever(self, manquante: DonneeManquante) -> None:
        self.manquantes.setdefault((manquante.cle, manquante.source), manquante)

    def nombre(self, liste: str) -> int:
        resultat = elements(liste, self.vue)
        if isinstance(resultat, DonneeManquante):
            self._relever(resultat)
            return 0
        return resultat

    def texte(self, liste: str, index: int, champ: str) -> str:
        resultat = texte_element(liste, index, champ, self.vue)
        if isinstance(resultat, DonneeManquante):
            self._relever(resultat)
            return marqueur(resultat.cle)
        return resultat

    def nombre_champ(self, liste: str, index: int, champ: str) -> int:
        resultat = nombre_dans_element(liste, index, champ, self.vue)
        if isinstance(resultat, DonneeManquante):
            self._relever(resultat)
            raise ElementManquantError(resultat)
        return resultat

    def liste_vide(self, liste: str) -> None:
        self._relever(manquante_liste_vide(liste))

    @property
    def tolerant(self) -> bool:
        return True


def _verifier_les_elements() -> None:
    """Garde-fou d'import : deux listes ne partagent pas un nom d'élément, et aucun élément ne
    porte le nom d'une liste (`phases.titre` serait lu tantôt comme l'un, tantôt comme l'autre).
    """
    noms = [c.element for c in COLLECTIONS.values() if c.element is not None]
    if len(noms) != len(set(noms)) or set(noms) & set(COLLECTIONS):
        raise RuntimeError(  # pragma: no cover - garde-fou d'import
            f"Catalogue des balises : noms d'élément en double ou ambigus : {sorted(noms)}."
        )


_verifier_les_elements()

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

Les quatre formats du cahier, et rien d'autre : `texte`, `montant`, `date`, `liste`. Chaque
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
premier enverrait une convention au mauvais destinataire.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, Final, Protocol

from app.core import libelles
from app.core.constants import (
    FORMAT_BALISE_DATE,
    FORMAT_BALISE_LISTE,
    FORMAT_BALISE_MONTANT,
    FORMAT_BALISE_TEXTE,
    MOTIF_NOM_PROPRIETE_HUBSPOT,
    OBJETS_HUBSPOT_PAR_PROVENANCE,
    ORIGINE_DONNEE_ANNUAIRE,
    ORIGINE_DONNEE_CONFIGURATION,
    ORIGINE_DONNEE_HUBSPOT,
    ORIGINE_DONNEE_PHASAGE,
    ORIGINE_DONNEE_RETRIBUTION,
    PROVENANCE_ANNUAIRE,
    PROVENANCE_AVENANT,
    PROVENANCE_CLIENT,
    PROVENANCE_ENTREPRISE,
    PROVENANCE_ETUDE,
    PROVENANCE_INTERVENANT,
    PROVENANCE_PAYEUR,
    PROVENANCE_PHASAGE,
    PROVENANCE_SIGNATAIRE,
    PROVENANCE_TRANSACTION,
)
from app.core.libelles import libelle
from app.core.typographie import INSECABLE, montant_francais, nombre_francais
from app.integrations.base import SERVICE_ANNUAIRE, SERVICE_HUBSPOT
from app.schemas.contexte import ContexteEtude, ContexteIntervenant
from app.services import roles_hubspot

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

    @property
    def origine_libelle(self) -> str:
        """Provenance telle qu'elle s'affiche."""
        return libelle(libelles.ORIGINES_DONNEE, self.origine)


@dataclass(frozen=True, slots=True)
class Resolution:
    """Ce que la génération reçoit : les remplacements faits, et ce qui manque.

    Les deux ensembles sont disjoints : une balise est résolue ou manquante, jamais
    remplacée par une valeur de repli. `complete` est le feu vert de GEN-04.
    """

    valeurs: dict[str, str] = field(default_factory=dict)
    manquantes: tuple[DonneeManquante, ...] = ()

    @property
    def complete(self) -> bool:
        """Aucune donnée manquante : la génération peut produire le document."""
        return not self.manquantes

    def remplacements(self) -> dict[str, str]:
        """Remplacements prêts pour l'API Google : `{{cle}}` → texte."""
        return {marqueur(cle): valeur for cle, valeur in self.valeurs.items()}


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


_HUBSPOT_INDISPONIBLE: Final[str] = (
    "HubSpot n'a pas répondu : réessayez dans un instant, puis relancez la génération."
)
_ANNUAIRE_INDISPONIBLE: Final[str] = (
    "L'annuaire ETIC n'a pas répondu : réessayez dans un instant, puis relancez la génération."
)

#: Phrase d'action par provenance — « où corriger », en une phrase que l'utilisateur peut
#: suivre sans connaître le fonctionnement interne.
_MESSAGE_PAR_ORIGINE: Final[dict[str, str]] = {
    ORIGINE_DONNEE_HUBSPOT: (
        "Renseignez cette donnée dans HubSpot, puis rafraîchissez la synchronisation."
    ),
    ORIGINE_DONNEE_PHASAGE: (
        "Cette donnée vient du phasage technique : déposez-le, ou appliquez une analyse "
        "qui la renseigne."
    ),
    # Le taux se règle dans une seule fenêtre, celle de la carte (GEN-08) : la phrase est lue
    # aussi dans l'admin, qui n'en a pas — elle nomme donc la carte, et l'édition du JSON
    # d'étude (MET-17) que l'admin garde.
    ORIGINE_DONNEE_RETRIBUTION: (
        "Le taux de rétribution n'est pas fixé : réglez-le avec le bouton « Rétribution » de la "
        "section « Gestion intervenants » de la carte HubSpot (ou dans le JSON d'étude depuis "
        "l'admin), puis relancez la génération."
    ),
    ORIGINE_DONNEE_ANNUAIRE: (
        "Ce poste n'est pas pourvu dans l'annuaire ETIC : complétez-le, puis relancez la "
        "génération."
    ),
    ORIGINE_DONNEE_CONFIGURATION: (
        "Complétez la configuration des balises de ce type de document, puis relancez la "
        "génération."
    ),
}


# --------------------------------------------------------------------------------------
# Formats de rendu
# --------------------------------------------------------------------------------------

#: Mois en toutes lettres — un document contractuel écrit « 15 décembre 2026 ».
_MOIS: Final[tuple[str, ...]] = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)

#: Formats de date acceptés en entrée d'une propriété HubSpot **texte** (`date_of_birth` en
#: est une sur ce portail) : l'ISO du JSON d'étude et la forme française saisie à la main.
_FORMATS_DATE_LUS: Final[tuple[str, ...]] = ("%Y-%m-%d", "%d/%m/%Y")

#: Nombre minimal de chiffres d'un horodatage HubSpot en millisecondes (10¹⁰ ms : avril 1970).
_CHIFFRES_MIN_MILLISECONDES: Final[int] = 11


def _rendre_texte(valeur: Any) -> str | None:
    """Rend une valeur en texte brut, sans jamais laisser passer une forme technique.

    `None` rend `None`, pas `"None"` : c'est ce qui fait qu'une description de phase absente
    devient une donnée manquante au lieu d'imprimer le mot dans une convention.
    """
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
    """Montant en euros lisible : `1 800,00 €`. Une valeur non numérique est manquante.

    La forme vient de `core/typographie.py`, partagée avec les écrans d'incohérence : le prix
    d'une phase s'écrit pareil dans la convention qui l'engage et dans l'écran qui la compare
    à HubSpot. Une propriété numérique du portail arrive en **chaîne** (`"1800.5"`) : elle est
    lue comme un nombre, et toute autre chaîne reste manquante.
    """
    if isinstance(valeur, bool):  # pragma: no cover - aucun montant n'est booléen
        return None
    if isinstance(valeur, str):
        try:
            valeur = float(valeur.strip())
        except ValueError:
            return None
    if isinstance(valeur, (int, float)) and math.isfinite(valeur):
        return montant_francais(valeur)
    return None


def _rendre_date(valeur: Any) -> str | None:
    """Date en français : `15 décembre 2026`, `1er septembre 2026` au premier du mois.

    Accepte une date du JSON d'étude et, pour une propriété HubSpot texte, les formes
    `AAAA-MM-JJ` et `JJ/MM/AAAA`. Toute autre saisie est **manquante** plutôt que recopiée :
    une date illisible imprimée telle quelle dans une convention est un défaut contractuel.
    """
    jour = _convertir_en_date(valeur)
    if jour is None:
        return None
    quantieme = "1er" if jour.day == 1 else str(jour.day)
    return f"{quantieme} {_MOIS[jour.month - 1]} {jour.year}"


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
    """
    if not isinstance(valeurs, list) or not valeurs:
        return None
    if any(not ligne for ligne in valeurs):
        return None
    return "\n".join(valeurs)


_RENDUS: Final[dict[str, Callable[[Any], str | None]]] = {
    FORMAT_BALISE_TEXTE: _rendre_texte,
    FORMAT_BALISE_MONTANT: _rendre_montant,
    FORMAT_BALISE_DATE: _rendre_date,
    FORMAT_BALISE_LISTE: _rendre_liste,
}


def _pourcentage(fraction: float | None) -> str | None:
    """`0.55` → `55 %`. Un taux est une fraction en base, un pourcentage sur un document."""
    if fraction is None:
        return None
    return f"{round(fraction * 100)}{INSECABLE}%"


# --------------------------------------------------------------------------------------
# Le catalogue des sources
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ContexteAvenant:
    """Ce qu'un **avenant** lit de son document d'origine (§5.3, §15.14) : son rang et ce qui
    désigne le document complété. Construit par la génération, depuis la base.
    """

    #: Rang de l'avenant parmi ceux du même document d'origine : 1 pour AV1.
    numero: int
    code_origine: str
    type_origine: str
    fichier_origine: str
    #: `documents.signe_le` du document d'origine (§15.16).
    date_origine: date | None


@dataclass(frozen=True, slots=True)
class ProprietesPortail:
    """Propriétés du portail HubSpot que les balises désignent (`hubspot.<provenance>.<nom>`),
    lues **sous leur nom du portail**, à la génération seulement (§15.15).

    Hors de `ContexteEtude`, qu'une route de l'admin sert : ces valeurs sont celles que l'admin a
    choisi d'imprimer — l'adresse d'un intervenant, une propriété sensible — et n'ont rien à faire
    dans une réponse de consultation (NFR-05, MET-18). Construites par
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


@dataclass(frozen=True, slots=True)
class _Vue:
    """Ce dans quoi un chemin est résolu : le contexte d'étude et, s'il y a lieu, l'intervenant,
    le document d'origine d'un avenant et les propriétés du portail lues pour les balises."""

    contexte: ContexteEtude
    intervenant: ContexteIntervenant | None = None
    avenant: ContexteAvenant | None = None
    portail: ProprietesPortail = field(default_factory=ProprietesPortail)

    @property
    def payload(self) -> Any:
        """JSON d'étude validé, ou `None` si l'étude n'en a pas encore."""
        return None if self.contexte.json_etude is None else self.contexte.json_etude.payload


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
    """Une liste du catalogue : rendue entière, par élément, ou projetée champ par champ."""

    libelle: str
    origine: str
    extraire: Callable[[_Vue], Any]
    ligne: Callable[[Any], str | None]
    champs: dict[str, _Champ]


def _sans_vide(*morceaux: Any) -> str | None:
    """Assemble des morceaux non vides séparés d'une espace, ou `None` s'il n'en reste rien."""
    textes = [str(morceau).strip() for morceau in morceaux if morceau is not None]
    assemble = " ".join(texte for texte in textes if texte)
    return assemble or None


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
    # Le libellé que HubSpot affiche (« Signataire »), pas le mot de l'interface : c'est lui
    # que l'utilisateur cherche dans la liste des associations.
    role_libelle = roles_hubspot.libelle_hubspot(role)
    trouves = [contact for contact in vue.contexte.contacts if contact.role_metier == role]
    if not trouves:
        return _Absence(
            ORIGINE_DONNEE_HUBSPOT,
            f"Aucun contact associé à la transaction ne porte le libellé "
            f"« {role_libelle} » : associez-le dans HubSpot.",
        )
    if len(trouves) > 1:
        return _Absence(
            ORIGINE_DONNEE_HUBSPOT,
            f"Plusieurs contacts associés à la transaction portent le libellé "
            f"« {role_libelle} » : n'en gardez qu'un dans HubSpot.",
        )
    return trouves[0]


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
        return _sans_vide(contact.proprietes.get("firstname"), contact.proprietes.get("lastname"))

    return extraire


def _champs_contact(role: str) -> dict[str, _Champ]:
    """Les champs d'un contact destinataire — ceux que le socle lit déjà (NFR-05)."""
    role_libelle = libelle(libelles.ROLES_METIER, role)
    formes = {
        "prenom": ("Prénom", _propriete_contact(role, "firstname")),
        "nom": ("Nom", _propriete_contact(role, "lastname")),
        "nom_complet": ("Prénom et nom", _nom_complet_contact(role)),
        "email": ("E-mail", _propriete_contact(role, "email")),
        "telephone": ("Téléphone", _propriete_contact(role, "phone")),
        "fonction": ("Fonction", _propriete_contact(role, "jobtitle")),
    }
    return {
        f"{role}.{nom}": _Champ(
            libelle=f"{role_libelle} — {intitule.lower()}",
            origine=ORIGINE_DONNEE_HUBSPOT,
            extraire=extraire,
        )
        for nom, (intitule, extraire) in formes.items()
    }


# --- Officiers de l'annuaire -----------------------------------------------------------


def _champs_officier(siege: str, intitule: str) -> dict[str, _Champ]:
    def officier(vue: _Vue) -> Any:
        if SERVICE_ANNUAIRE in vue.contexte.sources_indisponibles:
            return _Absence(ORIGINE_DONNEE_ANNUAIRE, _ANNUAIRE_INDISPONIBLE)
        return getattr(vue.contexte.officiers, siege)

    def champ(lecture: Callable[[Any], Any]) -> Callable[[_Vue], Any]:
        def extraire(vue: _Vue) -> Any:
            trouve = officier(vue)
            if isinstance(trouve, _Absence) or trouve is None:
                return trouve
            return lecture(trouve)

        return extraire

    formes = {
        "prenom": ("Prénom", lambda personne: personne.prenom),
        "nom": ("Nom", lambda personne: personne.nom),
        "nom_complet": (
            "Prénom et nom",
            lambda personne: personne.nom_affiche or _sans_vide(personne.prenom, personne.nom),
        ),
        "poste": ("Intitulé du poste", lambda p: None if p.poste is None else p.poste.libelle),
    }
    return {
        f"{siege}.{nom}": _Champ(
            libelle=f"{intitule} — {libelle_champ.lower()}",
            origine=ORIGINE_DONNEE_ANNUAIRE,
            extraire=champ(lecture),
        )
        for nom, (libelle_champ, lecture) in formes.items()
    }


# --- Blocs du JSON d'étude -------------------------------------------------------------


def _bloc(nom_bloc: str, champ: str) -> Callable[[_Vue], Any]:
    def extraire(vue: _Vue) -> Any:
        payload = vue.payload
        return None if payload is None else getattr(getattr(payload, nom_bloc), champ)

    return extraire


def _non_nul(valeur: Any) -> Any:
    """Un chiffre du phasage à `0` est **non renseigné**, pas une valeur à imprimer (GEN-04).

    Le schéma du JSON d'étude pose `0` par défaut sur les prix et les totaux : une étude sans
    phase porte `prix_total = 0`, et une phase posée sans prix du JEH porte `prix_jeh = 0`. Les
    deux sont indiscernables d'un zéro voulu, et « pour un montant de 0,00 € » dans une
    convention est un défaut contractuel. Une phase
    réellement gratuite n'existe pas dans une convention d'ETIC — le JEH est toujours facturé —
    et se refuserait au pire avec un message qui renvoie au phasage, où elle se corrige.
    """
    return None if valeur == 0 and not isinstance(valeur, bool) else valeur


def _bloc_non_nul(nom_bloc: str, champ: str) -> Callable[[_Vue], Any]:
    lire = _bloc(nom_bloc, champ)
    return lambda vue: _non_nul(lire(vue))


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


def _montant_champ(libelle_champ: str, origine: str, extraire: Callable[[_Vue], Any]) -> _Champ:
    return _Champ(
        libelle=libelle_champ,
        origine=origine,
        extraire=extraire,
        format_defaut=FORMAT_BALISE_MONTANT,
        formats_admis=(FORMAT_BALISE_MONTANT,),
    )


def _date_champ(libelle_champ: str, origine: str, extraire: Callable[[_Vue], Any]) -> _Champ:
    return _Champ(
        libelle=libelle_champ,
        origine=origine,
        extraire=extraire,
        format_defaut=FORMAT_BALISE_DATE,
        formats_admis=(FORMAT_BALISE_DATE,),
    )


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
        "Montant de la transaction", ORIGINE_DONNEE_HUBSPOT, _bloc("transaction", "montant")
    ),
    "transaction.total_signe_sans_frais": _montant_champ(
        "Total signé sans frais",
        ORIGINE_DONNEE_HUBSPOT,
        _bloc("transaction", "total_signe_sans_frais"),
    ),
    "transaction.montant_frais_gestion": _montant_champ(
        "Frais de gestion", ORIGINE_DONNEE_HUBSPOT, _bloc("transaction", "montant_frais_gestion")
    ),
    "transaction.montant_eco_participation": _montant_champ(
        "Éco-participation",
        ORIGINE_DONNEE_HUBSPOT,
        _bloc("transaction", "montant_eco_participation"),
    ),
    "dates.signature": _date_champ(
        "Date de signature", ORIGINE_DONNEE_HUBSPOT, _bloc("dates", "signature")
    ),
    "dates.fin_etude": _date_champ(
        "Date de fin d'étude", ORIGINE_DONNEE_HUBSPOT, _bloc("dates", "fin_etude")
    ),
    "synthese.description": _Champ(
        "Description de l'étude", ORIGINE_DONNEE_PHASAGE, _bloc("synthese", "description")
    ),
    "synthese.objectifs": _Champ(
        "Objectifs de l'étude", ORIGINE_DONNEE_PHASAGE, _bloc("synthese", "objectifs")
    ),
    "synthese.limites": _Champ(
        "Limites de l'étude", ORIGINE_DONNEE_PHASAGE, _bloc("synthese", "limites")
    ),
    "totaux.prix_total": _montant_champ(
        "Prix total des phases", ORIGINE_DONNEE_PHASAGE, _bloc_non_nul("totaux", "prix_total")
    ),
    "totaux.nb_jeh_total": _Champ(
        "Nombre total de JEH", ORIGINE_DONNEE_PHASAGE, _bloc_non_nul("totaux", "nb_jeh_total")
    ),
    "entreprise.nom": _Champ(
        "Entreprise — raison sociale", ORIGINE_DONNEE_HUBSPOT, _entreprise("name")
    ),
    "entreprise.adresse": _Champ(
        "Entreprise — adresse", ORIGINE_DONNEE_HUBSPOT, _entreprise("address")
    ),
    "entreprise.code_postal": _Champ(
        "Entreprise — code postal", ORIGINE_DONNEE_HUBSPOT, _entreprise("zip")
    ),
    "entreprise.ville": _Champ("Entreprise — ville", ORIGINE_DONNEE_HUBSPOT, _entreprise("city")),
    "entreprise.pays": _Champ("Entreprise — pays", ORIGINE_DONNEE_HUBSPOT, _entreprise("country")),
    "intervenant.civilite": _Champ(
        "Intervenant — civilité",
        ORIGINE_DONNEE_HUBSPOT,
        _intervenant(lambda personne: personne.civilite),
    ),
    "intervenant.prenom": _Champ(
        "Intervenant — prénom",
        ORIGINE_DONNEE_HUBSPOT,
        _intervenant(lambda personne: personne.prenom),
    ),
    "intervenant.nom": _Champ(
        "Intervenant — nom",
        ORIGINE_DONNEE_HUBSPOT,
        _intervenant(lambda personne: personne.nom),
    ),
    "intervenant.nom_complet": _Champ(
        "Intervenant — prénom et nom",
        ORIGINE_DONNEE_HUBSPOT,
        _intervenant(lambda personne: _sans_vide(personne.prenom, personne.nom)),
    ),
    "intervenant.email": _Champ(
        "Intervenant — e-mail",
        ORIGINE_DONNEE_HUBSPOT,
        _intervenant(lambda personne: personne.email),
    ),
    "intervenant.adresse": _Champ(
        "Intervenant — adresse",
        ORIGINE_DONNEE_HUBSPOT,
        _intervenant(lambda personne: personne.adresse),
    ),
    "intervenant.code_postal": _Champ(
        "Intervenant — code postal",
        ORIGINE_DONNEE_HUBSPOT,
        _intervenant(lambda personne: personne.code_postal),
    ),
    # Propriété **texte** du portail, pas une date HubSpot : `texte` par défaut, pour recopier
    # ce qui est saisi ; le format `date` reste admis là où le portail est tenu à l'ISO.
    "intervenant.date_naissance": _Champ(
        "Intervenant — date de naissance",
        ORIGINE_DONNEE_HUBSPOT,
        _intervenant(lambda personne: personne.date_naissance),
        formats_admis=(FORMAT_BALISE_TEXTE, FORMAT_BALISE_DATE),
    ),
    "intervenant.nationalite": _Champ(
        "Intervenant — nationalité",
        ORIGINE_DONNEE_HUBSPOT,
        _intervenant(lambda personne: personne.nationalite),
    ),
    "intervenant.numero_securite_sociale": _Champ(
        "Intervenant — numéro de sécurité sociale",
        ORIGINE_DONNEE_HUBSPOT,
        _intervenant(lambda personne: personne.numero_securite_sociale),
    ),
    "intervenant.nb_jeh": _Champ(
        "Intervenant — nombre de JEH",
        ORIGINE_DONNEE_PHASAGE,
        _intervenant(lambda personne: personne.nb_jeh or None),
    ),
    "intervenant.taux_retribution": _Champ(
        "Intervenant — taux de rétribution",
        ORIGINE_DONNEE_RETRIBUTION,
        _intervenant(lambda personne: _pourcentage(personne.taux_retribution)),
    ),
    # Avenant (§15.14) : son rang et le document qu'il complète, lus en base à la génération.
    "avenant.numero": _Champ(
        "Avenant — numéro", ORIGINE_DONNEE_CONFIGURATION, _avenant(lambda av: av.numero)
    ),
    "avenant.code_origine": _Champ(
        "Avenant — code du document complété",
        ORIGINE_DONNEE_CONFIGURATION,
        _avenant(lambda av: av.code_origine),
    ),
    "avenant.type_origine": _Champ(
        "Avenant — type du document complété",
        ORIGINE_DONNEE_CONFIGURATION,
        _avenant(lambda av: av.type_origine),
    ),
    "avenant.fichier_origine": _Champ(
        "Avenant — nom du document complété",
        ORIGINE_DONNEE_CONFIGURATION,
        _avenant(lambda av: av.fichier_origine),
    ),
    "avenant.date_origine": _date_champ(
        "Avenant — date de signature du document complété",
        ORIGINE_DONNEE_CONFIGURATION,
        _avenant(lambda av: av.date_origine),
    ),
    **_champs_contact(roles_hubspot.ROLE_CLIENT),
    **_champs_contact(roles_hubspot.ROLE_SIGNATAIRE),
    **_champs_contact(roles_hubspot.ROLE_PAYEUR),
    **_champs_officier("president", "Président"),
    **_champs_officier("secretaire_general", "Secrétaire général"),
    **_champs_officier("tresorier", "Trésorier"),
}


# --- Collections -----------------------------------------------------------------------


def _liste_json(nom_bloc: str) -> Callable[[_Vue], Any]:
    def extraire(vue: _Vue) -> Any:
        payload = vue.payload
        return None if payload is None else list(getattr(payload, nom_bloc))

    return extraire


def _ligne_phase(phase: Any) -> str | None:
    """Ligne d'une phase, ou `None` si son prix n'est pas renseigné (`_non_nul`).

    Une ligne sans prix rendrait la liste incomplète sans que personne le voie : la liste
    entière devient manquante (`_rendre_liste`), et la génération dit où corriger.
    """
    prix = _rendre_montant(_non_nul(phase.prix_phase))
    if prix is None:
        return None
    return f"Phase {phase.numero} — {phase.titre} : {phase.nb_jeh}{INSECABLE}JEH, {prix}"


def _ligne_livrable(livrable: Any) -> str | None:
    format_ = (livrable.format or "").strip()
    return f"{livrable.nom} ({format_})" if format_ else str(livrable.nom)


def _ligne_phase_intervenant(phase: Any) -> str | None:
    return f"Phase {phase.numero} — {phase.titre} : {phase.nb_jeh}{INSECABLE}JEH"


def _champs_livrable(intitule: str) -> dict[str, _Champ]:
    """Champs d'un livrable ou d'un élément à fournir : mêmes noms, même origine (le phasage).

    Les deux collections que cette fabrique sert viennent du phasage technique, et elles seules :
    d'où l'origine en dur plutôt qu'en paramètre — un paramètre toujours passé avec la même
    valeur laisse croire qu'une autre est possible.
    """
    formes = {
        "nom": "nom",
        "fonctionnalites": "fonctionnalités",
        "utilisation": "utilisation",
        "ressources": "ressources",
        "format": "format",
    }
    return {
        nom: _Champ(f"{intitule} — {libelle_champ}", ORIGINE_DONNEE_PHASAGE, _lecture(nom))
        for nom, libelle_champ in formes.items()
    }


def _lecture(attribut: str) -> Callable[[Any], Any]:
    """Lecture d'un attribut d'un **élément** de collection (pas d'une `_Vue`)."""
    return lambda element: getattr(element, attribut)


def _lecture_non_nulle(attribut: str) -> Callable[[Any], Any]:
    """Lecture d'un montant d'élément, `0` valant non renseigné (`_non_nul`)."""
    return lambda element: _non_nul(getattr(element, attribut))


#: Collections du catalogue, par racine de chemin. Aucune racine ne porte le nom d'un champ
#: simple : c'est ce qui rend l'analyse d'un chemin sans ambiguïté.
COLLECTIONS: Final[dict[str, _Collection]] = {
    "phases": _Collection(
        libelle="Phases de l'étude",
        origine=ORIGINE_DONNEE_PHASAGE,
        extraire=_liste_json("phases"),
        ligne=_ligne_phase,
        champs={
            "numero": _Champ("Phase — numéro", ORIGINE_DONNEE_PHASAGE, _lecture("numero")),
            "titre": _Champ("Phase — titre", ORIGINE_DONNEE_PHASAGE, _lecture("titre")),
            "description": _Champ(
                "Phase — description", ORIGINE_DONNEE_PHASAGE, _lecture("description")
            ),
            "nb_jeh": _Champ("Phase — nombre de JEH", ORIGINE_DONNEE_PHASAGE, _lecture("nb_jeh")),
            "prix_jeh": _montant_champ(
                "Phase — prix du JEH", ORIGINE_DONNEE_PHASAGE, _lecture_non_nulle("prix_jeh")
            ),
            "prix_phase": _montant_champ(
                "Phase — prix", ORIGINE_DONNEE_PHASAGE, _lecture_non_nulle("prix_phase")
            ),
            # Semaines comptées depuis la signature : l'échéancier d'une proposition
            # commerciale, quand la signature — donc les dates — n'est pas encore connue.
            "semaine_debut": _Champ(
                "Phase — semaine de début", ORIGINE_DONNEE_PHASAGE, _lecture("semaine_debut")
            ),
            "semaine_fin": _Champ(
                "Phase — semaine de fin", ORIGINE_DONNEE_PHASAGE, _lecture("semaine_fin")
            ),
            "date_debut": _date_champ(
                "Phase — date de début", ORIGINE_DONNEE_PHASAGE, _lecture("date_debut")
            ),
            "date_fin": _date_champ(
                "Phase — date de fin", ORIGINE_DONNEE_PHASAGE, _lecture("date_fin")
            ),
        },
    ),
    "livrables": _Collection(
        libelle="Livrables fournis au client",
        origine=ORIGINE_DONNEE_PHASAGE,
        extraire=_liste_json("livrables"),
        ligne=_ligne_livrable,
        champs=_champs_livrable("Livrable"),
    ),
    "elements_client": _Collection(
        libelle="Éléments à fournir par le client",
        origine=ORIGINE_DONNEE_PHASAGE,
        extraire=_liste_json("elements_client"),
        ligne=_ligne_livrable,
        champs=_champs_livrable("Élément à fournir"),
    ),
    "intervenant.phases": _Collection(
        libelle="Intervenant — ses phases",
        origine=ORIGINE_DONNEE_PHASAGE,
        extraire=_intervenant(lambda personne: list(personne.phases)),
        ligne=_ligne_phase_intervenant,
        champs={
            "numero": _Champ(
                "Phase de l'intervenant — numéro", ORIGINE_DONNEE_PHASAGE, _lecture("numero")
            ),
            "titre": _Champ(
                "Phase de l'intervenant — titre", ORIGINE_DONNEE_PHASAGE, _lecture("titre")
            ),
            "nb_jeh": _Champ(
                "Phase de l'intervenant — ses JEH", ORIGINE_DONNEE_PHASAGE, _lecture("nb_jeh")
            ),
            "date_debut": _date_champ(
                "Phase de l'intervenant — date de début",
                ORIGINE_DONNEE_PHASAGE,
                _lecture("date_debut"),
            ),
            "date_fin": _date_champ(
                "Phase de l'intervenant — date de fin",
                ORIGINE_DONNEE_PHASAGE,
                _lecture("date_fin"),
            ),
        },
    ),
}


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
#: par des virgules).
FORMATS_PROPRIETE: Final[tuple[str, ...]] = (
    FORMAT_BALISE_TEXTE,
    FORMAT_BALISE_MONTANT,
    FORMAT_BALISE_DATE,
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
            f"{libelle(libelles.PROVENANCES_BALISE, designee.provenance)} — propriété HubSpot "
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


#: Provenance de chaque racine du catalogue (`etude.numero` → `etude`) : l'écran range les
#: sources par provenance, comme l'admin pense une balise — « d'où vient l'information ? ».
_PROVENANCE_PAR_RACINE: Final[dict[str, str]] = {
    "etude": PROVENANCE_ETUDE,
    "transaction": PROVENANCE_TRANSACTION,
    "dates": PROVENANCE_TRANSACTION,
    "synthese": PROVENANCE_PHASAGE,
    "totaux": PROVENANCE_PHASAGE,
    "phases": PROVENANCE_PHASAGE,
    "livrables": PROVENANCE_PHASAGE,
    "elements_client": PROVENANCE_PHASAGE,
    "entreprise": PROVENANCE_ENTREPRISE,
    "intervenant": PROVENANCE_INTERVENANT,
    "avenant": PROVENANCE_AVENANT,
    roles_hubspot.ROLE_CLIENT: PROVENANCE_CLIENT,
    roles_hubspot.ROLE_SIGNATAIRE: PROVENANCE_SIGNATAIRE,
    roles_hubspot.ROLE_PAYEUR: PROVENANCE_PAYEUR,
    "president": PROVENANCE_ANNUAIRE,
    "secretaire_general": PROVENANCE_ANNUAIRE,
    "tresorier": PROVENANCE_ANNUAIRE,
}


def provenance(source: str) -> str | None:
    """Provenance d'une source — catalogue ou propriété du portail —, `None` si elle n'en a pas."""
    designee = propriete_designee(source)
    if designee is not None:
        return designee.provenance
    racine = re.split(r"[.\[]", source.strip(), maxsplit=1)[0]
    return _PROVENANCE_PAR_RACINE.get(racine)


def _verifier_les_provenances() -> None:
    """Garde-fou d'import : chaque racine du catalogue a une provenance, aucune ne commence par
    le préfixe des propriétés du portail."""
    racines = {re.split(r"[.\[]", chemin, maxsplit=1)[0] for chemin in [*CHAMPS, *COLLECTIONS]}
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
class _CheminAnalyse:
    """Un chemin reconnu : ce qu'il désigne et avec quels formats il peut être rendu."""

    libelle: str
    origine: str
    formats_admis: tuple[str, ...]
    format_defaut: str
    lire: Callable[[_Vue], Any]


def _analyser(chemin: str) -> _CheminAnalyse | None:
    """Traduit une source en accès typé, ou `None` si elle ne désigne rien du catalogue."""
    if chemin.strip().startswith(PREFIXE_HUBSPOT):
        return _analyser_propriete(chemin.strip())
    trouve = _MOTIF_CHEMIN.match(chemin.strip())
    if trouve is None:
        return None
    racine, index, champ = trouve["racine"], trouve["index"], trouve["champ"]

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
            if isinstance(valeurs, _Absence) or valeurs is None:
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
            if isinstance(valeurs, _Absence) or valeurs is None:
                return valeurs
            return [rendu(entree.extraire(element)) for element in valeurs]

        return _CheminAnalyse(
            libelle=f"{entree.libelle} (toutes les lignes)",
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
        if isinstance(valeurs, _Absence) or valeurs is None:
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
                    libelle=f"{entree.libelle} (toutes les lignes)",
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


def _manquante(
    cle: str, source: str | None, libelle_donnee: str, origine: str, message: str | None = None
) -> DonneeManquante:
    return DonneeManquante(
        cle=cle,
        source=source,
        libelle=libelle_donnee,
        origine=origine,
        message=message or _MESSAGE_PAR_ORIGINE[origine],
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
        return _manquante(cle, source, analyse.libelle, valeur.origine, valeur.message)

    rendu = None if valeur is None else _RENDUS[format_](valeur)
    if rendu is None:
        # Absence simple : l'origine de l'entrée dit déjà où corriger. Une **indisponibilité**
        # de source externe, elle, remonte en `_Absence` depuis l'extracteur qui lit en direct
        # (`_contact`, `_entreprise`, les officiers) : c'est le seul endroit qui la connaisse.
        # La généraliser ici ferait dire « HubSpot n'a pas répondu » d'un montant simplement
        # non renseigné, que le JSON d'étude porte de toute façon en base (NFR-06).
        return _manquante(cle, source, analyse.libelle, analyse.origine)
    return rendu


def resoudre(
    contexte: ContexteEtude,
    balises: Iterable[DefinitionBalise],
    *,
    intervenant: ContexteIntervenant | None = None,
    avenant: ContexteAvenant | None = None,
    portail: ProprietesPortail | None = None,
    cles_template: Sequence[str] | None = None,
) -> Resolution:
    """Résout toutes les balises d'un type de document (GEN-02).

    **Pure** : pas de session, pas d'appel réseau, pas d'horloge. Le contexte d'étude
    (GEN-01), pour un document intervenant le contexte intervenant (GEN-07), et les propriétés
    du portail que les balises désignent (`proprietes_requises`) sont lus avant l'appel ; ce qui
    sort ne dépend que d'eux.

    `cles_template` — les clés relevées dans le template copié (`cles_du_texte`) : une clé
    que le référentiel ne définit pas est une **donnée manquante** de plus, et non un
    `{{…}}` laissé dans un document contractuel. L'omettre résout seulement le référentiel.

    **Toutes** les balises du référentiel sont résolues, y compris celles que le relevé n'a
    pas trouvées dans le template : une balise déclarée sans source, ou dont la donnée
    manque, refuse donc la génération même absente du texte relevé. C'est voulu — le relevé ne
    lit pas les notes du présentateur d'un Slides, que le remplacement atteint (voir
    `generation._remplacements`), et une balise sans source est une faute du référentiel
    qu'il vaut mieux faire corriger que taire.

    Le résultat ne porte **aucune valeur de repli** : une balise est résolue ou manquante.
    C'est ce qui rend GEN-04 exécutable — `complete` est le feu vert de la génération.
    """
    vue = _Vue(
        contexte=contexte,
        intervenant=intervenant,
        avenant=avenant,
        portail=portail or ProprietesPortail(),
    )
    valeurs: dict[str, str] = {}
    manquantes: list[DonneeManquante] = []
    definies: set[str] = set()

    for definition in balises:
        definies.add(definition.cle)
        resultat = _resoudre_une(vue, definition)
        if isinstance(resultat, DonneeManquante):
            manquantes.append(resultat)
        else:
            valeurs[definition.cle] = resultat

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

    return Resolution(valeurs=valeurs, manquantes=tuple(manquantes))

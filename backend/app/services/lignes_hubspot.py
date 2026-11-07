"""Lignes de la transaction HubSpot — le stockage des phases vendues (§15.41).

Chaque phase non optionnelle a sa **ligne** dans la transaction : titre, description, JEH
(quantité), prix du JEH (prix unitaire), offerte (remise de 100 %), numéro, semaine de début et
durée en semaines. Chaque frais a la sienne, de numéro de phase 0. Le coût unitaire de toute
ligne écrite est vide : ETIC Docs n'en connaît aucun. Le JSON d'étude porte le
**reflet** des lignes (bloc `lignes`) et, pour chaque phase, l'identifiant de sa ligne ; il garde
seul ce qu'une ligne ne sait pas porter : intervenants, phases optionnelles, livrables.

Ce module tient les quatre règles qui en découlent, toutes **pures** — ni base ni HubSpot :

- **reflet** (`reflet`) : les lignes lues dans HubSpot, telles que le bloc `lignes` les écrit ;
- **adoption** (`phases_suivant_lignes`) : à la resynchronisation, les phases suivent leurs
  lignes. Une modification faite à la main dans HubSpot est reprise, sauf le numéro de phase
  (livrables et éléments client le désignent ; l'écriture suivante le rétablit) ; une phase
  dont la ligne a disparu est retirée ; une ligne de phase créée après l'application du phasage
  devient une phase sans intervenant ; une étude sans phase tire les siennes de toutes ses
  lignes ;
- **écriture** (`cibles`, `planifier`) : ce que la transaction doit porter selon le JSON, et ce
  qu'il faut créer, modifier ou supprimer pour y arriver — une ligne de phase reliée à aucune
  phase ou une ligne de frais en double est supprimée (ligne héritée de l'ancien outil) ;
- **contrôles** (`controles_phasage`, `controles_montant`, `divergences`) : ce qu'une
  modification faite à la main peut rompre.

Une ligne est **lisible** comme phase si elle porte un numéro de phase positif, un nom et une
quantité entière : une ligne illisible n'est jamais adoptée, et le contrôle la signale.
"""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Final

from app.core.constants import (
    CONTROLE_FRAIS_LIGNES,
    CONTROLE_LIGNES_PHASES,
    CONTROLE_MONTANT_LIGNES,
)
from app.schemas.etude_json import EtudeJsonV7, arrondir_montant
from app.schemas.etude_json.v7 import LONGUEUR_MAX_COURTE, LONGUEUR_MAX_TEXTE

#: Champ du reflet (`LigneTransaction`) → propriété de la ligne dans HubSpot, sous son nom
#: canonique (`integrations/hubspot.PROPRIETES_LIGNE`).
PROPRIETES_REFLET: Final[dict[str, str]] = {
    "nom": "name",
    "description": "description",
    "quantite": "quantity",
    "prix": "price",
    "remise": "hs_discount_percentage",
    "cout": "hs_cost_of_goods_sold",
    "montant": "amount",
    "numero_phase": "numero_de_phase",
    "semaine_debut": "semaine_de_debut",
    "semaines": "semaines",
    "rang": "hs_position_on_quote",
    "cree_le": "createdate",
}

#: Clé d'un frais (`coherence_json.FRAIS`) → nom de sa ligne.
NOMS_FRAIS: Final[dict[str, str]] = {
    "frais_gestion": "Frais de gestion",
    "eco_participation": "Éco-participation",
}

#: Nature d'une ligne : une phase, un frais (sa clé), ou rien de connu.
NATURE_PHASE: Final[str] = "phase"
NATURE_AUTRE: Final[str] = "autre"

#: Remise (en %) d'une phase offerte : facturée 0 €, ses JEH restent sur la ligne.
REMISE_OFFERTE: Final[float] = 100.0

_EPSILON: Final[float] = 1e-6


# --- Reflet ---------------------------------------------------------------------------------


def _nombre(valeur: Any) -> float | None:
    """Un nombre de HubSpot (servi en chaîne) ; `None` s'il est vide ou illisible."""
    if valeur is None or isinstance(valeur, bool):
        return None
    try:
        nombre = float(valeur)
    except (TypeError, ValueError):
        return None
    return nombre if math.isfinite(nombre) else None


def _entier(valeur: Any) -> int | None:
    """Un entier de HubSpot (`"3"`, `"3.0"`) ; `None` s'il est vide, illisible ou fractionnaire."""
    nombre = _nombre(valeur)
    if nombre is None or abs(nombre - round(nombre)) > _EPSILON:
        return None
    return round(nombre)


def _texte(valeur: Any) -> str | None:
    if not isinstance(valeur, str):
        return None
    return valeur.strip() or None


def _date(valeur: Any) -> datetime | None:
    if isinstance(valeur, datetime):
        return valeur
    if not isinstance(valeur, str) or not valeur.strip():
        return None
    try:
        return datetime.fromisoformat(valeur.strip())
    except ValueError:
        return None


#: Champ du reflet → lecture de sa propriété (mêmes clés que `PROPRIETES_REFLET`).
_LECTURES: Final[dict[str, Callable[[Any], Any]]] = {
    "nom": _texte,
    "description": _texte,
    "quantite": _nombre,
    "prix": _nombre,
    "remise": _nombre,
    "cout": _nombre,
    "montant": _nombre,
    "numero_phase": _entier,
    "semaine_debut": _entier,
    "semaines": _entier,
    "rang": _entier,
    "cree_le": _texte,
}


def reflet(objets: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Les lignes lues dans HubSpot (`{"id", "properties"}`, propriétés sous leur nom canonique)
    sous la forme du bloc `lignes` du JSON, dans leur ordre (rang, puis création)."""
    lignes = []
    for objet in objets:
        identifiant = str(objet.get("id") or "").strip()
        if not identifiant:
            continue
        proprietes = objet.get("properties") or {}
        lignes.append(
            {
                "id": identifiant,
                **{
                    champ: _LECTURES[champ](proprietes.get(propriete))
                    for champ, propriete in PROPRIETES_REFLET.items()
                },
            }
        )
    return sorted(lignes, key=_ordre)


def _ordre(ligne: Mapping[str, Any]) -> tuple[Any, ...]:
    rang = ligne.get("rang")
    cree_le = _date(ligne.get("cree_le"))
    return (
        rang is None,
        rang or 0,
        cree_le is None,
        cree_le.timestamp() if cree_le else 0.0,
        str(ligne.get("id")),
    )


# --- Nature d'une ligne ---------------------------------------------------------------------


def _cle_nom(nom: Any) -> str:
    """`« Éco-participation »` → `ecoparticipation` : sans accent, casse ni ponctuation."""
    if not isinstance(nom, str):
        return ""
    decompose = unicodedata.normalize("NFKD", nom)
    return "".join(c for c in decompose if c.isalnum() and not unicodedata.combining(c)).lower()


def cle_frais(nom: Any) -> str | None:
    """La clé du frais que nomme une ligne (« Frais de gestion », « eco-part »…), ou `None`."""
    cle = _cle_nom(nom)
    if cle in ("fraisdegestion", "fraisgestion"):
        return "frais_gestion"
    if cle.startswith("ecopart"):
        return "eco_participation"
    return None


def nature(ligne: Mapping[str, Any]) -> str:
    """`NATURE_PHASE` pour un numéro de phase positif, la clé du frais pour une ligne de frais
    (numéro 0 ou vide, et nom d'un frais), sinon `NATURE_AUTRE`."""
    numero = ligne.get("numero_phase")
    if isinstance(numero, int) and numero > 0:
        return NATURE_PHASE
    if numero in (0, None):
        cle = cle_frais(ligne.get("nom"))
        if cle is not None:
            return cle
    return NATURE_AUTRE


def montant_ligne(ligne: Mapping[str, Any]) -> float:
    """Montant d'une ligne : celui que HubSpot calcule, à défaut quantité × prix, remise
    déduite."""
    montant = ligne.get("montant")
    if isinstance(montant, (int, float)) and not isinstance(montant, bool):
        return float(montant)
    quantite = ligne.get("quantite") or 0.0
    prix = ligne.get("prix") or 0.0
    remise = ligne.get("remise") or 0.0
    return arrondir_montant(quantite * prix * (1 - remise / 100))


# --- Ce qu'une ligne dit d'une phase --------------------------------------------------------


def valeurs_de_la_ligne(ligne: Mapping[str, Any]) -> dict[str, Any] | None:
    """Les champs de phase que porte une ligne (§15.41), ou `None` si elle est illisible comme
    phase : sans numéro positif, sans nom, ou d'une quantité qui n'est pas un nombre entier de
    JEH. Le titre et la description sont coupés à leur longueur maximale."""
    numero = ligne.get("numero_phase")
    nom = ligne.get("nom")
    quantite = ligne.get("quantite")
    if not (isinstance(numero, int) and numero > 0) or not isinstance(nom, str) or not nom:
        return None
    nb_jeh = _entier(quantite)
    if nb_jeh is None or nb_jeh < 0:
        return None
    prix = ligne.get("prix")
    debut, duree = ligne.get("semaine_debut"), ligne.get("semaines")
    planifiee = isinstance(debut, int) and debut >= 1 and isinstance(duree, int) and duree >= 1
    description = ligne.get("description")
    return {
        "numero": numero,
        "titre": nom[:LONGUEUR_MAX_COURTE],
        "description": description[:LONGUEUR_MAX_TEXTE] if description else None,
        "nb_jeh": nb_jeh,
        # Une ligne sans prix ne dit pas une phase gratuite : son prix n'est pas connu (GEN-16).
        "prix_jeh": arrondir_montant(max(prix, 0.0)) if isinstance(prix, (int, float)) else None,
        "offerte": (ligne.get("remise") or 0.0) >= REMISE_OFFERTE - _EPSILON,
        "semaine_debut": debut if planifiee else None,
        "semaine_fin": debut + duree - 1 if planifiee else None,  # type: ignore[operator]
    }


#: Champs de phase dont la ligne fait foi : ceux de `valeurs_de_la_ligne`, sauf le numéro — que
#: livrables et éléments client désignent ; seule une phase nouvelle le prend de sa ligne.
CHAMPS_DE_LA_LIGNE: Final[tuple[str, ...]] = (
    "titre",
    "description",
    "nb_jeh",
    "prix_jeh",
    "offerte",
    "semaine_debut",
    "semaine_fin",
)


# --- Adoption (resynchronisation) -----------------------------------------------------------


def _liste(payload: Mapping[str, Any], cle: str) -> list[Mapping[str, Any]]:
    valeur = payload.get(cle)
    return [element for element in valeur if isinstance(element, Mapping)] if valeur else []


def _applique_le(payload: Mapping[str, Any]) -> datetime | None:
    phasage = payload.get("phasage")
    return _date(phasage.get("applique_le")) if isinstance(phasage, Mapping) else None


def _posterieure(ligne: Mapping[str, Any], applique_le: datetime | None) -> bool:
    """Ligne créée après l'application du phasage — ou étude sans phasage appliqué."""
    if applique_le is None:
        return True
    cree_le = _date(ligne.get("cree_le"))
    if cree_le is None:
        return False
    if (cree_le.tzinfo is None) != (applique_le.tzinfo is None):
        cree_le = cree_le.replace(tzinfo=applique_le.tzinfo)
    return cree_le > applique_le


def phases_suivant_lignes(
    payload: Mapping[str, Any], *, liaisons: Mapping[int, str] | None = None
) -> list[dict[str, Any]]:
    """Les phases du payload après adoption de ses lignes (bloc `lignes` déjà réécrit) — §15.41.

    - Une phase reliée à une ligne lisible en prend les champs (`CHAMPS_DE_LA_LIGNE`) — pas son
      numéro, que livrables et éléments client désignent : un numéro changé dans HubSpot n'est
      pas repris, l'écriture suivante le rétablit. Reliée à une ligne qui n'est plus lisible
      comme phase (numéro vidé ou mis à 0, nom vidé…), elle garde ses champs et perd seulement
      son lien : le contrôle la signale sans ligne.
    - Une phase dont la ligne a disparu de la transaction est **retirée** : on l'a supprimée
      dans HubSpot.
    - Une phase vendue sans ligne n'est reliée qu'à celle que `liaisons` lui donne (numéro →
      ligne, les lignes qu'ETIC Docs vient de créer), si nulle autre phase ne la désigne. Jamais
      par son seul numéro : une ligne de même numéro n'est pas forcément la sienne (ligne
      héritée de l'ancien outil, ancienne ligne d'une phase déliée par `delier_modifiees`).
    - Une ligne de phase lisible créée après l'application du phasage, reliée à aucune phase,
      devient une phase sans intervenant, sous le numéro de la ligne ; une étude **sans phase**
      tire ainsi les siennes de toutes ses lignes. Une ligne antérieure au phasage (ancien
      outil), ou dont le numéro est déjà pris, reste non reliée : le contrôle la signale,
      l'alignement la remplace.
    - Une phase optionnelle n'a pas de ligne : elle est gardée telle quelle.
    """
    toutes = {str(ligne["id"]): ligne for ligne in _liste(payload, "lignes") if ligne.get("id")}
    applique_le = _applique_le(payload)
    designees = {
        str(phase["hubspot_line_item_id"])
        for phase in _liste(payload, "phases")
        if phase.get("hubspot_line_item_id") and not phase.get("optionnelle")
    }
    liaisons = {
        numero: str(identifiant)
        for numero, identifiant in (liaisons or {}).items()
        if str(identifiant) not in designees
    }
    reliees: set[str] = set()
    phases: list[dict[str, Any]] = []

    for phase in _liste(payload, "phases"):
        courante = dict(phase)
        if courante.get("optionnelle"):
            courante.pop("hubspot_line_item_id", None)
            phases.append(courante)
            continue
        identifiant = courante.get("hubspot_line_item_id")
        if identifiant is None:
            identifiant = liaisons.get(courante.get("numero"))
            if identifiant is None or identifiant in reliees or identifiant not in toutes:
                phases.append(courante)
                continue
        identifiant = str(identifiant)
        ligne = toutes.get(identifiant)
        if ligne is None:
            continue  # ligne supprimée dans HubSpot : la phase l'est aussi
        # Deux phases, une ligne : la première la garde. Ligne illisible comme phase (de frais
        # ou d'autre nature comprise) : la phase garde ses champs et perd son lien.
        valeurs = None if identifiant in reliees else valeurs_de_la_ligne(ligne)
        if valeurs is None:
            courante.pop("hubspot_line_item_id", None)
            phases.append(courante)
            continue
        reliees.add(identifiant)
        adoptees = {champ: valeurs[champ] for champ in CHAMPS_DE_LA_LIGNE}
        phases.append({**courante, **adoptees, "hubspot_line_item_id": identifiant})

    pris = {phase.get("numero") for phase in phases}
    for identifiant, ligne in toutes.items():
        if identifiant in reliees or not _posterieure(ligne, applique_le):
            continue
        valeurs = valeurs_de_la_ligne(ligne)
        if valeurs is None or valeurs["numero"] in pris:
            continue
        pris.add(valeurs["numero"])
        reliees.add(identifiant)
        phases.append({**valeurs, "intervenants": [], "hubspot_line_item_id": identifiant})
    return sorted(phases, key=lambda phase: phase.get("numero") or 0)


def delier_modifiees(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Les phases du payload, sans lien vers leur ligne quand elles ne valent plus ce qu'elle
    dit — une correction (GEN-17) que l'écriture qui suit va porter dans HubSpot.

    Déliée, la phase corrigée reçoit une ligne neuve, et l'ancienne est supprimée. Une écriture
    refusée refuse la correction (`montants_hubspot.ecrire`) : rien n'est alors délié. Si
    c'est la resynchronisation qui suit l'écriture qui échoue, la suivante ne relie pas la
    phase par son seul numéro — elle signale la phase sans ligne et la ligne non reliée, que
    l'alignement répare."""
    corrigees = {chemin.split(".")[1] for chemin in divergences(payload)}
    phases = []
    for phase in _liste(payload, "phases"):
        courante = dict(phase)
        if str(courante.get("numero")) in corrigees or courante.get("optionnelle"):
            courante.pop("hubspot_line_item_id", None)
        phases.append(courante)
    return phases


# --- Écriture -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LigneCible:
    """Une ligne que la transaction doit porter : ses valeurs (champs du reflet qu'ETIC Docs
    écrit, sans `montant` ni `cree_le`, calculés par HubSpot), et la ligne existante qui la
    porte déjà, s'il y en a une."""

    #: `NATURE_PHASE` ou la clé d'un frais.
    nature: str
    #: Numéro de la phase (0 pour un frais).
    numero: int
    valeurs: dict[str, Any]
    #: Ligne de la phase (`Phase.hubspot_line_item_id`) ; `None` pour une phase sans ligne et
    #: pour un frais, que `planifier` cherche parmi les lignes existantes.
    ligne_id: str | None = None


def cibles(modele: EtudeJsonV7, frais: Mapping[str, float | None]) -> list[LigneCible]:
    """Les lignes que la transaction doit porter (§15.41) : une par phase non optionnelle, dans
    l'ordre des numéros, puis une par frais connu (`frais` : montant par clé, `None` quand la
    transaction ne porte pas ce frais — sa ligne n'est alors pas tenue).

    **Aucune ligne sans phase vendue** : une étude sans phase — une convention cadre, une étude
    pas encore phasée — n'en a pas, et ses lignes existantes ne sont pas touchées.
    """
    vendues = sorted(
        (phase for phase in modele.phases if not phase.optionnelle), key=lambda p: p.numero
    )
    if not vendues:
        return []
    resultat: list[LigneCible] = []
    for rang, phase in enumerate(vendues, start=1):
        planifiee = phase.semaine_debut is not None and phase.semaine_fin is not None
        resultat.append(
            LigneCible(
                nature=NATURE_PHASE,
                numero=phase.numero,
                ligne_id=phase.hubspot_line_item_id,
                valeurs={
                    "nom": phase.titre,
                    "description": phase.description,
                    "quantite": phase.nb_jeh,
                    "prix": phase.prix_jeh,
                    "remise": REMISE_OFFERTE if phase.offerte else 0.0,
                    "cout": None,
                    "numero_phase": phase.numero,
                    "semaine_debut": phase.semaine_debut if planifiee else None,
                    "semaines": (
                        phase.semaine_fin - phase.semaine_debut + 1  # type: ignore[operator]
                        if planifiee
                        else None
                    ),
                    "rang": rang,
                },
            )
        )
    rang = len(vendues)
    for cle, nom in NOMS_FRAIS.items():
        montant = frais.get(cle)
        if montant is None:
            continue
        rang += 1
        resultat.append(
            LigneCible(
                nature=cle,
                numero=0,
                valeurs={
                    "nom": nom,
                    "description": None,
                    "quantite": 1,
                    "prix": montant,
                    "remise": 0.0,
                    "cout": None,
                    "numero_phase": 0,
                    "semaine_debut": None,
                    "semaines": None,
                    "rang": rang,
                },
            )
        )
    return resultat


@dataclass(frozen=True, slots=True)
class PlanLignes:
    """Ce qu'une écriture fait des lignes de la transaction."""

    #: Lignes à créer, chacune avec sa cible (son numéro relie la phase à la ligne créée).
    creer: list[LigneCible] = field(default_factory=list)
    #: Ligne existante → valeurs qui changent.
    modifier: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: Lignes à supprimer : héritées, en double, ou d'une phase devenue optionnelle.
    supprimer: list[str] = field(default_factory=list)

    @property
    def vide(self) -> bool:
        return not (self.creer or self.modifier or self.supprimer)


def _egales(cible: Any, actuelle: Any) -> bool:
    """Même valeur à l'écriture près : un texte vide ou un nombre nul vaut `None` (une remise
    ou un coût vides valent 0, et inversement)."""
    if isinstance(cible, bool) or isinstance(actuelle, bool):
        return bool(cible) == bool(actuelle)
    if isinstance(cible, str) or isinstance(actuelle, str) or cible is None or actuelle is None:
        return (cible or None) == (actuelle or None)
    return abs(float(cible) - float(actuelle)) <= _EPSILON


def _changements(cible: LigneCible, ligne: Mapping[str, Any]) -> dict[str, Any]:
    return {
        champ: valeur
        for champ, valeur in cible.valeurs.items()
        if not _egales(valeur, ligne.get(champ))
    }


def planifier(
    lignes_cibles: Sequence[LigneCible], lignes: Sequence[Mapping[str, Any]]
) -> PlanLignes:
    """Ce qu'il faut créer, modifier et supprimer pour que la transaction porte
    `lignes_cibles`, depuis ses lignes actuelles (`lignes`, forme du reflet).

    Une phase garde sa ligne si elle existe encore ; un frais garde sa première ligne existante.
    **Sans cible, rien n'est touché** (`cibles`). Sinon, toute autre ligne est supprimée : ligne
    de phase reliée à aucune phase (héritée de l'ancien outil, ou d'une phase devenue
    optionnelle), frais en double, ligne de nature inconnue — la transaction ne porte plus que
    ce qu'ETIC Docs tient, et son montant en est la somme. Un frais sans montant connu garde ses
    lignes telles quelles.
    """
    if not lignes_cibles:
        return PlanLignes()
    par_id = {str(ligne["id"]): ligne for ligne in lignes if ligne.get("id")}
    gardees: set[str] = set()
    plan = PlanLignes()
    tenus = {cible.nature for cible in lignes_cibles if cible.nature != NATURE_PHASE}
    for cle in NOMS_FRAIS:
        if cle not in tenus:
            gardees.update(i for i, ligne in par_id.items() if nature(ligne) == cle)
    for cible in lignes_cibles:
        existante = cible.ligne_id if cible.ligne_id in par_id else None
        if existante is None and cible.nature != NATURE_PHASE:
            existante = next(
                (
                    identifiant
                    for identifiant, ligne in par_id.items()
                    if nature(ligne) == cible.nature and identifiant not in gardees
                ),
                None,
            )
        if existante is None:
            plan.creer.append(cible)
            continue
        gardees.add(existante)
        changements = _changements(cible, par_id[existante])
        if changements:
            plan.modifier[existante] = changements
    plan.supprimer.extend(identifiant for identifiant in par_id if identifiant not in gardees)
    return plan


def proprietes_hubspot(valeurs: Mapping[str, Any]) -> dict[str, str]:
    """Valeurs d'une ligne (champs du reflet) → propriétés HubSpot à écrire, en texte ; une
    valeur vide s'écrit `""`, ce qui vide la propriété."""
    proprietes = {}
    for champ, valeur in valeurs.items():
        if valeur is None:
            texte = ""
        elif isinstance(valeur, bool):
            texte = "true" if valeur else "false"
        elif isinstance(valeur, float) and valeur.is_integer():
            texte = str(int(valeur))
        else:
            texte = str(valeur)
        proprietes[PROPRIETES_REFLET[champ]] = texte
    return proprietes


def rediger_plan(plan: PlanLignes) -> str | None:
    """Le plan en clair (« 5 lignes créées, 1 modifiée, 7 supprimées ») ; `None` s'il est
    vide."""
    termes = []
    total = 0
    for nombre, singulier, pluriel in (
        (len(plan.creer), "créée", "créées"),
        (len(plan.modifier), "modifiée", "modifiées"),
        (len(plan.supprimer), "supprimée", "supprimées"),
    ):
        if nombre:
            termes.append(f"{nombre} {singulier if nombre == 1 else pluriel}")
            total += nombre
    if not termes:
        return None
    nom = "ligne" if total == 1 else "lignes"
    return f"{nom} de la transaction : {', '.join(termes)}"


# --- Contrôles ------------------------------------------------------------------------------


def _citee(ligne: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": ligne.get("id"),
        "nom": ligne.get("nom"),
        "numero": ligne.get("numero_phase"),
    }


#: Ce que comparent les contrôles des lignes (`controles_phasage`, `controles_montant`), tel
#: que `coherence_json.montants_non_renseignes` le nomme quand il manque.
VALEUR_LIGNES: Final[str] = "lignes"


def valeurs_comparees(payload: Mapping[str, Any]) -> tuple[str, ...]:
    """Ce que les contrôles des lignes exigent de la transaction : ses lignes, dès que l'étude
    a une phase vendue — sans ligne, ils sont sautés. Rien sans phase vendue."""
    vendue = any(not phase.get("optionnelle") for phase in _liste(payload, "phases"))
    return (VALEUR_LIGNES,) if vendue else ()


def controles_phasage(payload: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Contrôle `lignes_phases` (`phasage_incoherent`, §15.41) : une phase vendue sans ligne, ou
    une ligne de phase reliée à aucune phase — héritée, en double ou illisible.

    **Une transaction sans ligne n'est pas contrôlée** : les lignes ne sont pas obligatoires, et
    une étude dont la transaction n'en a aucune garde ses phases dans le JSON — la première
    écriture d'ETIC Docs les y crée (phasage, correction, frais, alignement). Une étude à
    phases vendues sans ligne en est avertie (`coherence_json.montants_non_renseignes`)."""
    phases = _liste(payload, "phases")
    lignes = _liste(payload, "lignes")
    if not lignes:
        return {}
    identifiants = {str(ligne.get("id")) for ligne in lignes}
    reliees = {
        str(phase["hubspot_line_item_id"])
        for phase in phases
        if phase.get("hubspot_line_item_id") and not phase.get("optionnelle")
    }
    sans_ligne = [
        phase.get("numero")
        for phase in phases
        if not phase.get("optionnelle")
        and str(phase.get("hubspot_line_item_id") or "") not in identifiants
    ]
    non_reliees = [
        _citee(ligne)
        for ligne in lignes
        if nature(ligne) == NATURE_PHASE and str(ligne.get("id")) not in reliees
    ]
    if not sans_ligne and not non_reliees:
        return {}
    return {
        CONTROLE_LIGNES_PHASES: {
            "etic_docs": sans_ligne,
            "hubspot": non_reliees,
            "phases_sans_ligne": sans_ligne,
            "lignes_non_reliees": non_reliees,
        }
    }


def controles_montant(payload: Mapping[str, Any], frais: Mapping[str, str]) -> dict[str, Any]:
    """Contrôles `montant_lignes` et `frais_lignes` (`montant_incoherent`, §15.41), quand la
    transaction a des lignes : le montant vaut leur somme, et chaque frais la somme de ses
    lignes (`frais` : clé d'un frais → champ du bloc `transaction`). Un montant ou un frais vide
    dans la transaction n'est comparé que s'il a des lignes."""
    lignes = _liste(payload, "lignes")
    transaction = payload.get("transaction")
    if not lignes or not isinstance(transaction, Mapping):
        return {}
    echecs: dict[str, Any] = {}
    somme = arrondir_montant(sum(montant_ligne(ligne) for ligne in lignes))
    montant = _nombre(transaction.get("montant"))
    if montant is not None and abs(somme - montant) > _EPSILON:
        echecs[CONTROLE_MONTANT_LIGNES] = {"etic_docs": somme, "hubspot": montant}
    ecarts: dict[str, dict[str, float | None]] = {}
    for cle, champ in frais.items():
        des_lignes = [montant_ligne(ligne) for ligne in lignes if nature(ligne) == cle]
        porte = _nombre(transaction.get(champ))
        if not des_lignes and porte is None:
            continue
        total = arrondir_montant(sum(des_lignes))
        if porte is None or abs(total - porte) > _EPSILON:
            ecarts[champ] = {"lignes": total if des_lignes else None, "transaction": porte}
    if ecarts:
        echecs[CONTROLE_FRAIS_LIGNES] = {"etic_docs": None, "hubspot": None, "frais": ecarts}
    return echecs


def divergences(payload: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Champs des phases qui ne valent plus ce que dit leur ligne, par chemin
    (`phases.<numéro>.<champ>`), avec la valeur de chaque côté — une phase corrigée dans l'admin
    (MET-17), que la resynchronisation suivante ramènera à sa ligne."""
    lignes = {str(ligne.get("id")): ligne for ligne in _liste(payload, "lignes")}
    divergents: dict[str, dict[str, Any]] = {}
    for phase in _liste(payload, "phases"):
        identifiant = phase.get("hubspot_line_item_id")
        ligne = lignes.get(str(identifiant)) if identifiant else None
        valeurs = valeurs_de_la_ligne(ligne) if ligne is not None else None
        if valeurs is None or phase.get("optionnelle"):
            continue
        for champ in CHAMPS_DE_LA_LIGNE:
            if not _egales(valeurs[champ], phase.get(champ)):
                chemin = f"phases.{phase.get('numero')}.{champ}"
                divergents[chemin] = {"etic_docs": phase.get(champ), "hubspot": valeurs[champ]}
    return divergents

"""Ce qui change si une analyse est appliquée — dans le JSON d'étude et dans HubSpot (PHA-09).

Module **pur** : il compare le payload que l'application écrirait (la projection de l'aperçu,
`etudes_json.projeter_phasage`) au JSON d'étude en vigueur, et la transaction que l'application
laissera aux reflets que le JSON garde de HubSpot. Aucun appel externe : l'aperçu se lit sans
HubSpot (NFR-10), et le JSON reflète la transaction à la dernière synchronisation.

**Par bloc** (`differences`) : synthèse, phases (reconnues à leur numéro), livrables et éléments
à fournir par le client (reconnus à leur nom), acompte, type de client — ce qui est ajouté, ce
qui est modifié (champ par champ, ancienne et nouvelle valeur), ce qui est retiré, et combien
d'éléments ne changent pas : l'écran replie ceux-là en une ligne (« 3 phases inchangées »).
Les valeurs sont **rédigées** ici, prêtes à afficher, comme partout où un code machine voyage
vers un écran (`schemas/phasage.py`).

**Propriétés HubSpot** (`proprietes_hubspot`) : celles que l'application mettra à jour — les
montants, par le calcul unique de `montants_hubspot`, puis les dates de signature et de fin
d'étude et la durée de la garantie que le document écrit —, chacune avec sa valeur actuelle et
la nouvelle. C'est ce que l'aperçu marque d'un « ! » jaune avant la confirmation (§15.46).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Final

from pydantic import BaseModel

from app.core import libelles
from app.core.typographie import date_courte, montant_ecran, pourcentage_francais
from app.schemas.etude_json import EtudeJsonV7
from app.schemas.extraction_phasage import (
    AcompteExtrait,
    DatesExtraites,
    ElementClientExtrait,
    ExtractionPhasage,
    LivrableExtrait,
    PhaseExtraite,
    SyntheseExtraite,
)
from app.services import coherence_json, montants_hubspot, phasage_resultat, type_client


@dataclass(frozen=True, slots=True)
class Champ:
    """Un champ modifié : son nom, son libellé, et ses valeurs rédigées (`None` : vide)."""

    champ: str
    libelle: str
    avant: str | None
    apres: str | None


@dataclass(frozen=True, slots=True)
class Element:
    """Un élément d'un bloc — une phase, un livrable, un élément client, ou le bloc lui-même
    pour la synthèse, l'acompte et le type de client —, nommé comme l'écran le montre. Ajouté ou
    retiré, `champs` porte ses valeurs ; modifié, les seuls champs qui changent."""

    libelle: str
    champs: tuple[Champ, ...] = ()


@dataclass(frozen=True, slots=True)
class DifferencesBloc:
    """Ce qui change dans un bloc du JSON (PHA-09)."""

    bloc: str
    libelle: str
    ajoutes: tuple[Element, ...]
    modifies: tuple[Element, ...]
    retires: tuple[Element, ...]
    inchanges: int


@dataclass(frozen=True, slots=True)
class ProprieteHubSpot:
    """Une propriété de la transaction que l'application mettra à jour (§15.46) : son nom
    interne logique, son libellé, sa valeur actuelle (reflet du JSON) et la nouvelle, rédigées."""

    propriete: str
    libelle: str
    actuelle: str | None
    nouvelle: str


# --- Rédaction des valeurs -----------------------------------------------------------------


def _rediger(champ: str, valeur: Any) -> str | None:
    """Valeur d'un champ, telle que l'écran l'affiche ; `None` pour une valeur vide."""
    if valeur is None or valeur == "" or valeur == []:
        return None
    if isinstance(valeur, bool):
        return "Oui" if valeur else "Non"
    if champ == "prix_jeh":
        return montant_ecran(valeur)
    if champ == "pourcentage":
        return pourcentage_francais(valeur)
    if champ == "type_client":
        return type_client.libelle(valeur)
    if isinstance(valeur, date):
        return date_courte(valeur)
    if isinstance(valeur, list):
        return ", ".join(str(element) for element in valeur)
    return str(valeur)


def _champs(
    bloc: str, avant: Mapping[str, Any] | None, apres: Mapping[str, Any], noms: Sequence[str]
):
    """Les champs de `noms` dont la valeur change de `avant` à `apres` — tous, rédigés, pour un
    élément ajouté (`avant` nul). `bloc` nomme ceux dont le nom dépend de la liste (les limites
    d'un livrable)."""
    return tuple(
        Champ(
            champ=nom,
            libelle=libelles.libelle_champ_phasage(nom, bloc),
            avant=None if avant is None else _rediger(nom, avant.get(nom)),
            apres=_rediger(nom, apres.get(nom)),
        )
        for nom in noms
        if avant is None or avant.get(nom) != apres.get(nom)
    )


# --- Blocs -----------------------------------------------------------------------------------


def _champs_du_schema(modele: type[BaseModel], cle: str | None = None) -> tuple[str, ...]:
    """Les champs que le document décide : ceux du schéma d'extraction, hors la `cle` qui
    reconnaît l'élément."""
    return tuple(champ for champ in modele.model_fields if champ != cle)


_CHAMPS_SYNTHESE: Final[tuple[str, ...]] = _champs_du_schema(SyntheseExtraite)
#: Champs d'une phase que le document décide, comparés sur `phasage_resultat.valeurs_phase` :
#: les dates d'une phase située en semaines n'y comptent pas — elles se calculent depuis la
#: signature (MET-06), et la date de signature changée a sa propre ligne dans HubSpot. Ses
#: intervenants viennent de la transaction, pas du document.
_CHAMPS_PHASE: Final[tuple[str, ...]] = _champs_du_schema(PhaseExtraite, "numero")
_CHAMPS_LIVRABLE: Final[tuple[str, ...]] = _champs_du_schema(LivrableExtrait, "nom")
_CHAMPS_ELEMENT_CLIENT: Final[tuple[str, ...]] = _champs_du_schema(ElementClientExtrait, "nom")
_CHAMPS_ACOMPTE: Final[tuple[str, ...]] = _champs_du_schema(AcompteExtrait)


def _cles(elements: Sequence[Any], cle: Callable[[Any], Any]) -> list[tuple[Any, int]]:
    """La clé de chaque élément, avec son rang parmi les éléments qui la partagent."""
    vus: Counter[Any] = Counter()
    cles: list[tuple[Any, int]] = []
    for element in elements:
        valeur = cle(element)
        cles.append((valeur, vus[valeur]))
        vus[valeur] += 1
    return cles


def _liste(
    bloc: str,
    avant: Sequence[Any],
    apres: Sequence[Any],
    *,
    cle: Callable[[Any], Any],
    valeurs: Callable[[Any], dict[str, Any]],
    nom: Callable[[Any], str],
    champs: Sequence[str],
) -> DifferencesBloc:
    """Une liste comparée élément par élément, reconnu à sa `cle` et à son rang parmi ceux qui
    la partagent : deux livrables « Rapport » restent deux éléments, et le retrait de l'un se
    voit."""
    anciens = dict(zip(_cles(avant, cle), avant, strict=True))
    cles_nouvelles = _cles(apres, cle)
    ajoutes, modifies, inchanges = [], [], 0
    for cle_element, element in zip(cles_nouvelles, apres, strict=True):
        ancien = anciens.get(cle_element)
        if ancien is None:
            ajoutes.append(Element(nom(element), _champs(bloc, None, valeurs(element), champs)))
            continue
        changes = _champs(bloc, valeurs(ancien), valeurs(element), champs)
        if changes:
            modifies.append(Element(nom(element), changes))
        else:
            inchanges += 1
    nouvelles = set(cles_nouvelles)
    retires = [
        Element(nom(element), _champs(bloc, None, valeurs(element), champs))
        for cle_element, element in anciens.items()
        if cle_element not in nouvelles
    ]
    return DifferencesBloc(
        bloc,
        libelles.BLOCS_ANALYSE[bloc],
        tuple(ajoutes),
        tuple(modifies),
        tuple(retires),
        inchanges,
    )


def _unique(
    bloc: str,
    avant: Mapping[str, Any] | None,
    apres: Mapping[str, Any] | None,
    champs: Sequence[str],
) -> DifferencesBloc:
    """Un bloc d'un seul tenant — synthèse, acompte, type de client : ajouté, modifié ou
    inchangé. L'application ne le retire jamais : un document qui ne le donne pas le laisse."""
    libelle = libelles.BLOCS_ANALYSE[bloc]
    vide = DifferencesBloc(bloc, libelle, (), (), (), 0)
    if apres is None or (avant is None and not any(v is not None for v in apres.values())):
        return vide if avant is None else DifferencesBloc(bloc, libelle, (), (), (), 1)
    if avant is None:
        return DifferencesBloc(
            bloc, libelle, (Element(libelle, _champs(bloc, None, apres, champs)),), (), (), 0
        )
    changes = _champs(bloc, avant, apres, champs)
    if not changes:
        return DifferencesBloc(bloc, libelle, (), (), (), 1)
    return DifferencesBloc(bloc, libelle, (), (Element(libelle, changes),), (), 0)


def _nom_phase(phase: Any) -> str:
    return f"Phase {phase.numero} — {phase.titre}"


def _bloc_synthese(
    actuel: EtudeJsonV7 | None, projete: EtudeJsonV7, champs: Sequence[str]
) -> DifferencesBloc:
    """La synthèse, comparée sur les `champs` que le document décide — une synthèse actuelle
    toute vide compte comme absente."""
    synthese = None if actuel is None else actuel.synthese.model_dump(include=set(champs))
    if synthese is not None and not any(synthese.values()):
        synthese = None
    return _unique("synthese", synthese, projete.synthese.model_dump(include=set(champs)), champs)


def _bloc_type_client(actuel: EtudeJsonV7 | None, projete: EtudeJsonV7) -> DifferencesBloc:
    client = None if actuel is None else actuel.type_client
    return _unique(
        "type_client",
        None if client is None else {"type_client": client},
        None if projete.type_client is None else {"type_client": projete.type_client},
        ("type_client",),
    )


def differences(actuel: EtudeJsonV7 | None, projete: EtudeJsonV7) -> tuple[DifferencesBloc, ...]:
    """Ce que l'application changerait au JSON, bloc par bloc (PHA-09), dans l'ordre de l'écran.

    `actuel` : le JSON en vigueur, `None` pour une étude qui n'en a pas encore — tout est alors
    ajouté."""
    acompte = None if actuel is None or actuel.acompte is None else actuel.acompte.model_dump()
    return (
        _bloc_synthese(actuel, projete, _CHAMPS_SYNTHESE),
        _liste(
            "phases",
            [] if actuel is None else actuel.phases,
            projete.phases,
            cle=lambda phase: phase.numero,
            valeurs=phasage_resultat.valeurs_phase,
            nom=_nom_phase,
            champs=_CHAMPS_PHASE,
        ),
        _liste(
            "livrables",
            [] if actuel is None else actuel.livrables,
            projete.livrables,
            cle=lambda livrable: livrable.nom,
            valeurs=lambda livrable: livrable.model_dump(include=set(_CHAMPS_LIVRABLE)),
            nom=lambda livrable: livrable.nom,
            champs=_CHAMPS_LIVRABLE,
        ),
        _liste(
            "elements_client",
            [] if actuel is None else actuel.elements_client,
            projete.elements_client,
            cle=lambda element: element.nom,
            valeurs=lambda element: element.model_dump(include=set(_CHAMPS_ELEMENT_CLIENT)),
            nom=lambda element: element.nom,
            champs=_CHAMPS_ELEMENT_CLIENT,
        ),
        _unique(
            "acompte",
            acompte,
            None if projete.acompte is None else projete.acompte.model_dump(),
            _CHAMPS_ACOMPTE,
        ),
        _bloc_type_client(actuel, projete),
    )


#: Champs de la synthèse qu'une convention cadre décide : ses limites ne se lisent pas (§5.6).
_CHAMPS_SYNTHESE_CC: Final[tuple[str, ...]] = ("description", "objectifs")


def differences_convention_cadre(
    actuel: EtudeJsonV7 | None, projete: EtudeJsonV7
) -> tuple[DifferencesBloc, ...]:
    """Ce que l'application d'une analyse de convention cadre changerait au JSON (§5.6) : sa
    synthèse — description et objectifs — et son type de client, les deux seuls blocs qu'elle
    écrit."""
    return (
        _bloc_synthese(actuel, projete, _CHAMPS_SYNTHESE_CC),
        _bloc_type_client(actuel, projete),
    )


# --- HubSpot ---------------------------------------------------------------------------------


def _dates_a_ecrire(dates: DatesExtraites | None) -> dict[str, str]:
    if dates is None:
        return {}
    valeurs = {"signature": dates.signature, "fin_etude": dates.fin_etude}
    return {
        coherence_json.PROPRIETES_DATES[champ]: valeur.isoformat()
        for champ, valeur in valeurs.items()
        if valeur is not None
    }


def proprietes_du_document(extraction: ExtractionPhasage) -> dict[str, str | int]:
    """Les propriétés de la transaction que le document écrit (PHA-09), par nom HubSpot
    logique : les dates (`coherence_json.PROPRIETES_DATES` : `date_signature`, `date_de_fin`),
    au format `AAAA-MM-JJ` d'une propriété date, et la durée de la garantie en mois
    (`garantie`) — celles qu'il ne donne pas laissent HubSpot. L'application les écrit avec les
    montants (`montants_hubspot.ecrire`)."""
    proprietes: dict[str, str | int] = {**_dates_a_ecrire(extraction.dates)}
    if extraction.garantie_mois is not None:
        proprietes[coherence_json.PROPRIETE_GARANTIE] = extraction.garantie_mois
    return proprietes


def proprietes_hubspot(annonce: montants_hubspot.Annonce) -> tuple[ProprieteHubSpot, ...]:
    """Les propriétés de la transaction que l'application mettra à jour (§15.46) : l'écart de
    l'`annonce` — les montants du calcul unique, puis les dates et la garantie que le document
    écrit —, chacune avec sa valeur dans le reflet que le JSON garde de HubSpot. Ce que
    l'écriture n'enverra pas, parce que HubSpot le porte déjà, n'est pas annoncé."""
    return tuple(
        ProprieteHubSpot(
            propriete=nom,
            libelle=montants_hubspot.libelle_propriete(nom),
            actuelle=montants_hubspot.rediger_valeur(
                nom, montants_hubspot.PROPRIETES_ECRITES[nom].lire(annonce.reflet, nom)
            ),
            nouvelle=str(montants_hubspot.rediger_valeur(nom, valeur)),
        )
        for nom, valeur in annonce.changees.items()
    )


#: Avertissement d'un montant total imprimé par le document qui n'est pas celui que
#: l'application écrira (PHA-09) : annoncé, jamais bloquant — le montant écrit est calculé.
AVERTISSEMENT_MONTANT_IMPRIME: Final[str] = (
    "Le document imprime un montant total de {imprime}, et l'application écrira {calcule} dans "
    "HubSpot : vérifiez le prix des phases et les frais."
)


def montant_imprime_different(imprime: float | None, calcule: float | None) -> bool:
    """Vrai si le document imprime un montant total qui diffère, au centime, du montant
    `calcule` que l'application écrira (`amount`, frais compris) — faux s'il concorde, si le
    document n'en imprime pas, ou si le montant écrit n'est pas calculable."""
    return (
        imprime is not None
        and calcule is not None
        and not coherence_json.egal_au_centime(imprime, calcule)
    )


def avertissement_montant_imprime(imprime: float | None, calcule: float | None) -> str | None:
    """L'avertissement d'un montant imprimé différent du montant `calcule`
    (`montant_imprime_different`), ou `None`."""
    if imprime is None or calcule is None or not montant_imprime_different(imprime, calcule):
        return None
    return AVERTISSEMENT_MONTANT_IMPRIME.format(
        imprime=montant_ecran(imprime), calcule=montant_ecran(calcule)
    )

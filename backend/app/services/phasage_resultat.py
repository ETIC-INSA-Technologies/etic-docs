"""Ce qu'un résultat d'extraction devient — complément, blocs, écarts (PHA-04, PHA-06).

Module **pur** : aucun accès base, aucun appel sortant, aucune écriture. Il ne fait que
transformer un `ExtractionPhasage` (ce que l'IA a rendu — `schemas/extraction_phasage.py`) en
trois choses, à partir de la transaction et de ses contacts que l'appelant lui passe :

1. un **complément** de ce qu'un phasage n'écrit pas (amendement du 2026-10-05) : le prix du
   JEH par défaut des paramètres (ADM-04), pour les phases dont le document ne donne pas le
   prix — le phasage alimente la transaction, il n'en tire pas son prix —, et les intervenants
   de chaque phase avec leurs JEH, pris parmi les contacts « Intervenant.e » de la transaction —
   tous les JEH à l'unique intervenant, ou la répartition saisie par l'utilisateur s'ils sont
   plusieurs ;
2. les **blocs de provenance phasage** du JSON d'étude (§5.4) — synthèse, phases, livrables,
   éléments client, et l'acompte et le type de client qu'une PC, une CE ou un BC écrivent
   (PHA-09) — prêts à être fusionnés dans un payload ;
3. les **écarts** avec la transaction, qui mettent l'analyse en attente (PHA-04).

Pourquoi un module à part de la machine à états : ce sont les fonctions dont dépend « l'aperçu
reflète exactement le résultat » (PHA-06). Un aperçu calculé ici et une application calculée
ailleurs finiraient par différer d'un arrondi ou d'un intervenant ; ici, l'aperçu **est** le
payload qui sera écrit, passé par la même validation et les mêmes recalculs (MET-06).

Le contrôle des totaux (JEH, prix), lui, n'est pas réécrit : c'est celui de MET-17, dans
`services/coherence_json.py`, appliqué au payload que l'application produirait. Deux
comparaisons pour une même règle finiraient par diverger, et l'analyse déclarerait « prête »
ce que l'écran des incohérences signalerait aussitôt.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Any, Final, Protocol

from pydantic import TypeAdapter, ValidationError

from app.core import libelles
from app.core.constants import (
    CONTROLE_ELEMENT_CLIENT_SANS_PHASE,
    CONTROLE_LIVRABLE_SANS_PHASE,
    ECART_AUCUN_INTERVENANT,
    ECART_REPARTITION_A_SAISIR,
)
from app.core.errors import champ_refuse
from app.integrations.hubspot import ContactAssocie
from app.schemas.corrections import PhaseCorrigeeIn
from app.schemas.etude_json import EtudeJsonV6, IntervenantPhase, repartition_juste
from app.schemas.extraction_phasage import (
    CHAMPS_PLANIFICATION,
    RAISON_NUMERO_EN_DOUBLE,
    RAISON_PLANIFICATION_ABSENTE,
    CibleManque,
    ElementClientExtrait,
    ExtractionPhasage,
    FicheEtude,
    LivrableExtrait,
    Manque,
    PhaseExtraite,
)
from app.services import coherence_json
from app.services.redaction_incoherences import livrable_cite, phrase_repartition

#: Raisons ajoutées à la liste des manques par le backend quand le document ne donne pas de
#: quoi construire une phase du JSON d'étude. Le schéma d'extraction accepte `None` — il décrit
#: ce que le document dit —, mais le JSON d'étude exige un nombre de JEH pour calculer un prix
#: de phase (MET-06). Une phase sans lui n'est pas appliquable : c'est un manque, pas une
#: valeur à zéro qui produirait un devis faux. Textes affichés à l'utilisateur.
RAISON_JEH_PHASE_ABSENT: Final[str] = "Le document n'indique pas le nombre de JEH de cette phase."
#: Un phasage **sans aucune phase** n'est pas un phasage : c'est un document qui n'en est pas
#: un, ou dont l'extraction a échoué sans le dire. Sans ce manque, un tel résultat serait
#: « complet » — aucun total à comparer, les contrôles de PHA-04 étant sautés faute de
#: phases — donc déclaré prêt, et son application **effacerait** les phases déjà présentes
#: dans le JSON d'étude (PHA-06 remplace intégralement).
RAISON_AUCUNE_PHASE: Final[str] = "Le document ne décrit aucune phase."
#: Une phase **à 0** — 0 JEH ou un prix du JEH nul —, offerte ou optionnelle comprise : une
#: phase gratuite se marque offerte et garde ses JEH, facturés 0 € (GEN-16).
RAISON_PHASE_A_ZERO: Final[str] = (
    "Une phase n'est jamais à 0 : donnez ses JEH et son prix, et marquez-la offerte si elle "
    "est gratuite."
)
#: Un livrable ou un élément à fournir par le client **rattaché à aucune phase** de l'étude
#: (GEN-16) : appliqué, il ouvrirait une incohérence qui refuse toute génération. Le document
#: le dit rarement par phase — une CE liste souvent ses prérequis pour toute l'étude — : c'est
#: à l'utilisateur de choisir, avant l'application. `{nom}` : le nom de l'élément, cité.
RAISON_LIVRABLE_SANS_PHASE: Final[str] = "{nom} : choisissez la phase qui le produit."
RAISON_ELEMENT_CLIENT_SANS_PHASE: Final[str] = (
    "{nom} : choisissez les phases pendant lesquelles le client doit le fournir."
)

#: Valeur d'un écart `repartition_a_saisir` : la répartition manque, celle qui a été saisie ne
#: tombe plus juste sur les phases, elle donne des JEH à un contact qui n'est plus
#: intervenant, ou elle omet un intervenant de la transaction. Rédigée par
#: `redaction_incoherences`.
REPARTITION_A_SAISIR: Final[str] = "a_saisir"
REPARTITION_PHASES: Final[str] = "phases_modifiees"
REPARTITION_CONTACT: Final[str] = "contact_desassocie"
REPARTITION_INTERVENANT_OMIS: Final[str] = "intervenant_omis"

#: Répartition des JEH : pour chaque phase, dans l'ordre du résultat, ses intervenants — la
#: forme même des intervenants d'une phase du JSON d'étude (`IntervenantPhase`), qui l'écrira.
Repartition = list[list[IntervenantPhase]]

_ADAPTATEUR_REPARTITION: Final[TypeAdapter[Repartition]] = TypeAdapter(Repartition)


@dataclass(frozen=True, slots=True)
class Complement:
    """Ce que l'analyse ajoute au document, depuis les paramètres et la transaction (PHA-04).

    `prix_jeh` : le prix du JEH par défaut lu au contrôle (`parametres.prix_jeh_defaut`) — il ne
    sert qu'aux phases dont le résultat ne donne pas le prix (`prix_par_defaut`) ; `None` dans
    un complément rangé sans prix, relu tel quel. `intervenants` : les contacts
    « Intervenant.e » au moment du contrôle, dans l'ordre des associations — de quoi proposer
    la saisie de la répartition sans relire HubSpot. `repartition` : celle qui sera écrite,
    `None` tant qu'elle n'est pas établie.
    """

    prix_jeh: float | None
    intervenants: tuple[str, ...]
    repartition: Repartition | None

    def persiste(self) -> dict[str, Any]:
        """Forme rangée sur la ligne d'analyse, relue par `depuis_persiste`."""
        return {
            "prix_jeh": self.prix_jeh,
            "intervenants": list(self.intervenants),
            "repartition": None
            if self.repartition is None
            else repartition_persistee(self.repartition),
        }

    @classmethod
    def depuis_persiste(cls, brut: Any) -> Complement | None:
        """Complément relu en base, ou `None` s'il n'y en a pas ou qu'il est illisible."""
        if not isinstance(brut, Mapping):
            return None
        prix = brut.get("prix_jeh")
        intervenants = brut.get("intervenants")
        if not isinstance(intervenants, list):
            return None
        repartition = None
        if brut.get("repartition") is not None:
            repartition = lire_repartition(brut["repartition"])
            if repartition is None:
                return None
        return cls(
            prix_jeh=float(prix) if isinstance(prix, (int, float)) else None,
            intervenants=tuple(str(contact_id) for contact_id in intervenants),
            repartition=repartition,
        )


def repartition_persistee(repartition: Repartition) -> list[list[dict[str, Any]]]:
    """Forme JSON d'une répartition : une liste d'intervenants par phase."""
    return _ADAPTATEUR_REPARTITION.dump_python(repartition)


def lire_repartition(brut: Any) -> Repartition | None:
    """Répartition relue depuis sa forme JSON, ou `None` si elle n'en a pas la forme."""
    try:
        return _ADAPTATEUR_REPARTITION.validate_python(brut)
    except ValidationError:
        return None


# --- Manques (PHA-10) ---------------------------------------------------------------------
#
# **Le backend classe les manques, pas l'IA** (§15.44). Les **bloquants** — ce sans quoi le
# JSON d'étude ne se calcule pas : aucune phase, une phase sans nombre de JEH, une phase
# à 0, une phase située ni en semaines ni en dates, deux phases du même numéro, un livrable
# ou un élément client rattaché à aucune phase — sont **calculés sur le résultat**, jamais
# lus dans la liste du fournisseur : une correction qui comble un trou le fait disparaître
# sans que personne n'ait à retirer une ligne. Ils retiennent l'analyse `incomplete`. Tous les
# autres manques — ceux que le document déclare et qui restent vides — sont **facultatifs** :
# ils n'empêchent pas l'application, et une génération qui en a besoin le signale (GEN-04).

#: Champs d'une phase dont le manque est un bloquant : le nombre de JEH, le prix du JEH (nul),
#: la planification et le numéro. Un manque du fournisseur sur l'un d'eux n'est pas servi tel
#: quel : le bloquant calculé le remplace, en reprenant sa raison s'il porte le même chemin.
_CHAMPS_BLOQUANTS: Final[frozenset[str]] = frozenset(
    {"nb_jeh", "prix_jeh", "numero", *CHAMPS_PLANIFICATION}
)

#: Cible d'un manque — l'éditeur que la ligne « À compléter » ouvre (PHA-10) — par liste du
#: résultat ; tout autre chemin ouvre la synthèse.
_CIBLES: Final[Mapping[str, CibleManque]] = {
    "phases": "phase",
    "livrables": "livrable",
    "elements_client": "element_client",
    "synthese": "synthese",
}

#: Un chemin de manque découpé (`libelles.segments`).
_Segments = Sequence[tuple[str, int | None]]


@dataclass(frozen=True, slots=True)
class ManqueClasse:
    """Un manque tel que l'écran le sert (PHA-10) : le manque, s'il bloque l'application, et
    l'élément à corriger — `cible` et `rang`, sa position dans la liste à partir de 0, `None`
    pour la liste entière ou la synthèse."""

    manque: Manque
    bloquant: bool
    cible: CibleManque
    rang: int | None


def _classe(manque: Manque, bloquant: bool, decoupe: _Segments) -> ManqueClasse:
    if not decoupe:
        return ManqueClasse(manque, bloquant, "synthese", None)
    nom, rang = decoupe[0]
    return ManqueClasse(manque, bloquant, _CIBLES.get(nom, "synthese"), rang)


def manques_bloquants(extraction: ExtractionPhasage) -> list[Manque]:
    """Ce sans quoi le JSON d'étude ne se calcule pas (PHA-10), calculé sur le résultat.

    - **Aucune phase** : un document qui n'en est pas un, ou une extraction qui a échoué sans le
      dire ; appliqué, il effacerait les phases du JSON (PHA-06 remplace intégralement).
    - **Une phase sans nombre de JEH** : le JSON calcule un prix de phase à partir de lui ; le
      remplacer par zéro produirait un devis faux (PHA-02 : rien n'est inféré).
    - **Une phase à 0** — 0 JEH, ou un prix du JEH nul — même offerte ou optionnelle : une
      phase gratuite se marque offerte et garde ses JEH (GEN-16).
    - **Une phase située ni en semaines ni en dates** (PHA-02).
    - **Deux phases du même numéro** : le JSON, qui y rattache les livrables (GEN-16), les
      refuserait à l'écriture.
    - **Un livrable ou un élément client rattaché à aucune phase** de l'étude (GEN-16) :
      appliqué, il ouvrirait une incohérence qui refuse toute génération (§15.23). Même règle
      que le contrôle du JSON (`coherence_json.controles_rattachement_en_echec`).

    Un manque du fournisseur au même chemin prête sa raison ; sinon, celle du backend — et
    toujours celle du backend pour un rattachement, qui nomme l'élément.
    """
    raisons = {manque.champ: manque.raison for manque in extraction.manques}
    bloquants: list[Manque] = []

    def ajouter(champ: str, raison: str, *, preter: bool = True) -> None:
        bloquants.append(
            Manque(champ=champ, raison=raisons.get(champ, raison) if preter else raison)
        )

    if not extraction.phases:
        ajouter("phases", RAISON_AUCUNE_PHASE)
    numeros: set[int] = set()
    for rang, phase in enumerate(extraction.phases):
        chemin = f"phases[{rang}]"
        for champ, regle in _bloquants_de_phase(phase):
            # Planification : le chemin que le fournisseur a déclaré, s'il en a déclaré un.
            declare = champ
            if regle is _NON_SITUEE:
                declare = next(
                    (nom for nom in CHAMPS_PLANIFICATION if f"{chemin}.{nom}" in raisons), champ
                )
            # Une phase à 0 garde la raison du backend : celle du fournisseur dirait le JEH
            # absent, et tairait que la phase peut être offerte.
            ajouter(f"{chemin}.{declare}", regle.raison, preter=regle is not _A_ZERO)
        if phase.numero in numeros:
            ajouter(f"{chemin}.numero", RAISON_NUMERO_EN_DOUBLE)
        numeros.add(phase.numero)
    non_rattaches = _non_rattaches(extraction)
    for rattachement in _RATTACHEMENTS:
        for element in non_rattaches[rattachement.liste]:
            ajouter(
                f"{rattachement.liste}[{element['position'] - 1}].{rattachement.champ}",
                rattachement.regle.raison.format(nom=rattachement.citer(element)),
                preter=False,
            )
    return bloquants


def _non_rattaches(extraction: ExtractionPhasage) -> dict[str, list[dict[str, Any]]]:
    """Par liste de `_RATTACHEMENTS`, ses éléments rattachés à aucune phase du résultat — sans
    phase, ou à une phase qu'il n'a pas —, en `{"position": n, "nom": …}` (position à partir
    de 1). La règle est celle du JSON d'étude (`coherence_json.controles_rattachement_en_echec`),
    et comme elle, un résultat sans phase n'a rien à quoi rattacher."""
    echecs = coherence_json.controles_rattachement_en_echec(
        extraction.model_dump(include={"phases", *(r.liste for r in _RATTACHEMENTS)})
    )
    return {r.liste: echecs.get(r.controle, {}).get(r.liste, []) for r in _RATTACHEMENTS}


def _bloquant_par_nature(decoupe: _Segments) -> bool:
    """Vrai si ce chemin désigne ce que les bloquants calculés couvrent : la liste des phases,
    le nombre de JEH, le prix du JEH, la planification ou le numéro d'une phase, ou le
    rattachement d'un livrable ou d'un élément client."""
    if not decoupe:
        return False
    liste, rang = decoupe[0]
    rattachement = next((r for r in _RATTACHEMENTS if r.liste == liste), None)
    if rattachement is not None:
        return rang is not None and len(decoupe) > 1 and decoupe[1][0] == rattachement.champ
    if liste != "phases":
        return False
    return rang is None or (len(decoupe) > 1 and decoupe[1][0] in _CHAMPS_BLOQUANTS)


def _reste_vide(extraction: ExtractionPhasage, decoupe: _Segments) -> bool:
    """Vrai si le champ que désigne ce chemin est encore vide dans le résultat — ou si le chemin
    ne désigne rien qu'on sache relire : un manque inconnu reste affiché plutôt que tu."""
    valeur: Any = extraction
    for nom, rang in decoupe:
        if not hasattr(valeur, nom):
            return True
        valeur = getattr(valeur, nom)
        if rang is not None:
            if not isinstance(valeur, list) or rang >= len(valeur):
                return True
            valeur = valeur[rang]
    return valeur is None or valeur == [] or valeur == ""


def manques_classes(extraction: ExtractionPhasage) -> list[ManqueClasse]:
    """Tous les manques d'un résultat, les bloquants d'abord (PHA-10), puis les facultatifs :
    ceux que le document déclare, hors bloquants, et que rien n'a comblés depuis — une
    correction de l'aperçu qui remplit le champ le fait quitter la liste."""
    classes = [
        _classe(manque, True, libelles.segments(manque.champ))
        for manque in manques_bloquants(extraction)
    ]
    for manque in extraction.manques:
        decoupe = libelles.segments(manque.champ)
        if not _bloquant_par_nature(decoupe) and _reste_vide(extraction, decoupe):
            classes.append(_classe(manque, False, decoupe))
    return classes


# --- Fiche de l'étude (PHA-09) ------------------------------------------------------------

#: Champs d'une phase du JSON d'étude que le document décide : ceux du schéma d'extraction. Ni
#: intervenants, ni ligne de la transaction, ni prix de phase calculé.
_CHAMPS_PHASE_DOCUMENT: Final[tuple[str, ...]] = tuple(PhaseExtraite.model_fields)


def valeurs_phase(phase: Any) -> dict[str, Any]:
    """Les valeurs d'une phase du JSON d'étude que le document décide (`_CHAMPS_PHASE_DOCUMENT`),
    telles que la fiche de l'étude les transmet et que l'aperçu de ce qui change les compare
    (PHA-09). Une phase située en semaines n'y porte que ses semaines : ses dates sont
    **calculées** depuis la signature (MET-06), pas écrites."""
    valeurs = {champ: getattr(phase, champ) for champ in _CHAMPS_PHASE_DOCUMENT}
    if phase.semaine_debut is not None and phase.semaine_fin is not None:
        valeurs["date_debut"] = valeurs["date_fin"] = None
    return valeurs


def fiche_etude(modele: EtudeJsonV6 | None) -> FicheEtude | None:
    """Ce que l'étude sait déjà (PHA-09) : les blocs du JSON que l'analyse écrit, dans la forme
    du résultat d'extraction — ou `None` si elle n'en sait rien, et l'analyse procède comme sur
    un premier phasage.

    Une phase située en semaines n'y porte que ses semaines (`valeurs_phase`) : transmettre ses
    dates calculées les ferait passer pour des dates du document. Un livrable n'y porte pas son
    identifiant (MET-20) : il se reconnaît à son nom, et l'application le lui rend
    (`etudes_json.reprendre_identifiants`).
    """
    if modele is None:
        return None
    fiche = FicheEtude.model_validate(
        {
            "synthese": modele.synthese.model_dump(),
            "phases": [valeurs_phase(phase) for phase in modele.phases],
            "livrables": [
                livrable.model_dump(include=set(LivrableExtrait.model_fields))
                for livrable in modele.livrables
            ],
            "elements_client": [
                element.model_dump(include=set(ElementClientExtrait.model_fields))
                for element in modele.elements_client
            ],
            "acompte": None if modele.acompte is None else modele.acompte.model_dump(),
            "type_client": modele.type_client,
        }
    )
    return None if fiche.vide else fiche


# --- Complément (PHA-04) ------------------------------------------------------------------


class PhaseRepartie(Protocol):
    """Ce qu'une phase apporte au contrôle de sa répartition : son numéro et ses JEH — une
    phase d'un résultat d'analyse (`PhaseExtraite`)."""

    @property
    def numero(self) -> int: ...

    @property
    def nb_jeh(self) -> int | None: ...


def erreurs_repartition(phases: Sequence[PhaseRepartie], repartition: Repartition) -> list[str]:
    """Ce qui rend une répartition saisie inapplicable, phase par phase (PHA-05).

    Une liste par phase ; dans chacune, un intervenant n'apparaît qu'une fois, et la somme de
    leurs JEH égale ceux de la phase (`etude_json.repartition_juste`, le prédicat même de
    l'écriture) — la CE et les RM ne peuvent pas se contredire. Même règle et **même
    rédaction** que l'écart `repartition_jeh_phase` du JSON
    (`redaction_incoherences.phrase_repartition`), phase nommée par son numéro : le refus de la
    saisie et l'incohérence qu'elle aurait ouverte se lisent mot pour mot pareil.
    """
    if len(repartition) != len(phases):
        return [
            f"La répartition décrit {len(repartition)} phase(s), l'analyse en compte {len(phases)}."
        ]
    erreurs: list[str] = []
    for phase, entrees in zip(phases, repartition, strict=True):
        if repartition_juste(phase.nb_jeh or 0, entrees):
            continue
        identifiants = [entree.hubspot_contact_id for entree in entrees]
        fautive = {
            "numero": phase.numero,
            "nb_jeh": phase.nb_jeh or 0,
            "nb_jeh_repartis": sum(entree.nb_jeh for entree in entrees),
            "doublons": sorted({i for i in identifiants if identifiants.count(i) > 1}),
        }
        erreurs.append(f"{phrase_repartition(fautive)}.")
    return erreurs


def realisants_hors_transaction(
    repartition: Repartition, intervenants: AbstractSet[str]
) -> set[str]:
    """Les contacts d'une répartition qui réalisent des JEH sans être intervenants de la
    transaction (PHA-05). À zéro JEH partout, un contact ne compte pas : il ne travaille sur
    aucune phase."""
    realisants = {jeh.hubspot_contact_id for phase in repartition for jeh in phase if jeh.nb_jeh}
    return realisants - intervenants


def intervenants_omis(repartition: Repartition, intervenants: AbstractSet[str]) -> frozenset[str]:
    """Les intervenants de la transaction qu'une répartition ne cite nulle part (PHA-05). Cité à
    0 JEH, un intervenant n'est pas omis (décision du 2026-10-21) : « tout à Jeanne » s'écrit
    Paul cité à 0. Lu par `repartition_a_revoir` et par le refus de la fenêtre de génération
    (`etudes_json.refuser_repartition_non_couvrante`)."""
    cites = {jeh.hubspot_contact_id for phase in repartition for jeh in phase}
    return frozenset(intervenants - cites)


@dataclass(frozen=True, slots=True)
class RepartitionARevoir:
    """Tout ce qui empêche une répartition saisie de s'appliquer à la transaction (PHA-05) —
    chaque constat, pas seulement le premier : la correction de l'aperçu d'une analyse refuse
    les deux derniers (`couverture_refusee`), et une somme fausse ne doit pas y masquer un
    contact hors transaction ou un intervenant omis.

    `erreurs` : les phases qui ne tombent pas juste (`erreurs_repartition`) ;
    `hors_transaction` : les contacts qui réalisent des JEH sans être intervenants ; `omis` :
    les intervenants de la transaction que la répartition ne cite nulle part.
    """

    erreurs: tuple[str, ...]
    hors_transaction: frozenset[str]
    omis: frozenset[str]

    @property
    def motif(self) -> str | None:
        """Le premier constat, dans l'ordre du contrôle — `None` si la répartition s'applique."""
        if self.erreurs:
            return REPARTITION_PHASES
        if self.hors_transaction:
            return REPARTITION_CONTACT
        if self.omis:
            return REPARTITION_INTERVENANT_OMIS
        return None


def repartition_a_revoir(
    phases: Sequence[PhaseRepartie], repartition: Repartition, intervenants: AbstractSet[str]
) -> RepartitionARevoir:
    """Le verdict d'une répartition saisie face à la transaction (PHA-05). **Le** contrôle de
    la saisie d'une analyse : celle de la fenêtre de répartition, relue par `completer`, et
    celle d'une correction de l'aperçu (`analyse_phasage._repartition_corrigee`). La fenêtre
    de génération n'en lit que l'omission (`intervenants_omis`, la même fonction).

    `motif`, dans l'ordre : une phase qui ne tombe pas juste (`REPARTITION_PHASES`) ; des JEH
    donnés à un contact qui n'est plus intervenant (`REPARTITION_CONTACT` — cité à 0 partout,
    il ne compte pas) ; un intervenant de la transaction que la répartition ne cite nulle part
    (`REPARTITION_INTERVENANT_OMIS`) : elle cite chacun d'eux au moins une fois, **0 JEH
    compris** (décision du 2026-10-21) — une saisie d'avant l'ajout de Paul dans HubSpot ne lui
    donne pas 0 en silence.
    """
    return RepartitionARevoir(
        erreurs=tuple(erreurs_repartition(phases, repartition)),
        hors_transaction=frozenset(realisants_hors_transaction(repartition, intervenants)),
        omis=intervenants_omis(repartition, intervenants),
    )


def couverture_refusee(verdict: RepartitionARevoir, intervenants: AbstractSet[str]) -> bool:
    """La correction de l'aperçu d'une analyse doit-elle être refusée pour ce verdict
    (décision du 2026-10-21) ? Oui si la répartition donne des JEH à un contact qui n'est pas
    intervenant de la transaction relue, ou si, à plusieurs intervenants, elle en omet un. La
    fenêtre de génération ne refuse que l'omission (`intervenants_omis`, lu par `etudes_json.
    refuser_repartition_non_couvrante`) : des JEH hors transaction y sont enregistrés puis
    signalés, comme toute incohérence (MET-17).

    Avec un seul intervenant, il n'y a pas de saisie — il reçoit tous les JEH d'une phase
    renvoyée sans répartition —, et une omission ne dit rien. Les phases qui ne tombent pas
    juste (`verdict.erreurs`) ne comptent pas ici : chaque voie en décide.
    """
    return bool(verdict.hors_transaction or (len(intervenants) > 1 and verdict.omis))


def _jeh_a_l_unique(nb_jeh: int | None, contact_id: str) -> list[IntervenantPhase]:
    """Tous les JEH d'une phase à l'unique intervenant (PHA-05) ; personne sur une phase sans
    JEH."""
    return [IntervenantPhase(hubspot_contact_id=contact_id, nb_jeh=nb_jeh)] if nb_jeh else []


def _repartition_unique(extraction: ExtractionPhasage, contact_id: str) -> Repartition:
    """Tous les JEH de chaque phase à l'unique intervenant de la transaction."""
    return [_jeh_a_l_unique(phase.nb_jeh, contact_id) for phase in extraction.phases]


def _ecart(code: str, etic_docs: Any = None, hubspot: Any = None) -> dict[str, Any]:
    """Forme commune des écarts : un code et ses valeurs brutes, que
    `redaction_incoherences.rediger_ecart` rédige au moment de les servir."""
    return {"ecart": code, "valeurs": {"etic_docs": etic_docs, "hubspot": hubspot}}


def completer(
    extraction: ExtractionPhasage,
    contacts: Sequence[ContactAssocie],
    saisie: Repartition | None,
    *,
    prix_jeh_defaut: float,
) -> tuple[Complement, list[dict[str, Any]]]:
    """Complète le résultat depuis les paramètres et la transaction, et dit ce qui l'empêche
    (PHA-04).

    - **Prix du JEH** : `prix_jeh_defaut`, le réglage des paramètres (ADM-04), pour les phases
      dont le résultat ne donne pas le prix — jamais un écart : l'analyse le signale
      (`prix_par_defaut`), et l'aperçu le corrige phase par phase.
    - **Intervenants** : les contacts « Intervenant.e » de la transaction. Aucun, c'est un
      écart ; un seul, il réalise tous les JEH ; plusieurs, la répartition saisie s'applique si
      elle est juste, cite chacun d'eux et ne donne de JEH qu'à eux
      (`repartition_a_revoir`) — sinon, elle est à saisir. Elle est rendue telle que saisie,
      intervenants à 0 compris : la validation du JSON d'étude, seule juge à l'écriture, les
      retire d'une répartition juste (`etude_json.v6.intervenants_ecrits`).
    """
    intervenants = tuple(coherence_json.identifiants_par_role(contacts)["intervenants"])
    ecarts: list[dict[str, Any]] = []

    repartition: Repartition | None = None
    if not intervenants:
        ecarts.append(_ecart(ECART_AUCUN_INTERVENANT))
    elif len(intervenants) == 1:
        repartition = _repartition_unique(extraction, intervenants[0])
    elif saisie is None:
        ecarts.append(_ecart(ECART_REPARTITION_A_SAISIR, REPARTITION_A_SAISIR, len(intervenants)))
    elif motif := repartition_a_revoir(extraction.phases, saisie, set(intervenants)).motif:
        # Les phases ont changé depuis la saisie (un « compléter »), ou les intervenants de la
        # transaction : un contact retiré y réalise des JEH, un intervenant ajouté n'y est pas.
        ecarts.append(_ecart(ECART_REPARTITION_A_SAISIR, motif, len(intervenants)))
    else:
        repartition = saisie

    return Complement(prix_jeh_defaut, intervenants, repartition), ecarts


@dataclass(frozen=True, slots=True)
class PrixParDefaut:
    """Le prix du JEH par défaut du complément, et les numéros des phases qui le reçoivent."""

    prix_jeh: float
    phases: list[int]


def prix_par_defaut(
    extraction: ExtractionPhasage, complement: Complement | None
) -> PrixParDefaut | None:
    """Le prix du JEH par défaut et les phases qui le reçoivent — celles dont le résultat ne
    donne pas le prix —, ou `None` s'il n'y en a pas (PHA-04).

    L'avertissement que l'admin et la carte affichent avec l'analyse : non bloquant, il dit d'où
    vient le prix des phases que le commercial n'a pas chiffrées. Une phase dont le prix est
    corrigé dans l'aperçu (`extraction_corrigee`) en sort.
    """
    if complement is None or complement.prix_jeh is None:
        return None
    phases = [phase.numero for phase in extraction.phases if phase.prix_jeh is None]
    return PrixParDefaut(complement.prix_jeh, phases) if phases else None


# --- Blocs (PHA-06) -----------------------------------------------------------------------


def blocs_phasage(extraction: ExtractionPhasage, complement: Complement) -> dict[str, Any]:
    """Les blocs de provenance phasage du JSON d'étude (§5.4), prêts à être fusionnés.

    Recopie lisible, et non table de correspondance : les noms de champs du schéma
    d'extraction sont **ceux du JSON d'étude** partout où le contenu est le même. Le complément
    fournit ce que le document ne dit pas : le prix du JEH d'une phase qui n'en écrit pas, et
    ses intervenants. Les semaines ne sont recopiées que par paire : une phase située en
    semaines a ses dates **calculées** par le JSON depuis la signature (MET-06).

    Suppose le complément établi et les manques levés : l'appelant ne construit ces blocs
    qu'une fois l'analyse jugée applicable.
    """
    repartition = repartition_persistee(complement.repartition or [])
    phases = []
    for rang, phase in enumerate(extraction.phases):
        prix_jeh = phase.prix_jeh if phase.prix_jeh is not None else complement.prix_jeh
        phases.append(
            {
                "numero": phase.numero,
                "titre": phase.titre,
                "description": phase.description,
                "nb_jeh": phase.nb_jeh or 0,
                "prix_jeh": prix_jeh or 0.0,
                "semaine_debut": phase.semaine_debut if phase.en_semaines else None,
                "semaine_fin": phase.semaine_fin if phase.en_semaines else None,
                "date_debut": phase.date_debut,
                "date_fin": phase.date_fin,
                "intervenants": repartition[rang] if rang < len(repartition) else [],
                "offerte": phase.offerte,
                "optionnelle": phase.optionnelle,
            }
        )
    # Les livrables portent leur phase de rattachement (GEN-16), pas d'identifiant : celui-ci
    # est repris ou attribué à l'écriture (`etudes_json.payload_avec_phasage`, MET-20).
    blocs: dict[str, Any] = {
        "synthese": extraction.synthese.model_dump(),
        "phases": phases,
        "livrables": [livrable.model_dump() for livrable in extraction.livrables],
        "elements_client": [element.model_dump() for element in extraction.elements_client],
    }
    # L'acompte et le type de client du document remplacent leurs blocs (PHA-09) ; absents, la
    # clé l'est aussi et l'étude garde les siens. Un pourcentage que le document n'écrit pas est
    # repris à l'écriture (`etudes_json.payload_avec_phasage`).
    if extraction.acompte is not None:
        blocs["acompte"] = extraction.acompte.model_dump()
    if extraction.type_client is not None:
        blocs["type_client"] = extraction.type_client
    return blocs


# --- Correction des phases et des livrables (PHA-06, GEN-17) -------------------------------

#: Champ d'une phase que seul l'aperçu d'une analyse corrige (`extraction_corrigee`) : le prix
#: du JEH, `null` pour le prix par défaut (PHA-04). La fenêtre de génération ne le corrige pas.
CHAMP_PRIX_JEH: Final[str] = "prix_jeh"

#: Champs d'une phase que l'éditeur corrige partout : ceux de `PhaseCorrigeeIn`, hors `origine`,
#: qui désigne la phase sans en être un champ, et hors `CHAMP_PRIX_JEH`. Les autres — numéro,
#: dates — restent ceux de la phase en place : les dates se calculent depuis la signature
#: (MET-06).
CHAMPS_PHASE_CORRIGES: Final[tuple[str, ...]] = tuple(
    champ for champ in PhaseCorrigeeIn.model_fields if champ not in ("origine", CHAMP_PRIX_JEH)
)

#: Ce qu'une phase ajoutée à un résultat d'analyse porte hors des champs corrigés : le prix du
#: JEH par défaut (PHA-04), sauf correction, et pas de dates, que le document ne donne pas.
_PHASE_AJOUTEE: Final[Mapping[str, Any]] = {"prix_jeh": None, "date_debut": None, "date_fin": None}

MESSAGE_AUCUNE_PHASE: Final[str] = "Gardez au moins une phase."
MESSAGE_LISTES_AVEC_PHASES: Final[str] = (
    "Des phases ajoutées ou retirées s'envoient avec les livrables et les éléments client, "
    "dont les rattachements suivent leur nouvelle numérotation."
)
MESSAGE_PHASE_NON_SITUEE: Final[str] = (
    "La phase {numero} n'est située ni en semaines ni en dates : donnez ses semaines."
)
MESSAGE_PHASE_SANS_JEH: Final[str] = "Donnez le nombre de JEH de la phase {numero}."
MESSAGE_PHASE_A_ZERO: Final[str] = (
    "La phase {numero} ne peut pas être à 0 : donnez ses JEH et son prix, et marquez-la offerte "
    "si elle est gratuite."
)
MESSAGE_LIVRABLE_SANS_PHASE: Final[str] = "Rattachez le livrable {nom} à la phase qui le produit."
MESSAGE_ELEMENT_CLIENT_SANS_PHASE: Final[str] = "Rattachez l'élément {nom} à au moins une phase."


@dataclass(frozen=True, slots=True)
class _Regle:
    """Un bloquant d'une phase (PHA-10) : la raison que « À compléter » affiche, et le message
    du refus d'une correction qui l'ajouterait (PHA-06)."""

    raison: str
    message: str


_SANS_JEH: Final = _Regle(RAISON_JEH_PHASE_ABSENT, MESSAGE_PHASE_SANS_JEH)
_A_ZERO: Final = _Regle(RAISON_PHASE_A_ZERO, MESSAGE_PHASE_A_ZERO)
_NON_SITUEE: Final = _Regle(RAISON_PLANIFICATION_ABSENTE, MESSAGE_PHASE_NON_SITUEE)


def _element_cite(element: Mapping[str, Any]) -> str:
    """`« Charte »` : un élément client, qui n'a pas de numéro, par son nom."""
    return f"« {element.get('nom') or 'sans nom'} »"


@dataclass(frozen=True, slots=True)
class _Rattachement:
    """Le rattachement à une phase d'une liste du résultat (GEN-16) : le champ qui le porte, le
    contrôle du JSON qui le juge, sa règle — `{nom}` : l'élément, tel que `citer` le nomme."""

    liste: str
    champ: str
    controle: str
    regle: _Regle
    citer: Callable[[Mapping[str, Any]], str]


_RATTACHEMENTS: Final[tuple[_Rattachement, ...]] = (
    _Rattachement(
        "livrables",
        "phase",
        CONTROLE_LIVRABLE_SANS_PHASE,
        _Regle(RAISON_LIVRABLE_SANS_PHASE, MESSAGE_LIVRABLE_SANS_PHASE),
        livrable_cite,
    ),
    _Rattachement(
        "elements_client",
        "phases",
        CONTROLE_ELEMENT_CLIENT_SANS_PHASE,
        _Regle(RAISON_ELEMENT_CLIENT_SANS_PHASE, MESSAGE_ELEMENT_CLIENT_SANS_PHASE),
        _element_cite,
    ),
)


#: Un bloquant constaté : le champ de la phase qui le porte, et sa règle.
_Bloquant = tuple[str, _Regle]


def _chiffrage(*, nb_jeh: int | None, prix_jeh: float | None) -> _Bloquant | None:
    """Le bloquant du chiffrage d'une phase, s'il en a un : pas de nombre de JEH, ou une phase
    **à 0** — 0 JEH, ou un prix du JEH nul (`None` : le prix par défaut, jamais nul, ADM-04).
    Aucune phase n'est à 0, offerte ou optionnelle comprise : une phase gratuite se marque
    offerte, et garde ses JEH, que comptent les JEH par intervenant et la rétribution (GEN-16).
    Une phase facturée à 0 abaisserait aussi le montant écrit dans HubSpot sans le dire."""
    if nb_jeh is None:
        return ("nb_jeh", _SANS_JEH)
    if nb_jeh == 0 or prix_jeh == 0:
        return ("nb_jeh" if nb_jeh == 0 else "prix_jeh", _A_ZERO)
    return None


def _bloquants_de_phase(phase: PhaseExtraite) -> list[_Bloquant]:
    """Les bloquants d'une phase de résultat — la seule liste des règles, que
    `manques_bloquants` affiche et que `_refuser_nouveaux_bloquants` refuse. Le numéro en
    double, qui tient à deux phases, est jugé à part ; la non-planification est portée par
    `semaine_debut`, à défaut du chemin que le fournisseur a déclaré (`manques_bloquants`)."""
    chiffrage = _chiffrage(nb_jeh=phase.nb_jeh, prix_jeh=phase.prix_jeh)
    bloquants = [chiffrage] if chiffrage is not None else []
    if not phase.planifiee:
        bloquants.append(("semaine_debut", _NON_SITUEE))
    return bloquants


#: `details.errors[0].type` d'une correction qui n'a pas autant de phases que ce qu'elle corrige.
TYPE_NOMBRE_DE_PHASES: Final[str] = "nombre_de_phases"
MESSAGE_NOMBRE_DE_PHASES: Final[str] = (
    "Les phases ont changé depuis l'ouverture de l'éditeur : rouvrez-le."
)

#: Ce que l'éditeur renvoie et qu'un résultat d'analyse ne porte pas : la répartition des JEH
#: est la saisie de PHA-05, rangée à part ; l'identifiant d'un livrable s'attribue à
#: l'application (MET-20), qui le reprend à son nom.
_HORS_EXTRACTION: Final[frozenset[str]] = frozenset({"intervenants", "id"})


def appliquer_corrections(
    actuelles: Mapping[str, Any],
    *,
    phases: Sequence[Mapping[str, Any]] | None,
    livrables: Sequence[Mapping[str, Any]] | None,
    elements_client: Sequence[Mapping[str, Any]] | None = None,
    intervenants: Sequence[str] = (),
    dates_calculees: bool = True,
) -> dict[str, Any]:
    """Les données `actuelles` — payload du JSON d'étude ou résultat d'analyse — dont les
    phases, les livrables et les éléments à fournir par le client sont corrigés (GEN-17,
    PHA-06). Fusion seule : ni validation ni écriture.

    Les phases se corrigent **à leur place** : autant que `actuelles` en porte, chacune ne
    remplaçant que `CHAMPS_PHASE_CORRIGES` — sinon `422` sur `phases`. Les livrables et les
    éléments client sont remplacés en entier, dans leur nouvel ordre, ces derniers avec leurs
    phases (GEN-16). Une liste `None` n'est pas touchée.

    `intervenants` : ceux de l'étude. Un seul, il réalise tous les JEH (PHA-05) : une phase
    renvoyée sans répartition la reçoit ici, comme `completer` la donne à une analyse. Les
    intervenants à 0 JEH restent tels qu'envoyés : la validation du JSON les retire d'une
    répartition juste (`etude_json.v6.intervenants_ecrits`), après ce choix — `[{A, 0}]` sur
    une phase de 5 JEH n'est pas « sans répartition », c'est une somme fausse, signalée.

    `dates_calculees` : vrai pour le JSON d'étude, où les dates d'une phase planifiée en
    semaines se calculent depuis la signature (MET-06, `v4.appliquer_calculs`). Une correction
    qui en efface les semaines efface donc aussi ces dates, sans quoi elles survivraient à
    leur source ; des semaines changées les font recalculer à la validation. Faux pour un
    résultat d'analyse, dont les dates sont celles que le document écrit.
    """
    donnees = dict(actuelles)
    if phases is not None:
        en_place = actuelles.get("phases") or []
        if len(phases) != len(en_place):
            raise champ_refuse("phases", MESSAGE_NOMBRE_DE_PHASES, type_=TYPE_NOMBRE_DE_PHASES)
        donnees["phases"] = []
        for actuelle, corrigee in zip(en_place, phases, strict=True):
            phase = dict(actuelle) | {champ: corrigee[champ] for champ in CHAMPS_PHASE_CORRIGES}
            if (
                dates_calculees
                and actuelle.get("semaine_debut") is not None
                and phase["semaine_debut"] is None
            ):
                phase["date_debut"] = phase["date_fin"] = None
            if len(intervenants) == 1 and not phase["intervenants"]:
                jeh = _jeh_a_l_unique(phase["nb_jeh"], intervenants[0])
                phase["intervenants"] = [entree.model_dump() for entree in jeh]
            donnees["phases"].append(phase)
    if livrables is not None:
        donnees["livrables"] = [dict(livrable) for livrable in livrables]
    if elements_client is not None:
        donnees["elements_client"] = [dict(element) for element in elements_client]
    return donnees


def refuser_phases_non_chiffrees(phases: Sequence[Mapping[str, Any]]) -> None:
    """Refuse en `422` sur `phases` la première phase d'un payload corrigé
    (`appliquer_corrections`, fenêtre de génération) sans nombre de JEH, ou à 0 JEH
    (`_chiffrage`) : la correction est écrite dans le JSON et dans HubSpot (MET-19). Une phase
    que le JSON portait déjà à 0 est refusée aussi : la fenêtre en saisit les JEH, elle la répare
    plutôt que de la réécrire. Le prix du JEH n'est pas jugé : la fenêtre ne le corrige pas
    (PHA-06), elle ne saurait donc réparer celui qu'elle refuserait."""
    for phase in phases:
        bloquant = _chiffrage(nb_jeh=phase.get("nb_jeh"), prix_jeh=None)
        if bloquant is not None:
            raise champ_refuse(
                "phases", bloquant[1].message.format(numero=phase["numero"]), type_="value_error"
            )


def repartition_du_payload(phases: Sequence[Mapping[str, Any]]) -> Repartition:
    """La répartition de phases corrigées (`appliquer_corrections`) telle qu'envoyée, **0 JEH
    compris** : de quoi la juger (`repartition_a_revoir`, `intervenants_omis`) avant que la
    validation du JSON d'étude n'en retire les zéros — et, avec eux, la trace de qui a été
    cité."""
    return [
        [IntervenantPhase.model_validate(entree) for entree in phase.get("intervenants") or []]
        for phase in phases
    ]


def _hors_extraction(elements: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Les éléments fusionnés, sans ce qu'un résultat d'analyse ne porte pas."""
    return [
        {champ: valeur for champ, valeur in element.items() if champ not in _HORS_EXTRACTION}
        for element in elements
    ]


def extraction_corrigee(
    extraction: ExtractionPhasage,
    *,
    phases: Sequence[Mapping[str, Any]] | None,
    livrables: Sequence[Mapping[str, Any]] | None,
    elements_client: Sequence[Mapping[str, Any]] | None = None,
    phases_modulables: bool = False,
) -> ExtractionPhasage:
    """Le résultat d'une analyse, corrigé dans son aperçu avant confirmation (PHA-06, GEN-17).

    La fusion de la fenêtre de génération (`appliquer_corrections`), à une différence près :
    un résultat ne porte ni la répartition des JEH — saisie à part, l'appelant la contrôle
    (PHA-05) —, ni l'identifiant d'un livrable, attribué à l'application (MET-20). Les éléments
    client s'y corrigent tels quels, phases comprises (GEN-16). Les manques déclarés par le
    document restent ceux du document.

    Le **prix du JEH** se corrige ici seulement (PHA-04) : une phase envoyée avec `prix_jeh` le
    prend — `None`, le prix par défaut des paramètres —, une phase envoyée sans garde celui en
    place (l'appelant ne met la clé que si le client l'a écrite).

    `phases_modulables` (décision du 2026-10-27) : les phases envoyées portent leur `origine`,
    même nulle — l'appelant le lit sur ce que le client a écrit, pas sur la valeur ; elles
    s'ajoutent et se retirent (`_phases_reconstruites`). Sinon, elles se corrigent à leur place,
    comme dans la fenêtre — ce que renvoie une carte d'avant cette décision. Les manques
    déclarés par le document suivent leur phase : renumérotés avec elle, retirés avec elle.

    Une correction ne peut pas **ajouter** de manque bloquant (PHA-06, PHA-10) — une phase
    ajoutée sans semaines, une phase située qui ne l'est plus, une phase chiffrée qui ne l'est
    plus : refusée en `422` sur `phases` (`_refuser_nouveaux_bloquants`) ; un livrable ou un
    élément client qui ne l'était pas rattaché à aucune phase : refusée sur sa liste
    (`_refuser_nouveaux_non_rattaches`). Elle peut en laisser : une analyse incomplète se comble
    un élément à la fois.
    """
    actuelles = extraction.model_dump()
    origines: list[int | None] = list(range(len(extraction.phases)))
    if phases is not None and phases_modulables:
        # Les rattachements désignent les phases renumérotées : une liste omise garderait les
        # numéros d'avant, et rattacherait ses éléments à une autre phase, ou à aucune.
        if livrables is None or elements_client is None:
            raise champ_refuse("phases", MESSAGE_LISTES_AVEC_PHASES, type_="value_error")
        actuelles["phases"] = _phases_reconstruites(actuelles["phases"], phases)
        rangs = {phase.numero: rang for rang, phase in enumerate(extraction.phases)}
        origines = [
            None if phase.get("origine") is None else rangs[phase["origine"]] for phase in phases
        ]
        actuelles["manques"] = _manques_suivant_les_phases(actuelles["manques"], origines)
    donnees = appliquer_corrections(
        actuelles,
        phases=phases,
        livrables=livrables,
        elements_client=elements_client,
        dates_calculees=False,
    )
    if phases is not None:
        for phase, envoyee in zip(donnees["phases"], phases, strict=True):
            if CHAMP_PRIX_JEH in envoyee:
                phase[CHAMP_PRIX_JEH] = envoyee[CHAMP_PRIX_JEH]
    for liste, corrigee in (("phases", phases), ("livrables", livrables)):
        if corrigee is not None:
            donnees[liste] = _hors_extraction(donnees[liste])
    try:
        corrigee = ExtractionPhasage.model_validate(donnees)
    except ValidationError as exc:
        envoyees = (
            ("phases", phases),
            ("livrables", livrables),
            ("elements_client", elements_client),
        )
        raise champ_refuse(
            next((nom for nom, liste in envoyees if liste is not None), "phases"),
            f"La correction est invalide : {exc.errors()[0]['msg']}",
            type_="value_error",
        ) from exc
    if phases is not None:
        _refuser_nouveaux_bloquants(extraction, corrigee, origines)
    _refuser_nouveaux_non_rattaches(extraction, corrigee)
    return corrigee


def _manques_suivant_les_phases(
    manques_: Sequence[Mapping[str, Any]], origines: Sequence[int | None]
) -> list[dict[str, Any]]:
    """Les manques du document, leurs chemins de phase renumérotés (`phases[i]` devient le rang
    de la phase qui vient de `i`) ; ceux d'une phase retirée disparaissent avec elle."""
    nouveaux = {origine: rang for rang, origine in enumerate(origines) if origine is not None}
    suivis = []
    for manque in manques_:
        decoupe = libelles.segments(manque["champ"])
        if not decoupe or decoupe[0][0] != "phases" or decoupe[0][1] is None:
            suivis.append(dict(manque))
        elif (rang := nouveaux.get(decoupe[0][1])) is not None:
            suite = "".join(
                f".{nom}" if indice is None else f".{nom}[{indice}]" for nom, indice in decoupe[1:]
            )
            suivis.append({**manque, "champ": f"phases[{rang}]{suite}"})
    return suivis


def _phases_reconstruites(
    actuelles: Sequence[Mapping[str, Any]], phases: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Les phases en place, dans l'ordre et au nombre de la correction (PHA-06, 2026-10-27).

    Chaque entrée reprend la phase en place que son `origine` désigne — numéro, prix du JEH,
    dates — ou, sans origine, une phase ajoutée (`_PHASE_AJOUTEE`) ; les champs corrigés y
    sont ensuite fusionnés (`appliquer_corrections`). Les phases sont renumérotées dans leur
    ordre : les livrables et les éléments client de la correction désignent ces numéros. Une
    origine inconnue ou citée deux fois — un éditeur ouvert sur un résultat qui a changé
    depuis — est refusée en `422`, comme une liste qui n'a plus le nombre de phases attendu.
    """
    en_place = {phase["numero"]: phase for phase in actuelles}
    origines = [phase.get("origine") for phase in phases]
    citees = [origine for origine in origines if origine is not None]
    if len(set(citees)) != len(citees) or not set(citees) <= en_place.keys():
        raise champ_refuse("phases", MESSAGE_NOMBRE_DE_PHASES, type_=TYPE_NOMBRE_DE_PHASES)
    return [
        {**(en_place[origine] if origine is not None else _PHASE_AJOUTEE), "numero": rang}
        for rang, origine in enumerate(origines, start=1)
    ]


def _refuser_nouveaux_bloquants(
    avant: ExtractionPhasage, corrigee: ExtractionPhasage, origines: Sequence[int | None]
) -> None:
    """Refuse en `422` une correction qui ajoute un manque bloquant (PHA-06, PHA-10) : aucune
    phase, ou un bloquant de phase (`_bloquants_de_phase`) qu'elle ne portait pas — ajoutée
    (`origine` nulle), ou venue d'une phase qui ne l'avait pas. Enregistrée, elle ferait d'une
    analyse prête une analyse incomplète. Un bloquant que la phase d'origine portait déjà reste
    admis : l'analyse incomplète se comble un élément à la fois, et la correction d'une phase
    n'oblige pas à combler celles des autres.

    `origines` : pour chaque phase corrigée, le rang de la phase d'`avant` dont elle vient."""
    if not corrigee.phases:
        raise champ_refuse("phases", MESSAGE_AUCUNE_PHASE, type_="value_error")
    for phase, origine in zip(corrigee.phases, origines, strict=True):
        deja = set() if origine is None else set(_bloquants_de_phase(avant.phases[origine]))
        for bloquant in _bloquants_de_phase(phase):
            if bloquant not in deja:
                _, regle = bloquant
                raise champ_refuse(
                    "phases", regle.message.format(numero=phase.numero), type_="value_error"
                )


def _refuser_nouveaux_non_rattaches(avant: ExtractionPhasage, corrigee: ExtractionPhasage) -> None:
    """Refuse en `422` une correction qui laisse rattaché à aucune phase un livrable, ou un
    élément client, qui ne l'était pas (PHA-10) : comme un bloquant de phase ajouté, elle
    ferait d'une analyse prête une analyse incomplète. Ceux qui l'étaient déjà restent admis ;
    un résultat qui n'avait aucune phase n'avait rien à quoi rattacher, et la correction qui
    lui en donne n'oblige pas à tout rattacher d'un coup.

    Ni livrable ni élément n'a d'identifiant dans un résultat : ils se reconnaissent à leur
    nom, et le refus nomme le premier qui n'était pas déjà sans phase."""
    if not avant.phases:
        return
    deja, apres = _non_rattaches(avant), _non_rattaches(corrigee)
    for rattachement in _RATTACHEMENTS:
        restants = Counter(element["nom"] for element in deja[rattachement.liste])
        for element in apres[rattachement.liste]:
            if restants[element["nom"]] > 0:
                restants[element["nom"]] -= 1
                continue
            raise champ_refuse(
                rattachement.liste,
                rattachement.regle.message.format(nom=rattachement.citer(element)),
                type_="value_error",
            )

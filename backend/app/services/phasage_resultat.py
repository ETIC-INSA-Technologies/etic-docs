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
   éléments client — prêts à être fusionnés dans un payload ;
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

from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Any, Final, Protocol

from pydantic import TypeAdapter, ValidationError

from app.core.constants import ECART_AUCUN_INTERVENANT, ECART_REPARTITION_A_SAISIR
from app.core.errors import champ_refuse
from app.integrations.hubspot import ContactAssocie
from app.schemas.corrections import PhaseCorrigeeIn
from app.schemas.etude_json import IntervenantPhase, repartition_juste
from app.schemas.extraction_phasage import ExtractionPhasage, Manque
from app.services import coherence_json
from app.services.redaction_incoherences import phrase_repartition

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


# --- Manques ------------------------------------------------------------------------------


def manques_d_application(extraction: ExtractionPhasage) -> list[Manque]:
    """Manques que le **JSON d'étude** impose en plus de ceux du document (PHA-02, MET-06).

    Le schéma d'extraction décrit ce que le document dit, et accepte donc un nombre de JEH nul.
    Le JSON d'étude, lui, calcule un prix de phase à partir de lui : sans lui, la phase ne
    s'écrit pas. Le déclarer manquant ici plutôt que de le remplacer par zéro est exactement la
    règle de PHA-02 — rien n'est inféré, et un devis à 0 € n'est pas un devis.

    Le cas le plus grave qu'ils couvrent est l'**absence totale de phases** : voir
    `RAISON_AUCUNE_PHASE`.

    Ils ne sont **pas** ajoutés au résultat conservé : celui-ci reste ce que le fournisseur a
    rendu. Ils s'ajoutent à sa liste de manques au moment de l'afficher et de décider de l'état.
    """
    manques: list[Manque] = []
    declares = {manque.champ for manque in extraction.manques}
    if not extraction.phases and "phases" not in declares:
        manques.append(Manque(champ="phases", raison=RAISON_AUCUNE_PHASE))
    for rang, phase in enumerate(extraction.phases):
        if phase.nb_jeh is None and f"phases[{rang}].nb_jeh" not in declares:
            manques.append(Manque(champ=f"phases[{rang}].nb_jeh", raison=RAISON_JEH_PHASE_ABSENT))
    return manques


def manques(extraction: ExtractionPhasage) -> list[Manque]:
    """Tous les manques d'un résultat : ceux du document, puis ceux de l'application."""
    return [*extraction.manques, *manques_d_application(extraction)]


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
      retire d'une répartition juste (`etude_json.v5.intervenants_ecrits`).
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
    return {
        "synthese": extraction.synthese.model_dump(),
        "phases": phases,
        "livrables": [livrable.model_dump() for livrable in extraction.livrables],
        "elements_client": [element.model_dump() for element in extraction.elements_client],
    }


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
    répartition juste (`etude_json.v5.intervenants_ecrits`), après ce choix — `[{A, 0}]` sur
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
    comme dans la fenêtre — ce que renvoie une carte d'avant cette décision. Une correction ne
    peut pas laisser l'analyse prête mais incomplète : elle est refusée en `422` sur `phases`
    (`_exiger_phases_completes`).
    """
    actuelles = extraction.model_dump()
    if phases is not None and phases_modulables:
        # Les rattachements désignent les phases renumérotées : une liste omise garderait les
        # numéros d'avant, et rattacherait ses éléments à une autre phase, ou à aucune.
        if livrables is None or elements_client is None:
            raise champ_refuse("phases", MESSAGE_LISTES_AVEC_PHASES, type_="value_error")
        actuelles["phases"] = _phases_reconstruites(actuelles["phases"], phases)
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
        _exiger_phases_completes(corrigee)
    return corrigee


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


def _exiger_phases_completes(corrigee: ExtractionPhasage) -> None:
    """Refuse en `422` une correction qui rendrait le résultat incomplet (PHA-02). Enregistrée,
    elle laisserait une analyse prête sans aperçu, que la confirmation renverrait à l'état
    incomplet.

    La décision est celle de l'analyse (`manques`) ; seul le message est propre à la correction,
    qui nomme les deux cas qu'elle peut créer — aucune phase, une phase non située. Une analyse
    prête n'a aucun manque : tout manque restant vient de la correction."""
    restants = manques(corrigee)
    if not restants:
        return
    if not corrigee.phases:
        raise champ_refuse("phases", MESSAGE_AUCUNE_PHASE, type_="value_error")
    for phase in corrigee.phases:
        if not phase.planifiee:
            raise champ_refuse(
                "phases",
                MESSAGE_PHASE_NON_SITUEE.format(numero=phase.numero),
                type_="value_error",
            )
    raise champ_refuse(
        "phases",
        f"La correction laisse l'analyse incomplète : {restants[0].raison}",
        type_="value_error",
    )

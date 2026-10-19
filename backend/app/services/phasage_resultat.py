"""Ce qu'un résultat d'extraction devient — complément, blocs, écarts (PHA-04, PHA-06).

Module **pur** : aucun accès base, aucun appel sortant, aucune écriture. Il ne fait que
transformer un `ExtractionPhasage` (ce que l'IA a rendu — `schemas/extraction_phasage.py`) en
trois choses, à partir de la transaction et de ses contacts que l'appelant lui passe :

1. un **complément** de ce qu'un phasage n'écrit pas (amendement du 2026-10-05) : le prix du
   JEH, tiré de la transaction quand le document ne le donne pas, et les intervenants de chaque
   phase avec leurs JEH, pris parmi les contacts « Intervenant.e » de la transaction — tous les
   JEH à l'unique intervenant, ou la répartition saisie par l'utilisateur s'ils sont plusieurs ;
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
from dataclasses import dataclass
from typing import Any, Final

from pydantic import TypeAdapter, ValidationError

from app.core.constants import (
    ECART_AUCUN_INTERVENANT,
    ECART_PRIX_JEH_INDETERMINE,
    ECART_REPARTITION_A_SAISIR,
)
from app.integrations.hubspot import ContactAssocie
from app.schemas.etude_json import IntervenantPhase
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
#: tombe plus juste sur les phases, ou elle donne des JEH à un contact qui n'est plus
#: intervenant. Rédigée par `redaction_incoherences`.
REPARTITION_A_SAISIR: Final[str] = "a_saisir"
REPARTITION_PHASES: Final[str] = "phases_modifiees"
REPARTITION_CONTACT: Final[str] = "contact_desassocie"

#: Répartition des JEH : pour chaque phase, dans l'ordre du résultat, ses intervenants — la
#: forme même des intervenants d'une phase du JSON d'étude (`IntervenantPhase`), qui l'écrira.
Repartition = list[list[IntervenantPhase]]

_ADAPTATEUR_REPARTITION: Final[TypeAdapter[Repartition]] = TypeAdapter(Repartition)


@dataclass(frozen=True, slots=True)
class Complement:
    """Ce que l'analyse ajoute au document, depuis la transaction (PHA-04).

    `prix_jeh` : prix unitaire tiré de la transaction (`None` s'il ne s'en déduit pas) — il ne
    sert qu'aux phases dont le document ne donne pas le prix. `intervenants` : les contacts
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


def erreurs_repartition(extraction: ExtractionPhasage, repartition: Repartition) -> list[str]:
    """Ce qui rend une répartition saisie inapplicable, phase par phase (PHA-05).

    Une liste par phase du résultat ; dans chacune, un intervenant n'apparaît qu'une fois, et
    la somme de leurs JEH égale ceux de la phase — la CE et les RM ne peuvent pas se
    contredire. Même règle et **même rédaction** que l'écart `repartition_jeh_phase` du JSON
    (`redaction_incoherences.phrase_repartition`), phase nommée par son numéro : le refus de la
    saisie et l'incohérence qu'elle aurait ouverte se lisent mot pour mot pareil.
    """
    if len(repartition) != len(extraction.phases):
        return [
            f"La répartition décrit {len(repartition)} phase(s), "
            f"l'analyse en compte {len(extraction.phases)}."
        ]
    erreurs: list[str] = []
    for phase, entrees in zip(extraction.phases, repartition, strict=True):
        identifiants = [entree.hubspot_contact_id for entree in entrees]
        fautive = {
            "numero": phase.numero,
            "nb_jeh": phase.nb_jeh or 0,
            "nb_jeh_repartis": sum(entree.nb_jeh for entree in entrees),
            "doublons": sorted({i for i in identifiants if identifiants.count(i) > 1}),
        }
        if fautive["nb_jeh_repartis"] != fautive["nb_jeh"] or fautive["doublons"]:
            erreurs.append(f"{phrase_repartition(fautive)}.")
    return erreurs


def _sans_zero(repartition: Repartition) -> Repartition:
    """Retire les intervenants à zéro JEH : ils ne travaillent pas sur la phase."""
    return [[jeh for jeh in phase if jeh.nb_jeh > 0] for phase in repartition]


def _repartition_unique(extraction: ExtractionPhasage, contact_id: str) -> Repartition:
    """Tous les JEH de chaque phase à l'unique intervenant de la transaction."""
    return [
        [IntervenantPhase(hubspot_contact_id=contact_id, nb_jeh=phase.nb_jeh)]
        if phase.nb_jeh
        else []
        for phase in extraction.phases
    ]


def _ecart(code: str, etic_docs: Any = None, hubspot: Any = None) -> dict[str, Any]:
    """Forme commune des écarts : un code et ses valeurs brutes, que
    `redaction_incoherences.rediger_ecart` rédige au moment de les servir."""
    return {"ecart": code, "valeurs": {"etic_docs": etic_docs, "hubspot": hubspot}}


def completer(
    extraction: ExtractionPhasage,
    proprietes: Mapping[str, Any],
    contacts: Sequence[ContactAssocie],
    saisie: Repartition | None,
) -> tuple[Complement, list[dict[str, Any]]]:
    """Complète le résultat depuis la transaction, et dit ce qui l'empêche (PHA-04).

    - **Prix du JEH** : celui de la transaction (`coherence_json.prix_jeh_transaction`) pour
      les phases dont le document ne donne pas le prix ; indéterminable, c'est un écart.
    - **Intervenants** : les contacts « Intervenant.e » de la transaction. Aucun, c'est un
      écart ; un seul, il réalise tous les JEH ; plusieurs, la répartition saisie s'applique si
      elle est juste et ne cite que des intervenants — sinon, elle est à saisir.
    """
    intervenants = tuple(coherence_json.identifiants_par_role(contacts)["intervenants"])
    prix_jeh = coherence_json.prix_jeh_transaction(proprietes)
    ecarts: list[dict[str, Any]] = []

    if prix_jeh is None and any(phase.prix_jeh is None for phase in extraction.phases):
        manquantes = coherence_json.proprietes_prix_jeh_manquantes(proprietes)
        ecarts.append(_ecart(ECART_PRIX_JEH_INDETERMINE, hubspot=manquantes))

    repartition: Repartition | None = None
    if not intervenants:
        ecarts.append(_ecart(ECART_AUCUN_INTERVENANT))
    elif len(intervenants) == 1:
        repartition = _repartition_unique(extraction, intervenants[0])
    elif saisie is None:
        ecarts.append(_ecart(ECART_REPARTITION_A_SAISIR, REPARTITION_A_SAISIR, len(intervenants)))
    elif erreurs_repartition(extraction, saisie):
        # Les phases ont changé depuis la saisie (un « compléter ») : elle ne tombe plus juste.
        ecarts.append(_ecart(ECART_REPARTITION_A_SAISIR, REPARTITION_PHASES, len(intervenants)))
    elif any(
        jeh.hubspot_contact_id not in intervenants for phase in _sans_zero(saisie) for jeh in phase
    ):
        # Un contact qui réalise des JEH n'est plus intervenant ; à zéro partout, il ne compte pas.
        ecarts.append(_ecart(ECART_REPARTITION_A_SAISIR, REPARTITION_CONTACT, len(intervenants)))
    else:
        repartition = _sans_zero(saisie)

    return Complement(prix_jeh, intervenants, repartition), ecarts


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
            }
        )
    return {
        "synthese": extraction.synthese.model_dump(),
        "phases": phases,
        "livrables": [livrable.model_dump() for livrable in extraction.livrables],
        "elements_client": [element.model_dump() for element in extraction.elements_client],
    }

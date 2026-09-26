"""Ce qu'un résultat d'extraction devient — rapprochement, blocs, écarts (PHA-04, PHA-06).

Module **pur** : aucun accès base, aucun appel sortant, aucune écriture. Il ne fait que
transformer un `ExtractionPhasage` (ce que l'IA a rendu — `schemas/extraction_phasage.py`) en
trois choses, à partir de la transaction et de ses contacts que l'appelant lui passe :

1. un **rapprochement** des intervenants cités : chaque prénom et nom lu dans le PDF est mis en
   face d'un contact « Intervenant.e » de la transaction (PHA-04) ;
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

import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final

from app.core.constants import (
    ECART_INTERVENANT_AMBIGU,
    ECART_INTERVENANT_INTROUVABLE,
)
from app.integrations.hubspot import ContactAssocie
from app.schemas.extraction_phasage import (
    ExtractionPhasage,
    IntervenantPhaseExtrait,
    Manque,
)
from app.services import roles_hubspot

#: Raisons ajoutées à la liste des manques par le backend quand le document ne donne pas de
#: quoi construire une phase du JSON d'étude. Le schéma d'extraction accepte `None` — il décrit
#: ce que le document dit —, mais le JSON d'étude exige un nombre de JEH et un prix unitaire
#: pour calculer un prix de phase (MET-06). Une phase sans eux n'est pas appliquable : c'est un
#: manque, pas une valeur à zéro qui produirait un devis faux. Textes affichés à l'utilisateur.
RAISON_JEH_PHASE_ABSENT: Final[str] = "Le document n'indique pas le nombre de JEH de cette phase."
RAISON_PRIX_JEH_ABSENT: Final[str] = (
    "Le document n'indique pas le prix unitaire du JEH pour cette phase."
)
#: Un phasage **sans aucune phase** n'est pas un phasage : c'est un document qui n'en est pas
#: un, ou dont l'extraction a échoué sans le dire. Sans ce manque, un tel résultat serait
#: « complet » — aucun nom à rapprocher, aucun total à comparer, les contrôles de PHA-04 étant
#: sautés faute de phases — donc déclaré prêt, et son application **effacerait** les phases
#: déjà présentes dans le JSON d'étude (PHA-06 remplace intégralement).
RAISON_AUCUNE_PHASE: Final[str] = "Le document ne décrit aucune phase."


@dataclass(frozen=True, slots=True)
class NomIntervenant:
    """Un intervenant tel que le document le nomme, sous sa forme comparable.

    `cle` est la forme normalisée servant au rapprochement ; `affichage` est ce que le PDF
    écrit, seul texte montré à l'utilisateur quand le rapprochement échoue.
    """

    affichage: str
    cle: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Rapprochement:
    """Résultat du rapprochement des noms cités avec les contacts de la transaction (PHA-04).

    `par_cle` donne l'identifiant de contact de chaque nom **résolu sans ambiguïté**.
    `introuvables` et `ambigus` portent les noms tels que le document les écrit : ce sont eux
    que l'utilisateur doit retrouver dans HubSpot.
    """

    par_cle: Mapping[tuple[str, ...], str] = field(default_factory=dict)
    introuvables: tuple[str, ...] = ()
    ambigus: tuple[str, ...] = ()

    @property
    def complet(self) -> bool:
        """Vrai si chaque nom cité désigne exactement un contact « Intervenant.e »."""
        return not self.introuvables and not self.ambigus


def _mots(valeur: str | None) -> tuple[str, ...]:
    """Mots d'un nom, sans accent, sans casse, sans ponctuation de liaison.

    Le rapprochement se fait entre un nom **saisi par un intervenant dans un document** et un
    nom **saisi dans HubSpot** : les deux diffèrent couramment par un accent, une casse ou un
    trait d'union (« LE GOFF », « Le Goff », « le-goff »). Les traiter comme trois personnes
    ferait refuser un phasage parfaitement correct.

    En revanche rien n'est deviné au-delà : ni diminutif, ni initiale, ni correspondance
    partielle. Un rapprochement approximatif affecterait des JEH à la mauvaise personne — le
    cahier veut un écart nommé, pas une supposition.
    """
    decompose = unicodedata.normalize("NFKD", valeur or "")
    sans_accent = "".join(lettre for lettre in decompose if not unicodedata.combining(lettre))
    separe = "".join(lettre if lettre.isalnum() else " " for lettre in sans_accent)
    return tuple(mot for mot in separe.casefold().split() if mot)


def cle_nom(prenom: str | None, nom: str | None) -> tuple[str, ...]:
    """Forme comparable d'un prénom et d'un nom : l'ensemble trié de leurs mots.

    Trié, et non ordonné : « Nom Prénom » dans HubSpot et « Prénom Nom » dans le document sont
    la même personne, et l'ordre des deux champs n'est fiable ni d'un côté ni de l'autre.
    """
    return tuple(sorted(_mots(prenom) + _mots(nom)))


def nom_affiche(intervenant: IntervenantPhaseExtrait) -> str:
    """Nom tel que le document l'écrit — le seul texte montré quand le nom ne se rapproche pas."""
    return " ".join(part for part in (intervenant.prenom, intervenant.nom) if part).strip()


def contacts_intervenants(contacts: Sequence[ContactAssocie]) -> list[ContactAssocie]:
    """Contacts de la transaction portant le libellé « Intervenant.e » (§5.2, MET-03).

    Le libellé est traduit **exclusivement** par `roles_hubspot` : lire `intervenant` en dur
    ici rouvrirait la confusion que MET-03 ferme (`signataire` désigne le *client*).
    """
    return [
        contact
        for contact in contacts
        if any(
            roles_hubspot.role_metier_connu(libelle) == roles_hubspot.ROLE_INTERVENANT
            for libelle in contact.libelles
        )
    ]


def rapprocher(extraction: ExtractionPhasage, contacts: Sequence[ContactAssocie]) -> Rapprochement:
    """Rapproche par prénom et nom les intervenants cités et les contacts associés (PHA-04).

    Un nom sans contact correspondant, ou correspondant à **plusieurs** contacts, est un écart :
    rien n'est choisi au hasard, et rien n'est appliqué tant que l'écart dure. Deux contacts
    homonymes associés à la même transaction sont rares mais possibles — et indiscernables sans
    intervention humaine dans HubSpot, ce que l'écart demande précisément.

    Les noms cités par plusieurs phases ne sont rapprochés qu'une fois : le résultat est indexé
    par forme normalisée, pas par occurrence.
    """
    par_cle: dict[tuple[str, ...], list[str]] = {}
    for contact in contacts_intervenants(contacts):
        cle = cle_nom(contact.proprietes.get("firstname"), contact.proprietes.get("lastname"))
        if cle:
            par_cle.setdefault(cle, []).append(contact.contact_id)

    resolus: dict[tuple[str, ...], str] = {}
    introuvables: dict[tuple[str, ...], str] = {}
    ambigus: dict[tuple[str, ...], str] = {}
    for cite in _noms_cites(extraction):
        if cite.cle in resolus or cite.cle in introuvables or cite.cle in ambigus:
            continue
        candidats = par_cle.get(cite.cle, [])
        if len(candidats) == 1:
            resolus[cite.cle] = candidats[0]
        elif candidats:
            ambigus[cite.cle] = cite.affichage
        else:
            introuvables[cite.cle] = cite.affichage

    return Rapprochement(
        par_cle=resolus,
        introuvables=tuple(introuvables.values()),
        ambigus=tuple(ambigus.values()),
    )


def _noms_cites(extraction: ExtractionPhasage) -> list[NomIntervenant]:
    """Noms cités par les phases, dans l'ordre d'apparition — doublons compris."""
    cites: list[NomIntervenant] = []
    for phase in extraction.phases:
        for intervenant in phase.intervenants:
            cle = cle_nom(intervenant.prenom, intervenant.nom)
            if cle:
                cites.append(NomIntervenant(affichage=nom_affiche(intervenant), cle=cle))
    return cites


def manques_d_application(extraction: ExtractionPhasage) -> list[Manque]:
    """Manques que le **JSON d'étude** impose en plus de ceux du document (PHA-02, MET-06).

    Le schéma d'extraction décrit ce que le document dit, et accepte donc un nombre de JEH ou
    un prix unitaire nuls. Le JSON d'étude, lui, calcule un prix de phase à partir des deux :
    sans eux, la phase ne s'écrit pas. Les déclarer manquants ici plutôt que de les remplacer
    par zéro est exactement la règle de PHA-02 — rien n'est inféré, et un devis à 0 € n'est pas
    un devis.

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
        if phase.prix_jeh is None and f"phases[{rang}].prix_jeh" not in declares:
            manques.append(Manque(champ=f"phases[{rang}].prix_jeh", raison=RAISON_PRIX_JEH_ABSENT))
    return manques


def manques(extraction: ExtractionPhasage) -> list[Manque]:
    """Tous les manques d'un résultat : ceux du document, puis ceux de l'application."""
    return [*extraction.manques, *manques_d_application(extraction)]


def blocs_phasage(extraction: ExtractionPhasage, rapprochement: Rapprochement) -> dict[str, Any]:
    """Les blocs de provenance phasage du JSON d'étude (§5.4), prêts à être fusionnés.

    Recopie lisible, et non table de correspondance : les noms de champs du schéma
    d'extraction sont **ceux du JSON d'étude** partout où le contenu est le même. Seule
    traduction : l'intervenant d'une phase, qui entre en prénom et nom et sort en identifiant
    de contact — c'est tout l'objet de PHA-04.

    Suppose le rapprochement complet et les manques levés : l'appelant ne construit ces blocs
    qu'une fois l'analyse jugée applicable. Un intervenant non résolu est ignoré plutôt que
    d'être inventé, ce que le contrôle en amont rend inatteignable.
    """
    return {
        "synthese": extraction.synthese.model_dump(),
        "phases": [
            {
                "numero": phase.numero,
                "titre": phase.titre,
                "description": phase.description,
                "nb_jeh": phase.nb_jeh or 0,
                "prix_jeh": phase.prix_jeh or 0.0,
                "date_debut": phase.date_debut,
                "date_fin": phase.date_fin,
                "intervenants": [
                    {
                        "hubspot_contact_id": rapprochement.par_cle[
                            cle_nom(intervenant.prenom, intervenant.nom)
                        ],
                        "nb_jeh": intervenant.nb_jeh or 0,
                    }
                    for intervenant in phase.intervenants
                    if cle_nom(intervenant.prenom, intervenant.nom) in rapprochement.par_cle
                ],
            }
            for phase in extraction.phases
        ],
        "livrables": [livrable.model_dump() for livrable in extraction.livrables],
        "elements_client": [element.model_dump() for element in extraction.elements_client],
    }


def ecarts_de_rapprochement(rapprochement: Rapprochement) -> list[dict[str, Any]]:
    """Écarts dus aux noms qui ne désignent pas exactement un contact (PHA-04).

    Forme commune à tous les écarts : un code machine, sur lequel l'écran branche son libellé,
    et les valeurs qui le motivent — ici, les noms tels que le document les écrit.
    """
    ecarts: list[dict[str, Any]] = []
    if rapprochement.introuvables:
        ecarts.append(
            {
                "ecart": ECART_INTERVENANT_INTROUVABLE,
                "valeurs": {"etic_docs": list(rapprochement.introuvables), "hubspot": None},
            }
        )
    if rapprochement.ambigus:
        ecarts.append(
            {
                "ecart": ECART_INTERVENANT_AMBIGU,
                "valeurs": {"etic_docs": list(rapprochement.ambigus), "hubspot": None},
            }
        )
    return ecarts

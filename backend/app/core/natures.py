"""Registre des **natures** de document — MET-04 amendée, décisions §15.13 révisée, §15.19,
§15.27, §15.29.

Une nature est l'une des seize sortes de document d'étude du cadre légal des Junior-Entreprises
que le code connaît, ou l'**autre document** (§15.59), hors de toute catégorie. Elle fixe le
**code**, la **famille** et la **cible** de son type de référence, créé au démarrage par le seed
(`seeds/seed.py::semer_types_reference`) ; le reste — libellé, rôle destinataire (MET-05),
template, balises, liens d'avenant — s'administre (ADM-03).
Les valeurs par défaut posées ici ne servent qu'à la création du type.

**Ce module est le seul endroit du code qui connaît une nature.** Un comportement propre à un
document s'attache à sa nature en lisant ce registre, jamais en comparant un code en dur ; la
mise en page, elle, reste générique (§5.7). Les migrations recopient la liste des codes (un
`CHECK` est un instantané) ; `tests/test_natures.py` vérifie qu'elles la suivent.

La **cible** est ce qu'un document désigne en plus de son étude : rien (`etude`), un intervenant
(MET-16) ou un livrable (MET-20). Celle d'un type de référence vient de sa nature ; celle d'un
type libre, de sa famille — `intervenant` pour la famille du même nom, `etude` sinon
(`cible`). La famille ne pilote plus que l'affichage (sections de la carte).

Ce module ne dépend que de `core/constants.py` : importable partout, migrations comprises.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from app.core.constants import (
    FAMILLE_AUTRE,
    FAMILLE_COMMERCIAL,
    FAMILLE_CONTRACTUEL,
    FAMILLE_INTERVENANT,
    SOURCE_ANALYSE_CC,
    TYPES_AVEC_PHASAGE,
    TYPES_CONTRAT,
)

# --- Cibles ------------------------------------------------------------------------------

#: Le document ne désigne que son étude.
CIBLE_ETUDE: Final[str] = "etude"
#: Le document désigne aussi un intervenant de l'étude (MET-16) : `documents.hubspot_contact_id`.
CIBLE_INTERVENANT: Final[str] = "intervenant"
#: Le document désigne aussi un livrable de l'étude (MET-20, PVFR).
CIBLE_LIVRABLE: Final[str] = "livrable"

# --- Listes corrigées à la génération (GEN-17) ---------------------------------------------

#: Les phases du JSON d'étude : titre, description, offerte ou optionnelle, JEH, semaines et
#: répartition des JEH entre les intervenants.
LISTE_PHASES: Final[str] = "phases"
#: Les livrables du JSON d'étude : champs texte et phase de rattachement ; ajout, retrait et
#: réordonnancement.
LISTE_LIVRABLES: Final[str] = "livrables"
#: Les éléments à fournir par le client : champs texte et phases où chacun est nécessaire
#: (GEN-16, 2026-10-20) ; ajout, retrait et réordonnancement.
LISTE_ELEMENTS_CLIENT: Final[str] = "elements_client"

# --- Sortes de modification d'un document d'origine (§15.27, §15.29) -----------------------
#
# Le code d'une nature qui en modifie une autre est `<origine><sorte>` (§15.29) : CEAV, BCRE,
# RMRU… La sorte (`SIGLES_MODIFICATION`) revient dans la référence (`3732/CE/AV1`) et dans le
# nom du fichier (`3732 - CE AV1 - …`) ; le code n'est jamais découpé pour la retrouver.

#: Un avenant (CEAV, CCAV, BCAV, RMAV) : il modifie certains articles du document d'origine ;
#: un document généré ensuite **ajoute** sa mention à la citation du contrat.
MODIFICATION_AVENANT: Final[str] = "avenant"
#: Un bon de commande rectificatif (BCRE) : il réécrit tout le document d'origine et le
#: **remplace** ; un document généré ensuite le cite à la place du BC.
MODIFICATION_RECTIFICATIF: Final[str] = "rectificatif"
#: Une rupture (CERU, BCRU, RMRU) : elle termine l'étude ou la mission, n'a pas de numéro — une
#: seule par document d'origine — et n'entre pas dans la citation du contrat.
MODIFICATION_RUPTURE: Final[str] = "rupture"

#: Sigle de chaque sorte, dans les références et les noms de fichier (§15.29).
SIGLES_MODIFICATION: Final[Mapping[str, str]] = MappingProxyType(
    {
        MODIFICATION_AVENANT: "AV",
        MODIFICATION_RECTIFICATIF: "RE",
        MODIFICATION_RUPTURE: "RU",
    }
)

# Rôles destinataires par défaut (clés de rôle métier, `core/constants.ROLES_METIER`).
_CLIENT: Final[str] = "client"
_SIGNATAIRE: Final[str] = "signataire"
_INTERVENANT: Final[str] = "intervenant"


@dataclass(frozen=True, slots=True)
class DefinitionNature:
    """Ce que le code sait d'une nature (tableau de MET-04 amendée).

    `code`, `famille` et `cible` sont figés pour le type de référence ; `libelle` et
    `role_destinataire` ne sont que ses valeurs de départ. `accepte_avenants` et `avenant_de`
    décrivent les liens d'avenant **de départ** (§5.3), posés une fois à la création du type et
    réglables ensuite dans l'admin.

    `corrections` : les listes du JSON d'étude que la fenêtre de génération fait corriger
    (GEN-17, tableau des natures de §5.7), dans l'ordre où elle les présente.
    """

    code: str
    libelle: str
    famille: str
    role_destinataire: str
    cible: str = CIBLE_ETUDE
    accepte_avenants: bool = False
    #: Codes des natures que celle-ci complète : non vide, c'est un avenant.
    avenant_de: tuple[str, ...] = ()
    #: Sa génération ouvre la fenêtre d'acompte (GEN-18, tableau des natures de §5.7) : la PC
    #: (§15.25), la CE, le BC et le BC Rectificatif (§15.27), qui partagent le bloc `acompte` du
    #: JSON. Figé par la nature,
    #: comme la cible : un type libre n'en demande jamais.
    demande_acompte: bool = False
    corrections: tuple[str, ...] = ()
    #: Pour un avenant, la sorte de modification qu'il apporte à son document d'origine
    #: (`MODIFICATION_*`, §15.27) ; `None` hors avenant.
    modification: str | None = None
    #: Le document porte le **numéro de son intervenant** (§15.29) : le RM, dont le premier fixe
    #: ce numéro, cité par sa référence (`RM2`) et par son nom de fichier.
    numero_intervenant: bool = False
    #: Un document de cette nature peut être la source d'une analyse (PHA-08, §15.43) : la PC,
    #: la CE, la CC et le BC, sous les contrats où ils se génèrent (`source_analyse_admise`).
    source_analyse: bool = False
    #: Document **hors catégorie** (§15.59) : un document que le client fait signer et qu'aucune
    #: autre nature ne décrit. Il ne fait que s'importer, sous le nom saisi à l'import, et ne
    #: porte aucune logique d'ETIC Docs : ni template, ni lien d'avenant.
    hors_categorie: bool = False


#: Phases, livrables et éléments à fournir par le client : ce que corrige la génération d'une
#: PC, d'une CE, d'un BC ou d'un BC Rectificatif (GEN-17, tableau des natures de §5.7).
_PHASES_ET_LIVRABLES: Final[tuple[str, ...]] = (
    LISTE_PHASES,
    LISTE_LIVRABLES,
    LISTE_ELEMENTS_CLIENT,
)

_DEFINITIONS: Final[tuple[DefinitionNature, ...]] = (
    DefinitionNature(
        "PC",
        "Proposition commerciale",
        FAMILLE_COMMERCIAL,
        _CLIENT,
        demande_acompte=True,
        corrections=_PHASES_ET_LIVRABLES,
        source_analyse=True,
    ),
    DefinitionNature(
        "NDA",
        "Accord de confidentialité",
        FAMILLE_CONTRACTUEL,
        _SIGNATAIRE,
    ),
    DefinitionNature(
        "CE",
        "Convention d'étude",
        FAMILLE_CONTRACTUEL,
        _SIGNATAIRE,
        accepte_avenants=True,
        demande_acompte=True,
        corrections=_PHASES_ET_LIVRABLES,
        source_analyse=True,
    ),
    DefinitionNature(
        "CC",
        "Convention cadre",
        FAMILLE_CONTRACTUEL,
        _SIGNATAIRE,
        accepte_avenants=True,
        source_analyse=True,
    ),
    DefinitionNature(
        "BC",
        "Bon de commande",
        FAMILLE_CONTRACTUEL,
        _SIGNATAIRE,
        accepte_avenants=True,
        demande_acompte=True,
        corrections=_PHASES_ET_LIVRABLES,
        source_analyse=True,
    ),
    DefinitionNature(
        "CEAV",
        "Avenant à la convention d'étude",
        FAMILLE_CONTRACTUEL,
        _SIGNATAIRE,
        avenant_de=("CE",),
        modification=MODIFICATION_AVENANT,
    ),
    DefinitionNature(
        "CCAV",
        "Avenant à la convention-cadre",
        FAMILLE_CONTRACTUEL,
        _SIGNATAIRE,
        avenant_de=("CC",),
        modification=MODIFICATION_AVENANT,
    ),
    DefinitionNature(
        "BCAV",
        "Avenant au bon de commande",
        FAMILLE_CONTRACTUEL,
        _SIGNATAIRE,
        avenant_de=("BC",),
        modification=MODIFICATION_AVENANT,
    ),
    DefinitionNature(
        "CERU",
        "Avenant de rupture de la convention d'étude",
        FAMILLE_CONTRACTUEL,
        _SIGNATAIRE,
        avenant_de=("CE",),
        modification=MODIFICATION_RUPTURE,
    ),
    # Le bon de commande rectificatif réécrit tout le BC et le remplace (§15.27) : il en porte
    # les exigences — acompte et corrections —, mais, avenant, il ne reçoit pas d'avenant
    # (§15.15). Les avenants CEAV et BCAV, eux, n'en portent aucune (2026-10-20).
    DefinitionNature(
        "BCRE",
        "Bon de commande rectificatif",
        FAMILLE_CONTRACTUEL,
        _SIGNATAIRE,
        avenant_de=("BC",),
        demande_acompte=True,
        corrections=_PHASES_ET_LIVRABLES,
        modification=MODIFICATION_RECTIFICATIF,
    ),
    DefinitionNature(
        "BCRU",
        "Avenant de rupture du bon de commande",
        FAMILLE_CONTRACTUEL,
        _SIGNATAIRE,
        avenant_de=("BC",),
        modification=MODIFICATION_RUPTURE,
    ),
    DefinitionNature(
        "PVFR",
        "Procès-verbal de fin de recette",
        FAMILLE_CONTRACTUEL,
        _SIGNATAIRE,
        cible=CIBLE_LIVRABLE,
    ),
    DefinitionNature(
        "PVF",
        "Procès-verbal de fin d'étude",
        FAMILLE_CONTRACTUEL,
        _SIGNATAIRE,
        corrections=(LISTE_LIVRABLES,),
    ),
    DefinitionNature(
        "RM",
        "Récapitulatif de mission",
        FAMILLE_INTERVENANT,
        _INTERVENANT,
        cible=CIBLE_INTERVENANT,
        accepte_avenants=True,
        numero_intervenant=True,
    ),
    DefinitionNature(
        "RMAV",
        "Avenant au récapitulatif de mission",
        FAMILLE_INTERVENANT,
        _INTERVENANT,
        cible=CIBLE_INTERVENANT,
        avenant_de=("RM",),
        modification=MODIFICATION_AVENANT,
    ),
    DefinitionNature(
        "RMRU",
        "Avenant de rupture du récapitulatif de mission",
        FAMILLE_INTERVENANT,
        _INTERVENANT,
        cible=CIBLE_INTERVENANT,
        avenant_de=("RM",),
        modification=MODIFICATION_RUPTURE,
    ),
    DefinitionNature(
        "AUTRE",
        "Autre document",
        FAMILLE_AUTRE,
        _CLIENT,
        hors_categorie=True,
    ),
)

#: Les dix-sept natures, par code, dans l'ordre du tableau de MET-04.
NATURES: Final[Mapping[str, DefinitionNature]] = MappingProxyType(
    {definition.code: definition for definition in _DEFINITIONS}
)
#: Codes des natures — miroir du `CHECK` de `types_document.nature`.
CODES_NATURE: Final[tuple[str, ...]] = tuple(NATURES)


def definition(nature: str | None) -> DefinitionNature | None:
    """La définition d'une nature ; `None` pour un type libre (`nature` nulle) ou un code
    inconnu."""
    return None if nature is None else NATURES.get(nature)


def cible(*, nature: str | None, famille: str) -> str:
    """Cible d'un type : celle de sa nature s'il en a une, sinon celle de sa famille — **la**
    règle de MET-16 et MET-20, lue par `TypeDocument.cible`.

    Un type libre de la famille `intervenant` désigne un intervenant ; un type libre d'une autre
    famille ne désigne que son étude — jamais un livrable, que seul le PVFR désigne (MET-20).
    """
    if (definie := definition(nature)) is not None:
        return definie.cible
    return CIBLE_INTERVENANT if famille == FAMILLE_INTERVENANT else CIBLE_ETUDE


def demande_acompte(nature: str | None) -> bool:
    """Vrai si la génération d'un type de cette nature ouvre la fenêtre d'acompte (GEN-18) —
    lu par `TypeDocument.demande_acompte`. Un type libre (`nature` nulle) n'en demande pas."""
    definie = definition(nature)
    return definie is not None and definie.demande_acompte


def listes_corrigees(nature: str | None) -> tuple[str, ...]:
    """Listes du JSON d'étude que la génération d'un type fait corriger (GEN-17) : celles de sa
    nature, aucune pour un type libre — sa mise en page lui appartient, pas son métier."""
    if (definie := definition(nature)) is None:
        return ()
    return definie.corrections


def modification(nature: str | None) -> str | None:
    """Sorte de modification qu'apporte un avenant de cette nature (`MODIFICATION_*`, §15.27) ;
    `None` hors avenant, et pour un type libre — lu par la citation du contrat
    (`services/avenants.py::modifications_signees`)."""
    definie = definition(nature)
    return None if definie is None else definie.modification


def contrats_admis(nature: str | None) -> tuple[str, ...]:
    """Types de contrat d'étude (§5.1.1) sous lesquels un document de cette nature se génère
    (§15.36) : une nature qui porte le code d'un contrat — CE, CC, BC — ne se génère que sous
    lui, et ses avenants (`avenant_de`) avec elle ; toute autre, type libre compris, sous tous.
    Lu par `types_document.est_proposable`."""
    if (definie := definition(nature)) is not None:
        origine = (definie.avenant_de or (definie.code,))[0]
        if origine in TYPES_CONTRAT:
            return (origine,)
    return TYPES_CONTRAT


#: Codes des natures dont un document peut être la source d'une analyse (PHA-08) — miroir de
#: `constants.SOURCES_ANALYSE`, hors le phasage technique, qui n'est pas un document d'étude.
NATURES_ANALYSABLES: Final[tuple[str, ...]] = tuple(
    code for code, definie in NATURES.items() if definie.source_analyse
)


def source_analyse_admise(nature: str | None, type_contrat: str) -> bool:
    """Vrai si un document de cette nature peut être la source d'une analyse d'une étude de ce
    type de contrat (PHA-08) : la CE sous une étude CE, le BC sous une étude BC, la PC sous
    l'une ou l'autre — les contrats où elle se génère (`contrats_admis`) qui ont un phasage
    (`constants.TYPES_AVEC_PHASAGE`) —, et sous un contrat sans phasage, la seule nature de ce
    contrat : la CC sous une étude CC (§5.6). Un type libre n'en est jamais une."""
    definie = definition(nature)
    return (
        definie is not None
        and definie.source_analyse
        and type_contrat in contrats_admis(nature)
        and (type_contrat in TYPES_AVEC_PHASAGE or definie.code == type_contrat)
    )


def est_convention_cadre(source: str) -> bool:
    """Vrai pour la source d'une analyse de convention cadre (§5.6) : l'analyse propre d'une
    CC, sans phase ni montant — le seul test de la sorte d'une analyse, partout."""
    return source == SOURCE_ANALYSE_CC


def porte_numero_intervenant(nature: str | None) -> bool:
    """Vrai si un document de cette nature porte le numéro de son intervenant (§15.29) : le RM.
    Ses avenants le lisent sur lui."""
    definie = definition(nature)
    return definie is not None and definie.numero_intervenant


#: Familles dont toute nature s'envoie en signature électronique (Lot 3, décision du
#: 2026-10-29) : contractuel et intervenant — pas la PC, de la famille commerciale.
_FAMILLES_SIGNABLES: Final[frozenset[str]] = frozenset({FAMILLE_CONTRACTUEL, FAMILLE_INTERVENANT})


def nature_signable(nature: str | None) -> bool:
    """Vrai si un document de cette nature s'envoie en signature électronique (Lot 3) : sa
    famille — figée par la nature — est contractuelle ou intervenant. Un type libre (`nature`
    nulle) ne s'envoie jamais — sa famille, choisie librement, ne suffit pas à dire qu'il engage
    qui que ce soit."""
    definie = definition(nature)
    return definie is not None and definie.famille in _FAMILLES_SIGNABLES


def hors_categorie(nature: str | None) -> bool:
    """Vrai pour l'**autre document** (§15.59) : importé seulement, sous le nom saisi, sans
    template ni lien d'avenant. Un type libre n'en est jamais un : sa logique, il la tient de
    ce que l'admin lui règle."""
    definie = definition(nature)
    return definie is not None and definie.hors_categorie

"""Registre des **natures** de document — MET-04 amendée, décisions §15.13 révisée et §15.19.

Une nature est l'une des quinze sortes de document d'étude du cadre légal des Junior-Entreprises
que le code connaît. Elle fixe le **code**, la **famille** et la **cible** de son type de
référence, créé au démarrage par le seed (`seeds/seed.py::semer_types_reference`) ; le reste —
libellé, rôle destinataire (MET-05), template, balises, liens d'avenant — s'administre (ADM-03).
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
    FAMILLE_COMMERCIAL,
    FAMILLE_CONTRACTUEL,
    FAMILLE_INTERVENANT,
)

# --- Cibles ------------------------------------------------------------------------------

#: Le document ne désigne que son étude.
CIBLE_ETUDE: Final[str] = "etude"
#: Le document désigne aussi un intervenant de l'étude (MET-16) : `documents.hubspot_contact_id`.
CIBLE_INTERVENANT: Final[str] = "intervenant"
#: Le document désigne aussi un livrable de l'étude (MET-20, PVFR).
CIBLE_LIVRABLE: Final[str] = "livrable"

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
    """

    code: str
    libelle: str
    famille: str
    role_destinataire: str
    cible: str = CIBLE_ETUDE
    accepte_avenants: bool = False
    #: Codes des natures que celle-ci complète : non vide, c'est un avenant.
    avenant_de: tuple[str, ...] = ()


_DEFINITIONS: Final[tuple[DefinitionNature, ...]] = (
    DefinitionNature("PC", "Proposition commerciale", FAMILLE_COMMERCIAL, _CLIENT),
    DefinitionNature("NDA", "Accord de confidentialité", FAMILLE_CONTRACTUEL, _SIGNATAIRE),
    DefinitionNature(
        "CE", "Convention d'étude", FAMILLE_CONTRACTUEL, _SIGNATAIRE, accepte_avenants=True
    ),
    DefinitionNature(
        "CC", "Convention cadre", FAMILLE_CONTRACTUEL, _SIGNATAIRE, accepte_avenants=True
    ),
    DefinitionNature(
        "BC", "Bon de commande", FAMILLE_CONTRACTUEL, _SIGNATAIRE, accepte_avenants=True
    ),
    DefinitionNature(
        "AVCE",
        "Avenant à la convention d'étude",
        FAMILLE_CONTRACTUEL,
        _SIGNATAIRE,
        avenant_de=("CE",),
    ),
    DefinitionNature(
        "AVCC",
        "Avenant à la convention cadre",
        FAMILLE_CONTRACTUEL,
        _SIGNATAIRE,
        avenant_de=("CC",),
    ),
    DefinitionNature(
        "AVBC",
        "Avenant au bon de commande",
        FAMILLE_CONTRACTUEL,
        _SIGNATAIRE,
        avenant_de=("BC",),
    ),
    DefinitionNature(
        "CER",
        "Avenant de rupture de la convention d'étude",
        FAMILLE_CONTRACTUEL,
        _SIGNATAIRE,
        avenant_de=("CE",),
    ),
    DefinitionNature(
        "BCR",
        "Bon de commande de rupture",
        FAMILLE_CONTRACTUEL,
        _SIGNATAIRE,
        avenant_de=("BC",),
    ),
    DefinitionNature(
        "PVFR",
        "Procès-verbal de fin de recette",
        FAMILLE_CONTRACTUEL,
        _SIGNATAIRE,
        cible=CIBLE_LIVRABLE,
    ),
    DefinitionNature("PVF", "Procès-verbal de fin d'étude", FAMILLE_CONTRACTUEL, _SIGNATAIRE),
    DefinitionNature(
        "RM",
        "Récapitulatif de mission",
        FAMILLE_INTERVENANT,
        _INTERVENANT,
        cible=CIBLE_INTERVENANT,
        accepte_avenants=True,
    ),
    DefinitionNature(
        "ARM",
        "Avenant au récapitulatif de mission",
        FAMILLE_INTERVENANT,
        _INTERVENANT,
        cible=CIBLE_INTERVENANT,
        avenant_de=("RM",),
    ),
    DefinitionNature(
        "RMR",
        "Avenant de rupture du récapitulatif de mission",
        FAMILLE_INTERVENANT,
        _INTERVENANT,
        cible=CIBLE_INTERVENANT,
        avenant_de=("RM",),
    ),
)

#: Les quinze natures, par code, dans l'ordre du tableau de MET-04.
NATURES: Final[Mapping[str, DefinitionNature]] = MappingProxyType(
    {definition.code: definition for definition in _DEFINITIONS}
)
#: Codes des natures — miroir du `CHECK` de `types_document.nature`.
CODES_NATURE: Final[tuple[str, ...]] = tuple(NATURES)


def cible(*, nature: str | None, famille: str) -> str:
    """Cible d'un type : celle de sa nature s'il en a une, sinon celle de sa famille — **la**
    règle de MET-16 et MET-20, lue par `TypeDocument.cible`.

    Un type libre de la famille `intervenant` désigne un intervenant ; un type libre d'une autre
    famille ne désigne que son étude — jamais un livrable, que seul le PVFR désigne (MET-20).
    """
    if nature is not None and (definie := NATURES.get(nature)) is not None:
        return definie.cible
    return CIBLE_INTERVENANT if famille == FAMILLE_INTERVENANT else CIBLE_ETUDE

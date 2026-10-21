"""Références imprimées, noms de fichier et codes affichés des documents d'étude — décision
§15.29 (2026-10-20).

**Une référence se lit `<étude>/<document>/<modification>`** : chaque « / » descend d'un cran.
Le contrat n'apparaît que pour lui-même et pour ses modifications ; un RM ou un PV ne modifie pas
la CE, il s'exécute dans son cadre.

| Document | Sous une CE (3732) | Sous un BC (39851, BC n° 1 de la CC 3985) |
|---|---|---|
| Étude | `3732` | `3985/BC1` (la CC : `3985`) |
| Contrat | `3732/CE` | `3985/BC1` (la CC : `3985/CC`) |
| Avenant, rectificatif | `3732/CE/AV1` | `3985/BC1/AV1`, `3985/BC1/RE1` (`3985/CC/AV1`) |
| Rupture | `3732/CE/RU` | `3985/BC1/RU` |
| RM, son avenant | `3732/RM2`, `3732/RM2/AV1` | `3985/BC1/RM1`, `3985/BC1/RM1/AV1` |
| Rupture d'un RM | `3732/RM2/RU` | `3985/BC1/RM1/RU` |
| PVFR, PVF | `3732/PVFR2`, `3732/PVF` | `3985/BC1/PVFR1`, `3985/BC1/PVF` |
| PC, NDA | `3732/PC`, `3732/NDA` | `3985/BC1/PC`, `3985/BC1/NDA` |
| Type libre, son avenant | `3732/CR`, `3732/CE/XY1` | `3985/BC1/CR` |

- L'**étude** est son numéro (`3732`) ; un BC est l'étude `<n° de CC>/BC<n>` — le numéro de la CC
  et celui du BC viennent de l'identifiant de l'étude, seule source du code (MET-13).
- Un document qui n'est pas une modification est `<étude>/<segment>`, le segment étant son code
  suivi du numéro d'intervenant d'un RM (`RM2`) ou du numéro de livrable d'un PVFR (`PVFR2`). Le
  BC, lui, **est** l'étude : sa référence est celle de l'étude.
- Une **modification** descend de son document d'origine : `<origine>/<sorte><rang>`, la sorte
  étant `AV`, `RE` ou `RU` (`natures.SIGLES_MODIFICATION`) ; la rupture, unique, n'a pas de rang.
  L'avenant d'un type libre prend son code à la place de la sorte (`3732/CE/XY1`).

Le **nom de fichier** suit la même logique, à plat : `<identifiant> - <bloc> - <libellé>`, le
bloc étant le code, suivi du numéro d'intervenant d'un RM (`RM2`) ou du numéro de livrable d'un
PVFR (`PVFR L2`) ; pour une modification, le bloc de son origine, une espace, puis la sorte et le
rang (`CE AV1`, `RM2 RU`). L'identifiant d'un BC dans le Drive reste `39851`.

Le **code affiché** d'un type (`code_affiche`) met la même espace entre l'origine et la sorte :
`CE AV` pour CEAV. Seuls les types de référence en ont un distinct ; un code libre s'affiche tel
quel.

**Pur** : ni session, ni modèle. `services/nommage.py` construit les `Designation` depuis la
base ; la résolution des balises et la génération les lisent ici.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core import natures
from app.core.constants import LONGUEUR_NUMERO_CONVENTION, TYPE_CONTRAT_BC, TYPE_CONTRAT_CC


@dataclass(frozen=True, slots=True)
class Designation:
    """Ce qui nomme un document : son type, et ce qui le distingue des autres de ce type.

    `origine` : la désignation du document d'origine d'un avenant, `None` sinon ; `rang` : celui
    de l'avenant parmi ceux de sa nature au même document d'origine (`avenants.rang`).
    """

    code: str
    nature: str | None
    numero_intervenant: int | None = None
    numero_livrable: int | None = None
    rang: int | None = None
    origine: Designation | None = None


def reference_etude(numero: str, type_contrat: str) -> str:
    """L'étude dans une référence : `3732`, ou `3985/BC1` pour le BC `39851`."""
    if type_contrat == TYPE_CONTRAT_BC:
        convention = numero[:LONGUEUR_NUMERO_CONVENTION]
        return f"{convention}/BC{numero[LONGUEUR_NUMERO_CONVENTION:]}"
    return numero


def reference_contrat(numero: str, type_contrat: str) -> str:
    """Référence du contrat de l'étude : `3732/CE`, `3985/CC`, `3985/BC1` (étude `39851`)."""
    etude = reference_etude(numero, type_contrat)
    return etude if type_contrat == TYPE_CONTRAT_BC else f"{etude}/{type_contrat}"


def reference_convention_cadre(numero: str, type_contrat: str) -> str | None:
    """Référence de la convention-cadre d'une étude : `3985/CC` pour la CC `3985` et pour ses
    BC (`39851`), dont l'identifiant commence par le sien ; `None` sous une CE, qui n'en a
    pas."""
    if type_contrat == TYPE_CONTRAT_BC:
        return f"{numero[:LONGUEUR_NUMERO_CONVENTION]}/{TYPE_CONTRAT_CC}"
    if type_contrat == TYPE_CONTRAT_CC:
        return reference_contrat(numero, type_contrat)
    return None


def suffixe_modification(modification: str, rang: int | None) -> str:
    """`AV1`, `RE2`, `RU` : la sorte et le rang d'une modification ; une rupture n'a pas de
    rang."""
    sigle = natures.SIGLES_MODIFICATION[modification]
    if modification == natures.MODIFICATION_RUPTURE or rang is None:
        return sigle
    return f"{sigle}{rang}"


def reference_modification(contrat: str, modification: str, rang: int) -> str:
    """Référence d'une modification du contrat (`3732/CE/AV1`, `3985/BC1/RE1`) — celle que cite
    `etude.dernier_avenant.reference`."""
    return f"{contrat}/{suffixe_modification(modification, rang)}"


def reference_rm(etude: str, numero_intervenant: int) -> str:
    """Référence du RM d'un intervenant : `3732/RM2`, `3985/BC1/RM1`."""
    return f"{etude}/RM{numero_intervenant}"


def piece_validation(etude: str, numero_livrable: int, *, final: bool) -> str:
    """Pièce qui valide un livrable : le PVF pour un livrable final (`3732/PVF`), son PVFR sinon
    (`3732/PVFR2`)."""
    return f"{etude}/PVF" if final else f"{etude}/PVFR{numero_livrable}"


def _segment(designation: Designation) -> str:
    """Segment d'un document qui n'est pas une modification : son code, suivi du numéro
    d'intervenant (`RM2`) ou du numéro de livrable (`PVFR2`) qui le distingue."""
    numero = designation.numero_intervenant or designation.numero_livrable
    return designation.code if numero is None else f"{designation.code}{numero}"


def reference(designation: Designation, *, numero: str, type_contrat: str) -> str:
    """Référence imprimée d'un document de l'étude `numero` (tableau du module)."""
    if designation.origine is not None:
        origine = reference(designation.origine, numero=numero, type_contrat=type_contrat)
        sorte = natures.modification(designation.nature)
        if sorte is None:  # avenant d'un type libre : son code et son rang
            return f"{origine}/{designation.code}{designation.rang or ''}"
        return f"{origine}/{suffixe_modification(sorte, designation.rang)}"
    if designation.nature == TYPE_CONTRAT_BC == type_contrat:
        return reference_etude(numero, type_contrat)
    return f"{reference_etude(numero, type_contrat)}/{_segment(designation)}"


def bloc_nom(designation: Designation) -> str:
    """Bloc du code dans un nom de fichier : `CE`, `RM2`, `PVFR L2`, `CE AV1`, `RM2 RU`, et pour
    l'avenant d'un type libre son code et son rang (`XY1`)."""
    if designation.origine is not None:
        sorte = natures.modification(designation.nature)
        if sorte is None:
            return f"{designation.code}{designation.rang or ''}"
        origine = bloc_nom(designation.origine)
        return f"{origine} {suffixe_modification(sorte, designation.rang)}"
    bloc = designation.code
    if designation.numero_intervenant is not None:
        bloc = f"{bloc}{designation.numero_intervenant}"
    if designation.numero_livrable is not None:
        bloc = f"{bloc} L{designation.numero_livrable}"
    return bloc


def code_affiche(code: str, nature: str | None) -> str:
    """Code d'un type tel qu'un humain le lit : `CE AV` pour CEAV, `BC RE` pour BCRE — l'origine,
    une espace, la sorte. Seuls les types de référence d'une modification en ont un distinct ;
    tout autre code s'affiche tel quel."""
    definie = natures.definition(nature)
    if definie is None or definie.modification is None or not definie.avenant_de:
        return code
    return f"{definie.avenant_de[0]} {natures.SIGLES_MODIFICATION[definie.modification]}"

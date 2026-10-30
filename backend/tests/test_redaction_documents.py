"""Règles de rédaction des documents — `ARCHITECTURE.md` §13.

Une règle écrite n'empêche pas un document de regrossir : chaque tâche ajoutait sa date, son
historique, sa section renvoyée puis renumérotée. Ces tests en gardent la part vérifiable :

- aucune section « Historique » ni date de narration (« livré le 2026-… ») dans les documents —
  seul le cahier date ses décisions, en §15 ;
- tout renvoi `FICHIER.md §x.y`, depuis un document ou le code, désigne une section qui existe,
  listes (`§3 conventions, §7 routes`) et renvois coupés par un retour à la ligne compris.

Seuls les fichiers du dépôt sont lus : les contrats recopiés d'ETIC Members (`docs/etic-members/`,
`docs/etic-data/`) renvoient aux documents de leur dépôt, pas à ceux-ci.
"""

from __future__ import annotations

import functools
import re
from pathlib import Path

import pytest

from tests.aides import RACINE_APP, source

pytestmark = pytest.mark.croise

RACINE = RACINE_APP.parent.parent

#: Documents que régissent les règles de §13 ; le cahier l'est hors de sa §15.
DOCUMENTS_REGIS = (
    "CLAUDE.md",
    "README.md",
    "ONBOARDING.md",
    "ARCHITECTURE.md",
    "DATABASE.md",
    "INTEGRATIONS.md",
    "EXPLOITATION.md",
    "CAHIER_DES_CHARGES.md",
    "hubspot-card/README.md",
)

#: Ce que lit le contrôle des renvois — à garder égal à `lus_par_croises` de `verifier.sh`,
#: sans quoi une modification échapperait à son empreinte.
DOSSIERS_LUS = (
    "backend/app",
    "backend/alembic",
    "backend/tests",
    ".github",
    "frontend/src",
    "hubspot-card/src",
    "scripts",
    "docs/templates",
)
SUFFIXES_LUS = {".md", ".py", ".ts", ".tsx", ".sh", ".yml"}

#: Documents qu'un renvoi peut désigner ; « cahier §x » désigne le premier.
CIBLES = {
    "CAHIER_DES_CHARGES": "CAHIER_DES_CHARGES.md",
    "cahier": "CAHIER_DES_CHARGES.md",
    "ARCHITECTURE": "ARCHITECTURE.md",
    "DATABASE": "DATABASE.md",
    "INTEGRATIONS": "INTEGRATIONS.md",
    "EXPLOITATION": "EXPLOITATION.md",
}

_NUMERO = r"§\s?\d+(?:\.\d+)*"
#: Un document, puis soit une parenthèse qui liste ses sections, soit une suite de sections
#: séparées par des virgules, « et » ou « ; ». `\s` couvre le retour à la ligne.
RENVOI = re.compile(
    r"\b(CAHIER_DES_CHARGES|ARCHITECTURE|DATABASE|INTEGRATIONS|EXPLOITATION|cahier)(?:\.md)?`?"
    rf"(\s*\([^()]*\)|\s*,?\s*{_NUMERO}(?:\s*(?:,|;|et)\s*{_NUMERO})*)"
)
NUMERO = re.compile(r"§\s?(\d+(?:\.\d+)*)")
TITRE_NUMEROTE = re.compile(r"^#+\s+(\d+(?:\.\d+)*)\.?\s", re.MULTILINE)
#: Les décisions du cahier (§15.x) et d'autres entrées numérotées sont des lignes de tableau.
LIGNE_NUMEROTEE = re.compile(r"^\|\s*(\d+\.\d+)\s*\|", re.MULTILINE)

TITRE_HISTORIQUE = re.compile(r"^#+\s.*\bhistorique\b", re.IGNORECASE)
DATE_DE_NARRATION = re.compile(
    r"\b(?:livr|tranch|ajout|consult|amend|corrig)ée?s?\s+(?:le\s+)?\d{4}-\d{2}-\d{2}"
    r"|\bdepuis\s+le\s+\d{4}-\d{2}-\d{2}"
    r"|\b(?:décision|précision)\s+du\s+\d{4}-\d{2}-\d{2}",
    re.IGNORECASE,
)
DEBUT_DECISIONS_DU_CAHIER = re.compile(r"^## 15\.")


@functools.cache
def _sections(document: str) -> frozenset[str]:
    texte = source(RACINE / document)
    return frozenset(TITRE_NUMEROTE.findall(texte) + LIGNE_NUMEROTEE.findall(texte))


def _lignes_regies(document: str) -> list[tuple[int, str]]:
    lignes = []
    for numero, ligne in enumerate(source(RACINE / document).splitlines(), 1):
        if document == "CAHIER_DES_CHARGES.md" and DEBUT_DECISIONS_DU_CAHIER.match(ligne):
            break  # §15 et la suite : les décisions gardent leur date
        lignes.append((numero, ligne))
    return lignes


def _fichiers_lus() -> list[Path]:
    fichiers = [RACINE / document for document in DOCUMENTS_REGIS]
    for dossier in DOSSIERS_LUS:
        fichiers += [
            chemin
            for chemin in sorted((RACINE / dossier).rglob("*"))
            if chemin.suffix in SUFFIXES_LUS and "node_modules" not in chemin.parts
        ]
    return fichiers


@pytest.mark.parametrize("document", DOCUMENTS_REGIS)
def test_un_document_ne_tient_pas_d_historique(document: str) -> None:
    """L'état présent seulement : l'historique est celui de `git log` (§13)."""
    fautes = [
        f"{document}:{numero} : {ligne.strip()[:100]}"
        for numero, ligne in _lignes_regies(document)
        if TITRE_HISTORIQUE.match(ligne) or DATE_DE_NARRATION.search(ligne)
    ]
    assert not fautes, "historique ou date de narration :\n" + "\n".join(fautes)


def test_chaque_renvoi_designe_une_section_qui_existe() -> None:
    """Numérotation stable (§13) : un renvoi cassé envoie le lecteur nulle part, sans bruit."""
    fautes = []
    for chemin in _fichiers_lus():
        texte = source(chemin)
        for renvoi in RENVOI.finditer(texte):
            cible = CIBLES[renvoi.group(1)]
            ligne = texte.count("\n", 0, renvoi.start()) + 1
            fautes += [
                f"{chemin.relative_to(RACINE)}:{ligne} : {cible} §{numero}"
                for numero in NUMERO.findall(renvoi.group(2))
                if numero not in _sections(cible)
            ]
    assert not fautes, "renvois vers une section absente :\n" + "\n".join(fautes)

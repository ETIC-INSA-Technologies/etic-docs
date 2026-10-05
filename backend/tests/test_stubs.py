"""Points non livrés — `ARCHITECTURE.md` §1.1.

**État : les Lots 1 et 2 sont livrés, aucun service ne porte de stub.** Ce fichier reste la
garantie exécutable de la convention pour tout point qui ne serait pas livré, Lot 3 compris :

- un stub répond `501 not_implemented`, **jamais** `200` avec une donnée inventée ;
- il porte un marqueur `TODO(Lot <n> — <exigence>, §<section>)` **citant l'exigence** qu'il porte ;
- ses `details` citent une section, jamais un code d'exigence, qui finirait affiché.

**L'inventaire n'est pas écrit à la main** : il est dérivé du code par analyse AST. Tout appel à
`not_implemented()` dans `app/services/` est un stub, qu'il ait été déclaré ici ou non.
"""

from __future__ import annotations

import ast
import fnmatch
import functools
import re
from pathlib import Path

import pytest

from app.core.errors import not_implemented
from tests.aides import RACINE_APP, arbre_ast, source

pytestmark = pytest.mark.croise

#: Modules de service portant **délibérément** un stub. Vide : les Lots 1 et 2 sont livrés.
#: Ajouter un stub sans l'y déclarer, ou livrer un stub sans l'en retirer, fait échouer la suite.
MODULES_STUB_DECLARES: frozenset[str] = frozenset()

#: Marqueur d'un stub : lot à venir et identifiant d'exigence (`ADM-02`, `MET-10`…).
MARQUEUR_AVEC_EXIGENCE = re.compile(r"TODO\(Lot [23] — [^)]*\b[A-Z]{2,4}-\d{2}\b")


def _modules_avec_stub() -> dict[str, list[int]]:
    """Inventaire des stubs **dérivé du code** : module → lignes appelant `not_implemented`.

    Analyse AST plutôt que `grep` : l'import, la docstring qui parle du helper et un nom de
    variable homonyme ne sont pas des sites d'appel.
    """
    inventaire: dict[str, list[int]] = {}
    for chemin in sorted((RACINE_APP / "services").glob("*.py")):
        lignes = [
            noeud.lineno
            for noeud in ast.walk(arbre_ast(chemin))
            if isinstance(noeud, ast.Call)
            and isinstance(noeud.func, ast.Name)
            and noeud.func.id == "not_implemented"
        ]
        if lignes:
            inventaire[chemin.name] = lignes
    return inventaire


def test_l_inventaire_des_stubs_est_celui_du_code() -> None:
    """Un stub apparu sans déclaration, ou livré sans être retiré, se voit ici."""
    assert set(_modules_avec_stub()) == set(MODULES_STUB_DECLARES)


def test_chaque_stub_porte_son_marqueur_et_son_exigence() -> None:
    """Marqueur grep-able **citant** son exigence — un stub sans exigence est un écart."""
    for module, lignes in _modules_avec_stub().items():
        texte = source(RACINE_APP / "services" / module)
        marqueurs = [ligne for ligne in texte.splitlines() if "TODO(Lot" in ligne]
        assert marqueurs, f"{module} : stub sans marqueur (lignes {lignes})"
        assert any(map(MARQUEUR_AVEC_EXIGENCE.search, marqueurs)), f"{module} : sans exigence"


def test_le_marqueur_exige_un_identifiant_d_exigence() -> None:
    """La règle est vérifiée même sans stub : un renvoi à une section seule ne suffit pas."""
    assert MARQUEUR_AVEC_EXIGENCE.search("# TODO(Lot 3 — INT-06, §7.4) : envoi en signature.")
    assert not MARQUEUR_AVEC_EXIGENCE.search("# TODO(Lot 3 — §7.4) : formulaire trésorerie.")


def test_un_stub_repond_501_sans_donnee() -> None:
    """La forme d'un stub reste celle de §1.1, prête pour un point non livré."""
    erreur = not_implemented("Fonction à venir.", section="§7.3")

    assert erreur.http_status == 501
    assert erreur.code == "not_implemented"
    assert "exigence" not in erreur.details


#: Arbres hors backend qui portent, eux aussi, des points ouverts (§1.1).
SOURCES_HORS_BACKEND: tuple[tuple[str, str], ...] = (
    ("frontend/src", "*.ts*"),
    ("hubspot-card/src", "*.ts*"),
)

#: Forme minimale d'un marqueur hors backend : lot, puis **au moins** une section du cahier.
#: Le Lot 3 n'est pas spécifié (§3.4) — ses points ouverts n'ont pas d'exigence à citer ; ceux
#: du Lot 2 en ont une, et `MARQUEUR_AVEC_EXIGENCE` l'exige.
MARQUEUR_AVEC_RENVOI = re.compile(r"TODO\(Lot [23] — [^)]*§\d|" + MARQUEUR_AVEC_EXIGENCE.pattern)


@functools.cache
def _marqueurs_hors_backend() -> tuple[tuple[str, str], ...]:
    """(chemin relatif, ligne) de chaque `TODO(Lot …)` du front et de la carte.

    `node_modules` est élagué : les dépendances de la carte sont installées **sous**
    `hubspot-card/src`, et `rglob` y lisait des milliers de fichiers tiers à chaque appel.
    """
    racine = Path(RACINE_APP).resolve().parent.parent
    return tuple(
        (str(chemin.relative_to(racine)), ligne.strip())
        for dossier, motif in SOURCES_HORS_BACKEND
        for chemin in _sources(racine / dossier, motif)
        for ligne in chemin.read_text(encoding="utf-8").splitlines()
        if "TODO(Lot" in ligne
    )


def _sources(dossier: Path, motif: str) -> list[Path]:
    """Fichiers de `dossier` qui répondent à `motif`, sans descendre dans `node_modules`."""
    trouves = []
    for parent, sous_dossiers, fichiers in dossier.walk():
        sous_dossiers[:] = [nom for nom in sous_dossiers if nom != "node_modules"]
        trouves += [parent / nom for nom in fichiers if fnmatch.fnmatch(nom, motif)]
    return sorted(trouves)


def test_les_marqueurs_hors_backend_restent_grep_ables() -> None:
    """Les points ouverts du front et de la carte portent le **même** marqueur (§1.1).

    La règle vérifiée est la forme, pas la présence dans un fichier donné : un point livré fait
    disparaître son marqueur, et nommer un fichier rendait ce test dépendant de l'ordre des
    livraisons. Ce qui ne doit jamais arriver, c'est un marqueur qui ne renvoie nulle part : il
    échapperait à l'inventaire de ce qui reste à faire.
    """
    fautifs = [
        f"{chemin} : {ligne}"
        for chemin, ligne in _marqueurs_hors_backend()
        if not MARQUEUR_AVEC_RENVOI.search(ligne)
    ]
    assert not fautifs, "marqueurs sans renvoi au cahier :\n" + "\n".join(fautifs)


def test_un_marqueur_de_lot_2_hors_backend_cite_son_exigence() -> None:
    """Le Lot 2 est spécifié : chacun de ses points ouverts porte l'exigence qu'il tient."""
    fautifs = [
        f"{chemin} : {ligne}"
        for chemin, ligne in _marqueurs_hors_backend()
        if "TODO(Lot 2" in ligne and not MARQUEUR_AVEC_EXIGENCE.search(ligne)
    ]
    assert not fautifs, "marqueurs de Lot 2 sans exigence :\n" + "\n".join(fautifs)

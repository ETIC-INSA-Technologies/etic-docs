"""Points non livrés — `ARCHITECTURE.md` §1.1.

**État : le socle du Lot 1 ne compte plus aucun stub.** La création d'étude (§15.6), dernier
endpoint à répondre `501`, est livrée. Ce fichier reste la garantie exécutable de la convention
pour la suite — le Lot 2 en réintroduira :

- un stub répond `501 not_implemented`, **jamais** `200` avec une donnée inventée ;
- il porte un marqueur `TODO(Lot 2|3 — <exigence>, §<section>)` **citant l'exigence** qu'il porte ;
- ses `details` citent une section, jamais un code d'exigence, qui finirait affiché.

**L'inventaire n'est pas écrit à la main** : il est dérivé du code par analyse AST. Tout appel à
`not_implemented()` dans `app/services/` est un stub, qu'il ait été déclaré ici ou non.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

from app.core.errors import not_implemented
from tests.aides import RACINE_APP, arbre_ast, source

#: Modules de service portant **délibérément** un stub. Vide : le Lot 1 est entièrement livré.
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
    assert MARQUEUR_AVEC_EXIGENCE.search("# TODO(Lot 2 — ADM-02, §8.2) : statut obligatoire.")
    assert not MARQUEUR_AVEC_EXIGENCE.search("# TODO(Lot 3 — §7.4) : formulaire trésorerie.")


def test_un_stub_repond_501_sans_donnee() -> None:
    """La forme d'un stub reste celle de §1.1, prête pour le Lot 2."""
    erreur = not_implemented("Fonction à venir.", section="§7.3")

    assert erreur.http_status == 501
    assert erreur.code == "not_implemented"
    assert "exigence" not in erreur.details


def test_les_marqueurs_hors_backend_restent_grep_ables() -> None:
    """Les points ouverts du front portent le même marqueur que ceux du backend (§1.1)."""
    racine = Path(RACINE_APP).resolve().parent.parent
    chemin = racine / "frontend" / "src" / "pages" / "ParametresPage.tsx"
    if chemin.is_file():  # dépôt partiel (image backend seule)
        assert "TODO(Lot " in chemin.read_text(encoding="utf-8")

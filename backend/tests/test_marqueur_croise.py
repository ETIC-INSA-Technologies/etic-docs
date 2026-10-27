"""Le marqueur `croise` suit ce que les tests lisent — `scripts/verifier.sh`, bloc PROJET.

`verifier.sh` joue à part les tests marqués `croise`, seuls rejoués quand l'admin ou la carte
change : leur étape a `frontend/src` et `hubspot-card/src` dans son empreinte, l'étape des autres
tests ne les a pas. Un test qui lirait ces sources sans le marqueur ne serait pas relancé par
une modification du front. Il ne collecte que les fichiers où `grep` trouve `mark.croise` : le
contrôle ci-dessous cherche le même texte.
"""

from __future__ import annotations

from pathlib import Path

from tests.aides import litteraux_operants, source

CE_FICHIER = Path(__file__).resolve()

#: Premiers segments d'un chemin relatif à la racine du dépôt qui désignent le front ou la carte.
SOURCES_CROISEES = frozenset({"frontend", "hubspot-card"})


def _lit_le_front_ou_la_carte(chemin: Path) -> bool:
    """Une chaîne opérante du test commence par un dossier de `SOURCES_CROISEES`.

    Le texte est filtré avant l'analyse AST, la seule coûteuse : une chaîne qui commence par
    `frontend` ou `hubspot-card` porte ce mot tel quel dans la source. Seuls quelques fichiers sur
    une centaine sont alors analysés.
    """
    if not any(dossier in source(chemin) for dossier in SOURCES_CROISEES):
        return False
    return any(texte.split("/")[0] in SOURCES_CROISEES for texte in litteraux_operants(chemin))


def test_un_test_qui_lit_le_front_ou_la_carte_porte_le_marqueur_croise() -> None:
    sans_marqueur = [
        chemin.name
        for chemin in sorted(CE_FICHIER.parent.glob("test_*.py"))
        # Ce fichier cite les dossiers sans les lire.
        if chemin != CE_FICHIER
        and "mark.croise" not in source(chemin)
        and _lit_le_front_ou_la_carte(chemin)
    ]
    assert sans_marqueur == []

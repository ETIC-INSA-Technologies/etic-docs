"""Les boutons et onglets que citent les consignes existent, sous ce nom, dans la carte et l'admin.

Une consigne dit où corriger en nommant le bouton tel qu'il s'affiche (cahier §5.1.1) :
« Rafraîchir la synchro » sur la carte, « Synchroniser » dans l'admin, l'onglet « Contenu »… Le
serveur rédige la consigne, l'écran porte le bouton : rien ne les lie. Un bouton renommé laissait
la consigne citer un bouton disparu — c'est arrivé avec « Resynchroniser depuis HubSpot », devenu
« Synchroniser » dans l'admin.

Ce test relève chaque nom entre guillemets français des textes de consigne
(`redaction_incoherences`, phrases d'action de `libelles`) et exige qu'il soit **déclaré** ici,
avec l'écran qui le porte — puis que cet écran le porte bien. Les libellés de bouton que le
serveur sert lui-même (correction du contenu, « Écrire dans HubSpot ») n'ont pas de copie à
contrôler : leur seule source est le serveur.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Final

import pytest

from app.core import libelles
from app.services import redaction_incoherences
from tests.aides import source

pytestmark = pytest.mark.croise

RACINE: Final = Path(__file__).resolve().parents[2]
CARTE: Final = RACINE / "hubspot-card" / "src" / "app" / "cards"
ADMIN: Final = RACINE / "frontend" / "src"

#: Nom cité → fichiers d'écran et forme sous laquelle il y figure (texte d'un bouton, titre
#: d'onglet, début d'un libellé composé).
BOUTONS_CITES: Final[dict[str, list[tuple[Path, str]]]] = {
    "Rafraîchir la synchro": [
        (CARTE / "milieu" / "EnTeteEtude.tsx", "Rafraîchir la synchro"),
        (CARTE / "components" / "BandeauIncoherences.tsx", "Rafraîchir la synchro"),
    ],
    "Synchroniser": [
        (ADMIN / "pages" / "EtudeDetailPage.tsx", "Synchroniser\n"),
        (ADMIN / "components" / "etude" / "ATraiter.tsx", "Synchroniser\n"),
    ],
    "Contenu": [(CARTE / "milieu" / "EtudeMilieu.tsx", 'title="Contenu"')],
    "Intervenants": [(CARTE / "milieu" / "EtudeMilieu.tsx", 'title="Intervenants"')],
    "Trésorerie": [(CARTE / "milieu" / "EtudeMilieu.tsx", 'title="Trésorerie"')],
    # La fenêtre de génération nomme son bouton d'après les listes qu'elle corrige :
    # « Corriger les phases, les livrables et les éléments client ».
    "Corriger": [(CARTE / "components" / "generation" / "Correction.tsx", "`Corriger ${")],
}

#: Noms servis par le serveur lui-même, tels que l'écran les affiche.
SERVIS: Final = frozenset({libelles.BOUTON_ECRIRE_HUBSPOT, redaction_incoherences._LIBELLE_CONTENU})

GUILLEMETS: Final = re.compile(r"« ([^»]+?) »")


def _textes_de_consigne() -> list[str]:
    """Les textes dont les consignes sont faites : constantes de `redaction_incoherences`, et
    phrases d'action des données manquantes (`libelles.ACTION*`)."""
    textes = [
        valeur
        for nom, valeur in vars(redaction_incoherences).items()
        if isinstance(valeur, str) and not nom.startswith("__")
    ]
    for nom, valeur in vars(libelles).items():
        if not nom.startswith("ACTION"):
            continue
        if isinstance(valeur, str):
            textes.append(valeur)
        elif hasattr(valeur, "values"):
            textes += [texte for texte in valeur.values() if isinstance(texte, str)]
    return textes


def _cites() -> set[str]:
    return {nom for texte in _textes_de_consigne() for nom in GUILLEMETS.findall(texte)}


def test_chaque_nom_cite_par_une_consigne_est_declare() -> None:
    """Une consigne qui cite un bouton nouveau le déclare ici, avec l'écran qui le porte."""
    inconnus = _cites() - BOUTONS_CITES.keys() - SERVIS
    assert not inconnus, f"Noms cités sans écran déclaré : {sorted(inconnus)}"


@pytest.mark.parametrize("nom", sorted(BOUTONS_CITES))
def test_chaque_nom_cite_figure_dans_son_ecran(nom: str) -> None:
    """Le bouton ou l'onglet cité porte ce nom dans l'écran déclaré : un renommage fait échouer
    ce test au lieu de laisser une consigne fausse."""
    for chemin, forme in BOUTONS_CITES[nom]:
        assert forme in source(chemin), f"« {nom} » introuvable dans {chemin.relative_to(RACINE)}"


def test_la_table_ne_garde_pas_de_nom_qu_aucune_consigne_ne_cite() -> None:
    """Un nom qui n'est plus cité sort de la table : elle ne contrôle que ce qui sert."""
    assert set(BOUTONS_CITES) <= _cites()

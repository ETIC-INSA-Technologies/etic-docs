"""Pureté de la résolution et des planificateurs : ni base, ni HubSpot à l'import.

`resolution_balises` et `rendus/*` se disent purs (`ARCHITECTURE.md` §3) : leur import ne doit
charger ni la session SQL (`app.core.db` construit un moteur au chargement), ni le modèle, ni
le client HubSpot, ni le service des paramètres. Vérifié dans un sous-processus, sur un
interpréteur neuf : le processus de test a déjà tout importé.

Un seul sous-processus pour tous les modules (un interpréteur coûte ~0,4 s) : ils y sont importés
l'un après l'autre, et chacun répond des interdits chargés par **son** import. Un interdit déjà
chargé par un module précédent est imputé à celui-ci, qui échoue donc le premier.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

RACINE_BACKEND = Path(__file__).resolve().parents[1]

#: Ce qu'un module pur ne charge pas.
INTERDITS = (
    "app.core.db",
    "app.models",
    "sqlalchemy",
    "app.integrations.hubspot",
    "app.services.parametres",
)

MODULES_PURS = (
    "app.services.resolution_balises",
    "app.services.rendus.conditions",
    "app.services.rendus.echeancier",
    "app.services.rendus.marqueurs",
    "app.services.rendus.texte_conditionnel",
)

_SONDE = f"""
import importlib, json, sys
charges = {{}}
for module in {MODULES_PURS!r}:
    avant = set(sys.modules)
    importlib.import_module(module)
    charges[module] = [m for m in {INTERDITS!r} if m in sys.modules and m not in avant]
print(json.dumps(charges))
"""


def test_un_module_pur_ne_charge_ni_la_base_ni_hubspot() -> None:
    sortie = subprocess.run(
        [sys.executable, "-c", _SONDE],
        capture_output=True,
        text=True,
        check=True,
        cwd=RACINE_BACKEND,
    )
    charges = json.loads(sortie.stdout)
    assert {module: interdits for module, interdits in charges.items() if interdits} == {}

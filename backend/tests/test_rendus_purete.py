"""Pureté de la résolution et des planificateurs : ni base, ni HubSpot à l'import.

`resolution_balises` et `rendus/*` se disent purs (`ARCHITECTURE.md` §3) : leur import ne doit
charger ni la session SQL (`app.core.db` construit un moteur au chargement), ni le modèle, ni
le client HubSpot, ni le service des paramètres. Vérifié dans un sous-processus, sur un
interpréteur neuf : le processus de test a déjà tout importé.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

RACINE_BACKEND = Path(__file__).resolve().parents[1]

#: Ce qu'un module pur ne charge pas.
INTERDITS = (
    "app.core.db",
    "app.models",
    "sqlalchemy",
    "app.integrations.hubspot",
    "app.services.parametres",
)


@pytest.mark.parametrize(
    "module",
    [
        "app.services.resolution_balises",
        "app.services.rendus.conditions",
        "app.services.rendus.echeancier",
        "app.services.rendus.marqueurs",
        "app.services.rendus.texte_conditionnel",
    ],
)
def test_un_module_pur_ne_charge_ni_la_base_ni_hubspot(module: str) -> None:
    code = (
        f"import sys; import {module}; "
        f"print(','.join(m for m in {INTERDITS!r} if m in sys.modules))"
    )
    sortie = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
        cwd=RACINE_BACKEND,
    )
    assert sortie.stdout.strip() == ""

"""Chaque clé du registre des réglages a son champ dans la page Paramètres de l'admin (ADM-04).

La page n'a plus de section générique où régler une clé en JSON : une clé ajoutée à
`services/parametres.py::REGLAGES` sans son champ ne serait réglable nulle part, alors que tout
doit rester faisable dans l'admin. Ce test lit l'admin et exige :

- que les constantes `CLE_*` de `frontend/src/lib/parametres.ts` soient exactement les clés du
  registre — ni clé oubliée, ni constante d'une clé retirée ;
- que la page écrive chacune par un champ : `nombre(X)` pour un réglage chiffré (dont la clé est
  déclarée dans `components/parametres/reglages.ts`), `changer(CLE_…)` ou
  `saisieChangee(CLE_…)` pour les autres.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.services import parametres

pytestmark = pytest.mark.croise

_FRONT = Path(__file__).resolve().parents[2] / "frontend" / "src"
CLES_FRONT = _FRONT / "lib" / "parametres.ts"
REGLAGES_FRONT = _FRONT / "components" / "parametres" / "reglages.ts"
PAGE = _FRONT / "pages" / "ParametresPage.tsx"


def _constantes_de_cle() -> dict[str, str]:
    """`export const CLE_X = "cle";` de `lib/parametres.ts` : nom de constante → clé."""
    source = CLES_FRONT.read_text(encoding="utf-8")
    return dict(re.findall(r'^export const (CLE_\w+) = "([^"]+)";', source, flags=re.MULTILINE))


def _reglages_chiffres() -> dict[str, str]:
    """`export const X: ReglageNombre = { … cle: CLE_Y … };` : nom du réglage → constante."""
    source = REGLAGES_FRONT.read_text(encoding="utf-8")
    blocs = re.findall(
        r"^export const (\w+): ReglageNombre = \{(.*?)^\};", source, flags=re.MULTILINE | re.DOTALL
    )
    return {
        nom: cle.group(1)
        for nom, corps in blocs
        if (cle := re.search(r"^\s*cle: (CLE_\w+),", corps, flags=re.MULTILINE))
    }


def _constantes_ecrites_par_la_page() -> set[str]:
    """Les constantes de clé que la page écrit par un champ."""
    page = PAGE.read_text(encoding="utf-8")
    ecrites = set(re.findall(r"\b(?:changer|saisieChangee)\((CLE_\w+)\b", page))
    chiffres = _reglages_chiffres()
    ecrites |= {chiffres[nom] for nom in re.findall(r"\bnombre\((\w+)\)", page) if nom in chiffres}
    return ecrites


def test_l_admin_declare_exactement_les_cles_du_registre() -> None:
    declarees = set(_constantes_de_cle().values())

    assert declarees, f"aucune constante CLE_* lue dans {CLES_FRONT}"
    assert sorted(set(parametres.REGLAGES) - declarees) == [], "clé du registre sans constante"
    assert sorted(declarees - set(parametres.REGLAGES)) == [], "constante d'une clé hors registre"


def test_chaque_cle_du_registre_a_son_champ_dans_la_page() -> None:
    constantes = _constantes_de_cle()
    ecrites = {constantes[nom] for nom in _constantes_ecrites_par_la_page() if nom in constantes}

    assert sorted(set(parametres.REGLAGES) - ecrites) == []


def test_la_lecture_de_la_page_voit_chaque_forme_de_champ() -> None:
    """Garde-fou du garde-fou : une lecture qui ne verrait plus une forme serait verte à tort."""
    ecrites = _constantes_ecrites_par_la_page()

    assert "CLE_PRIX_JEH_DEFAUT" in ecrites  # nombre(PRIX_JEH)
    assert "CLE_SLACK_CANAL_ALERTES" in ecrites  # changer(…)
    assert "CLE_SIGNATURE_ADRESSE_PRESIDENT" in ecrites  # saisieChangee(…)

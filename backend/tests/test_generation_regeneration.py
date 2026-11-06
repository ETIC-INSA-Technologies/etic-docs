"""Message de régénération d'un document envoyé ou signé (GEN-06, §15.14, §15.27).

Ce que la confirmation suggère plutôt qu'une nouvelle version : les avenants et le rectificatif
du document d'origine, sous les codes que l'interface affiche — jamais une rupture, qui met fin
au contrat au lieu de le refaire.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.core import natures
from app.core.constants import ORIGINE_DOCUMENT_GENERE
from app.core.references import code_affiche
from app.services import avenants, statuts_document
from app.services.generation import preparation


def _type(code: str) -> SimpleNamespace:
    """Un type de référence : sa nature est son code (`core/natures.py`)."""
    assert natures.modification(code) is not None
    return SimpleNamespace(code=code, nature=code, code_affiche=code_affiche(code, code))


BC_AV, BC_RE, BC_RU = _type("BCAV"), _type("BCRE"), _type("BCRU")
CE_AV, CE_RU = _type("CEAV"), _type("CERU")


def _document(statut: str) -> SimpleNamespace:
    return SimpleNamespace(statut=statut, origine=ORIGINE_DOCUMENT_GENERE)


def _signe() -> SimpleNamespace:
    return _document(statuts_document.STATUT_SIGNE)


def test_gen06_le_remplacement_d_un_brouillon_ne_redit_pas_le_document() -> None:
    """Le brouillon remplacé est montré à côté du message, titre et fichier compris."""
    regeneration = preparation._regeneration(  # type: ignore[arg-type]
        _document(statuts_document.STATUT_BROUILLON)
    )

    assert regeneration is not None
    assert not regeneration.confirmation_requise
    assert regeneration.message == "Le brouillon existant sera mis à la corbeille du Drive."


def test_gen06_la_confirmation_ne_redit_pas_le_nom_du_fichier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(avenants, "types_possibles", lambda _document: [])

    regeneration = preparation._regeneration(_signe())  # type: ignore[arg-type]

    assert regeneration is not None
    assert regeneration.message == (
        "Ce document a déjà été signé. Il sera conservé, et un nouveau document sera créé."
    )


@pytest.mark.parametrize(
    ("possibles", "suggestion", "avenant"),
    [
        (
            [BC_RU, BC_AV, BC_RE],
            " Un avenant (BC AV) ou un rectificatif (BC RE) est en général préférable à une "
            "nouvelle version.",
            BC_AV,
        ),
        (
            [CE_RU, CE_AV],
            " Un avenant (CE AV) est en général préférable à une nouvelle version.",
            CE_AV,
        ),
        (
            [BC_RE],
            " Un rectificatif (BC RE) est en général préférable à une nouvelle version.",
            BC_RE,
        ),
        ([CE_RU], "", None),
    ],
    ids=["bc", "ce", "rectificatif_seul", "rupture_seule"],
)
def test_gen06_la_regeneration_suggere_avenants_et_rectificatif_jamais_une_rupture(
    monkeypatch: pytest.MonkeyPatch, possibles, suggestion: str, avenant
) -> None:
    monkeypatch.setattr(avenants, "types_possibles", lambda _document: possibles)

    regeneration = preparation._regeneration(_signe())  # type: ignore[arg-type]

    assert regeneration is not None
    assert regeneration.confirmation_requise
    assert regeneration.message.endswith(
        "Il sera conservé, et un nouveau document sera créé." + suggestion
    )
    assert regeneration.avenant is avenant

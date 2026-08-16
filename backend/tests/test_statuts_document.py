"""Machine à états des statuts de document — DATA-03 (`DATABASE.md` §6).

La base garantit le **domaine de valeurs**, l'application garantit les **transitions** :
`brouillon → envoye → signe`, sans retour arrière. Toute transition non listée est rejetée.
"""

from __future__ import annotations

import itertools

import pytest

from app.core.constants import STATUTS_DOCUMENT
from app.core.errors import AppError
from app.services.statuts_document import (
    TRANSITIONS,
    exiger_statut_connu,
    statut_connu,
    statut_initial,
    transition_autorisee,
    transitions_possibles,
    verifier_transition,
)

#: Les seules transitions admises, énoncées **ici** et non lues depuis `TRANSITIONS` : le
#: test doit échouer si la table du code change sans que `DATABASE.md` §6 change aussi.
TRANSITIONS_VALIDES: set[tuple[str, str]] = {("brouillon", "envoye"), ("envoye", "signe")}

TOUTES_LES_PAIRES = sorted(itertools.product(STATUTS_DOCUMENT, repeat=2))


@pytest.mark.parametrize(("depuis", "vers"), sorted(TRANSITIONS_VALIDES))
def test_data03_transitions_valides_acceptees(depuis: str, vers: str) -> None:
    """DATA-03 : `brouillon → envoye → signe` sont les deux transitions du cycle de vie."""
    assert verifier_transition(depuis=depuis, vers=vers) == vers
    assert transition_autorisee(depuis=depuis, vers=vers)


@pytest.mark.parametrize(
    ("depuis", "vers"),
    [paire for paire in TOUTES_LES_PAIRES if paire not in TRANSITIONS_VALIDES],
)
def test_data03_toute_transition_non_listee_est_rejetee(depuis: str, vers: str) -> None:
    """DATA-03 : tout le reste du produit cartésien est refusé — retours arrière compris."""
    with pytest.raises(AppError) as capture:
        verifier_transition(depuis=depuis, vers=vers)

    exc = capture.value
    assert exc.code == "invalid_status_transition"
    assert exc.http_status == 409
    assert exc.details["statut_actuel"] == depuis
    assert exc.details["statut_demande"] == vers
    assert not transition_autorisee(depuis=depuis, vers=vers)


def test_data03_transition_sur_place_rejetee() -> None:
    """DATA-03 : `envoye → envoye` produirait un audit sans changement réel (NFR-04)."""
    with pytest.raises(AppError) as capture:
        verifier_transition(depuis="envoye", vers="envoye")

    assert capture.value.code == "invalid_status_transition"


def test_data03_signe_est_terminal() -> None:
    """DATA-03 : un document signé ne redevient rien — le statut reste une preuve (INT-06)."""
    assert transitions_possibles("signe") == ()
    assert TRANSITIONS["signe"] == frozenset()


def test_data03_statut_hors_domaine_est_une_donnee_invalide() -> None:
    """DATA-03 : hors domaine → 400 (donnée invalide), pas 409 (conflit d'état)."""
    with pytest.raises(AppError) as capture:
        verifier_transition(depuis="brouillon", vers="archive")

    assert capture.value.code == "invalid_request"
    assert capture.value.http_status == 400

    with pytest.raises(AppError) as capture_filtre:
        exiger_statut_connu("brouilon", champ="statut")

    assert capture_filtre.value.code == "invalid_request"


def test_data03_machine_alignee_sur_le_domaine_de_la_base() -> None:
    """DATA-03 : la machine à états couvre exactement `STATUTS_DOCUMENT` (`DATABASE.md` §6)."""
    assert set(TRANSITIONS) == set(STATUTS_DOCUMENT)
    for arrivees in TRANSITIONS.values():
        assert arrivees <= set(STATUTS_DOCUMENT)


def test_data03_statut_initial_est_brouillon() -> None:
    """DATA-03 : un document créé par ETIC Docs part en `brouillon`."""
    assert statut_initial() == "brouillon"
    assert statut_connu("brouillon")
    assert not statut_connu("importe")

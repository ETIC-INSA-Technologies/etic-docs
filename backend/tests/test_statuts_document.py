"""Machine à états des statuts de document — DATA-03 (`DATABASE.md` §6).

La base garantit le **domaine de valeurs**, l'application garantit les **transitions** : à la
main, `brouillon → envoye → signe`, sans retour arrière ; par la signature électronique,
`brouillon → envoye`, puis `envoye → signe | brouillon`. Toute transition non listée est
rejetée.
"""

from __future__ import annotations

import itertools
from datetime import UTC, date, datetime

import pytest

from app.core.constants import STATUTS_DOCUMENT
from app.core.errors import AppError
from app.services import statuts_document
from app.services.statuts_document import (
    TRANSITIONS,
    TRANSITIONS_SIGNATURE,
    exiger_statut_connu,
    signe_le,
    statut_connu,
    statut_initial,
    transition_autorisee,
    transitions_possibles,
    verifier_transition,
)

#: Les seules transitions admises, énoncées **ici** et non lues depuis `TRANSITIONS` : le
#: test doit échouer si la table du code change sans que `DATABASE.md` §6 change aussi.
TRANSITIONS_VALIDES: set[tuple[str, str]] = {("brouillon", "envoye"), ("envoye", "signe")}
#: Celles de la voie automatique (signature électronique), énoncées ici pour la même raison.
TRANSITIONS_SIGNATURE_VALIDES: set[tuple[str, str]] = {
    ("brouillon", "envoye"),
    ("envoye", "signe"),
    ("envoye", "brouillon"),
}

TOUTES_LES_PAIRES = sorted(itertools.product(STATUTS_DOCUMENT, repeat=2))


@pytest.mark.parametrize(("depuis", "vers"), sorted(TRANSITIONS_VALIDES))
def test_data03_transitions_valides_acceptees(depuis: str, vers: str) -> None:
    """DATA-03 : `brouillon → envoye → signe` sont les deux transitions du cycle de vie."""
    assert verifier_transition(depuis=depuis, vers=vers) == vers


@pytest.mark.parametrize(("depuis", "vers"), TOUTES_LES_PAIRES)
def test_signature_la_voie_automatique_a_sa_propre_table(depuis: str, vers: str) -> None:
    """La signature électronique envoie un brouillon, signe un document envoyé ou le ramène en
    brouillon (refus, expiration, annulation) — et rien d'autre, sans lever. La voie manuelle
    garde sa table."""
    attendu = (depuis, vers) in TRANSITIONS_SIGNATURE_VALIDES
    assert transition_autorisee(depuis=depuis, vers=vers, voie="signature") is attendu
    manuelle = (depuis, vers) in TRANSITIONS_VALIDES
    assert transition_autorisee(depuis=depuis, vers=vers, voie="manuelle") is manuelle


def test_signature_le_retour_en_brouillon_reste_ferme_a_la_main() -> None:
    """Un document envoyé ne redevient pas brouillon par `PATCH …/statut` : ce retour n'est
    ouvert qu'à la voie automatique."""
    with pytest.raises(AppError) as capture:
        verifier_transition(depuis="envoye", vers="brouillon")

    assert capture.value.code == "invalid_status_transition"
    assert TRANSITIONS_SIGNATURE["envoye"] == {"signe", "brouillon"}


def test_signe_le_horodatage_du_fournisseur_en_date_de_paris(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """La date réelle du fournisseur est la date civile à Paris (22 h 30 UTC le 31 mai = 1er juin
    à Paris) ; sans elle, la présomption du jour (UTC) demeure ; hors `signe`, aucune date."""
    monkeypatch.setattr(
        statuts_document, "maintenant", lambda: datetime(2026, 10, 19, 23, 59, tzinfo=UTC)
    )
    instant = datetime(2026, 5, 31, 22, 30, tzinfo=UTC)

    assert signe_le("signe", instant) == date(2026, 6, 1)
    assert signe_le("signe", datetime(2026, 5, 31, 22, 30)) == date(2026, 6, 1)  # naïf = UTC
    assert signe_le("signe") == date(2026, 10, 19)
    assert signe_le("envoye", instant) is None
    assert signe_le("brouillon") is None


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


def test_data03_transition_sur_place_rejetee() -> None:
    """DATA-03 : `envoye → envoye` produirait un audit sans changement réel (NFR-04)."""
    with pytest.raises(AppError) as capture:
        verifier_transition(depuis="envoye", vers="envoye")

    assert capture.value.code == "invalid_status_transition"


def test_data03_signe_est_terminal() -> None:
    """DATA-03 : un document signé ne redevient rien — le statut reste une preuve (INT-06)."""
    assert transitions_possibles("signe", en_signature=False) == ()
    assert TRANSITIONS["signe"] == frozenset()


def test_sig10_rien_a_la_main_pendant_une_signature() -> None:
    """SIG-10 : un document en cours de signature n'a aucune transition manuelle proposée."""
    assert transitions_possibles("envoye", en_signature=False) == ("signe",)
    assert transitions_possibles("envoye", en_signature=True) == ()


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

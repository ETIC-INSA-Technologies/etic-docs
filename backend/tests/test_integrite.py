"""Violations d'unicité traduites en conflit — MET-01, MET-02 (`ARCHITECTURE.md` §3.3).

`grep IntegrityError` ne renvoyait rien dans `app/` : un doublon de `uq_etudes_numero` ou
`uq_etudes_hubspot_deal_id` serait sorti en `internal_error`, alors qu'`errors.conflict()`
existe et que l'appelant a besoin de savoir qu'il a simplement réessayé une valeur prise.

Le contrôle préalable en Python ne suffit pas : deux requêtes concurrentes le passent toutes
les deux, et seule la base tranche. C'est pourquoi le filet est posé au bord de l'écriture.
"""

from __future__ import annotations

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import conflit_si_doublon, nom_contrainte
from app.core.errors import AppError
from app.models import Etude


def _inserer(db: Session, etude: Etude, message: str, **details: object) -> None:
    """Insère sous le filet — la forme exacte d'un bord d'écriture applicatif."""
    with conflit_si_doublon(message, **details):
        db.add(etude)
        db.flush()


def test_met01_un_numero_d_etude_en_doublon_devient_un_conflit(db: Session, make_etude) -> None:
    """MET-01 : `409` citant la valeur fautive, jamais `internal_error`."""
    make_etude(numero="0421", hubspot_deal_id="DEAL-A")

    with pytest.raises(AppError) as capture:
        _inserer(
            db,
            Etude(numero="0421", hubspot_deal_id="DEAL-B", type_contrat="CE"),
            "Une étude porte déjà ce numéro.",
            numero="0421",
        )

    assert capture.value.code == "conflict"
    assert capture.value.http_status == 409
    assert capture.value.details["numero"] == "0421"
    db.rollback()


def test_met02_une_transaction_deja_rattachee_devient_un_conflit(db: Session, make_etude) -> None:
    """MET-02 : une transaction HubSpot ne porte qu'une étude."""
    make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    with pytest.raises(AppError) as capture:
        _inserer(
            db,
            Etude(numero="0999", hubspot_deal_id="DEAL-0421", type_contrat="CE"),
            "Cette transaction est déjà rattachée à une étude.",
            hubspot_deal_id="DEAL-0421",
        )

    assert capture.value.details["hubspot_deal_id"] == "DEAL-0421"
    db.rollback()


def test_la_contrainte_violee_est_nommee_dans_les_details(db: Session, make_etude) -> None:
    """Le détail dit **laquelle** des unicités a sauté — sans jamais exposer le SQL brut."""
    make_etude(numero="0421", hubspot_deal_id="DEAL-A")

    with pytest.raises(AppError) as capture:
        _inserer(
            db,
            Etude(numero="0421", hubspot_deal_id="DEAL-B", type_contrat="CE"),
            "Doublon.",
            numero="0421",
        )

    contrainte = capture.value.details["contrainte"]
    assert "numero" in contrainte
    assert "INSERT" not in contrainte, "aucun fragment de SQL dans une réponse d'API"
    db.rollback()


def test_une_contrainte_non_identifiee_ne_bloque_pas_la_traduction() -> None:
    """Le nom de contrainte enrichit le conflit ; il ne le conditionne pas."""
    exception = IntegrityError("INSERT ...", None, Exception("message sans nom de contrainte"))

    assert nom_contrainte(exception) is None

    with pytest.raises(AppError) as capture, conflit_si_doublon("Doublon."):
        raise exception

    assert capture.value.code == "conflict"
    assert "contrainte" not in capture.value.details


def test_une_autre_exception_traverse_sans_etre_requalifiee() -> None:
    """Seules les violations d'intégrité deviennent des conflits — pas tout ce qui échoue."""
    with pytest.raises(ValueError, match="autre chose"):
        _lever(ValueError("autre chose"))


def _lever(exception: BaseException) -> None:
    """Lève sous le filet, pour distinguer ce qu'il requalifie de ce qu'il laisse passer."""
    with conflit_si_doublon("Doublon."):
        raise exception

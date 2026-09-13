"""Journalisation structurée — NFR-08 (`ARCHITECTURE.md` §9).

Le format des logs et le masquage des secrets n'étaient couverts par aucun test, alors que ce
sont eux qui rendent un incident diagnosticable : sans `correlation_id`, suivre une requête de
bout en bout est impossible ; sans masquage, un `extra` malheureux publie un jeton dans les
journaux agrégés du VPS mutualisé.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import pytest

from app.core.logging import JsonFormatter, get_correlation_id, set_correlation_id


def _formater(**extra: Any) -> dict[str, Any]:
    """Formate un enregistrement réel avec le formatter de production, et relit son JSON."""
    enregistrement = logging.LogRecord(
        name="eticdocs.essai",
        level=logging.INFO,
        pathname=__file__,
        lineno=42,
        msg="evenement_de_test",
        args=(),
        exc_info=None,
    )
    for cle, valeur in extra.items():
        setattr(enregistrement, cle, valeur)
    return json.loads(JsonFormatter().format(enregistrement))


def test_nfr08_chaque_ligne_est_un_json_portant_les_champs_attendus() -> None:
    """Une ligne = un objet JSON : c'est ce qui rend les journaux exploitables par un agrégateur."""
    charge = _formater(service="hubspot")

    assert charge["level"] == "INFO"
    assert charge["logger"] == "eticdocs.essai"
    assert charge["message"] == "evenement_de_test"
    assert charge["service"] == "hubspot"
    assert charge["source"].endswith(":42")
    assert charge["timestamp"].endswith("+00:00"), "UTC explicite (VPS mutualisé, §9)"


def test_nfr08_le_correlation_id_de_la_requete_est_repris() -> None:
    """NFR-08 : suivre une requête de bout en bout est un simple filtre sur ce champ."""
    set_correlation_id("abc123")
    try:
        charge = _formater()
    finally:
        set_correlation_id(None)

    assert charge["correlation_id"] == "abc123"
    assert get_correlation_id() is None


@pytest.mark.parametrize(
    "cle",
    ["token", "session_token", "SESSION_SECRET", "authorization", "cookie", "jeton_liage"],
)
def test_nfr08_les_cles_sensibles_sont_masquees(cle: str) -> None:
    """Le masquage porte sur le **nom** de la clé, quelle que soit sa casse ou son préfixe."""
    charge = _formater(**{cle: "valeur-tres-secrete"})

    assert charge[cle] == "***"
    assert "valeur-tres-secrete" not in json.dumps(charge)


def test_nfr08_le_masquage_descend_dans_les_structures_imbriquees() -> None:
    """Même règle que le journal d'audit, qui est récursif : deux règles pour les mêmes
    secrets, c'en est une de trop."""
    charge = _formater(
        contexte={"membre": "M-1", "identifiants": {"api_key": "sk-123"}},
        tentatives=[{"authorization": "Bearer xyz"}],
    )

    assert charge["contexte"]["identifiants"]["api_key"] == "***"
    assert charge["tentatives"][0]["authorization"] == "***"
    assert "sk-123" not in json.dumps(charge)
    assert charge["contexte"]["membre"] == "M-1", "seul le sensible est masqué"


def test_nfr08_un_extra_non_serialisable_ne_fait_pas_echouer_le_log() -> None:
    """Un log ne doit jamais casser le traitement qu'il documente."""

    class Opaque:
        def __str__(self) -> str:
            return "objet-opaque"

    charge = _formater(objet=Opaque())

    assert charge["objet"] == "objet-opaque"


def test_nfr08_la_trace_reste_cote_serveur() -> None:
    """`ARCHITECTURE.md` §3.3 : la trace est journalisée, jamais renvoyée à l'appelant."""
    try:
        raise ValueError("panne interne")
    except ValueError:
        import sys

        enregistrement = logging.LogRecord(
            "eticdocs.essai", logging.ERROR, __file__, 1, "echec", (), sys.exc_info()
        )
        charge = json.loads(JsonFormatter().format(enregistrement))

    assert "panne interne" in charge["exception"]

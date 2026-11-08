"""Réglages du moteur PostgreSQL (`app/core/db.py`), vérifiés sans s'y connecter.

La suite tourne sous SQLite : sans ce test, le pool et les paramètres de connexion de la
production ne seraient jamais construits avant le déploiement.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import event

from app.core.db import creer_engine


class _ConnexionIntercepteeError(Exception):
    """Levée à la place de la connexion : le test lit ses paramètres sans réseau."""


def test_moteur_postgres_borne_l_attente_et_entretient_ses_connexions() -> None:
    moteur = creer_engine("postgresql+psycopg://app:secret@hote-inexistant:5432/eticdocs")
    recus: dict[str, Any] = {}

    @event.listens_for(moteur, "do_connect")
    def _intercepter(_dialecte: Any, _record: Any, _cargs: Any, cparams: dict[str, Any]) -> None:
        recus.update(cparams)
        raise _ConnexionIntercepteeError

    with pytest.raises(_ConnexionIntercepteeError):
        moteur.connect()

    # Sous les ~900 s après lesquelles l'overlay de Docker Swarm oublie une connexion inactive.
    assert moteur.pool._recycle < 900
    assert moteur.pool._timeout == 5
    assert moteur.pool._pre_ping is True
    assert recus["connect_timeout"] == 5
    assert recus["keepalives"] == 1
    # Une connexion morte est déclarée telle avant le recyclage.
    sonde = recus["keepalives_idle"] + recus["keepalives_interval"] * recus["keepalives_count"]
    assert sonde < moteur.pool._recycle
    moteur.dispose()

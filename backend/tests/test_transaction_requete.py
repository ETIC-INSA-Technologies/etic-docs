"""Transaction de requête — le commit précède la réponse (`ARCHITECTURE.md` §3.5, NFR-04).

`core/db.py::get_db` valide la transaction à sa sortie. Si cette sortie ne s'exécute qu'après
l'envoi de la réponse (scope `request` par défaut de FastAPI), un commit refusé par la base
laisse au client un `200` alors que rien n'est écrit — ni la donnée, ni son entrée d'audit.
Ce test force l'échec du commit sur une écriture réelle et exige une erreur, pas un succès.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

import app.core.db as module_db
from app.models import TypeDocument
from tests.aides import erreur, evenements_audit


def test_un_commit_refuse_repond_500_et_non_un_succes(
    application: FastAPI,
    entetes_manage: dict[str, str],
    make_type_document,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Le client doit apprendre l'échec : un `2xx` sans données ni audit serait un mensonge."""
    type_document = make_type_document(code="CX", libelle="Convention")
    fabrique_origine = module_db.SessionLocal

    def fabrique_commit_refuse() -> Session:
        session = fabrique_origine()

        def commit_refuse() -> None:
            raise OperationalError("COMMIT", {}, Exception("connexion perdue"))

        session.commit = commit_refuse  # type: ignore[method-assign]
        return session

    # `raise_server_exceptions=False` : on observe ce que reçoit réellement le client, et non
    # l'exception que `FiletExceptionsMiddleware` relaie après avoir répondu.
    with TestClient(application, raise_server_exceptions=False) as client:
        # Après le `lifespan` : seules les sessions de requête (`get_db`) sont visées.
        monkeypatch.setattr(module_db, "SessionLocal", fabrique_commit_refuse)
        reponse = client.patch(
            f"/api/v1/types-document/{type_document.id}",
            headers=entetes_manage,
            json={"libelle": "Convention d'étude"},
        )

    assert reponse.status_code == 500, reponse.text
    assert erreur(reponse)["code"] == "internal_error"
    # Rien n'a été écrit : ni la modification, ni sa trace.
    db.expire_all()
    assert db.get(TypeDocument, type_document.id).libelle == "Convention"
    assert list(evenements_audit(db, action="type.modification")) == []

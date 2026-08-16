"""Aides partagées de la suite de tests — fonctions pures, sans état.

Tout ce qui a besoin d'une fixture (session, client, fabriques) vit dans `conftest.py` ;
ce module ne contient que des outils réutilisables par plusieurs fichiers de test.
"""

from __future__ import annotations

import ast
import base64
import hashlib
import hmac
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from sqlalchemy import select
from sqlalchemy.orm import Session

import app as paquet_application
from app.core.db import engine
from app.models import Base, EvenementAudit

#: Racine du code applicatif — cible des vérifications « par recherche dans le code ».
RACINE_APP: Path = Path(paquet_application.__file__).resolve().parent


# --- Signature v3 HubSpot (AUTH-03) -----------------------------------------------------


def signer_v3(*, methode: str, uri: str, corps: bytes, horodatage: str, secret: str) -> str:
    """`base64(HMAC-SHA256(secret, methode + uri + corps + horodatage))`.

    Réimplémenté ici à partir du **contrat** (`ARCHITECTURE.md` §5.2) plutôt qu'importé de
    `app.auth.hubspot_signature` : un test qui signerait avec le code qu'il vérifie
    passerait encore si les deux dérivaient ensemble.
    """
    base = methode.upper().encode() + uri.encode() + corps + horodatage.encode()
    return base64.b64encode(hmac.new(secret.encode(), base, hashlib.sha256).digest()).decode()


def chemin_avec_params(chemin: str, **params: str | None) -> str:
    """Chemin + query string, encodés **une seule fois**.

    La signature v3 porte sur l'URI telle qu'elle part sur le réseau : construire l'URL et la
    chaîne signée depuis la même fonction est ce qui garantit qu'elles ne divergent pas.
    """
    query = urlencode({cle: valeur for cle, valeur in params.items() if valeur is not None})
    return f"{chemin}?{query}" if query else chemin


# --- Lecture de l'audit (NFR-04) --------------------------------------------------------


def evenements_audit(db: Session, *, action: str | None = None) -> Sequence[EvenementAudit]:
    """Journal d'audit courant, du plus ancien au plus récent.

    `expire_all()` d'abord : la session du test et celle de la requête partagent la même
    connexion SQLite, mais pas la même carte d'identité d'objets.
    """
    db.expire_all()
    requete = select(EvenementAudit).order_by(EvenementAudit.id)
    if action is not None:
        requete = requete.where(EvenementAudit.action == action)
    return db.execute(requete).scalars().all()


# --- Minimisation des données (NFR-05) --------------------------------------------------


def base_contient(motif: str) -> bool:
    """Vrai si `motif` apparaît **où que ce soit** dans la base.

    Balaye toutes les tables et toutes les colonnes : c'est ce qui permet d'affirmer qu'un
    e-mail de rapprochement n'est persisté nulle part (NFR-05), et pas seulement qu'il est
    absent de la colonne qu'on avait en tête.
    """
    with engine.connect() as connexion:
        for table in Base.metadata.sorted_tables:
            for ligne in connexion.execute(select(table)):
                if motif in json.dumps(list(ligne), default=str, ensure_ascii=False):
                    return True
    return False


# --- Vérification « par recherche dans le code » (MET-03) -------------------------------


def _identifiants_docstrings(arbre: ast.AST) -> set[int]:
    porteurs = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    identifiants: set[int] = set()
    for noeud in ast.walk(arbre):
        if not isinstance(noeud, porteurs):
            continue
        corps = noeud.body
        if (
            corps
            and isinstance(corps[0], ast.Expr)
            and isinstance(corps[0].value, ast.Constant)
            and isinstance(corps[0].value.value, str)
        ):
            identifiants.add(id(corps[0].value))
    return identifiants


def litteraux_operants(chemin: Path) -> list[str]:
    """Chaînes littérales **opérantes** d'un module Python : docstrings exclues.

    Une prose d'avertissement qui cite un nom interne HubSpot est utile ; une chaîne qui le
    *manipule* hors du module de mapping est un bug MET-03. L'analyse AST est ce qui permet
    de distinguer les deux, là où un `grep` confondrait tout.
    """
    arbre = ast.parse(chemin.read_text(encoding="utf-8"))
    docstrings = _identifiants_docstrings(arbre)
    return [
        noeud.value
        for noeud in ast.walk(arbre)
        if isinstance(noeud, ast.Constant)
        and isinstance(noeud.value, str)
        and id(noeud) not in docstrings
    ]


def modules_applicatifs() -> list[Path]:
    """Tous les modules Python de `app/`, triés — l'ordre rend les échecs reproductibles."""
    return sorted(RACINE_APP.rglob("*.py"))


# --- Confort ----------------------------------------------------------------------------


def erreur(reponse: Any) -> dict[str, Any]:
    """Enveloppe d'erreur d'une réponse (`ARCHITECTURE.md` §3.3), avec un échec lisible."""
    charge = reponse.json()
    assert "error" in charge, f"réponse sans enveloppe d'erreur : {charge!r}"
    return charge["error"]

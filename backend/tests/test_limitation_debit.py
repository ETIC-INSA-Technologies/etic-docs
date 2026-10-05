"""Limitation de débit (audit S9) — `core/limitation_debit.py`, `ARCHITECTURE.md` §3.3.

Le limiteur passe **avant** toute authentification : les requêtes ci-dessous sont anonymes, et
leur réponse « normale » est donc celle d'une requête non authentifiée (302 vers le SSO, 401).
"""

from __future__ import annotations

import pytest

from app.core import limitation_debit
from app.core.errors import CODE_RATE_LIMITED
from app.core.limitation_debit import REGLES_DEBIT, RegleDebit, regle_du_chemin

# (chemin, méthode, statut attendu sous le plafond)
CHEMINS_LIMITES = [
    ("/api/v1/auth/login", "GET", 302),
    ("/api/v1/carte/contexte", "GET", 401),
    ("/api/v1/incoherences/verifier", "POST", 401),
]


@pytest.mark.parametrize(("chemin", "methode", "statut_normal"), CHEMINS_LIMITES)
def test_au_dela_du_plafond_429_rate_limited(client, chemin, methode, statut_normal) -> None:
    _, regle = regle_du_chemin(chemin)

    for _ in range(regle.par_ip):
        reponse = client.request(methode, chemin, follow_redirects=False)
        assert reponse.status_code == statut_normal

    reponse = client.request(methode, chemin, follow_redirects=False)

    assert reponse.status_code == 429
    erreur = reponse.json()["error"]
    assert erreur["code"] == CODE_RATE_LIMITED
    attente = int(reponse.headers["Retry-After"])
    assert 1 <= attente <= regle.fenetre_secondes + 1
    assert erreur["details"] == {"retry_after_seconds": attente}
    # Le 429 traverse la corrélation, comme toute autre erreur.
    assert reponse.headers.get("X-Request-ID")


def test_route_non_listee_jamais_limitee(client) -> None:
    for _ in range(50):
        assert client.get("/health").status_code == 200


def test_routes_de_carte_partagent_un_compteur(client) -> None:
    """Une clé en `/` couvre le sous-arbre : alterner les routes ne double pas le plafond."""
    _, regle = regle_du_chemin("/api/v1/carte/contexte")
    for i in range(regle.par_ip):
        chemin = "/api/v1/carte/contexte" if i % 2 else "/api/v1/carte/resynchroniser"
        methode = "GET" if i % 2 else "POST"
        assert client.request(methode, chemin).status_code != 429

    assert client.post("/api/v1/carte/etudes").status_code == 429


def test_plafond_par_ip_puis_plafond_global(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(REGLES_DEBIT, "/test", RegleDebit(par_ip=2, par_chemin=3))
    horloge = [1000.0]
    monkeypatch.setattr(limitation_debit.time, "monotonic", lambda: horloge[0])

    assert limitation_debit._verifier("/test", "10.0.0.1") is None
    assert limitation_debit._verifier("/test", "10.0.0.1") is None
    # Même IP : bloquée ; une autre IP passe encore, jusqu'au plafond global.
    assert limitation_debit._verifier("/test", "10.0.0.1") is not None
    assert limitation_debit._verifier("/test", "10.0.0.2") is not None  # global déjà à 3

    # Fenêtre glissante : une minute plus tard, tout repart.
    horloge[0] += 61
    assert limitation_debit._verifier("/test", "10.0.0.1") is None


def test_depot_de_phasage_quelques_ip_ne_bloquent_pas_les_depots_legitimes() -> None:
    """Audit S5 : le global du dépôt est propre à la route et large.

    Dix IP, chacune à son plafond, sans le moindre jeton : avec l'ancien global (60/min),
    elles rendaient `429` à tout dépôt légitime. Le plafond par IP, lui, tient.
    """
    chemin = "/api/v1/phasage/depot"
    _, regle = regle_du_chemin(chemin)
    for numero in range(10):
        for _ in range(regle.par_ip):
            assert limitation_debit._verifier(chemin, f"10.0.0.{numero}") is None

    assert limitation_debit._verifier(chemin, "192.0.2.1") is None
    assert limitation_debit._verifier(chemin, "10.0.0.0") is not None

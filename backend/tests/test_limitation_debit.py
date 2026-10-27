"""Limitation de débit (audit S9) — `core/limitation_debit.py`, `ARCHITECTURE.md` §3.3.

Le limiteur passe **avant** toute authentification : la plupart des requêtes ci-dessous sont
anonymes, et leur réponse « normale » est donc celle d'une requête non authentifiée (302 vers le
SSO, 401). Exception : le global de la carte, décompté après la signature, s'éprouve avec des
requêtes signées.

Les plafonds sont ceux de `REGLES_DEBIT`, jamais une règle factice, mais les compteurs sont
remplis par `_verifier` — la seule décision du middleware — plutôt que par des dizaines de
requêtes HTTP : seules les dernières, celles qui franchissent le plafond, passent par l'API.
Elles vérifient ce que `_verifier` seul ne couvre pas : la lecture de l'IP dans
`scope["client"]` et la réponse `429`.
"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app.core import limitation_debit
from app.core.constants import PERMISSION_READ
from app.core.errors import CODE_RATE_LIMITED
from app.core.limitation_debit import REGLES_DEBIT, RegleDebit, regle_du_chemin
from tests.conftest import CHEMIN_CARTE_CONTEXTE

# (chemin, méthode, statut attendu sous le plafond)
CHEMINS_LIMITES = [
    ("/api/v1/auth/login", "GET", 302),
    ("/api/v1/carte/contexte", "GET", 401),
    ("/api/v1/incoherences/verifier", "POST", 401),
]

#: IP que le `TestClient` de Starlette place dans `scope["client"]` sans `client=` explicite.
IP_CLIENT_DE_TEST = "testclient"


def _remplir(chemin: str, ip: str, nombre: int) -> list[float | None]:
    """Verdicts de `nombre` appels de `chemin` depuis `ip`, tels que le middleware les rend."""
    return [limitation_debit._verifier(chemin, ip) for _ in range(nombre)]


@pytest.mark.parametrize(("chemin", "methode", "statut_normal"), CHEMINS_LIMITES)
def test_au_dela_du_plafond_429_rate_limited(client, chemin, methode, statut_normal) -> None:
    _, regle = regle_du_chemin(chemin)
    assert _remplir(chemin, IP_CLIENT_DE_TEST, regle.par_ip - 1) == [None] * (regle.par_ip - 1)

    # La dernière requête admise, puis la première refusée, passent par l'API : un middleware
    # qui lirait une autre IP, ou décompterait deux fois, rendrait 429 dès la première.
    assert client.request(methode, chemin, follow_redirects=False).status_code == statut_normal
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
    assert regle_du_chemin("/health") is None
    assert _remplir("/health", IP_CLIENT_DE_TEST, 1000) == [None] * 1000

    assert client.get("/health").status_code == 200


def test_routes_de_carte_partagent_un_compteur(client) -> None:
    """Une clé en `/` couvre le sous-arbre : alterner les routes ne double pas le plafond."""
    cle, regle = regle_du_chemin("/api/v1/carte/contexte")
    assert regle_du_chemin("/api/v1/carte/etudes")[0] == cle
    _remplir("/api/v1/carte/contexte", IP_CLIENT_DE_TEST, regle.par_ip - 1)

    # Trois routes du sous-arbre, un seul compteur : la 60e passe, la 61e est refusée.
    assert client.post("/api/v1/carte/resynchroniser").status_code != 429
    assert client.post("/api/v1/carte/etudes").status_code == 429


def test_plafond_par_ip_puis_plafond_global(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(REGLES_DEBIT, "/test", RegleDebit(par_ip=2, par_chemin=3))
    horloge = [1000.0]
    monkeypatch.setattr(limitation_debit.time, "monotonic", lambda: horloge[0])

    assert limitation_debit._verifier("/test", "10.0.0.1") is None
    assert limitation_debit._verifier("/test", "10.0.0.1") is None
    # Même IP : bloquée, et ce refus n'est pas décompté dans le global (audit M1)…
    assert limitation_debit._verifier("/test", "10.0.0.1") is not None
    assert limitation_debit._verifier("/test", "10.0.0.1") is not None
    # …une autre IP passe donc encore, jusqu'au plafond global.
    assert limitation_debit._verifier("/test", "10.0.0.2") is None  # global à 3
    assert limitation_debit._verifier("/test", "10.0.0.3") is not None

    # Fenêtre glissante : une minute plus tard, tout repart.
    horloge[0] += 61
    assert limitation_debit._verifier("/test", "10.0.0.1") is None


def test_une_ip_au_dela_de_son_plafond_de_connexion_ne_bloque_pas_les_autres(
    application,
) -> None:
    """Audit M1 : les refus d'une IP bloquée ne comptent pas dans le global de `/auth/login`.

    L'IP insiste jusqu'au plafond global : avec l'ancien décompte, toute autre IP recevait
    ensuite `429`, et plus personne ne se connectait à l'admin.
    """
    chemin = "/api/v1/auth/login"
    _, regle = regle_du_chemin(chemin)
    verdicts = _remplir(chemin, "203.0.113.66", regle.par_chemin - 1)
    assert verdicts.count(None) == regle.par_ip

    with (
        TestClient(application, client=("203.0.113.66", 4444)) as insistante,
        TestClient(application, client=("198.51.100.7", 5555)) as autre,
    ):
        assert insistante.get(chemin, follow_redirects=False).status_code == 429
        assert autre.get(chemin, follow_redirects=False).status_code == 302


# --- Carte : le global ne compte que les requêtes signées (audit M1) ------------------------


@pytest.fixture
def carte_ouvrable(transaction_hubspot, droits_carte, liaison_carte, make_etude) -> None:
    """`HS-1`, lié à `M-1` (`read`), ouvre la carte d'une transaction rattachée à une étude."""
    transaction_hubspot()
    droits_carte("M-1", permissions=(PERMISSION_READ,))
    make_etude(numero="0421", hubspot_deal_id="DEAL-0421")


def test_carte_requetes_non_signees_ne_saturent_pas_le_global(
    application, requete_carte, carte_ouvrable
) -> None:
    """Les requêtes non signées ne comptent pas dans le global : il reste aux requêtes signées.

    Une seule IP ne peut pas l'éprouver (son plafond, 60, est sous le global, 120) : le trafic
    anonyme est réparti sur assez d'IP pour que, décompté dans le global, il le remplisse.
    Puis une requête non signée atteint la garde (401) : décomptée avant la vérification de
    signature, elle prendrait la dernière place du global, et la requête signée qui suit, 429.
    """
    cle, regle = regle_du_chemin(CHEMIN_CARTE_CONTEXTE)
    nb_ip = -(-regle.par_chemin // regle.par_ip)
    for n in range(nb_ip):
        ip = f"203.0.113.{n + 1}"
        assert _remplir(CHEMIN_CARTE_CONTEXTE, ip, regle.par_ip) == [None] * regle.par_ip
    with TestClient(application, client=("198.51.100.9", 4444)) as anonyme:
        reponse = anonyme.get(f"{CHEMIN_CARTE_CONTEXTE}?hubspot_deal_id=X")
    assert reponse.status_code == 401, reponse.text

    # Le global, réel, admet encore toutes les requêtes signées : `par_chemin` - 1 déjà passées
    # (décomptées par la primitive du limiteur, sans dépendre de `decompter_global`)…
    cle_globale = (limitation_debit._GLOBAL, cle)
    for _ in range(regle.par_chemin - 1):
        attente = limitation_debit._consommer(
            cle_globale, regle.par_chemin, regle.fenetre_secondes, time.monotonic()
        )
        assert attente is None
    # …puis la dernière, relayée par HubSpot depuis une autre IP.
    reponse = requete_carte(CHEMIN_CARTE_CONTEXTE, hubspot_deal_id="DEAL-0421")

    assert reponse.status_code == 200, reponse.text


def test_carte_le_global_des_requetes_signees_rend_le_429_du_limiteur(
    requete_carte, carte_ouvrable, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Décompté après la signature, le global rend la même réponse que le middleware."""
    monkeypatch.setitem(
        REGLES_DEBIT,
        "/api/v1/carte/",
        RegleDebit(par_ip=60, par_chemin=2, global_apres_signature=True),
    )
    for _ in range(2):
        reponse = requete_carte(CHEMIN_CARTE_CONTEXTE, hubspot_deal_id="DEAL-0421")
        assert reponse.status_code == 200, reponse.text

    reponse = requete_carte(CHEMIN_CARTE_CONTEXTE, hubspot_deal_id="DEAL-0421")

    assert reponse.status_code == 429
    erreur = reponse.json()["error"]
    assert erreur["code"] == CODE_RATE_LIMITED
    attente = int(reponse.headers["Retry-After"])
    assert 1 <= attente <= 61
    assert erreur["details"] == {"retry_after_seconds": attente}
    assert reponse.headers.get("X-Request-ID")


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

"""Contrôle d'origine des écritures authentifiées par cookie (audit S3) — posé par `etic_auth`
et réglé par `auth/sso.py` (origines, chemins exemptés, nom du cookie).

`SameSite=Lax` laisse partir le cookie depuis tout sous-domaine d'`etic-insa.com`, et un
`multipart/form-data` n'a pas de preflight : une page same-site pouvait déposer un fichier au
nom d'un administrateur connecté. Une écriture qui porte le cookie n'est désormais servie que
si le navigateur atteste qu'elle vient de l'admin.
"""

from __future__ import annotations

import pytest

from app.auth.sso import NOM_COOKIE_HTTP
from app.core.errors import CODE_FORBIDDEN
from tests.aides import erreur

#: Route d'écriture authentifiée par le cookie — celle que l'audit prend en exemple.
CHEMIN_DEPOT_ADMIN = "/api/v1/phasage"

#: Le cookie de la suite (sans HTTPS) : c'est sa présence que le contrôle regarde.
COOKIE = {"Cookie": f"{NOM_COOKIE_HTTP}=valeur-quelconque"}


def _refusee(reponse) -> bool:
    return reponse.status_code == 403 and erreur(reponse)["details"].get("raison") == (
        "origine_non_admise"
    )


@pytest.mark.parametrize(
    "entetes",
    [
        pytest.param({"Origin": "https://vitrine.etic-insa.com"}, id="origine_same_site"),
        pytest.param({"Origin": "https://attaquant.example"}, id="origine_etrangere"),
        pytest.param({"Origin": "null"}, id="origine_opaque"),
        pytest.param({"Sec-Fetch-Site": "same-site"}, id="sec_fetch_same_site"),
        pytest.param(
            {"Sec-Fetch-Site": "same-site", "Origin": "https://members.etic-insa.com"},
            id="satellite_same_site",
        ),
    ],
)
def test_s3_une_ecriture_par_cookie_d_une_autre_origine_est_refusee(
    client, entetes: dict[str, str]
) -> None:
    reponse = client.post(
        CHEMIN_DEPOT_ADMIN,
        headers={**COOKIE, **entetes},
        files={"fichier": ("phasage.pdf", b"%PDF-1.7", "application/pdf")},
        data={"etude_id": "1", "nature": "phasage"},
    )

    assert _refusee(reponse)
    assert erreur(reponse)["code"] == CODE_FORBIDDEN
    # Le refus traverse la corrélation et CORS, comme toute autre erreur.
    assert reponse.headers.get("X-Request-ID")


@pytest.mark.parametrize(
    "entetes",
    [
        pytest.param({"Sec-Fetch-Site": "same-origin"}, id="sec_fetch_same_origin"),
        # Un `Origin: null` accompagné de `same-origin` : l'admin sous `no-referrer`.
        pytest.param(
            {"Sec-Fetch-Site": "same-origin", "Origin": "null"}, id="admin_sous_no_referrer"
        ),
        pytest.param({"Origin": "https://docs.test"}, id="origine_admin_base_url"),
        pytest.param({"Origin": "http://localhost:5173"}, id="origine_cors_declaree"),
        pytest.param({}, id="pas_de_navigateur"),
    ],
)
def test_s3_une_ecriture_de_l_admin_passe(client, entetes: dict[str, str]) -> None:
    reponse = client.post("/api/v1/auth/logout", headers={**COOKIE, **entetes})

    assert not _refusee(reponse)


def test_s3_sans_cookie_rien_n_est_controle(client) -> None:
    """Sans cookie, pas de session à détourner : l'authentification ordinaire répond."""
    reponse = client.post(
        CHEMIN_DEPOT_ADMIN, headers={"Origin": "https://attaquant.example"}, data={}
    )

    assert not _refusee(reponse)


def test_s3_les_lectures_ne_sont_pas_controlees(client) -> None:
    reponse = client.get("/api/health", headers={**COOKIE, "Origin": "https://attaquant.example"})

    assert reponse.status_code == 200


@pytest.mark.parametrize("chemin", ["/api/v1/carte/resynchroniser", "/api/v1/phasage/depot"])
def test_s3_carte_et_page_de_depot_exemptees(client, chemin: str) -> None:
    """La carte s'authentifie par sa signature, la page de dépôt par son jeton : le cookie
    n'y ouvre rien."""
    reponse = client.post(
        chemin, headers={**COOKIE, "Origin": "https://attaquant.example"}, data={}
    )

    assert not _refusee(reponse)

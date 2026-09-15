"""Session admin et garde de permission — AUTH-01, AUTH-02, AUTH-08.

Trois invariants : sans session, rien ; toute route de données de l'admin exige
`eticdocs.manage` ; un refus est un `403` qui **dit** quel droit manque. Le serveur fait
autorité, toujours — le choix d'écran de l'interface est cosmétique (`ARCHITECTURE.md` §5.1).
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute, iter_route_contexts
from starlette.testclient import TestClient

from app.auth.deps import Principal
from app.core.constants import PERMISSION_MANAGE, PERMISSION_READ, PERMISSION_WRITE
from tests.aides import erreur

#: Toutes les routes de données de l'admin (`ARCHITECTURE.md` §7), hors `/auth` (ouvert à
#: toute session) et hors carte HubSpot qui a sa propre garde (AUTH-03). Consultations comprises :
#: l'admin est réservée à `manage` (AUTH-08). `{etude}` et `{document}` sont substitués par le
#: test. `test_auth08_aucune_route_admin_sans_garde_manage` garantit qu'aucune n'échappe à la garde,
#: y compris une route ajoutée plus tard et oubliée ici.
ROUTES_ADMIN: list[tuple[str, str, dict[str, Any]]] = [
    ("GET", "/api/v1/etudes", {}),
    ("GET", "/api/v1/etudes/{etude}", {}),
    ("GET", "/api/v1/etudes/{etude}/json", {}),
    ("GET", "/api/v1/etudes/{etude}/contexte", {}),
    ("GET", "/api/v1/incoherences", {}),
    ("GET", "/api/v1/documents", {}),
    ("GET", "/api/v1/types-document", {}),
    ("GET", "/api/v1/types-document/1", {}),
    ("GET", "/api/v1/types-document/1/balises", {}),
    ("GET", "/api/v1/parametres", {}),
    ("POST", "/api/v1/etudes", {"json": {"hubspot_deal_id": "DEAL-NEW"}}),
    ("PUT", "/api/v1/etudes/{etude}/json", {"json": {"payload": {}}}),
    ("POST", "/api/v1/etudes/{etude}/resynchroniser", {}),
    ("GET", "/api/v1/etudes/export", {}),
    ("PATCH", "/api/v1/documents/{document}/statut", {"json": {"statut": "envoye"}}),
    (
        "POST",
        "/api/v1/types-document",
        {
            "json": {
                "code": "XX",
                "libelle": "Type X",
                "famille": "contractuel",
                "role_destinataire": "signataire",
            }
        },
    ),
    ("PATCH", "/api/v1/types-document/1", {"json": {"actif": False}}),
    ("PUT", "/api/v1/types-document/1/balises", {"json": {"balises": []}}),
    ("PUT", "/api/v1/parametres/taux.frais_gestion", {"json": {"valeur": 0.05}}),
    ("GET", "/api/v1/audit", {}),
]


@pytest.fixture
def contexte_routes(make_document, sources_externes) -> dict[str, int]:
    """Une étude et un document réels : un 403 doit précéder tout 404, jamais l'inverse.

    Les sources externes sont déclarées parce que le contexte agrégé (GEN-01) les lit : ces
    tests portent sur les **droits**, ils ne doivent échouer ni sur un appel non mocké ni sur
    ce que HubSpot répond.
    """
    sources_externes()
    document = make_document()
    return {"etude": document.etude_id, "document": document.id}


def _appeler(
    client: TestClient,
    methode: str,
    gabarit: str,
    options: dict[str, Any],
    contexte: dict[str, int],
    entetes: dict[str, str] | None,
) -> Any:
    chemin = gabarit.format(**contexte)
    return client.request(methode, chemin, headers=entetes or {}, **options)


# --- AUTH-01 : sans session, rien ---------------------------------------------------------


@pytest.mark.parametrize(
    ("methode", "gabarit", "options"),
    ROUTES_ADMIN,
    ids=[f"{m}-{g}" for m, g, _ in ROUTES_ADMIN],
)
def test_auth01_401_sans_session(
    client, contexte_routes, methode: str, gabarit: str, options: dict[str, Any]
) -> None:
    """AUTH-01 : aucune session → `401 unauthenticated`, sur toutes les routes gardées."""
    reponse = _appeler(client, methode, gabarit, options, contexte_routes, None)

    assert reponse.status_code == 401, f"{methode} {gabarit} : {reponse.text}"
    assert erreur(reponse)["code"] == "unauthenticated"


def test_auth01_me_expose_la_session_courante(client, entetes_manage) -> None:
    """AUTH-01 : `/auth/me` sert l'identité et les droits — jamais le jeton ETIC Members."""
    reponse = client.get("/api/v1/auth/me", headers=entetes_manage)

    assert reponse.status_code == 200
    charge = reponse.json()
    assert charge["membre_id"] == "membre-gestionnaire"
    assert sorted(charge["permissions"]) == [PERMISSION_MANAGE, PERMISSION_READ, PERMISSION_WRITE]
    assert charge["origine"] == "admin"
    assert "token" not in reponse.text
    assert "jeton" not in reponse.text


def test_auth01_me_401_sans_session(client) -> None:
    """AUTH-01 : `/auth/me` n'a pas de mode anonyme."""
    assert client.get("/api/v1/auth/me").status_code == 401


def test_auth01_logout_reussit_meme_sans_session(client) -> None:
    """AUTH-01 : se déconnecter d'une session déjà expirée réussit — pas de 401 inutile."""
    reponse = client.post("/api/v1/auth/logout")

    assert reponse.status_code == 200
    assert reponse.json() == {"ok": True}


def test_auth01_login_redirige_vers_etic_members(client) -> None:
    """AUTH-01 : `/auth/login` → 302 vers `/authorize` avec un `state` anti-CSRF.

    Contrat 2.0 : l'URL d'autorisation est un endpoint de l'API (l'ancienne page de l'admin
    n'existe plus) et le `state` fait 16 à 512 caractères (`422` sinon).
    """
    reponse = client.get("/api/v1/auth/login", follow_redirects=False)

    assert reponse.status_code == 302
    destination = reponse.headers["location"]
    assert destination.startswith("https://auth.members.test/api/v1/auth/sso/authorize?")
    parametres = httpx.URL(destination).params
    assert 16 <= len(parametres["state"]) <= 512
    assert parametres["app"] == "eticdocs"
    # Le secret d'application ne quitte jamais le backend (AUTH-01).
    assert "secret" not in destination.lower()


def test_auth01_login_refuse_une_redirection_ouverte(client) -> None:
    """AUTH-01 : `?suivant=` n'accepte qu'un chemin relatif — pas un tremplin de phishing."""
    reponse = client.get(
        "/api/v1/auth/login", params={"suivant": "https://evil.test/vol"}, follow_redirects=False
    )

    assert reponse.status_code == 302
    assert "evil.test" not in reponse.headers["location"]


def test_auth01_callback_refuse_un_state_absent(client) -> None:
    """AUTH-01 : le `state` est vérifié **avant** l'échange — aucun code n'est soumis sans lui.

    L'échec est rendu comme un **écran** : le navigateur est renvoyé vers `/auth/callback` du
    front avec le seul code machine. Une enveloppe JSON brute dans la fenêtre n'aiderait
    personne, et c'est ce qui rendait cette route du front inatteignable.
    """
    reponse = client.get(
        "/api/v1/auth/callback", params={"code": "code-vole"}, follow_redirects=False
    )

    assert reponse.status_code == 302
    destination = reponse.headers["location"]
    assert "/auth/callback?error=unauthenticated" in destination
    # Aucune session n'est ouverte : l'échec reste un échec.
    assert client.get("/api/v1/auth/me").status_code == 401


# --- AUTH-02, AUTH-08 : la garde unique, `manage` sur toute l'admin ------------------------


PREFIXES_HORS_ADMIN = ("/api/v1/auth", "/api/v1/carte")


def _gardes(dependant: Dependant) -> set[str]:
    """Noms des dépendances d'une route, à toute profondeur."""
    noms: set[str] = set()
    for dependance in dependant.dependencies:
        noms.add(getattr(dependance.call, "__name__", ""))
        noms |= _gardes(dependance)
    return noms


def test_auth08_aucune_route_admin_sans_garde_manage(application: FastAPI) -> None:
    """AUTH-08, **structurel** : toute route de données de l'admin dépend de la garde `manage`.

    Lu dans l'arbre de dépendances de l'application réelle, pas dans une liste tenue à la main :
    une route ajoutée demain avec une garde `read`, ou sans garde, fait échouer ce test.
    """
    # `iter_route_contexts` aplatit les routeurs inclus : `application.routes` ne liste plus, depuis
    # FastAPI 0.141, que des routeurs, et chaque route n'y porte que son chemin relatif.
    routes_admin = [
        (contexte.path, contexte.original_route)
        for contexte in iter_route_contexts(application.routes)
        if isinstance(contexte.original_route, APIRoute)
        and (contexte.path or "").startswith("/api/v1/")
        and not (contexte.path or "").startswith(PREFIXES_HORS_ADMIN)
    ]

    assert routes_admin, "aucune route d'admin trouvée : le filtre ne voit plus l'API"
    sans_garde = [
        f"{sorted(route.methods)} {chemin}"
        for chemin, route in routes_admin
        if "require_permission_eticdocs_manage" not in _gardes(route.dependant)
    ]
    assert sans_garde == []


@pytest.mark.parametrize("identite", ["entetes_read", "entetes_write"])
@pytest.mark.parametrize(
    ("methode", "gabarit", "options"),
    ROUTES_ADMIN,
    ids=[f"{m}-{g}" for m, g, _ in ROUTES_ADMIN],
)
def test_auth08_read_et_write_refuses_sur_toute_route_admin(
    request: pytest.FixtureRequest,
    client,
    contexte_routes,
    identite: str,
    methode: str,
    gabarit: str,
    options: dict[str, Any],
) -> None:
    """AUTH-08 : un `read` comme un `write` reçoit `403` partout dans l'admin, consultations
    comprises — `write` n'ouvre que les écritures de la carte. Le 403 **dit** quelle permission
    manque."""
    reponse = _appeler(
        client, methode, gabarit, options, contexte_routes, request.getfixturevalue(identite)
    )

    assert reponse.status_code == 403, f"{methode} {gabarit} : {reponse.text}"
    corps = erreur(reponse)
    assert corps["code"] == "forbidden"
    assert corps["details"]["required_permission"] == PERMISSION_MANAGE


def test_auth02_read_refuse_sur_import_multipart(client, contexte_routes, entetes_read) -> None:
    """AUTH-02 : l'import de document (multipart) est gardé comme le reste (ADM-02)."""
    reponse = client.post(
        "/api/v1/documents",
        headers=entetes_read,
        files={"fichier": ("convention.pdf", b"%PDF-1.7", "application/pdf")},
        data={"etude_id": contexte_routes["etude"], "type_document_id": 1},
    )

    assert reponse.status_code == 403, reponse.text
    assert erreur(reponse)["details"]["required_permission"] == PERMISSION_MANAGE


@pytest.mark.parametrize(
    ("methode", "gabarit", "options"),
    [route for route in ROUTES_ADMIN if route[0] == "GET"],
    ids=[f"{m}-{g}" for m, g, _ in ROUTES_ADMIN if m == "GET"],
)
def test_auth08_manage_passe_sur_les_consultations(
    client, contexte_routes, entetes_manage, methode: str, gabarit: str, options: dict[str, Any]
) -> None:
    """AUTH-08 : un `manage` passe la garde sur toutes les consultations — ni 401 ni 403."""
    reponse = _appeler(client, methode, gabarit, options, contexte_routes, entetes_manage)

    assert reponse.status_code not in (401, 403), f"{methode} {gabarit} : {reponse.text}"


def test_auth08_un_read_garde_son_profil_et_sa_deconnexion(client, entetes_read) -> None:
    """AUTH-08 : sans accès à l'admin, un `read` lit son profil et se déconnecte.

    C'est ce qui permet à l'interface de lui rendre une page de profil plutôt qu'une erreur.
    """
    profil = client.get("/api/v1/auth/me", headers=entetes_read)

    assert profil.status_code == 200
    assert profil.json()["permissions"] == [PERMISSION_READ]
    assert client.post("/api/v1/auth/logout", headers=entetes_read).status_code == 200


def test_auth08_un_write_garde_son_profil(client, entetes_write) -> None:
    """AUTH-08 : un `write` n'ouvre pas l'admin, mais lit son profil et ses droits développés."""
    profil = client.get("/api/v1/auth/me", headers=entetes_write)

    assert profil.status_code == 200
    assert profil.json()["permissions"] == [PERMISSION_READ, PERMISSION_WRITE]


def test_auth02_manage_passe_sur_une_ecriture_reelle(client, contexte_routes, entetes_manage):
    """AUTH-02 : un `manage` passe la garde et l'écriture aboutit."""
    reponse = client.patch(
        f"/api/v1/documents/{contexte_routes['document']}/statut",
        json={"statut": "envoye"},
        headers=entetes_manage,
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["statut"] == "envoye"


def test_auth02_permissions_vides_sont_un_etat_normal(client, entetes, contexte_routes) -> None:
    """AUTH-02 : « membre actif sans droit » se connecte et lit `403`, jamais `401`."""
    sans_droit = Principal(
        membre_id="membre-sans-droit",
        email=None,
        permissions=frozenset(),
        is_superadmin=False,
        origine="admin",
    )

    assert client.get("/api/v1/auth/me", headers=entetes(sans_droit)).status_code == 200
    reponse = client.get("/api/v1/etudes", headers=entetes(sans_droit))

    assert reponse.status_code == 403
    assert erreur(reponse)["details"]["required_permission"] == PERMISSION_MANAGE


def test_auth02_superadmin_couvre_les_permissions_non_developpees(client, entetes) -> None:
    """AUTH-02 : le drapeau superadmin est un filet, jamais un wildcard stocké."""
    superadmin = Principal(
        membre_id="membre-superadmin",
        email=None,
        permissions=frozenset(),
        is_superadmin=True,
        origine="admin",
    )

    assert client.get("/api/v1/audit", headers=entetes(superadmin)).status_code == 200


def test_auth02_le_serveur_fait_autorite_malgre_les_entetes(client, entetes_read) -> None:
    """AUTH-02 : déclarer une permission côté client ne suffit pas — elle doit être servie.

    Ici le mode `mock` *est* la source déclarative ; le test vérifie l'autre moitié de la
    règle : une permission absente de la liste n'est jamais devinée à partir d'une autre.
    """
    reponse = client.get("/api/v1/audit", headers=entetes_read)

    assert reponse.status_code == 403
    assert erreur(reponse)["details"]["required_permission"] == PERMISSION_MANAGE


# --------------------------------------------------------------------------------------
# Nom d'affichage de la session (`AUTHENTICATION.md` §3.5)
# --------------------------------------------------------------------------------------


def test_auth01_me_sert_le_libelle_calcule_par_etic_members(client, entetes_manage) -> None:
    """AUTH-01 : `nom_affichage` est le `display_name` de l'introspection, servi tel quel.

    ETIC Members applique une règle unique — « Prénom Nom », le **rôle** d'un compte
    fonctionnel, l'e-mail à défaut — et la sert déjà résolue. ETIC Docs ne la rejoue pas :
    il n'y a ici ni concaténation, ni repli, ni appel supplémentaire.
    """
    charge = client.get("/api/v1/auth/me", headers=entetes_manage).json()

    assert charge["nom_affichage"] == "Camille Gestion"


def test_auth01_compte_fonctionnel_nomme_par_son_role(client, entetes) -> None:
    """AUTH-01 : un compte fonctionnel est nommé par son rôle, jamais par son adresse.

    C'est précisément ce que `first_name` + `last_name` ne saurait pas faire : un compte
    fonctionnel n'a ni l'un ni l'autre (§3.5), et la concaténation donnerait une chaîne vide.
    """
    fonctionnel = Principal(
        membre_id="membre-fonctionnel",
        email="responsable.dsi@etic-insa.com",
        permissions=frozenset({PERMISSION_READ}),
        is_superadmin=False,
        origine="admin",
        nom_affichage="Responsable DSI",
    )

    charge = client.get("/api/v1/auth/me", headers=entetes(fonctionnel)).json()

    assert charge["nom_affichage"] == "Responsable DSI"


def test_auth01_libelle_absent_est_dit_absent(client, entetes) -> None:
    """AUTH-01 : sans libellé, `nom_affichage` vaut `null` — l'interface retombe sur l'e-mail.

    Le cas existe hors admin : une requête de **carte** ne passe par aucune introspection et
    n'a donc pas de `display_name`. Rien n'est inventé côté serveur, et surtout pas un
    identifiant technique déguisé en nom.
    """
    sans_libelle = Principal(
        membre_id="membre-sans-libelle",
        email="a@etic-insa.com",
        permissions=frozenset({PERMISSION_READ}),
        is_superadmin=False,
        origine="admin",
    )

    charge = client.get("/api/v1/auth/me", headers=entetes(sans_libelle)).json()

    assert charge["nom_affichage"] is None
    assert charge["email"] == "a@etic-insa.com"


def test_auth01_le_retour_vers_la_page_demandee_est_respecte(client, respx_router) -> None:
    """AUTH-01 / HUB-05 : arriver sur `/etudes/42` depuis la carte y ramène après connexion.

    La destination était absolutisée au login puis revalidée au callback par un contrôle qui
    exige un `/` initial : elle était donc systématiquement perdue, et le mécanisme soigné
    côté front (`ProtectedRoute`) neutralisé. Aucun test ne couvrait un callback réussi
    portant un `suivant`.
    """
    import httpx

    from tests import HOTE_ETIC_MEMBERS

    depart = client.get(
        "/api/v1/auth/login", params={"suivant": "/etudes/42"}, follow_redirects=False
    )
    state = httpx.URL(depart.headers["location"]).params["state"]
    respx_router.route(method="POST", host=HOTE_ETIC_MEMBERS, path="/api/ext/v1/sso/token").mock(
        return_value=httpx.Response(
            200,
            json={
                "access_token": "jeton-utilisateur",
                "token_type": "Bearer",
                "expires_in": 3600,
                "member": {"id": "M-1", "email": "camille@etic-insa.com", "display_name": "C"},
            },
        )
    )

    retour = client.get(
        "/api/v1/auth/callback",
        params={"code": "code-sso", "state": state},
        follow_redirects=False,
    )

    assert retour.status_code == 302
    assert retour.headers["location"].endswith("/etudes/42")


def test_auth01_une_destination_absolue_ramene_a_la_racine(client, respx_router) -> None:
    """La validation reste à l'entrée : une URL absolue n'est jamais mémorisée."""
    import httpx

    from tests import HOTE_ETIC_MEMBERS

    depart = client.get(
        "/api/v1/auth/login",
        params={"suivant": "https://evil.test/vol"},
        follow_redirects=False,
    )
    state = httpx.URL(depart.headers["location"]).params["state"]
    respx_router.route(method="POST", host=HOTE_ETIC_MEMBERS, path="/api/ext/v1/sso/token").mock(
        return_value=httpx.Response(
            200,
            json={
                "access_token": "jeton-utilisateur",
                "token_type": "Bearer",
                "expires_in": 3600,
                "member": {"id": "M-1", "email": "camille@etic-insa.com", "display_name": "C"},
            },
        )
    )

    retour = client.get(
        "/api/v1/auth/callback",
        params={"code": "code-sso", "state": state},
        follow_redirects=False,
    )

    assert "evil.test" not in retour.headers["location"]


def test_auth02_manage_implique_write_et_read(client, entetes, make_document) -> None:
    """AUTH-02 : les trois droits sont cumulatifs, `manage ⇒ write ⇒ read`.

    Un compte porteur du seul `manage` ouvre l'admin, et `/auth/me` lui sert `write` et `read`
    en plus : sans ces implications, la carte — dont les écritures sont gardées par `write` et
    les lectures par `read` — lui masquerait ce que le serveur lui accorde.
    """
    document = make_document()
    gestionnaire_seul = Principal(
        membre_id="membre-manage-seul",
        email=None,
        permissions=frozenset({PERMISSION_MANAGE}),
        is_superadmin=False,
        origine="admin",
    )
    entetes_manage_seul = entetes(gestionnaire_seul)

    assert client.get("/api/v1/documents", headers=entetes_manage_seul).status_code == 200
    assert (
        client.get(f"/api/v1/etudes/{document.etude_id}", headers=entetes_manage_seul).status_code
        == 200
    )
    # `/auth/me` sert les permissions **effectives** : l'interface masque exactement ce que
    # le serveur refuserait, ni plus ni moins.
    profil = client.get("/api/v1/auth/me", headers=entetes_manage_seul).json()
    assert profil["permissions"] == [PERMISSION_MANAGE, PERMISSION_READ, PERMISSION_WRITE]


@pytest.mark.parametrize(
    ("detenues", "effectives"),
    [
        ({PERMISSION_READ}, {PERMISSION_READ}),
        ({PERMISSION_WRITE}, {PERMISSION_WRITE, PERMISSION_READ}),
        ({PERMISSION_MANAGE}, {PERMISSION_MANAGE, PERMISSION_WRITE, PERMISSION_READ}),
        ({"eticdocs.inconnu"}, {"eticdocs.inconnu"}),
        (set(), set()),
    ],
    ids=["read", "write", "manage", "code-inconnu", "aucun"],
)
def test_auth02_permissions_effectives(detenues: set[str], effectives: set[str]) -> None:
    """AUTH-02 : chaque niveau apporte ceux qu'il implique, jamais davantage."""
    principal = Principal(
        membre_id="membre",
        email=None,
        permissions=frozenset(detenues),
        is_superadmin=False,
        origine="admin",
    )

    assert principal.permissions_effectives == effectives
    assert all(principal.a_permission(code) for code in effectives)

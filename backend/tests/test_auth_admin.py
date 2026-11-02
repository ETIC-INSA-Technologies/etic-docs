"""Session admin et garde de permission — AUTH-01, AUTH-02, AUTH-08.

Trois invariants : sans session, rien ; toute route de données de l'admin exige
`eticdocs.manage` ; un refus est un `403` qui **dit** quel droit manque. Le serveur fait
autorité, toujours — le choix d'écran de l'interface est cosmétique (`ARCHITECTURE.md` §5.1).
"""

from __future__ import annotations

import ast
import inspect
import textwrap
from collections.abc import Callable
from typing import Annotated, Any

import httpx
import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute, iter_route_contexts
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from app.api.v1.carte import _exiger
from app.auth.deps import Principal, get_principal_carte, mode_mock_actif
from app.core.config import get_settings
from app.core.constants import PERMISSION_MANAGE, PERMISSION_READ, PERMISSION_WRITE
from app.models.etude import Etude
from app.models.etude_json import EtudeJson
from app.schemas.etude_json import SCHEMA_VERSION_COURANTE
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
    ("GET", "/api/v1/types-document/templates", {}),
    ("GET", "/api/v1/types-document/templates/dossier", {}),
    ("GET", "/api/v1/types-document/{type}", {}),
    ("GET", "/api/v1/types-document/{type}/balises", {}),
    ("GET", "/api/v1/parametres", {}),
    ("POST", "/api/v1/etudes", {"json": {"hubspot_deal_id": "DEAL-NEW"}}),
    ("PUT", "/api/v1/etudes/{etude}/json", {"json": {"payload": {}, "confirmation": True}}),
    ("POST", "/api/v1/etudes/{etude}/json/simulation", {"json": {"payload": {}}}),
    ("POST", "/api/v1/etudes/{etude}/resynchroniser", {}),
    ("DELETE", "/api/v1/etudes/{etude}", {}),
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
    ("PATCH", "/api/v1/types-document/{type}", {"json": {"archive": True}}),
    ("DELETE", "/api/v1/types-document/{type}", {}),
    ("PUT", "/api/v1/types-document/{type}/balises", {"json": {"balises": []}}),
    ("PUT", "/api/v1/parametres/essai.reglage", {"json": {"valeur": 0.05}}),
    ("GET", "/api/v1/audit", {}),
]


#: Identifiants qui ne désignent rien : un refus de droits précède toute recherche d'objet, et un
#: 404 rendu avant lui serait vu comme tel (avec des objets réels, il serait masqué).
IDENTIFIANTS_FICTIFS: dict[str, int] = {"etude": 987654, "document": 987654, "type": 987654}


@pytest.fixture
def contexte_routes(make_document, sources_externes) -> dict[str, int]:
    """Une étude et un document réels, pour les tests où le handler s'exécute (droits admis).

    Les refus (401, 403) s'éprouvent, eux, sur `IDENTIFIANTS_FICTIFS` : la garde doit répondre
    sans qu'aucun objet existe. Les sources externes sont déclarées parce que le contexte agrégé
    (GEN-01) les lit : ces tests portent sur les **droits**, ils ne doivent échouer ni sur un
    appel non mocké ni sur ce que HubSpot répond.
    """
    sources_externes()
    document = make_document()
    return {
        "etude": document.etude_id,
        "document": document.id,
        "type": document.type_document_id,
    }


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


def _exiger_partout(
    client: TestClient,
    routes: list[tuple[str, str, dict[str, Any]]],
    contexte: dict[str, int],
    entetes: dict[str, str] | None,
    controle: Callable[[httpx.Response], bool],
) -> None:
    """Échoue en nommant chaque route dont la réponse ne passe pas le `controle`.

    Toutes les routes sont appelées, même après un premier écart : l'échec les liste toutes,
    chacune avec son statut et le début de son corps.
    """
    fautes = []
    for methode, gabarit, options in routes:
        try:
            reponse = _appeler(client, methode, gabarit, options, contexte, entetes)
        except Exception as exc:  # garde régressée : le handler atteint un appel non mocké
            fautes.append(f"{methode} {gabarit} : {exc!r}")
            continue
        if not controle(reponse):
            fautes.append(f"{methode} {gabarit} : {reponse.status_code} {reponse.text[:200]}")
    assert not fautes, "\n".join(fautes)


# --- AUTH-01 : sans session, rien ---------------------------------------------------------


def test_auth01_401_sans_session(client) -> None:
    """AUTH-01 : aucune session → `401 unauthenticated`, sur toutes les routes gardées."""

    def refus(reponse: httpx.Response) -> bool:
        return reponse.status_code == 401 and erreur(reponse)["code"] == "unauthenticated"

    _exiger_partout(client, ROUTES_ADMIN, IDENTIFIANTS_FICTIFS, None, refus)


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


#: Surfaces qui ne sont pas l'admin, et n'ont donc pas à dépendre de `manage` : le SSO
#: (`/auth`), la carte HubSpot (`/carte`, gardée par la signature v3) et la **page de dépôt du
#: phasage** (AUTH-09), authentifiée par son seul jeton — à usage unique, de courte durée,
#: rattaché à une étude et à un membre. Cette dernière est nommée route par route, et non par
#: préfixe : le reste de `/api/v1/phasage` **est** l'admin (ADM-06) et doit garder `manage`.
PREFIXES_HORS_ADMIN = ("/api/v1/auth", "/api/v1/carte")
ROUTES_HORS_ADMIN = (
    "/api/v1/phasage/depot",
    # Sa lecture préalable : le seul contexte de l'étude du lien, sans consommer le jeton.
    "/api/v1/phasage/depot/contexte",
    # Rappel du prestataire de signature (SIG-05) : anonyme, il ne fait que déclencher la
    # relecture du statut chez le prestataire, jamais une écriture sur sa parole.
    "/api/v1/signature/retour/{jeton}",
)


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
        and (contexte.path or "") not in ROUTES_HORS_ADMIN
    ]

    assert routes_admin, "aucune route d'admin trouvée : le filtre ne voit plus l'API"
    sans_garde = [
        f"{sorted(route.methods)} {chemin}"
        for chemin, route in routes_admin
        if "require_permission_eticdocs_manage" not in _gardes(route.dependant)
    ]
    assert sans_garde == []


#: Principal d'une route de carte factice (garde-fou du contrôle structurel) — au niveau du
#: module : sous `from __future__ import annotations`, FastAPI ne résout pas un alias local.
PrincipalCarteFactice = Annotated[Principal, Depends(get_principal_carte)]

#: Méthodes d'écriture : sur la carte, elles exigent `eticdocs.write`.
METHODES_ECRITURE = frozenset({"POST", "PUT", "PATCH", "DELETE"})

#: Routes de la carte **volontairement** hors de `get_principal_carte`, avec leur raison. Toute
#: autre exception fait échouer le test : elle doit être ajoutée ici, justifiée, en revue.
#: Aucune aujourd'hui : même le liage passe par la garde, dont le refus `account_link_required`
#: porte le lien de connexion (`details.url_liage`, `auth/deps.py::get_principal_carte`).
CARTE_SANS_PRINCIPAL: frozenset[str] = frozenset()


def _controle_en_tete(handler: Any) -> tuple[str, str] | None:
    """`(fonction, permission)` du contrôle placé en **première instruction** du handler.

    Lu dans l'AST du handler : `_exiger(principal, PERMISSION_WRITE)` n'est pas une dépendance
    FastAPI, `_gardes` ne le voit pas. Exiger la première instruction (docstring exceptée), et
    non « un appel quelque part », c'est exiger qu'aucun traitement ne le précède.
    """
    arbre = ast.parse(textwrap.dedent(inspect.getsource(handler)))
    fonction = arbre.body[0]
    assert isinstance(fonction, ast.FunctionDef | ast.AsyncFunctionDef)
    corps = [
        instruction
        for instruction in fonction.body
        if not (isinstance(instruction, ast.Expr) and isinstance(instruction.value, ast.Constant))
    ]
    if not corps:
        return None
    premiere = corps[0]
    if not (
        isinstance(premiere, ast.Expr)
        and isinstance(premiere.value, ast.Call)
        and isinstance(premiere.value.func, ast.Name)
        and len(premiere.value.args) == 2
        and isinstance(premiere.value.args[1], ast.Name)
    ):
        return None
    return premiere.value.func.id, premiere.value.args[1].id


def _ecarts_carte(application: FastAPI) -> list[str]:
    """Routes de la carte sans garde conforme — vide si tout est gardé."""
    routes_carte = [
        (contexte.path, contexte.original_route)
        for contexte in iter_route_contexts(application.routes)
        if isinstance(contexte.original_route, APIRoute)
        and (contexte.path or "").startswith("/api/v1/carte")
    ]
    assert routes_carte, "aucune route de carte trouvée : le filtre ne voit plus l'API"

    ecarts: list[str] = []
    for chemin, route in routes_carte:
        if chemin in CARTE_SANS_PRINCIPAL:
            continue
        libelle = f"{sorted(route.methods)} {chemin}"
        gardes = _gardes(route.dependant)
        if "get_principal_carte" not in gardes:
            ecarts.append(f"{libelle} : principal non résolu par la garde de la carte")
            continue

        ecriture = bool(route.methods & METHODES_ECRITURE)
        admises = {"PERMISSION_WRITE"} if ecriture else {"PERMISSION_READ", "PERMISSION_WRITE"}
        gardes_admises = {"require_permission_eticdocs_write", "require_permission_eticdocs_manage"}
        if not ecriture:
            gardes_admises.add("require_permission_eticdocs_read")
        if gardes & gardes_admises:
            continue
        controle = _controle_en_tete(route.endpoint)
        if controle is None or controle[0] != "_exiger" or controle[1] not in admises:
            ecarts.append(f"{libelle} : aucun `_exiger({'|'.join(sorted(admises))})` en tête")
    return ecarts


def test_auth08_aucune_route_de_carte_sans_garde(application: FastAPI) -> None:
    """AUTH-06/AUTH-08, **structurel** : toute route de la carte résout son principal par
    `get_principal_carte` (signature vérifiée), et contrôle sa permission **avant** tout
    traitement — `write` pour une écriture, au moins `read` pour une consultation.

    Le contrôle de la carte est un appel `_exiger(…)` en tête de handler, pas une dépendance
    (voir `api/v1/carte.py::_exiger`) : il est donc lu dans le code source. Une garde
    `require_permission(write|manage)` en dépendance est acceptée aussi. Une route d'écriture
    ajoutée demain sans l'un ou l'autre fait échouer ce test.
    """
    assert _ecarts_carte(application) == []


def test_auth08_le_controle_structurel_voit_une_route_de_carte_non_gardee() -> None:
    """Garde-fou du test précédent, sur une application factice : une écriture de carte qui ne
    contrôle que `read`, ou rien, ou une route qui ne résout pas le principal, est détectée."""
    routeur = APIRouter(prefix="/api/v1/carte")

    @routeur.post("/ecriture-sans-controle")
    async def ecriture_sans_controle(principal: PrincipalCarteFactice) -> None:
        return None

    @routeur.post("/ecriture-controlee-en-lecture")
    async def ecriture_controlee_en_lecture(principal: PrincipalCarteFactice) -> None:
        _exiger(principal, PERMISSION_READ)

    @routeur.get("/sans-principal")
    async def sans_principal() -> None:
        return None

    @routeur.post("/ecriture-gardee")
    async def ecriture_gardee(principal: PrincipalCarteFactice) -> None:
        """Seule route conforme."""
        _exiger(principal, PERMISSION_WRITE)

    factice = FastAPI()
    factice.include_router(routeur)

    ecarts = _ecarts_carte(factice)

    assert len(ecarts) == 3
    assert not any("ecriture-gardee" in ecart for ecart in ecarts)


def test_auth08_le_controle_structurel_de_la_carte_voit_une_ecriture_sans_garde() -> None:
    """Garde-fou du test précédent : il détecte bien une écriture qui ne contrôle rien, ou
    qui ne contrôle que `read`, ou qui contrôle trop tard."""

    async def sans_controle(principal: Principal) -> None:
        """Docstring : ignorée."""
        return None

    async def controle_read(principal: Principal) -> None:
        _exiger(principal, PERMISSION_READ)

    async def controle_tardif(principal: Principal) -> None:
        principal.a_permission(PERMISSION_READ)
        _exiger(principal, PERMISSION_WRITE)

    async def controle_write(principal: Principal) -> None:
        """Docstring : ignorée."""
        _exiger(principal, PERMISSION_WRITE)

    assert _controle_en_tete(sans_controle) is None
    assert _controle_en_tete(controle_read) == ("_exiger", "PERMISSION_READ")
    assert _controle_en_tete(controle_tardif) is None
    assert _controle_en_tete(controle_write) == ("_exiger", "PERMISSION_WRITE")


@pytest.mark.parametrize("identite", ["entetes_read", "entetes_write"])
def test_auth08_read_et_write_refuses_sur_toute_route_admin(
    request: pytest.FixtureRequest, client, identite: str
) -> None:
    """AUTH-08 : un `read` comme un `write` reçoit `403` partout dans l'admin, consultations
    comprises — `write` n'ouvre que les écritures de la carte. Le 403 **dit** quelle permission
    manque."""

    def refus(reponse: httpx.Response) -> bool:
        if reponse.status_code != 403:
            return False
        corps = erreur(reponse)
        return (
            corps["code"] == "forbidden"
            and corps["details"]["required_permission"] == PERMISSION_MANAGE
        )

    entetes = request.getfixturevalue(identite)
    _exiger_partout(client, ROUTES_ADMIN, IDENTIFIANTS_FICTIFS, entetes, refus)


def test_auth02_read_refuse_sur_import_multipart(client, contexte_routes, entetes_read) -> None:
    """AUTH-02 : l'import de document (multipart) est gardé comme le reste (ADM-02)."""
    reponse = client.post(
        "/api/v1/documents",
        headers=entetes_read,
        files={"fichier": ("convention.pdf", b"%PDF-1.7", "application/pdf")},
        data={"etude_id": contexte_routes["etude"], "type_document_id": contexte_routes["type"]},
    )

    assert reponse.status_code == 403, reponse.text
    assert erreur(reponse)["details"]["required_permission"] == PERMISSION_MANAGE


def test_auth08_manage_passe_sur_les_consultations(
    client, contexte_routes, entetes_manage, drive_simule, db: Session
) -> None:
    """AUTH-08 : un `manage` passe la garde sur toutes les consultations, jusqu'au `200`.

    L'étude reçoit un JSON (sans lui, `/json` rend 404) et le Drive est simulé (la liste des
    templates le lit) : toute réponse autre que `200` vient alors de la garde ou d'une régression.
    """
    etude = db.get(Etude, contexte_routes["etude"])
    bloc_etude = {
        "numero": etude.numero,
        "hubspot_deal_id": etude.hubspot_deal_id,
        "type_contrat": etude.type_contrat,
        "titre": None,
    }
    db.add(
        EtudeJson(
            etude_id=etude.id,
            payload={"schema_version": SCHEMA_VERSION_COURANTE, "etude": bloc_etude},
            schema_version=SCHEMA_VERSION_COURANTE,
        )
    )
    db.commit()
    consultations = [route for route in ROUTES_ADMIN if route[0] == "GET"]

    def admis(reponse: httpx.Response) -> bool:
        return reponse.status_code == 200

    _exiger_partout(client, consultations, contexte_routes, entetes_manage, admis)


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


def test_auth01_le_retour_vers_la_page_demandee_est_respecte(client, route_token) -> None:
    """AUTH-01 / HUB-05 : arriver sur `/etudes/42` depuis la carte y ramène après connexion.

    La destination était absolutisée au login puis revalidée au callback par un contrôle qui
    exige un `/` initial : elle était donc systématiquement perdue, et le mécanisme soigné
    côté front (`ProtectedRoute`) neutralisé. Aucun test ne couvrait un callback réussi
    portant un `suivant`.
    """
    import httpx

    depart = client.get(
        "/api/v1/auth/login", params={"suivant": "/etudes/42"}, follow_redirects=False
    )
    state = httpx.URL(depart.headers["location"]).params["state"]
    route_token.mock(
        return_value=httpx.Response(
            200,
            json={
                "access_token": "jeton-utilisateur",
                "token_type": "Bearer",
                "expires_in": 3600,
                "refresh_token": "refresh-utilisateur",
                "refresh_expires_in": 2_592_000,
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


def test_auth01_une_destination_absolue_ramene_a_la_racine(client, route_token) -> None:
    """La validation reste à l'entrée : une URL absolue n'est jamais mémorisée."""
    import httpx

    depart = client.get(
        "/api/v1/auth/login",
        params={"suivant": "https://evil.test/vol"},
        follow_redirects=False,
    )
    state = httpx.URL(depart.headers["location"]).params["state"]
    route_token.mock(
        return_value=httpx.Response(
            200,
            json={
                "access_token": "jeton-utilisateur",
                "token_type": "Bearer",
                "expires_in": 3600,
                "refresh_token": "refresh-utilisateur",
                "refresh_expires_in": 2_592_000,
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


# --- NFR-01 : le mode `mock` n'existe qu'en développement -----------------------------------


@pytest.mark.parametrize("environnement", ["staging", "prod"])
def test_nfr01_mode_mock_actif_leve_hors_developpement(
    monkeypatch: pytest.MonkeyPatch, environnement: str
) -> None:
    """NFR-01 : second verrou, aligné sur la garde de démarrage — `staging` compris.

    Si la garde de démarrage était contournée, une recette exposée ne doit pas pour autant
    accepter les en-têtes de simulation.
    """
    monkeypatch.setenv("APP_ENV", environnement)
    get_settings.cache_clear()

    with pytest.raises(RuntimeError, match=f"APP_ENV={environnement}"):
        mode_mock_actif()

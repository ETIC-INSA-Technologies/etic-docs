"""Client Google Drive — INT-03, INT-04, INT-05, NFR-06, NFR-07.

Le module `integrations/drive.py` n'était couvert par aucun test : 391 lignes portant
l'arborescence imposée (INT-03), le confinement au Drive partagé (INT-05) et la traduction
des pannes (NFR-06). Ces tests exercent le **vrai** client contre un service Google simulé
(`tests/faux_drive.py`) : ce sont ses requêtes qui sont vérifiées, pas une doublure de
lui-même.
"""

from __future__ import annotations

import io

import pytest

from app.core.config import get_settings
from app.integrations.base import IntegrationError
from app.integrations.drive import (
    SOUS_DOSSIER_ETUDES,
    SOUS_DOSSIER_TEMPLATES,
    DriveClient,
    lien_fichier,
    nom_dossier_etude,
)
from tests.faux_drive import erreur_http

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def client_drive(drive_simule) -> DriveClient:
    """Client visant un Drive partagé et une racine explicites — jamais « My Drive »."""
    return DriveClient(
        service_account_json='{"type": "service_account"}',
        shared_drive_id="DRIVE-ETIC",
        racine_id="RACINE",
    )


# --- Arborescence imposée (INT-03) ------------------------------------------------------


async def test_int03_le_dossier_d_etude_est_cree_s_il_n_existe_pas(client_drive, drive_simule):
    """« Le dossier est créé automatiquement s'il n'existe pas » — critère d'INT-03."""
    identifiant = await client_drive.dossier_etude("0421", "CE")

    noms_crees = [appel["body"]["name"] for appel in drive_simule.parametres("create")]
    assert noms_crees == [SOUS_DOSSIER_ETUDES, "0421 - CE"]
    assert identifiant == drive_simule.dossiers[(_parent(drive_simule), "0421 - CE")]


def _parent(drive_simule) -> str:
    """Identifiant du dossier `Etudes` créé sous la racine."""
    return next(
        identifiant
        for (parent, nom), identifiant in drive_simule.dossiers.items()
        if nom == SOUS_DOSSIER_ETUDES and parent == "RACINE"
    )


async def test_int03_un_dossier_existant_n_est_pas_recree(client_drive, drive_simule):
    """Résolution avant création : deux imports ne créent pas deux « ETUDE 0421 »."""
    drive_simule.dossiers[("RACINE", SOUS_DOSSIER_ETUDES)] = "DOSSIER-ETUDES"
    drive_simule.dossiers[("DOSSIER-ETUDES", "0421 - CE")] = "DOSSIER-0421"

    identifiant = await client_drive.dossier_etude("0421", "CE")

    assert identifiant == "DOSSIER-0421"
    assert drive_simule.parametres("create") == []


async def test_int03_le_dossier_resolu_est_mis_en_cache(client_drive, drive_simule):
    """Deux appels, une seule résolution : les quotas Drive sont un risque identifié (§14.3)."""
    await client_drive.dossier_etude("0421", "CE")
    appels_apres_premier = len(drive_simule.appels)

    await client_drive.dossier_etude("0421", "CE")

    assert len(drive_simule.appels) == appels_apres_premier


async def test_int03_dossier_templates(client_drive, drive_simule):
    """`ETIC Docs/Templates` — l'autre moitié de l'arborescence imposée (ADM-03)."""
    await client_drive.dossier_templates()

    assert [appel["body"]["name"] for appel in drive_simule.parametres("create")] == [
        SOUS_DOSSIER_TEMPLATES
    ]


@pytest.mark.parametrize(
    ("numero", "type_contrat", "nom"),
    [
        ("3732", "CE", "3732 - CE"),
        ("4117", "CC", "4117 - CC"),
        ("41171", "BC", "41171 - BC1"),
        ("411712", "BC", "411712 - BC12"),
    ],
)
async def test_int03_nom_du_dossier_selon_le_type_de_contrat(numero, type_contrat, nom):
    """§5.1.1 : l'identifiant ouvre toujours le nom — une recherche Drive le retrouve."""
    assert nom_dossier_etude(numero, type_contrat) == nom


@pytest.mark.parametrize(
    ("numero", "type_contrat"),
    [
        ("42", "CE"),
        ("04211", "CE"),
        ("abcd", "CC"),
        ("", "CE"),
        ("3938", "BC"),
        ("39380", "BC"),
        ("0421", "XX"),
    ],
)
async def test_met13_un_identifiant_non_conforme_est_un_defaut_de_programmation(
    client_drive, numero: str, type_contrat: str
):
    """L'identifiant est dérivé en amont (MET-13) : ici, un écart est un bug, pas une saisie."""
    with pytest.raises(ValueError, match=r"invalide|inconnu"):
        await client_drive.dossier_etude(numero, type_contrat)


# --- Confinement au Drive partagé (INT-05, NFR-03) --------------------------------------


async def test_int05_toutes_les_recherches_restent_dans_le_drive_partage(
    client_drive, drive_simule
):
    """`corpora=drive` + `driveId` : jamais de parcours du « My Drive » d'un membre."""
    await client_drive.dossier_etude("0421", "CE")

    for parametres in drive_simule.parametres("list"):
        assert parametres["corpora"] == "drive"
        assert parametres["driveId"] == "DRIVE-ETIC"
        assert parametres["supportsAllDrives"] is True
        assert parametres["includeItemsFromAllDrives"] is True
    for parametres in drive_simule.parametres("create"):
        assert parametres["supportsAllDrives"] is True


async def test_int05_la_recherche_cible_le_parent_et_le_nom_demandes(client_drive, drive_simule):
    """Le langage `q` filtre sur le parent, le nom, le type dossier et la corbeille."""
    await client_drive.dossier_etude("0421", "CE")

    requete = drive_simule.parametres("list")[0]["q"]
    assert "'RACINE' in parents" in requete
    assert f"name = '{SOUS_DOSSIER_ETUDES}'" in requete
    assert "trashed = false" in requete


async def test_les_apostrophes_d_un_nom_sont_echappees(client_drive, drive_simule):
    """Une apostrophe dans un nom ne doit pas casser — ni détourner — la requête `q`."""
    await client_drive.lister(dossier_id="DOSSIER-O'BRIEN")

    assert "\\'" in drive_simule.parametres("list")[0]["q"]


# --- Téléversement (ADM-02, INT-04) -----------------------------------------------------


async def test_adm02_le_fichier_est_depose_dans_le_dossier_de_l_etude(client_drive, drive_simule):
    """INT-03 : « tout fichier importé pour l'étude 0421 est déposé dans ETUDE 0421 »."""
    fichier = await client_drive.televerser_dans_etude(
        "0421",
        "CE",
        nom="convention.pdf",
        flux=io.BytesIO(b"%PDF-1.7"),
        mime_type="application/pdf",
    )

    dossier_etude = drive_simule.dossiers[(_parent(drive_simule), "0421 - CE")]
    depose = drive_simule.fichiers[-1]
    assert depose["parents"] == [dossier_etude]
    assert depose["name"] == "convention.pdf"
    assert fichier.id == depose["id"]


async def test_int04_le_lien_est_calcule_sans_appel_reseau():
    """INT-04 : le lien se déduit de l'identifiant — 50 documents listés, 0 appel Drive."""
    assert lien_fichier("abc/def") == "https://drive.google.com/open?id=abc%2Fdef"


# --- Traduction des pannes (NFR-06) -----------------------------------------------------


async def test_nfr06_une_erreur_http_devient_une_integration_error(client_drive, drive_simule):
    """Une panne Drive est identifiable **par service** — jamais un 500 anonyme."""
    drive_simule.erreur = erreur_http(500)

    with pytest.raises(IntegrationError) as capture:
        await client_drive.dossier_etude("0421", "CE")

    assert capture.value.service == "drive"
    assert capture.value.code == "http_500"


@pytest.mark.parametrize(
    "fabrique_erreur",
    [
        pytest.param(lambda: _erreur_dns(), id="dns"),
        pytest.param(lambda: _erreur_auth(), id="cle_de_service"),
        pytest.param(lambda: TimeoutError("délai"), id="timeout"),
        pytest.param(lambda: OSError("réseau"), id="reseau"),
    ],
)
async def test_nfr06_les_pannes_de_transport_sont_traduites(
    client_drive, drive_simule, fabrique_erreur
):
    """Échec DNS et clé de service invalide ne dérivent ni d'`OSError` ni de `TimeoutError`.

    Sans traduction explicite, ces deux pannes — les plus probables en exploitation —
    sortiraient en `500` juste à côté de l'`IntegrationError` prévue pour elles.
    """
    drive_simule.erreur = fabrique_erreur()

    with pytest.raises(IntegrationError) as capture:
        await client_drive.dossier_etude("0421", "CE")

    assert capture.value.service == "drive"


def _erreur_dns() -> BaseException:
    import httplib2

    return httplib2.ServerNotFoundError("Unable to find the server")


def _erreur_auth() -> BaseException:
    from google.auth import exceptions

    return exceptions.RefreshError("invalid_grant")


# --- Configuration (NFR-02) -------------------------------------------------------------


@pytest.mark.parametrize(
    ("identifiants", "code"),
    [
        pytest.param("", "configuration_absente", id="absente"),
        pytest.param("{pas du json", "configuration_invalide", id="json_tronque"),
        pytest.param('["liste"]', "configuration_invalide", id="json_qui_n_est_pas_un_objet"),
        pytest.param("/chemin/absent.json", "configuration_invalide", id="chemin_introuvable"),
    ],
)
async def test_nfr02_une_configuration_absente_ou_illisible_est_une_erreur_explicite(
    monkeypatch: pytest.MonkeyPatch, identifiants: str, code: str
):
    """Un `GOOGLE_SERVICE_ACCOUNT_JSON` tronqué doit se dire, pas remonter en `500`.

    Le message ne cite **jamais** le contenu : il porte une clé privée (NFR-02).
    """
    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_JSON", identifiants)
    get_settings.cache_clear()
    client = DriveClient(shared_drive_id="DRIVE-ETIC", racine_id="RACINE")

    with pytest.raises(IntegrationError) as capture:
        client._identifiants_service_account()

    assert capture.value.code == code
    assert identifiants not in capture.value.message or not identifiants

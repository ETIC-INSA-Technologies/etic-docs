"""Client Google Drive — INT-03, INT-04, INT-05, NFR-06, NFR-07.

Le module `integrations/drive.py` n'était couvert par aucun test : 391 lignes portant
l'arborescence imposée (INT-03), le confinement au Drive partagé (INT-05) et la traduction
des pannes (NFR-06). Ces tests exercent le **vrai** client contre un service Google simulé
(`tests/faux_drive.py`) : ce sont ses requêtes qui sont vérifiées, pas une doublure de
lui-même.
"""

from __future__ import annotations

import asyncio
import io

import pytest

from app.core.config import get_settings
from app.integrations.base import IntegrationError
from app.integrations.drive import (
    SOUS_DOSSIER_ETUDES,
    SOUS_DOSSIER_TEMPLATES,
    DriveClient,
    FichierDrive,
    client_drive_partage,
    lien_fichier,
    nom_dossier_etude,
    reinitialiser_client_drive,
)
from tests.faux_drive import CLE_PRIVEE_CORROMPUE, erreur_http

# `client_drive` (racine `RACINE` du Drive partagé `DRIVE-ETIC`) vient du `conftest`.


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
    """Résolution avant création : deux imports ne créent pas deux « 0421 - CE »."""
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
    """INT-03 : tout fichier importé pour l'étude 0421 est déposé dans `Etudes/0421 - CE`."""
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


@pytest.mark.parametrize(
    "identifiants",
    [
        pytest.param(CLE_PRIVEE_CORROMPUE, id="cle_privee_corrompue"),
        pytest.param('{"type": "service_account"}', id="champs_manquants"),
    ],
)
async def test_nfr06_une_cle_de_service_inexploitable_est_une_erreur_drive(identifiants: str):
    """M8 : `from_service_account_info` lève un `ValueError` nu sur une clé corrompue.

    Sans traduction, il traversait `_appeler` et sortait en `500` anonyme ; c'est une erreur
    de configuration du service Drive, donc un `502 service=drive` (NFR-06). Le message ne
    cite jamais la clé (NFR-02).
    """
    client = DriveClient(
        service_account_json=identifiants, shared_drive_id="DRIVE-ETIC", racine_id="RACINE"
    )

    with pytest.raises(IntegrationError) as capture:
        await client.dossier_etude("0421", "CE")

    assert capture.value.service == "drive"
    assert capture.value.code == "configuration_invalide"
    assert "PRIVATE KEY" not in capture.value.message


# --- Rejeux Drive (NFR-07) ----------------------------------------------------------------


async def test_nfr07_un_echec_transitoire_est_rejoue_par_googleapiclient(drive_simule):
    """`num_retries` porte `EXTERNAL_MAX_RETRIES` : une `503` isolée ne fait pas échouer."""
    drive_simule.erreurs_transitoires = [erreur_http(503), erreur_http(429)]
    client = DriveClient(
        service_account_json="{}", shared_drive_id="DRIVE-ETIC", racine_id="RACINE", max_retries=2
    )

    identifiant = await client.dossier_etude("0421", "CE")

    assert identifiant == drive_simule.dossiers[(_parent(drive_simule), "0421 - CE")]
    assert set(drive_simule.num_retries_recus) == {2}


async def test_nfr07_sans_rejeu_un_echec_transitoire_remonte_en_integration_error(
    drive_simule,
):
    """Rejeux épuisés : la panne remonte, nommée par son service — jamais un `500`."""
    drive_simule.erreurs_transitoires = [erreur_http(503)]
    client = DriveClient(
        service_account_json="{}", shared_drive_id="DRIVE-ETIC", racine_id="RACINE", max_retries=0
    )

    with pytest.raises(IntegrationError) as capture:
        await client.dossier_etude("0421", "CE")

    assert capture.value.code == "http_503"


async def test_nfr07_le_nombre_de_rejeux_vient_de_la_configuration(
    monkeypatch: pytest.MonkeyPatch, drive_simule
):
    """Sans argument explicite, le client lit `EXTERNAL_MAX_RETRIES` (NFR-07)."""
    monkeypatch.setenv("EXTERNAL_MAX_RETRIES", "3")
    get_settings.cache_clear()

    await DriveClient(racine_id="RACINE").dossier_etude("0421", "CE")

    assert set(drive_simule.num_retries_recus) == {3}


async def test_nfr07_une_erreur_metier_n_est_jamais_rejouee(drive_simule):
    """Un `404` ne guérit pas en le répétant : il remonte à la première tentative."""
    drive_simule.erreurs_transitoires = [erreur_http(404), erreur_http(503)]
    client = DriveClient(
        service_account_json="{}", shared_drive_id="DRIVE-ETIC", racine_id="RACINE", max_retries=2
    )

    with pytest.raises(IntegrationError) as capture:
        await client.dossier_etude("0421", "CE")

    assert capture.value.code == "http_404"
    assert len(drive_simule.erreurs_transitoires) == 1


# --- Client partagé par le processus ------------------------------------------------------


async def test_un_seul_client_drive_par_processus(drive_simule):
    """Cache de dossiers et verrou ne servent que s'ils survivent d'un import à l'autre."""
    premier = client_drive_partage()

    assert client_drive_partage() is premier
    reinitialiser_client_drive()
    assert client_drive_partage() is not premier


async def test_deux_resolutions_simultanees_ne_creent_qu_un_dossier(drive_simule):
    """Deux imports concurrents sur une étude sans dossier : un seul `0421 - CE` créé.

    C'est ce que garantit le verrou du client partagé — **dans un worker**. Deux clients
    distincts (l'ancien comportement : un par import) créaient deux dossiers homonymes.
    """
    client = client_drive_partage()

    await asyncio.gather(client.dossier_etude("0421", "CE"), client.dossier_etude("0421", "CE"))

    noms_crees = [appel["body"]["name"] for appel in drive_simule.parametres("create")]
    assert noms_crees.count("0421 - CE") == 1


# --- Fichier par identifiant (ADM-03) -----------------------------------------------------


async def test_adm03_un_fichier_est_lu_par_son_identifiant(client_drive, drive_simule):
    """Métadonnées d'un fichier existant, lues dans le Drive partagé (`supportsAllDrives`)."""
    identifiant = drive_simule.deposer_template("Convention", racine="RACINE")

    fichier = await client_drive.fichier(identifiant)

    assert fichier is not None
    assert fichier.nom == "Convention"
    assert fichier.parents == (drive_simule.dossiers[("RACINE", SOUS_DOSSIER_TEMPLATES)],)
    assert fichier.corbeille is False
    assert fichier.version == drive_simule.version(identifiant)
    (lecture,) = drive_simule.parametres("get")
    assert lecture["supportsAllDrives"] is True
    assert {champ.strip() for champ in lecture["fields"].split(",")} >= {"trashed", "version"}


def test_la_version_d_un_fichier_lu_ailleurs_que_par_son_identifiant_est_inconnue():
    """Seul `files.get` demande la version : une copie ou un listage n'en a pas, et un examen
    de template sans version n'est pas mis en cache."""
    assert FichierDrive.depuis_api({"id": "F", "version": "12"}).version == "12"
    assert FichierDrive.depuis_api({"id": "F"}).version is None


async def test_adm03_un_fichier_inconnu_du_drive_vaut_none(client_drive, drive_simule):
    """`404` : identifiant faux, ou fichier hors de portée du compte de service — pas une panne."""
    assert await client_drive.fichier("INCONNU") is None


async def test_adm03_une_panne_drive_a_la_lecture_d_un_fichier_reste_une_panne(
    client_drive, drive_simule
):
    drive_simule.erreur = erreur_http(500)

    with pytest.raises(IntegrationError):
        await client_drive.fichier("QUELCONQUE")

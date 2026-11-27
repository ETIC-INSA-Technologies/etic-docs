"""Appels Google : threads, délais, rejeux et copie incertaine — NFR-06, NFR-07.

Ce que l'audit des intégrations du 2026-10-21 a relevé sur le socle `ClientGoogle` :

- un service `googleapiclient` se construit **dans** le thread qui exécute l'appel, jamais sur
  la boucle — sinon un seul `httplib2.Http`, qui n'est pas sûr entre threads, les sert tous ;
- les trois appels lourds (copie, lot `batchUpdate`, export PDF) ont chacun leur délai et ne
  sont **jamais** rejoués : un lot rejoué après un délai dépassé s'appliquerait deux fois ;
- une copie dont l'appel échoue sans dire si Google l'a faite est retrouvée par sa marque et
  mise à la corbeille, sans jamais toucher au brouillon homonyme qu'une régénération remplace.

Les services Google sont ceux de `tests/faux_drive.py`, branchés par les fixtures du `conftest`.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.integrations import drive as module_drive
from app.integrations.base import IntegrationError
from app.integrations.docs_slides import DocsSlidesClient
from app.integrations.docs_slides_requetes import remplacer_tout_texte
from app.integrations.drive import (
    CLE_MARQUE_COPIE,
    MIME_DOCUMENT,
    MIME_PRESENTATION,
    ClientGoogle,
    DriveClient,
)
from app.models import Document
from tests.aides_generation import (
    _a_la_corbeille,
    _erreur,
    _generer,
    installer_sources,
    type_ce_simple,
)
from tests.faux_drive import FauxServiceDocsSlides, FauxServiceDrive, erreur_http

RACINE = "RACINE"


@pytest.fixture
def type_ce(db: Session, type_reference, drive_simule):
    return type_ce_simple(db, type_reference, drive_simule)


@pytest.fixture
def sans_attente(monkeypatch: pytest.MonkeyPatch) -> None:
    """Les recherches d'une copie incertaine s'enchaînent sans attendre : un test ne dort pas."""
    monkeypatch.setattr(module_drive, "ATTENTES_RECHERCHE_COPIE_SECONDES", (0.0, 0.0, 0.0))


def _client_drive(**options: Any) -> DriveClient:
    return DriveClient(
        service_account_json='{"type": "service_account"}',
        shared_drive_id="DRIVE-ETIC",
        racine_id=RACINE,
        **options,
    )


def _client_docs(**options: Any) -> DocsSlidesClient:
    return DocsSlidesClient(service_account_json='{"type": "service_account"}', **options)


@pytest.fixture
def services_observes(
    monkeypatch: pytest.MonkeyPatch,
    drive_simule: FauxServiceDrive,
    docs_slides_simule: FauxServiceDocsSlides,
) -> list[tuple[str, float | None, int, str]]:
    """Chaque demande de service : `(api, délai demandé, thread, nom du thread)`."""
    demandes: list[tuple[str, float | None, int, str]] = []

    def _noter(api: str, delai: float | None) -> None:
        courant = threading.current_thread()
        demandes.append((api, delai, threading.get_ident(), courant.name))

    def _drive(self: DriveClient, delai: float | None = None) -> FauxServiceDrive:
        _noter("drive", delai)
        return drive_simule

    def _docs(
        self: DocsSlidesClient, mime_type: str, delai: float | None = None
    ) -> FauxServiceDocsSlides:
        _noter(mime_type, delai)
        return docs_slides_simule

    monkeypatch.setattr(DriveClient, "_service", _drive)
    monkeypatch.setattr(DocsSlidesClient, "_service", _docs)
    return demandes


# --- Un service par thread, construit dans le thread qui l'exécute -----------------------


async def test_nfr07_les_services_docs_slides_se_construisent_hors_de_la_boucle(
    drive_simule, services_observes
):
    """Lire, lire la structure et composer : aucun service n'est demandé sur le thread de la
    boucle. Construit là, il serait celui de ce thread, partagé par tout l'exécuteur."""
    boucle = threading.get_ident()
    pc = drive_simule.ajouter_fichier("PC", parents=(RACINE,), mime_type=MIME_PRESENTATION)
    client = _client_docs()

    await asyncio.gather(
        client.lire_entier(file_id=pc, mime_type=MIME_PRESENTATION),
        client.lire_structure(file_id=pc, mime_type=MIME_PRESENTATION),
        client.texte(file_id=pc, mime_type=MIME_PRESENTATION),
    )
    await client.appliquer(
        file_id=pc, mime_type=MIME_PRESENTATION, requetes=[remplacer_tout_texte("{{a}}", "1")]
    )

    assert len(services_observes) == 4
    assert all(thread != boucle for _api, _delai, thread, _nom in services_observes)


async def test_nfr07_les_appels_google_ont_leur_propre_executeur(drive_simule, services_observes):
    """Un appel Google lent tient son thread jusqu'à son délai : il ne prend pas ceux de
    l'exécuteur par défaut, qui servent aussi la résolution DNS des clients httpx."""
    await _client_drive().fichier("INCONNU")

    assert [nom.startswith("google") for *_debut, nom in services_observes] == [True]


async def test_la_recherche_du_dossier_d_etude_a_son_propre_executeur(
    drive_simule, services_observes
):
    """Abandonnée au bout de son budget, la recherche du lien de la carte garde son thread :
    elle tourne à part, sans prendre ceux des générations ; l'appel suivant revient à
    l'exécuteur commun."""
    client = _client_drive()
    await client.chercher_dossier_etude("4117", "CE")
    await client.fichier("INCONNU")

    noms = [nom for *_debut, nom in services_observes]
    assert noms[0].startswith("google-lecture")
    assert not noms[-1].startswith("google-lecture")


def test_nfr07_un_service_par_thread_et_par_delai(monkeypatch: pytest.MonkeyPatch) -> None:
    """Même thread et même délai : le même service. Autre thread ou autre délai : un autre."""
    construits: list[tuple[str, float]] = []

    def _construire(self: ClientGoogle, api: str, version: str, *, delai: float) -> object:
        construits.append((api, delai))
        return object()

    monkeypatch.setattr(ClientGoogle, "_construire_service", _construire)
    client = _client_drive()

    def _service(delai: float = 10.0) -> object:
        return client._service_du_thread("drive", "v3", delai)

    ici = (_service(), _service(), _service(20.0))
    ailleurs: list[object] = []
    fil = threading.Thread(target=lambda: ailleurs.append(_service()))
    fil.start()
    fil.join()

    assert ici[0] is ici[1]
    assert ici[2] is not ici[0]
    assert ailleurs[0] is not ici[0]
    assert construits == [("drive", 10.0), ("drive", 20.0), ("drive", 10.0)]


async def test_televersement_de_plusieurs_blocs(monkeypatch: pytest.MonkeyPatch) -> None:
    """Drive répond `308 Resume Incomplete`, sans `Location`, à chaque bloc d'un téléversement
    `resumable` sauf le dernier : le transport doit le rendre à `googleapiclient`, pas le suivre
    comme une redirection. Suivi, il levait `RedirectMissingLocation` sur tout fichier de plus
    d'un bloc. Transport réel (`_construire_service`), seule la socket est simulée —
    `httplib2.Http._conn_request`, point d'injection privé, faute d'un autre hors ligne."""
    import io
    import json

    import httplib2
    from google.auth.credentials import AnonymousCredentials

    reponses = [
        ({"status": "200", "location": "https://www.googleapis.com/upload/session"}, b""),
        ({"status": "308", "range": "bytes=0-3"}, b""),
        ({"status": "200"}, json.dumps({"id": "F1", "name": "phasage.pdf"}).encode()),
    ]
    methodes: list[str] = []

    def _socket(_http: object, _conn: object, _uri: str, methode: str, *_reste: object) -> Any:
        methodes.append(methode)
        entetes, corps = reponses.pop(0)
        return httplib2.Response(entetes), corps

    monkeypatch.setattr(httplib2.Http, "_conn_request", _socket)
    client = _client_drive()
    monkeypatch.setattr(client, "_identifiants_du_thread", AnonymousCredentials)

    fichier = await client.televerser(
        dossier_id="D1",
        nom="phasage.pdf",
        flux=io.BytesIO(b"12345678"),
        mime_type="application/pdf",
        taille_bloc=4,
    )

    assert fichier.id == "F1"
    assert methodes == ["POST", "PUT", "PUT"]


def test_nfr07_un_thread_inactif_rouvre_ses_connexions(monkeypatch: pytest.MonkeyPatch) -> None:
    """Google coupe une connexion persistante restée inactive : la reprendre donnait un
    « Broken pipe » ou une requête sans réponse jusqu'au délai. Après une minute sans appel, le
    thread ferme ses connexions — la suivante se reconnecte — et garde ses services."""

    class Connexions:
        fermetures = 0

        def close(self) -> None:
            self.fermetures += 1

    connexions = Connexions()

    def _construire(self: ClientGoogle, api: str, version: str, *, delai: float) -> object:
        self._local.transports.append(connexions)
        return object()

    instant = [1000.0]
    monkeypatch.setattr(ClientGoogle, "_construire_service", _construire)
    monkeypatch.setattr(module_drive, "_horloge", lambda: instant[0])
    client = _client_drive()

    service = client._service_du_thread("drive", "v3", 10.0)
    instant[0] += module_drive.INACTIVITE_MAX_CONNEXION_SECONDES
    assert client._service_du_thread("drive", "v3", 10.0) is service
    assert connexions.fermetures == 0

    instant[0] += module_drive.INACTIVITE_MAX_CONNEXION_SECONDES + 1
    assert client._service_du_thread("drive", "v3", 10.0) is service
    assert connexions.fermetures == 1


# --- Un délai par sorte d'appel -------------------------------------------------------------


async def test_nfr07_chaque_appel_lourd_a_son_delai(
    monkeypatch: pytest.MonkeyPatch, drive_simule, services_observes
):
    """Copie, lot et export prennent le délai de leur variable ; une lecture, la création du
    PDF et la corbeille gardent celui par défaut (`None` : `EXTERNAL_TIMEOUT_SECONDS`)."""
    monkeypatch.setenv("GOOGLE_TIMEOUT_COPIE_SECONDS", "21")
    monkeypatch.setenv("GOOGLE_TIMEOUT_LOT_SECONDS", "22")
    monkeypatch.setenv("GOOGLE_TIMEOUT_EXPORT_SECONDS", "43")
    get_settings.cache_clear()
    template = drive_simule.deposer_template("Modèle", racine=RACINE, texte="{{a}}")
    drive, docs = _client_drive(), _client_docs()

    copie = await drive.copier(file_id=template, dossier_id=RACINE, nom="Copie")
    await docs.lire_entier(file_id=copie.id, mime_type=MIME_DOCUMENT)
    await docs.remplacer_balises(
        file_id=copie.id, mime_type=MIME_DOCUMENT, remplacements={"{{a}}": "1"}
    )
    await drive.exporter_pdf(file_id=copie.id, nom="Copie.pdf")

    assert [(api, delai) for api, delai, *_fin in services_observes] == [
        ("drive", 21.0),  # files.copy
        (MIME_DOCUMENT, None),  # documents.get
        (MIME_DOCUMENT, 22.0),  # documents.batchUpdate
        ("drive", None),  # files.get du document exporté
        ("drive", 43.0),  # files.export
        ("drive", None),  # files.create du PDF
    ]


@pytest.mark.parametrize(
    "variable",
    ["GOOGLE_TIMEOUT_COPIE_SECONDS", "GOOGLE_TIMEOUT_LOT_SECONDS", "GOOGLE_TIMEOUT_EXPORT_SECONDS"],
)
def test_nfr07_un_delai_google_reste_sous_le_budget_de_la_carte(variable: str) -> None:
    """La carte abandonne une génération au bout de 90 s : un appel seul n'y a pas droit."""
    with pytest.raises(ValidationError):
        Settings(**{variable: 90})


# --- Un lot n'est jamais rejoué -------------------------------------------------------------


@pytest.mark.parametrize("panne", [503, 429], ids=["5xx", "quota"])
async def test_nfr07_un_lot_batch_update_n_est_jamais_rejoue(
    drive_simule, docs_slides_simule, panne: int
):
    """Google a pu appliquer le lot avant le `5xx` ou le délai dépassé : rejoué, il insérerait
    ou supprimerait une seconde fois, ou rendrait `occurrencesChanged = 0`."""
    document = drive_simule.ajouter_fichier("Convention", parents=(RACINE,), texte="{{a}}")
    drive_simule.erreurs_transitoires = [erreur_http(panne)]

    with pytest.raises(IntegrationError) as capture:
        await _client_docs(max_retries=2).remplacer_balises(
            file_id=document, mime_type=MIME_DOCUMENT, remplacements={"{{a}}": "1"}
        )

    assert capture.value.code == f"http_{panne}"
    assert drive_simule.num_retries_recus == [0]
    assert docs_slides_simule.texte(document) == "{{a}}"


async def test_nfr07_une_lecture_reste_rejouee(drive_simule, docs_slides_simule):
    """Une lecture ne modifie rien : elle garde ses `EXTERNAL_MAX_RETRIES` rejeux."""
    pc = drive_simule.ajouter_fichier("PC", parents=(RACINE,), mime_type=MIME_PRESENTATION)
    drive_simule.erreurs_transitoires = [erreur_http(503)]

    await _client_docs(max_retries=2).lire_structure(file_id=pc, mime_type=MIME_PRESENTATION)

    assert drive_simule.num_retries_recus == [2]


async def test_nfr07_un_export_n_est_pas_rejoue(drive_simule, docs_slides_simule):
    """Trois exports de 40 s dépasseraient les 90 s de la carte : l'export se relance."""
    document = drive_simule.ajouter_fichier("Convention", parents=(RACINE,), texte="CE")
    client = _client_drive(max_retries=2)
    original = drive_simule.files

    class _ExportEnPanne:
        def __getattr__(self, nom: str) -> Any:
            return getattr(original(), nom)

        def export_media(self, **kw: Any) -> Any:
            drive_simule.erreurs_transitoires = [erreur_http(503)]
            return original().export_media(**kw)

    drive_simule.files = _ExportEnPanne  # type: ignore[method-assign]
    with pytest.raises(IntegrationError):
        await client.exporter_pdf(file_id=document, nom="Convention.pdf")

    assert drive_simule.num_retries_recus[-1] == 0
    assert drive_simule.parametres("create") == []


# --- Copie incertaine -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "panne",
    [TimeoutError("délai dépassé"), erreur_http(503)],
    ids=["delai_depasse", "5xx"],
)
async def test_nfr06_une_copie_faite_malgre_l_echec_est_mise_a_la_corbeille(
    drive_simule, sans_attente, panne: BaseException
):
    """L'appel échoue, mais Google a copié : sans identifiant, l'appelant ne pourrait rien
    compenser. La copie est retrouvée par sa marque et mise à la corbeille ; un fichier du même
    nom dans le même dossier — le brouillon qu'une régénération remplace — n'est pas touché."""
    template = drive_simule.deposer_template("Modèle", racine=RACINE, texte="{{a}}")
    homonyme = drive_simule.ajouter_fichier("Convention 0421", parents=(RACINE,))
    drive_simule.erreur_copie = panne

    with pytest.raises(IntegrationError):
        await _client_drive().copier(file_id=template, dossier_id=RACINE, nom="Convention 0421")

    copies = [f for f in drive_simule.fichiers if CLE_MARQUE_COPIE in f.get("appProperties", {})]
    assert len(copies) == 1
    assert copies[0]["trashed"] is True
    assert drive_simule._fichier(homonyme)["trashed"] is False
    assert len(drive_simule.parametres("copy")) == 1


async def test_nfr06_une_copie_refusee_ne_lance_aucune_recherche(drive_simule, sans_attente):
    """Un `4xx` n'a rien créé : rien n'est cherché, rien n'est mis à la corbeille."""
    template = drive_simule.deposer_template("Modèle", racine=RACINE, texte="{{a}}")
    drive_simule.erreur_copie = erreur_http(403)

    with pytest.raises(IntegrationError):
        await _client_drive().copier(file_id=template, dossier_id=RACINE, nom="Convention")

    assert drive_simule.parametres("list") == []
    assert drive_simule.parametres("update") == []


async def test_nfr06_une_copie_introuvable_est_signalee_pour_reprise(
    drive_simule, sans_attente, caplog: pytest.LogCaptureFixture
):
    """Google n'a pas (encore) fait la copie : trois recherches, puis un avertissement qui
    donne le dossier et la marque — de quoi la retrouver à la main —, sans le nom du fichier."""
    drive_simule.erreur_copie = TimeoutError()
    template = drive_simule.deposer_template("Modèle", racine=RACINE, texte="{{a}}")
    original = drive_simule.files

    class _CopieJamaisVue:
        def __getattr__(self, nom: str) -> Any:
            return getattr(original(), nom)

        def copy(self, **kw: Any) -> Any:
            requete = original().copy(**kw)
            drive_simule.fichiers.pop()  # la copie n'existe pas côté Google
            return requete

    drive_simule.files = _CopieJamaisVue  # type: ignore[method-assign]
    with (
        caplog.at_level(logging.WARNING, logger="app.integrations.drive"),
        pytest.raises(IntegrationError) as capture,
    ):
        await _client_drive().copier(file_id=template, dossier_id=RACINE, nom="Jeanne Martin")

    assert capture.value.code == "timeout"
    assert len(drive_simule.parametres("list")) == 3
    avertissement = next(r for r in caplog.records if "orpheline" in r.getMessage())
    assert avertissement.dossier_id == RACINE
    assert avertissement.marque_copie
    assert "Jeanne Martin" not in caplog.text


async def test_nfr06_une_recherche_en_panne_ne_masque_pas_l_erreur_d_origine(
    drive_simule, sans_attente
):
    """La recherche de la copie échoue à son tour : c'est le délai dépassé de la copie qui
    remonte, pas la panne de la recherche."""
    template = drive_simule.deposer_template("Modèle", racine=RACINE, texte="{{a}}")
    drive_simule.erreur_copie = TimeoutError()
    original = drive_simule.files

    class _ListeEnPanne:
        def __getattr__(self, nom: str) -> Any:
            return getattr(original(), nom)

        def list(self, **kw: Any) -> Any:
            drive_simule.erreur = erreur_http(500)
            return original().list(**kw)

    drive_simule.files = _ListeEnPanne  # type: ignore[method-assign]
    with pytest.raises(IntegrationError) as capture:
        await _client_drive().copier(file_id=template, dossier_id=RACINE, nom="Convention")

    assert capture.value.code == "timeout"


def test_nfr06_une_regeneration_dont_la_copie_expire_garde_l_ancien_brouillon(
    client,
    entetes_manage,
    etude,
    type_ce,
    drive_simule,
    docs_slides_simule,
    sans_attente,
    transaction_hubspot,
    contacts_hubspot,
    entreprise_hubspot,
    officiers_annuaire,
    db: Session,
):
    """De bout en bout : la copie dépasse son délai, mais Google l'a faite. La génération
    répond `502`, la copie part à la corbeille, et le brouillon en place — même nom, même
    dossier — reste le document de l'étude."""
    installer_sources(transaction_hubspot, contacts_hubspot, entreprise_hubspot, officiers_annuaire)
    premiere = _generer(client, entetes_manage, etude, type_ce)
    assert premiere.status_code == 201, premiere.text
    brouillon = premiere.json()["drive_file_id"]
    drive_simule.erreur_copie = TimeoutError()

    _erreur(_generer(client, entetes_manage, etude, type_ce), 502)

    copies = [f for f in drive_simule.fichiers if CLE_MARQUE_COPIE in f.get("appProperties", {})]
    assert len(copies) == 2
    assert [f["id"] for f in copies if not f.get("trashed")] == [brouillon]
    assert _a_la_corbeille(drive_simule, brouillon) is False
    db.expire_all()
    assert [d.drive_file_id for d in db.query(Document).all()] == [brouillon]

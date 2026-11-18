"""Photos des contacts ETIC dans un document généré — GEN-19 (« Vos contacts »).

Le template Slides désigne l'image à remplacer par une balise de photo dans son texte alternatif ;
la génération la remplace par la photo ETIC Members du membre, que Google lit sous un lien signé
d'ETIC Docs (`services/generation/photos.py`, `api/v1/photos.py`). Une photo absente de la fiche
n'est pas une donnée manquante : la génération la tolère sur accord (`sans_photo`) et garde
l'image du template.

HubSpot et l'annuaire sont mockés au niveau HTTP (`respx`), Drive et Slides par leurs services
simulés : c'est le vrai client qui est exercé.
"""

from __future__ import annotations

import io
from typing import Any

import httpx
import pytest
import respx
from PIL import Image
from sqlalchemy.orm import Session

from app.integrations.docs_slides_structure import lire_presentation
from app.integrations.drive import MIME_PRESENTATION
from app.services.generation import photos
from app.services.rendus.marqueurs import balises_des_images
from tests import HOTE_ETIC_MEMBERS, VARIABLES
from tests.aides import appels, erreur, erreur_members, rattacher_balise
from tests.faux_docs_slides_structure import (
    ADRESSES_ILLISIBLES,
    diapositive,
    forme,
    groupe,
    image,
    presentation,
)
from tests.test_contacts_etic import (  # noqa: F401 - fixtures
    OWNER_CDP,
    TEMOINS_CDP,
    USER_CDP,
    membres_annuaire,
    owners_hubspot,
    sources_generation,
)

RACINE_DRIVE = VARIABLES["GOOGLE_SHARED_DRIVE_ID"]
MEMBRE = TEMOINS_CDP["id"]
CHEMIN_PHOTO = f"/api/ext/v1/directory/members/{MEMBRE}/photo"
DEMONSTRATION = "https://exemple.test/demonstration.jpg"


def _png(mode: str = "RGBA") -> bytes:
    sortie = io.BytesIO()
    Image.new(mode, (40, 30), (200, 10, 10, 128) if mode == "RGBA" else (200, 10, 10)).save(
        sortie, "PNG"
    )
    return sortie.getvalue()


def _webp() -> bytes:
    sortie = io.BytesIO()
    Image.new("RGB", (2400, 1600), (10, 120, 10)).save(sortie, "WEBP")
    return sortie.getvalue()


@pytest.fixture
def photo_annuaire(respx_router: respx.MockRouter):
    """`GET /directory/members/{id}/photo` : le contenu servi, ou un statut HTTP."""

    def _installer(contenu: bytes | int = b"", type_mime: str = "image/png") -> respx.Route:
        route = respx_router.route(method="GET", host=HOTE_ETIC_MEMBERS, path=CHEMIN_PHOTO)
        if isinstance(contenu, int):
            return route.mock(return_value=erreur_members(contenu))
        return route.mock(
            return_value=httpx.Response(200, content=contenu, headers={"content-type": type_mime})
        )

    return _installer


# --------------------------------------------------------------------------------------
# Lien signé
# --------------------------------------------------------------------------------------


def test_gen19_le_jeton_porte_le_membre_le_temps_du_lien():
    jeton = photos.jeton_photo(MEMBRE, maintenant=1_000)

    assert MEMBRE not in jeton
    assert photos.membre_du_jeton(jeton, maintenant=1_000) == MEMBRE
    assert photos.membre_du_jeton(jeton, maintenant=1_000 + photos.DUREE_LIEN_SECONDES) == MEMBRE
    assert photos.membre_du_jeton(jeton, maintenant=1_001 + photos.DUREE_LIEN_SECONDES) is None


@pytest.mark.parametrize("jeton", ["p1.abcdefghijklmnop", "n'importe quoi", ""])
def test_gen19_un_jeton_forge_ne_vaut_rien(jeton):
    assert photos.membre_du_jeton(jeton) is None


def test_gen19_un_jeton_altere_ne_vaut_rien():
    jeton = photos.jeton_photo(MEMBRE)
    altere = jeton[:-6] + ("A" if jeton[-6] != "A" else "B") + jeton[-5:]

    assert photos.membre_du_jeton(altere) is None


def test_gen19_l_url_est_celle_de_l_admin():
    assert photos.url_photo(MEMBRE).startswith(f"{VARIABLES['ADMIN_BASE_URL']}/api/v1/photos/p1.")


# --------------------------------------------------------------------------------------
# Réencodage
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "contenu", [_png(), _png("RGB"), _webp()], ids=["png_alpha", "png", "webp"]
)
def test_gen19_toute_photo_sort_en_jpeg_borne(contenu):
    jpeg = photos.en_jpeg(contenu)

    assert jpeg is not None
    with Image.open(io.BytesIO(jpeg)) as lue:
        assert lue.format == "JPEG"
        assert max(lue.size) <= photos.COTE_MAX_PIXELS
        assert "exif" not in lue.info


def test_gen19_un_contenu_qui_n_est_pas_une_image_ne_sort_pas():
    assert photos.en_jpeg(b"<svg><script>alert(1)</script></svg>") is None


def test_gen19_une_image_demesuree_n_est_pas_decodee(monkeypatch):
    monkeypatch.setattr(photos, "PIXELS_MAX", 40 * 30 - 1)

    assert photos.en_jpeg(_png("RGB")) is None


# --------------------------------------------------------------------------------------
# Route publique
# --------------------------------------------------------------------------------------


def test_gen19_la_route_sert_la_photo_du_jeton_en_jpeg(client, photo_annuaire):
    route = photo_annuaire(_webp(), "image/webp")

    reponse = client.get(f"/api/v1/photos/{photos.jeton_photo(MEMBRE)}")

    assert reponse.status_code == 200
    assert reponse.headers["content-type"] == "image/jpeg"
    assert reponse.headers["cache-control"] == "no-store"
    assert reponse.content.startswith(b"\xff\xd8")
    assert route.call_count == 1
    assert route.calls.last.request.headers["X-Application-Code"]


@pytest.mark.parametrize(
    ("jeton", "statut_annuaire"),
    [
        pytest.param("p1.abcdefghijklmnopqrstuvwxyz", None, id="jeton_forge"),
        pytest.param(None, 404, id="membre_sans_photo"),
    ],
)
def test_gen19_la_route_repond_404_sans_dire_pourquoi(
    client, photo_annuaire, jeton, statut_annuaire
):
    route = photo_annuaire(statut_annuaire or b"")

    reponse = client.get(f"/api/v1/photos/{jeton or photos.jeton_photo(MEMBRE)}")

    assert reponse.status_code == 404
    assert erreur(reponse)["message"] == "Photo introuvable."
    assert route.called is (statut_annuaire is not None)


# --------------------------------------------------------------------------------------
# Relevé des images d'un template
# --------------------------------------------------------------------------------------


def test_gen19_les_balises_se_lisent_dans_le_texte_alternatif_des_images():
    structure = lire_presentation(
        presentation(
            diapositive(
                "contacts",
                image("photo_cdp", titre="{{cdp_photo}}"),
                groupe("g", image("photo_pres", description="{{ pres_photo }}")),
                forme("texte", "{{cdp_nom}}", titre="{{autre}}"),
                image("decor", titre="Shooting_Photo.jpg"),
                image("cond", titre="{{#if x is y}}"),
            )
        )
    )

    assert balises_des_images(structure) == {
        "cdp_photo": ("photo_cdp",),
        "pres_photo": ("photo_pres",),
    }


# --------------------------------------------------------------------------------------
# De bout en bout
# --------------------------------------------------------------------------------------


def _template_contacts() -> dict[str, Any]:
    return presentation(
        diapositive(
            "contacts",
            forme("titre", "Vos contacts"),
            forme("nom", "{{cdp_nom}}"),
            image("photo_cdp", titre="{{cdp_photo}}"),
            image("photo_decor", titre="Shooting_Photo.jpg"),
        )
    )


@pytest.fixture
def pc_contacts(db: Session, type_reference, drive_simule):
    type_document = type_reference(
        "PC",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle PC",
            racine=RACINE_DRIVE,
            mime_type=MIME_PRESENTATION,
            structure=_template_contacts(),
        ),
    )
    rattacher_balise(db, type_document, "cdp_nom", "contacts.chef_projet.nom_complet")
    rattacher_balise(db, type_document, "cdp_photo", "contacts.chef_projet.photo")
    return type_document


@pytest.fixture
def etude_contacts(make_etude, sources_generation, owners_hubspot):  # noqa: F811
    sources_generation(charge_de_qualite=OWNER_CDP)
    owners_hubspot()
    return make_etude(numero="0421", hubspot_deal_id="DEAL-0421")


@pytest.fixture
def annuaire_photo(membres_annuaire, noms_annuaire):  # noqa: F811
    """Le chef de projet lu dans l'annuaire, puis sa photo par son identifiant (`has_photo`)."""

    def _installer(a_photo: bool) -> None:
        membres_annuaire()
        noms_annuaire[MEMBRE] = {"has_photo": a_photo}

    return _installer


def _corps(etude, type_document, **champs: Any) -> dict[str, Any]:
    return {"etude_id": etude.id, "type_document_id": type_document.id, **champs}


def _sources_images(drive_simule, file_id: str) -> dict[str, str]:
    diapo = drive_simule.structures[file_id]["slides"][0]
    return {
        element["objectId"]: element["image"]["sourceUrl"]
        for element in diapo["pageElements"]
        if "image" in element
    }


def test_gen19_la_photo_du_chef_de_projet_remplace_l_image_du_template(
    client,
    entetes_manage,
    etude_contacts,
    pc_contacts,
    annuaire_photo,
    photo_annuaire,
    drive_simule,
    docs_slides_simule,
    respx_router,
):
    annuaire_photo(True)
    photo_annuaire(_png())

    reponse = client.post(
        "/api/v1/generation", headers=entetes_manage, json=_corps(etude_contacts, pc_contacts)
    )

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["avertissements"] == []
    copie = reponse.json()["drive_file_id"]
    sources = _sources_images(drive_simule, copie)
    assert sources["photo_decor"] == DEMONSTRATION
    lien = sources["photo_cdp"]
    assert lien.startswith(f"{VARIABLES['ADMIN_BASE_URL']}/api/v1/photos/")
    assert MEMBRE not in lien
    # Le nom est imprimé, l'identifiant du membre jamais.
    assert MEMBRE not in docs_slides_simule.texte(copie)
    assert appels(respx_router, "GET", f"/api/ext/v1/directory/members/{MEMBRE}") >= 1
    # Le lien que Google lirait sert bien la photo.
    servie = client.get(lien.removeprefix(VARIABLES["ADMIN_BASE_URL"]))
    assert servie.status_code == 200
    assert servie.headers["content-type"] == "image/jpeg"


def test_gen19_sans_photo_l_apercu_demande_l_accord_et_la_generation_l_exige(
    client,
    entetes_manage,
    etude_contacts,
    pc_contacts,
    annuaire_photo,
    drive_simule,
    docs_slides_simule,
):
    annuaire_photo(False)

    apercu = client.post(
        "/api/v1/generation/simulation",
        headers=entetes_manage,
        json=_corps(etude_contacts, pc_contacts),
    )
    assert apercu.status_code == 200, apercu.text
    assert apercu.json()["generation_possible"] is True
    assert apercu.json()["donnees_manquantes"] == []
    (demande,) = [d for d in apercu.json()["demandes"] if d["sorte"] == "sans_photo"]
    (photo,) = demande["photos"]
    assert photo["cle"] == "cdp_photo"
    assert "Bérénice Temoinvald" in photo["message"]

    refus = client.post(
        "/api/v1/generation", headers=entetes_manage, json=_corps(etude_contacts, pc_contacts)
    )
    assert refus.status_code == 422, refus.text
    details = erreur(refus)["details"]
    assert details["errors"][0]["loc"] == ["body", "sans_photo"]
    assert details["errors"][0]["type"] == "confirmation_requise"
    assert [p["cle"] for p in details["photos"]] == ["cdp_photo"]
    assert drive_simule.parametres("copy") == []

    reponse = client.post(
        "/api/v1/generation",
        headers=entetes_manage,
        json=_corps(etude_contacts, pc_contacts, sans_photo=True),
    )
    assert reponse.status_code == 201, reponse.text
    sources = _sources_images(drive_simule, reponse.json()["drive_file_id"])
    assert sources == {"photo_cdp": DEMONSTRATION, "photo_decor": DEMONSTRATION}


def test_gen19_une_photo_que_google_ne_lit_pas_est_un_avertissement(
    client,
    entetes_manage,
    etude_contacts,
    pc_contacts,
    annuaire_photo,
    drive_simule,
    docs_slides_simule,
    monkeypatch,
):
    annuaire_photo(True)
    monkeypatch.setattr(photos, "url_photo", lambda _membre: "https://illisible.test/photo")
    ADRESSES_ILLISIBLES.add("https://illisible.test/photo")
    try:
        reponse = client.post(
            "/api/v1/generation", headers=entetes_manage, json=_corps(etude_contacts, pc_contacts)
        )
    finally:
        ADRESSES_ILLISIBLES.discard("https://illisible.test/photo")

    assert reponse.status_code == 201, reponse.text
    (avertissement,) = reponse.json()["avertissements"]
    assert avertissement["code"] == "photo_non_posee"
    assert "chef de projet" in avertissement["message"]
    sources = _sources_images(drive_simule, reponse.json()["drive_file_id"])
    assert sources["photo_cdp"] == DEMONSTRATION


def test_gen19_une_balise_photo_ecrite_dans_le_texte_est_refusee(
    client,
    entetes_manage,
    etude_contacts,
    db: Session,
    type_reference,
    drive_simule,
    annuaire_photo,
    docs_slides_simule,
):
    annuaire_photo(True)
    type_document = type_reference(
        "PC",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle PC",
            racine=RACINE_DRIVE,
            mime_type=MIME_PRESENTATION,
            structure=presentation(diapositive("d", forme("f", "Photo : {{cdp_photo}}"))),
        ),
    )
    rattacher_balise(db, type_document, "cdp_photo", "contacts.chef_projet.photo")

    reponse = client.post(
        "/api/v1/generation", headers=entetes_manage, json=_corps(etude_contacts, type_document)
    )

    assert reponse.status_code == 409, reponse.text
    (manquante,) = erreur(reponse)["details"]["donnees_manquantes"]
    assert "texte alternatif" in manquante["message"]
    assert drive_simule.parametres("copy") == []


def test_gen19_un_template_sans_photo_ne_la_demande_pas(
    client,
    entetes_manage,
    etude_contacts,
    db: Session,
    type_reference,
    drive_simule,
    membres_annuaire,  # noqa: F811
    docs_slides_simule,
    respx_router,
):
    """La balise de photo rattachée au type, absente du template : ni `has_photo` lu, ni scope
    `directory.photo` exigé."""
    membres_annuaire()
    type_document = type_reference(
        "PC",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle PC",
            racine=RACINE_DRIVE,
            mime_type=MIME_PRESENTATION,
            structure=presentation(diapositive("d", forme("f", "{{cdp_nom}}"))),
        ),
    )
    rattacher_balise(db, type_document, "cdp_nom", "contacts.chef_projet.nom_complet")
    rattacher_balise(db, type_document, "cdp_photo", "contacts.chef_projet.photo")

    reponse = client.post(
        "/api/v1/generation", headers=entetes_manage, json=_corps(etude_contacts, type_document)
    )

    assert reponse.status_code == 201, reponse.text
    assert appels(respx_router, "GET", f"/api/ext/v1/directory/members/{MEMBRE}") == 0

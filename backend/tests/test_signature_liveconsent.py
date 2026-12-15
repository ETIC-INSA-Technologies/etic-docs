"""Fournisseur de signature LiveConsent — `INTEGRATIONS.md` §4 (Lot 3, INT-06).

L'API est simulée par `respx` sur les requêtes et réponses de sa documentation : authentification
par clé secrète, création, statuts du dossier et des destinataires, abandon, prolongation,
archives de documents et de certificats. Les constats sur le service réel restent à faire
(`INTEGRATIONS.md` §7).
"""

from __future__ import annotations

import base64
import io
import json
import logging
import zipfile
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx

from app.core.config import get_settings
from app.integrations import base as integrations_base
from app.integrations.base import SERVICE_SIGNATURE, IntegrationError
from app.integrations.signature import liveconsent
from app.integrations.signature.base import (
    DemandeSignature,
    EmplacementSignature,
    FournisseurSignature,
    SignataireSignature,
    StatutSignataire,
    StatutSignature,
)
from app.integrations.signature.liveconsent import FournisseurSignatureLiveConsent

BASE = "https://api.liveconsent.test/LCSWS"
JETON = "e73df0cc-bc5e-48d4-82f0-6adc74ad105a"
CLE_DEV = "cle-developpeur-test"
CLE_SECRETE = "cle-secrete-test"
PDF = b"%PDF-1.7 convention signee"

PRESIDENT = SignataireSignature(
    nom_complet="Alice Martin",
    email="presidence@exemple.test",
    role="president",
    ordre=1,
    emplacements=(EmplacementSignature(page=3, x=100.4, y=150.6),),
    prenom="Alice",
    nom="Martin",
)
SIGNATAIRE = SignataireSignature(
    nom_complet="Clara Dupont de Nemours",
    email="clara@exemple.test",
    role="signataire",
    ordre=2,
    emplacements=(EmplacementSignature(page=3, x=400, y=150),),
)


@pytest.fixture
def fournisseur() -> FournisseurSignatureLiveConsent:
    return FournisseurSignatureLiveConsent(
        base_url=BASE, username="api@etic.test", developer_key=CLE_DEV, secret_key=CLE_SECRETE
    )


@pytest.fixture
def rejeu(monkeypatch: pytest.MonkeyPatch) -> None:
    """Deux nouvelles tentatives permises, sans backoff : un test ne dort pas."""
    monkeypatch.setenv("EXTERNAL_MAX_RETRIES", "2")
    get_settings.cache_clear()
    monkeypatch.setattr(integrations_base, "_ATTENTE_BASE", lambda _etat: 0.0)


@pytest.fixture
def horloge(monkeypatch: pytest.MonkeyPatch) -> list[datetime]:
    """Horloge du module, avançable par le test (`horloge[0] += …`)."""
    instant = [datetime(2026, 10, 29, 10, 0, tzinfo=UTC)]
    monkeypatch.setattr(liveconsent, "maintenant", lambda: instant[0])
    return instant


@pytest.fixture
def auth(respx_router: respx.MockRouter, horloge: list[datetime]) -> respx.Route:
    """Authentification : un jeton valable une heure à partir de l'horloge du test."""

    def _repondre(_requete: httpx.Request) -> httpx.Response:
        expire = (horloge[0] + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        rang = auth.call_count + 1
        return httpx.Response(
            200,
            json={
                "username": "api@etic.test",
                "authorization_token": f"{JETON}-{rang}",
                "expires_at": expire,
            },
        )

    auth = respx_router.post(f"{BASE}/account/auth/api-secret-key").mock(side_effect=_repondre)
    return auth


def _demande(**kw) -> DemandeSignature:
    valeurs = {
        "document_id": "42",
        "nom_document": "CE 0421 - Convention: étude",
        "contenu": io.BytesIO(PDF),
        "signataires": (SIGNATAIRE, PRESIDENT),
        "url_retour": "https://docs.etic-insa.com/api/v1/signature/retour/jeton-de-rappel",
        "reference": "dossier-7",
    }
    valeurs.update(kw)
    return DemandeSignature(**valeurs)


def _archive(*fichiers: tuple[str, bytes]) -> str:
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w") as zip_:
        for nom, contenu in fichiers:
            zip_.writestr(nom, contenu)
    return base64.b64encode(tampon.getvalue()).decode("ascii")


# --- Contrat ------------------------------------------------------------------------------


def test_liveconsent_satisfait_le_protocole(fournisseur) -> None:
    assert isinstance(fournisseur, FournisseurSignature)
    assert fournisseur.nom == "liveconsent"


# --- Envoi --------------------------------------------------------------------------------


async def test_envoi_cree_la_demande_dans_l_ordre(fournisseur, auth, respx_router) -> None:
    """`createrequest` : ordre, rôle pour identifiant, code par e-mail, PDF en base64,
    emplacements en coordonnées PDF, rappel et référence du dossier."""
    creation = respx_router.post(f"{BASE}/createrequest").mock(
        return_value=httpx.Response(201, json={"request_id": "05AXCR"})
    )

    dossier = await fournisseur.envoyer(_demande())

    requete = creation.calls.last.request
    assert requete.headers["developer_key"] == CLE_DEV
    assert requete.headers["authorization_token"] == f"{JETON}-1"
    corps = json.loads(requete.content)
    assert corps["request"] == {
        "request_name": "CE 0421 - Convention: étude",
        "signatures_order": True,
        "request_custom": "42",
        "unique_submit_id": "dossier-7",
        "request_callback_url": (
            "https://docs.etic-insa.com/api/v1/signature/retour/jeton-de-rappel"
        ),
    }
    assert corps["documents"] == [
        {
            "document_type": "base64",
            "document_content": base64.b64encode(PDF).decode("ascii"),
            "document_filename": "CE 0421 - Convention  étude.pdf",
        }
    ]
    assert corps["recipients"] == [
        {
            "firstname": "Alice",
            "lastname": "Martin",
            "email": "presidence@exemple.test",
            "code_delivery": "email",
            "recipient_unique_id": "president",
            "order": 1,
        },
        {
            "firstname": "Clara",
            "lastname": "Dupont de Nemours",
            "email": "clara@exemple.test",
            "code_delivery": "email",
            "recipient_unique_id": "signataire",
            "order": 2,
        },
    ]
    assert corps["signatures"] == [
        {
            "signature_recipient": "presidence@exemple.test",
            "recipient_unique_id": "president",
            "signature_document": "CE 0421 - Convention  étude.pdf",
            "signature_page_number": 3,
            "signature_position": "100,151",
            "coordinates_type": "pdf",
        },
        {
            "signature_recipient": "clara@exemple.test",
            "recipient_unique_id": "signataire",
            "signature_document": "CE 0421 - Convention  étude.pdf",
            "signature_page_number": 3,
            "signature_position": "400,150",
            "coordinates_type": "pdf",
        },
    ]

    assert dossier.dossier_id == "05AXCR"
    assert dossier.statut is StatutSignature.ENVOYE
    assert dossier.document_id == "42"
    assert [(s.ordre, s.role, s.statut) for s in dossier.signataires] == [
        (1, "president", StatutSignataire.ENVOYE),
        (2, "signataire", StatutSignataire.EN_ATTENTE),
    ]


async def test_envoi_jamais_rejoue(fournisseur, auth, respx_router, rejeu) -> None:
    """Une création est facturée : un `503` n'est pas rejoué."""
    creation = respx_router.post(f"{BASE}/createrequest").mock(return_value=httpx.Response(503))

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.envoyer(_demande())

    assert creation.call_count == 1
    assert capture.value.service == SERVICE_SIGNATURE


async def test_envoi_412_credits_insuffisants(fournisseur, auth, respx_router) -> None:
    """Refus dont LiveConsent dit qu'il manque de crédits : code et message explicites."""
    respx_router.post(f"{BASE}/createrequest").mock(
        return_value=httpx.Response(412, json={"return_code": 2, "description": "No credits"})
    )

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.envoyer(_demande())

    assert capture.value.code == "credits_insuffisants"
    assert capture.value.status == 412
    assert "Crédits" in capture.value.message
    assert capture.value.motif == "No credits"
    assert capture.value.details["code_service"] == 2


@pytest.mark.parametrize(
    ("reponse", "motif"),
    [
        pytest.param(
            httpx.Response(
                412,
                json={"return_code": 5, "description": "Invalid email jean+sig@exemple.fr"},
            ),
            "Invalid email jean+sig@exemple.fr",
            id="412_autre_motif",
        ),
        pytest.param(
            httpx.Response(412, json={"return_code": 3, "description": "Draft limit reached"}),
            "Draft limit reached",
            id="412_limite_brouillons",
        ),
        pytest.param(
            # Le mot « credits » ne vaut pas le code : seul `return_code` 2 dit les crédits.
            httpx.Response(412, json={"description": "Not enough credits"}),
            "Not enough credits",
            id="412_mot_credits_sans_code",
        ),
        pytest.param(
            httpx.Response(400, json={"message": "  signature_page_number\n out of range "}),
            "signature_page_number out of range",
            id="400_message",
        ),
        pytest.param(
            httpx.Response(412, json={"errors": [{"message": "a"}, {"detail": "b"}]}),
            "a ; b",
            id="liste",
        ),
        pytest.param(httpx.Response(412), None, id="sans_corps"),
    ],
)
async def test_envoi_refuse_jamais_lu_comme_credits(
    fournisseur, auth, respx_router, reponse, motif
) -> None:
    """Un refus à la création n'est un manque de crédits que si LiveConsent le dit : sinon son
    motif, tel qu'il l'écrit, ou l'aveu qu'il n'en donne pas."""
    respx_router.post(f"{BASE}/createrequest").mock(return_value=reponse)

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.envoyer(_demande())

    assert capture.value.code == "demande_refusee"
    assert capture.value.status == reponse.status_code
    assert capture.value.motif == motif
    assert "Crédits" not in capture.value.message
    assert (motif or "sans en donner le motif") in capture.value.message
    code = reponse.json().get("return_code") if reponse.content else None
    assert capture.value.details.get("code_service") == code


async def test_403_d_authentification_cite_le_motif(fournisseur, respx_router) -> None:
    """Un `403` à l'authentification n'est pas présumé venir de l'IP : le motif de LiveConsent
    est cité, l'IP n'est qu'une cause possible."""
    respx_router.post(f"{BASE}/account/auth/api-secret-key").mock(
        return_value=httpx.Response(403, json={"description": "Account suspended"})
    )

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.envoyer(_demande())

    assert capture.value.code == "acces_refuse"
    assert capture.value.motif == "Account suspended"
    assert "« Account suspended »" in capture.value.message
    assert "adresse IP du serveur non autorisée" in capture.value.message
    assert "identifiants" not in capture.value.message


@pytest.mark.parametrize(
    ("remplacements", "motif"),
    [
        pytest.param({"signataires": ()}, "au moins un signataire", id="sans_signataire"),
        pytest.param({"signataires": (PRESIDENT, PRESIDENT)}, "même rôle", id="role_en_double"),
        pytest.param({"mime_type": "application/msword"}, "PDF", id="pas_un_pdf"),
        pytest.param({"url_retour": "http://docs.test/retour"}, "HTTPS", id="rappel_en_clair"),
        pytest.param(
            {"url_retour": "https://docs.test/" + "x" * 240}, "HTTPS", id="rappel_trop_long"
        ),
    ],
)
async def test_envoi_invalide_refuse_sans_appel(
    fournisseur, auth, respx_router, remplacements, motif
) -> None:
    creation = respx_router.post(f"{BASE}/createrequest")

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.envoyer(_demande(**remplacements))

    assert capture.value.code == "invalid_request"
    assert motif in capture.value.message
    assert creation.call_count == 0
    assert auth.call_count == 0


# --- Jeton --------------------------------------------------------------------------------


async def test_jeton_reutilise_puis_renouvele_avant_expiration(
    fournisseur, auth, respx_router, horloge
) -> None:
    """Un jeton par heure, pas un par appel ; renouvelé à moins de 4 minutes de l'échéance."""
    statut = respx_router.get(f"{BASE}/request/status").mock(
        return_value=httpx.Response(
            200, json={"request_status": 4, "request_status_info": "REQUEST_LIVE"}
        )
    )
    respx_router.get(f"{BASE}/request/recipientsstatus").mock(
        return_value=httpx.Response(200, json={"recipients_status": []})
    )

    await fournisseur.statut("05AXCR")
    horloge[0] += timedelta(minutes=50)
    await fournisseur.statut("05AXCR")
    assert auth.call_count == 1
    assert statut.calls.last.request.headers["authorization_token"] == f"{JETON}-1"

    horloge[0] += timedelta(minutes=7)  # 3 minutes avant l'échéance
    await fournisseur.statut("05AXCR")

    assert auth.call_count == 2
    assert statut.calls.last.request.headers["authorization_token"] == f"{JETON}-2"
    corps = json.loads(auth.calls.last.request.content)
    assert corps == {
        "username": "api@etic.test",
        "developer_key": CLE_DEV,
        "secret_key": CLE_SECRETE,
    }


async def test_jeton_partage_entre_instances(auth, respx_router) -> None:
    """Le jeton vit au niveau du module : une instance par action ne réauthentifie pas."""
    respx_router.post(f"{BASE}/request/addextratime").mock(
        return_value=httpx.Response(201, json={"request_status": 4})
    )
    _etat_relu(respx_router, 4)
    for _ in range(2):
        await FournisseurSignatureLiveConsent(
            base_url=BASE,
            username="api@etic.test",
            developer_key=CLE_DEV,
            secret_key=CLE_SECRETE,
        ).relancer("05AXCR")

    assert auth.call_count == 1


@pytest.fixture
def refus_signales(monkeypatch: pytest.MonkeyPatch) -> list[IntegrationError]:
    """INT-13 : les refus d'accès signalés aux observateurs de `integrations.base`."""
    signales: list[IntegrationError] = []
    monkeypatch.setattr(integrations_base, "_observateurs_acces_refuse", [signales.append])
    return signales


async def test_401_renouvelle_le_jeton_et_rejoue_une_fois(
    fournisseur, auth, respx_router, refus_signales
) -> None:
    """Un jeton révoqué côté serveur : renouvelé, et l'appel — même une création — rejoué une
    fois, un `401` n'ayant rien consommé. Guéri, ce refus n'est pas signalé."""
    creation = respx_router.post(f"{BASE}/createrequest").mock(
        side_effect=[
            httpx.Response(401, json={"description": "Unauthorized"}),
            httpx.Response(201, json={"request_id": "05AXCR"}),
        ]
    )

    dossier = await fournisseur.envoyer(_demande())

    assert dossier.dossier_id == "05AXCR"
    assert auth.call_count == 2
    assert creation.calls[1].request.headers["authorization_token"] == f"{JETON}-2"
    assert refus_signales == []


async def test_401_persistant_remonte(fournisseur, auth, respx_router, refus_signales) -> None:
    respx_router.get(f"{BASE}/request/status").mock(return_value=httpx.Response(401))

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.statut("05AXCR")

    assert capture.value.status == 401
    assert auth.call_count == 2
    # Signalé une fois, après le renouvellement qui n'y a rien changé (INT-13).
    assert [erreur.status for erreur in refus_signales] == [401]


async def test_authentification_refusee_pour_l_ip(fournisseur, respx_router) -> None:
    respx_router.post(f"{BASE}/account/auth/api-secret-key").mock(
        return_value=httpx.Response(403, json={"description": "Access denied: IP not allowed"})
    )

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.statut("05AXCR")

    assert capture.value.code == "acces_refuse"
    assert "IP" in capture.value.message


async def test_identifiants_absents_sans_appel(respx_router) -> None:
    fournisseur = FournisseurSignatureLiveConsent(
        base_url=BASE, username="", developer_key="", secret_key=""
    )

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.statut("05AXCR")

    assert capture.value.code == "configuration_absente"
    assert respx_router.calls.call_count == 0


# --- Statut -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("code", "attendu"),
    [
        (2, StatutSignature.BROUILLON),
        (3, StatutSignature.SIGNE),
        (4, StatutSignature.ENVOYE),
        (5, StatutSignature.ANNULE),
        (6, StatutSignature.REFUSE),
        (7, StatutSignature.EXPIRE),
    ],
)
async def test_correspondance_des_statuts_du_dossier(
    fournisseur, auth, respx_router, code, attendu
) -> None:
    respx_router.get(f"{BASE}/request/status").mock(
        return_value=httpx.Response(
            200, json={"request_status": code, "request_status_date": "2026-10-28T15:27:08Z"}
        )
    )
    respx_router.get(f"{BASE}/request/recipientsstatus").mock(
        return_value=httpx.Response(200, json={"recipients_status": []})
    )

    dossier = await fournisseur.statut("05AXCR")

    assert dossier.statut is attendu
    assert dossier.horodatage == datetime(2026, 10, 28, 15, 27, 8, tzinfo=UTC)


async def test_suivi_par_signataire_sans_email(fournisseur, auth, respx_router) -> None:
    """Statuts 1 à 5 des destinataires ; l'identifiant est passé en en-tête ; le suivi ne
    garde ni e-mail ni téléphone (MET-18)."""
    statut = respx_router.get(f"{BASE}/request/status").mock(
        return_value=httpx.Response(200, json={"request_status": 4})
    )
    respx_router.get(f"{BASE}/request/recipientsstatus").mock(
        return_value=httpx.Response(
            200,
            json={
                "recipients_status": [
                    {
                        "email": "presidence@exemple.test",
                        "recipient_unique_id": "president",
                        "recipient_status": 4,
                        "recipient_status_date": "2026-10-28T09:00:00Z",
                    },
                    {
                        "email": "clara@exemple.test",
                        "recipient_unique_id": "signataire",
                        "recipient_status": 3,
                        "recipient_status_date": "2026-10-28T10:00:00Z",
                    },
                ]
            },
        )
    )

    dossier = await fournisseur.statut("05AXCR")

    assert statut.calls.last.request.headers["request_id"] == "05AXCR"
    assert [(s.ordre, s.role, s.statut) for s in dossier.signataires] == [
        (1, "president", StatutSignataire.SIGNE),
        (2, "signataire", StatutSignataire.OUVERT),
    ]
    assert "exemple.test" not in repr(dossier)


@pytest.mark.parametrize(
    ("code", "attendu"),
    [
        (1, StatutSignataire.EN_ATTENTE),
        (2, StatutSignataire.ENVOYE),
        (3, StatutSignataire.OUVERT),
        (4, StatutSignataire.SIGNE),
        (5, StatutSignataire.REFUSE),
    ],
)
async def test_correspondance_des_statuts_des_signataires(
    fournisseur, auth, respx_router, code, attendu
) -> None:
    respx_router.get(f"{BASE}/request/status").mock(
        return_value=httpx.Response(200, json={"request_status": 4})
    )
    respx_router.get(f"{BASE}/request/recipientsstatus").mock(
        return_value=httpx.Response(
            200,
            json={"recipients_status": [{"recipient_unique_id": "x", "recipient_status": code}]},
        )
    )

    dossier = await fournisseur.statut("05AXCR")

    assert dossier.signataires[0].statut is attendu


async def test_un_identifiant_de_destinataire_inconnu_ne_devient_pas_un_role(
    fournisseur, auth, respx_router
) -> None:
    """Le rôle n'est jamais inventé : absent ou hors des rôles métier, il est `None`, et le
    domaine écarte le signataire du suivi (`suivi.normaliser`)."""
    respx_router.get(f"{BASE}/request/status").mock(
        return_value=httpx.Response(200, json={"request_status": 4})
    )
    respx_router.get(f"{BASE}/request/recipientsstatus").mock(
        return_value=httpx.Response(
            200,
            json={
                "recipients_status": [
                    {"recipient_status": 4},
                    {"recipient_unique_id": "clara@exemple.test", "recipient_status": 2},
                    {"recipient_unique_id": "intervenant", "recipient_status": 1},
                ]
            },
        )
    )

    dossier = await fournisseur.statut("05AXCR")

    assert [(s.ordre, s.role) for s in dossier.signataires] == [
        (1, None),
        (2, None),
        (3, "intervenant"),
    ]


async def test_statut_inconnu_est_une_reponse_invalide(fournisseur, auth, respx_router) -> None:
    respx_router.get(f"{BASE}/request/status").mock(
        return_value=httpx.Response(200, json={"request_status": 9})
    )
    respx_router.get(f"{BASE}/request/recipientsstatus").mock(
        return_value=httpx.Response(200, json={"recipients_status": []})
    )

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.statut("05AXCR")

    assert capture.value.code == "invalid_response"


async def test_statut_rejoue_une_lecture_en_echec(fournisseur, auth, respx_router, rejeu) -> None:
    """Une lecture est rejouée sur `503`, contrairement à une écriture."""
    statut = respx_router.get(f"{BASE}/request/status").mock(
        side_effect=[httpx.Response(503), httpx.Response(200, json={"request_status": 3})]
    )
    respx_router.get(f"{BASE}/request/recipientsstatus").mock(
        return_value=httpx.Response(200, json={"recipients_status": []})
    )

    dossier = await fournisseur.statut("05AXCR")

    assert dossier.statut is StatutSignature.SIGNE
    assert statut.call_count == 2


# --- Annulation, relance ------------------------------------------------------------------


def _etat_relu(respx_router: respx.MockRouter, request_status: int) -> respx.Route:
    """`statut()` répond : le dossier à `request_status`, un signataire signé."""
    respx_router.get(f"{BASE}/request/recipientsstatus").mock(
        return_value=httpx.Response(
            200,
            json={
                "recipients_status": [{"recipient_unique_id": "president", "recipient_status": 4}]
            },
        )
    )
    return respx_router.get(f"{BASE}/request/status").mock(
        return_value=httpx.Response(
            200,
            json={"request_status": request_status, "request_status_date": "2026-10-29T10:00:00Z"},
        )
    )


@pytest.mark.parametrize("reponse", [{"request_status": 5}, {}, None])
async def test_annulation(fournisseur, auth, respx_router, reponse) -> None:
    """Un succès HTTP vaut abandon ; l'état rendu est relu par `statut()`, que la réponse porte
    ou non `request_status` (ou pas de corps du tout)."""
    abandon = respx_router.post(f"{BASE}/request/abandon").mock(
        return_value=httpx.Response(201, json=reponse)
        if reponse is not None
        else httpx.Response(204)
    )
    relu = _etat_relu(respx_router, 5)

    dossier = await fournisseur.annuler("05AXCR", motif="devis revu en interne")

    assert dossier.statut is StatutSignature.ANNULE
    assert [s.role for s in dossier.signataires] == ["president"]
    assert relu.call_count == 1
    corps = json.loads(abandon.calls.last.request.content)
    assert corps == {"request_id": "05AXCR", "send_notification": True}


@pytest.mark.parametrize(
    ("reponse", "expire_le"),
    [
        (
            {"request_status": 4, "expire_date": "2026-11-28T10:00:00Z"},
            datetime(2026, 11, 28, 10, tzinfo=UTC),
        ),
        ({"expire_date": "2026-11-28T10:00:00Z"}, datetime(2026, 11, 28, 10, tzinfo=UTC)),
        ({}, None),
    ],
)
async def test_relance(fournisseur, auth, respx_router, reponse, expire_le) -> None:
    """Un succès HTTP vaut prolongation ; l'échéance, champ neutre `expire_le`, est lue dans la
    réponse si elle y est ; l'état est relu par `statut()`."""
    prolongation = respx_router.post(f"{BASE}/request/addextratime").mock(
        return_value=httpx.Response(201, json=reponse)
    )
    _etat_relu(respx_router, 4)

    dossier = await fournisseur.relancer("05AXCR")

    assert dossier.statut is StatutSignature.ENVOYE
    assert dossier.expire_le == expire_le
    assert "expire_le" not in dossier.details
    corps = json.loads(prolongation.calls.last.request.content)
    assert corps == {"request_id": "05AXCR", "send_notification": True}


async def test_annulation_reussie_relecture_en_echec(
    fournisseur, auth, respx_router, rejeu
) -> None:
    """L'abandon a eu lieu : une relecture en échec ne le change pas en erreur."""
    respx_router.post(f"{BASE}/request/abandon").mock(return_value=httpx.Response(201, json={}))
    respx_router.get(f"{BASE}/request/status").mock(return_value=httpx.Response(503))
    respx_router.get(f"{BASE}/request/recipientsstatus").mock(return_value=httpx.Response(503))

    dossier = await fournisseur.annuler("05AXCR")

    assert dossier.statut is StatutSignature.ANNULE
    assert dossier.signataires == ()


# --- Recherche par référence ----------------------------------------------------------------


async def test_retrouver_par_la_reference(fournisseur, auth, respx_router) -> None:
    """`GET /request/status` par `unique_submit_id` donne le `request_id`, puis l'état est lu."""

    def _repondre(requete: httpx.Request) -> httpx.Response:
        if requete.headers.get("request_id_type") == "unique_submit_id":
            assert requete.headers["request_id"] == "dossier-7"
            return httpx.Response(200, json={"request_id": "05AXCR", "request_status": 4})
        assert requete.headers["request_id"] == "05AXCR"
        return httpx.Response(200, json={"request_status": 4})

    respx_router.get(f"{BASE}/request/status").mock(side_effect=_repondre)
    respx_router.get(f"{BASE}/request/recipientsstatus").mock(
        return_value=httpx.Response(200, json={"recipients_status": []})
    )

    dossier = await fournisseur.retrouver("dossier-7")

    assert dossier is not None
    assert dossier.dossier_id == "05AXCR"
    assert dossier.statut is StatutSignature.ENVOYE


@pytest.mark.parametrize("statut", [400, 404])
async def test_retrouver_une_reference_absente(fournisseur, auth, respx_router, statut) -> None:
    """Le `return_code` dit l'absence, quel que soit le statut HTTP qui le porte."""
    respx_router.get(f"{BASE}/request/status").mock(
        return_value=httpx.Response(
            statut, json={"return_code": 21, "description": "Error: request_id not exist"}
        )
    )

    assert await fournisseur.retrouver("dossier-7") is None


@pytest.mark.parametrize(
    "reponse",
    [
        httpx.Response(503),
        httpx.Response(200, json={"request_status": 4}),
        # Un `404` ne dit pas l'absence : ni seul, ni d'un proxy, ni avec un autre code.
        httpx.Response(404),
        httpx.Response(404, text="<html>Not Found</html>"),
        httpx.Response(404, json={"description": "request_id not exist"}),
        httpx.Response(400, json={"return_code": 20, "description": "not valid format"}),
    ],
)
async def test_retrouver_en_echec_ne_presume_pas_l_absence(
    fournisseur, auth, respx_router, reponse
) -> None:
    respx_router.get(f"{BASE}/request/status").mock(return_value=reponse)

    with pytest.raises(IntegrationError):
        await fournisseur.retrouver("dossier-7")


@pytest.mark.parametrize(
    ("operation", "chemin"), [("annuler", "abandon"), ("relancer", "addextratime")]
)
async def test_412_sur_un_dossier_termine(fournisseur, auth, respx_router, operation, chemin):
    route = respx_router.post(f"{BASE}/request/{chemin}").mock(
        return_value=httpx.Response(
            412, json={"return_code": 130, "description": "Invalid request status"}
        )
    )

    with pytest.raises(IntegrationError) as capture:
        await getattr(fournisseur, operation)("05AXCR")

    assert capture.value.code == "statut_incompatible"
    assert capture.value.motif == "Invalid request status"
    assert capture.value.details["code_service"] == 130
    assert "(HTTP 412, code LiveConsent 130) : « Invalid request status »" in (
        capture.value.message
    )
    assert route.call_count == 1


# --- Téléchargements ----------------------------------------------------------------------


async def test_telechargement_du_pdf_signe(fournisseur, auth, respx_router) -> None:
    documents = respx_router.get(f"{BASE}/request/documents").mock(
        return_value=httpx.Response(
            200,
            json={
                "archive_content": _archive(("CE 0421.pdf", PDF)),
                "archive_filename": "05AXCR-20261029T100000Z-001.zip",
                "archive_checksum": "ignoree",
            },
        )
    )
    destination = io.BytesIO()

    octets = await fournisseur.telecharger_signe("05AXCR", destination)

    assert octets == len(PDF)
    assert destination.getvalue() == PDF
    entetes = documents.calls.last.request.headers
    assert entetes["request_id"] == "05AXCR"
    assert entetes["download_type"] == "base64"


async def test_telechargement_du_certificat(fournisseur, auth, respx_router) -> None:
    certificats = respx_router.get(f"{BASE}/request/certificates").mock(
        return_value=httpx.Response(
            200, json={"archive_content": _archive(("certificat.pdf", b"%PDF certificat"))}
        )
    )
    destination = io.BytesIO()

    await fournisseur.telecharger_certificat("05AXCR", destination)

    assert destination.getvalue() == b"%PDF certificat"
    assert certificats.calls.last.request.headers["language"] == "fr"


@pytest.mark.parametrize(
    "archive",
    [
        pytest.param("pas du base64 !", id="base64_invalide"),
        pytest.param(base64.b64encode(b"pas un zip").decode(), id="zip_invalide"),
        pytest.param(_archive(("lisez-moi.txt", b"x")), id="aucun_pdf"),
        pytest.param(_archive(("a.pdf", PDF), ("b.pdf", PDF)), id="deux_pdf"),
    ],
)
async def test_archive_inattendue(fournisseur, auth, respx_router, archive) -> None:
    respx_router.get(f"{BASE}/request/documents").mock(
        return_value=httpx.Response(200, json={"archive_content": archive})
    )

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.telecharger_signe("05AXCR", io.BytesIO())

    assert capture.value.code == "invalid_response"


async def test_pdf_trop_volumineux(fournisseur, auth, respx_router, monkeypatch) -> None:
    monkeypatch.setattr(liveconsent, "TAILLE_MAX_PDF", 4)
    respx_router.get(f"{BASE}/request/documents").mock(
        return_value=httpx.Response(200, json={"archive_content": _archive(("a.pdf", PDF))})
    )

    with pytest.raises(IntegrationError, match="volumineux"):
        await fournisseur.telecharger_signe("05AXCR", io.BytesIO())


# --- Journalisation -----------------------------------------------------------------------


async def test_rien_de_sensible_dans_les_journaux(fournisseur, auth, respx_router, caplog) -> None:
    """Ni jeton, ni clé, ni e-mail, ni PDF dans les journaux, même sur une erreur (NFR-08) : du
    corps d'erreur, seul le motif du service."""
    respx_router.post(f"{BASE}/createrequest").mock(
        return_value=httpx.Response(
            400, json={"return_code": 1, "description": "Invalid recipient clara@x.fr"}
        )
    )

    with caplog.at_level(logging.DEBUG), pytest.raises(IntegrationError):
        await fournisseur.envoyer(_demande())

    journal = "\n".join(
        f"{enregistrement.getMessage()} {enregistrement.__dict__}"
        for enregistrement in caplog.records
    )
    for sensible in (JETON, CLE_DEV, CLE_SECRETE, "exemple.test", "JVBERi"):
        assert sensible not in journal
    assert "Invalid recipient clara@x.fr" in journal

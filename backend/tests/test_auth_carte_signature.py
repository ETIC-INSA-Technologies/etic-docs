"""Requêtes signées de la carte HubSpot — AUTH-03, NFR-01.

La vérification de signature n'a **aucun mode de contournement** : elle a lieu avant tout
traitement métier, et `AUTH_MODE=mock` ne la désactive pas. Les tests le prouvent en visant
une route dont le traitement métier a une réponse *distincte* de 401 (un stub à 501, un
contexte à 200) : si la réponse était celle du métier, c'est que la garde aurait été franchie.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

import pytest
from sqlalchemy.orm import Session

from app.auth.hubspot_signature import (
    EN_TETE_HORODATAGE,
    EN_TETE_SIGNATURE_V3,
    TOLERANCE_SECONDES,
    verifier_signature_v3,
)
from app.core.constants import PERMISSION_READ
from app.core.errors import AppError
from app.models import LiaisonCompte
from tests import BASE_TEST, PORTAIL_HUBSPOT, SECRET_HUBSPOT, SECRET_HUBSPOT_ETRANGER
from tests.aides import chemin_avec_params, erreur, evenements_audit, signer_v3
from tests.conftest import CHEMIN_CARTE_CONTEXTE, CHEMIN_CARTE_RESYNC

# --- Signature valide : le traitement normal a lieu ---------------------------------------


def test_auth03_signature_valide_traitement_normal(
    requete_carte, transaction_hubspot, droits_carte, make_liaison, make_etude
) -> None:
    """AUTH-03 : signature valide → la requête est servie normalement.

    Chemin complet et sans raccourci : signature vérifiée, liaison résolue, puis droits lus
    auprès d'ETIC Members (`/authz/permissions`) — c'est bien `eticdocs.read` qui ouvre la
    lecture, pas la seule validité de la signature.
    """
    transaction_hubspot()
    droits_carte("M-1", permissions=(PERMISSION_READ,))
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    reponse = requete_carte(CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["etude"]["numero"] == "0421"


def test_auth03_signature_couvre_la_query_string(
    client, entetes_carte, make_liaison, make_etude
) -> None:
    """AUTH-03 : rejouer une signature sur une autre query string échoue."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    premiere = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    seconde = make_etude(numero="0422", hubspot_deal_id="DEAL-0422")

    signe = chemin_avec_params(
        CHEMIN_CARTE_CONTEXTE,
        hubspot_deal_id=premiere.hubspot_deal_id,
        userId="HS-1",
        portalId=PORTAIL_HUBSPOT,
    )
    detourne = chemin_avec_params(
        CHEMIN_CARTE_CONTEXTE,
        hubspot_deal_id=seconde.hubspot_deal_id,
        userId="HS-1",
        portalId=PORTAIL_HUBSPOT,
    )

    reponse = client.get(detourne, headers=entetes_carte(signe))

    assert reponse.status_code == 401
    assert erreur(reponse)["details"]["raison"] == "signature_invalide"


def test_auth03_signature_couvre_le_corps(client, entetes_carte, make_liaison, make_etude) -> None:
    """AUTH-03 : altérer le corps après signature invalide la requête."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    chemin = chemin_avec_params(CHEMIN_CARTE_RESYNC, userId="HS-1", portalId=PORTAIL_HUBSPOT)
    signe = json.dumps({"hubspot_deal_id": etude.hubspot_deal_id}).encode()
    altere = json.dumps({"hubspot_deal_id": "DEAL-AUTRE"}).encode()

    reponse = client.post(
        chemin,
        content=altere,
        headers={
            **entetes_carte(chemin, methode="POST", corps=signe),
            "Content-Type": "application/json",
        },
    )

    assert reponse.status_code == 401
    assert erreur(reponse)["details"]["raison"] == "signature_invalide"


# --- Signature refusée : 401, et rien d'autre ---------------------------------------------


def _entetes_alterees(entetes: dict[str, str]) -> dict[str, str]:
    signature = entetes[EN_TETE_SIGNATURE_V3]
    premier = "B" if signature[0] != "B" else "C"
    return {**entetes, EN_TETE_SIGNATURE_V3: premier + signature[1:]}


@pytest.mark.parametrize(
    "cas",
    ["absente", "alteree", "mauvais_secret", "horodatage_perime", "horodatage_futur"],
)
def test_auth03_signature_refusee_donne_401(
    client, entetes_carte, make_liaison, make_etude, cas: str
) -> None:
    """AUTH-03 : absente, altérée, calculée avec un autre secret, ou périmée → 401."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    chemin = chemin_avec_params(
        CHEMIN_CARTE_CONTEXTE,
        hubspot_deal_id=etude.hubspot_deal_id,
        userId="HS-1",
        portalId=PORTAIL_HUBSPOT,
    )
    maintenant_ms = int(time.time() * 1000)

    entetes: dict[str, str] = {
        "absente": {},
        "alteree": _entetes_alterees(entetes_carte(chemin)),
        "mauvais_secret": entetes_carte(chemin, secret=SECRET_HUBSPOT_ETRANGER),
        "horodatage_perime": entetes_carte(
            chemin, horodatage_ms=maintenant_ms - (TOLERANCE_SECONDES + 60) * 1000
        ),
        "horodatage_futur": entetes_carte(
            chemin, horodatage_ms=maintenant_ms + (TOLERANCE_SECONDES + 60) * 1000
        ),
    }[cas]

    reponse = client.get(chemin, headers=entetes)

    assert reponse.status_code == 401, f"{cas} : {reponse.text}"
    assert erreur(reponse)["code"] == "unauthenticated"


def test_auth03_401_avant_tout_traitement_metier(
    client,
    requete_carte,
    entetes_carte,
    entetes_manage,
    make_liaison,
    make_etude,
    sources_externes,
    db,
) -> None:
    """AUTH-03/NFR-01 : la signature est vérifiée **avant** le métier.

    Avec une signature valide, cette route resynchronise et journalise ; avec une signature
    périmée elle doit répondre `401` et ne laisser **aucune trace** — c'est cette asymétrie
    qui prouve que la vérification précède le travail.
    """
    sources_externes()
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    corps = json.dumps({"hubspot_deal_id": etude.hubspot_deal_id}).encode()

    valide = requete_carte(CHEMIN_CARTE_RESYNC, corps=corps, entetes_droits=entetes_manage)
    # Même requête, signée une heure plus tôt : seul l'horodatage diffère.
    chemin = chemin_avec_params(CHEMIN_CARTE_RESYNC, userId="HS-1", portalId=PORTAIL_HUBSPOT)
    perime = client.post(
        chemin,
        content=corps,
        headers={
            **entetes_carte(
                chemin,
                methode="POST",
                corps=corps,
                horodatage_ms=int(time.time() * 1000) - 3_600_000,
            ),
            **entetes_manage,
            "Content-Type": "application/json",
        },
    )

    assert valide.status_code == 200, valide.text
    assert perime.status_code == 401, perime.text
    assert erreur(perime)["details"]["raison"] == "horodatage_hors_tolerance"
    # Exactement une trace : celle de la requête signée valablement, aucune pour l'autre.
    assert [entree.action for entree in evenements_audit(db)] == ["json.resynchronisation"]


def test_nfr01_mode_mock_ne_desactive_pas_la_signature(
    client, entetes_manage, make_liaison, make_etude
) -> None:
    """NFR-01 : `AUTH_MODE=mock` est actif — et la carte exige quand même sa signature."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    chemin = chemin_avec_params(
        CHEMIN_CARTE_CONTEXTE,
        hubspot_deal_id=etude.hubspot_deal_id,
        userId="HS-1",
        portalId=PORTAIL_HUBSPOT,
    )

    # Les en-têtes du mode mock, et rien d'autre : aucune signature.
    reponse = client.get(chemin, headers=entetes_manage)

    assert reponse.status_code == 401, reponse.text
    assert erreur(reponse)["details"]["raison"] == "signature_absente"


def test_auth03_identite_hubspot_absente_refusee(requete_carte, make_etude) -> None:
    """AUTH-03 : aucun repli permissif — pas d'identité dans la requête signée, pas d'accès."""
    etude = make_etude(hubspot_deal_id="DEAL-0421")

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, user_id=None
    )

    assert reponse.status_code == 401
    assert erreur(reponse)["details"]["raison"] == "identite_hubspot_absente"


def test_auth03_identite_lue_uniquement_de_sources_signees(
    client, entetes_carte, make_liaison, make_etude
) -> None:
    """AUTH-03 : les en-têtes ne portent jamais l'identité — ils ne sont pas signés."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    chemin = chemin_avec_params(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, portalId=PORTAIL_HUBSPOT
    )

    reponse = client.get(chemin, headers={**entetes_carte(chemin), "X-HubSpot-User-Id": "HS-1"})

    assert reponse.status_code == 401
    assert erreur(reponse)["details"]["raison"] == "identite_hubspot_absente"


def test_auth03_identite_jamais_lue_du_corps(requete_carte, make_liaison, make_etude) -> None:
    """AUTH-03 : le corps est rédigé par la carte — signé, il reste une déclaration.

    L'identité vient des paramètres que **HubSpot** ajoute à la query string ; une extension
    modifiée qui poserait `userId` dans son corps n'obtient rien, alors même que sa signature
    est parfaitement valide.
    """
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    reponse = requete_carte(
        CHEMIN_CARTE_RESYNC,
        corps={"hubspot_deal_id": etude.hubspot_deal_id, "userId": "HS-1"},
        user_id=None,
    )

    assert reponse.status_code == 401
    assert erreur(reponse)["details"]["raison"] == "identite_hubspot_absente"


# --- Portail : `userId` n'est unique qu'au sein d'un portail HubSpot ----------------------


@pytest.mark.parametrize(
    "portail", [pytest.param("999999", id="autre_portail"), pytest.param(None, id="absent")]
)
def test_auth03_portail_etranger_refuse(
    requete_carte, make_liaison, make_etude, db: Session, portail: str | None
) -> None:
    """AUTH-03 : une requête **parfaitement signée** venant d'un autre portail — l'app installée
    sur une sandbox — n'hérite pas de la liaison du `userId` homonyme du portail d'ETIC.

    `portalId` absent : HubSpot le pose toujours, son absence n'est pas un « portail par
    défaut ». Le refus précède la liaison : rien n'est écrit, l'annuaire n'est pas consulté
    (aucune route `respx` déclarée — un appel échouerait bruyamment).
    """
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    avant = len(list(evenements_audit(db)))

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, portal_id=portail
    )

    assert reponse.status_code == 401, reponse.text
    corps = erreur(reponse)
    assert corps["code"] == "unauthenticated"
    assert corps["details"]["raison"] == "portail_inattendu"
    assert "url_liage" not in corps["details"]
    assert len(list(evenements_audit(db))) == avant


def test_auth03_portail_etranger_sans_liaison_n_obtient_pas_de_lien_de_liage(
    requete_carte, make_etude, db: Session
) -> None:
    """AUTH-03/AUTH-05 : un utilisateur d'un autre portail ne se voit jamais proposer le liage
    — un jeton de liage l'aurait laissé se lier à un compte ETIC Members."""
    etude = make_etude(hubspot_deal_id="DEAL-0421")

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE,
        hubspot_deal_id=etude.hubspot_deal_id,
        user_id="HS-INCONNU",
        portal_id="999999",
    )

    assert reponse.status_code == 401
    assert erreur(reponse)["details"]["raison"] == "portail_inattendu"
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 0


# --- Vérification unitaire de la primitive ------------------------------------------------


def test_auth03_primitive_conforme_au_contrat() -> None:
    """AUTH-03 : `base64(HMAC-SHA256(secret, methode + uri + corps + horodatage))`."""
    horodatage = str(int(time.time() * 1000))
    uri = f"{BASE_TEST}/api/v1/carte/contexte?hubspot_deal_id=DEAL-1"
    corps = b'{"a":1}'
    signature = signer_v3(
        methode="POST", uri=uri, corps=corps, horodatage=horodatage, secret=SECRET_HUBSPOT
    )

    verifier_signature_v3(
        methode="POST",
        uri=uri,
        corps=corps,
        signature=signature,
        horodatage=horodatage,
        secret=SECRET_HUBSPOT,
    )

    # La méthode fait partie de la chaîne signée : la changer invalide.
    with pytest.raises(AppError):
        verifier_signature_v3(
            methode="GET",
            uri=uri,
            corps=corps,
            signature=signature,
            horodatage=horodatage,
            secret=SECRET_HUBSPOT,
        )


def test_auth03_horodatage_illisible_refuse() -> None:
    """AUTH-03 : un horodatage non numérique est refusé, jamais interprété."""
    with pytest.raises(AppError) as capture:
        verifier_signature_v3(
            methode="GET",
            uri="http://x/y",
            corps=b"",
            signature="peu-importe",
            horodatage="hier",
            secret=SECRET_HUBSPOT,
        )

    assert capture.value.details["raison"] == "horodatage_invalide"


def test_auth03_aucune_ecriture_sur_signature_refusee(
    client, entetes_carte, make_etude, db: Session
) -> None:
    """AUTH-03 : une requête refusée n'écrit rien — ni liaison, ni audit."""
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    chemin = chemin_avec_params(
        CHEMIN_CARTE_CONTEXTE,
        hubspot_deal_id=etude.hubspot_deal_id,
        userId="HS-INCONNU",
        portalId=PORTAIL_HUBSPOT,
    )

    reponse = client.get(chemin, headers=entetes_carte(chemin, secret=SECRET_HUBSPOT_ETRANGER))

    assert reponse.status_code == 401
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 0
    assert list(evenements_audit(db)) == []


# --- URI signée : décodage exigé par HubSpot (« Validating requests », v3) ------------------


def _signature_hubspot_a_la_main(*, methode: str, uri: str, horodatage: str) -> str:
    """Signature v3 calculée **sans aucune aide de la suite** : ni `signer_v3`, ni
    `chemin_avec_params`. `uri` est écrite à la main, telle que HubSpot la signe."""
    base = f"{methode}{uri}{horodatage}".encode()
    return base64.b64encode(
        hmac.new(SECRET_HUBSPOT.encode(), base, hashlib.sha256).digest()
    ).decode()


def test_auth03_uri_signee_decodee_comme_le_fait_hubspot(
    client, transaction_hubspot, droits_carte, make_liaison, make_etude
) -> None:
    """AUTH-03 : HubSpot signe l'URI **après** avoir décodé `%40`, `%3A`, `%2F`… ; le backend
    doit reconstruire la même chaîne.

    `hubspot.fetch()` ajoute `userEmail=…%40…` à **chaque** appel de la carte : sans ce
    décodage, toutes ses requêtes répondaient `401`. La signature attendue est calculée à la
    main sur l'URI décodée — surtout pas avec l'aide de signature de la suite, qui dériverait
    avec le code qu'elle vérifie. `%2f` en minuscules : la casse de l'encodage n'est pas fixée.
    """
    transaction_hubspot()
    droits_carte("M-1", permissions=(PERMISSION_READ,))
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    emise = (
        f"/api/v1/carte/contexte?hubspot_deal_id=DEAL-0421&userId=HS-1&portalId={PORTAIL_HUBSPOT}"
        "&userEmail=clara.dupont%40etic-insa.com&origine=a%3Ab%2fc%2A%28x%29%21%24%27%2C%3B%3F"
        "&espace=a%20b"
    )
    signee = (
        f"{BASE_TEST}/api/v1/carte/contexte?hubspot_deal_id=DEAL-0421&userId=HS-1"
        f"&portalId={PORTAIL_HUBSPOT}"
        "&userEmail=clara.dupont@etic-insa.com&origine=a:b/c*(x)!$',;?"
        "&espace=a%20b"
    )
    horodatage = str(int(time.time() * 1000))
    entetes = {
        EN_TETE_SIGNATURE_V3: _signature_hubspot_a_la_main(
            methode="GET", uri=signee, horodatage=horodatage
        ),
        EN_TETE_HORODATAGE: horodatage,
    }

    reponse = client.get(emise, headers=entetes)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["etude"]["numero"] == "0421"


def test_auth03_signature_calculee_sur_l_uri_brute_refusee(
    client, make_liaison, make_etude
) -> None:
    """AUTH-03 : une signature calculée sur l'URI **encodée** n'est pas celle de HubSpot."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    make_etude(hubspot_deal_id="DEAL-0421")
    emise = (
        "/api/v1/carte/contexte?hubspot_deal_id=DEAL-0421&userId=HS-1"
        "&userEmail=clara.dupont%40etic-insa.com"
    )
    horodatage = str(int(time.time() * 1000))
    entetes = {
        EN_TETE_SIGNATURE_V3: _signature_hubspot_a_la_main(
            methode="GET", uri=f"{BASE_TEST}{emise}", horodatage=horodatage
        ),
        EN_TETE_HORODATAGE: horodatage,
    }

    reponse = client.get(emise, headers=entetes)

    assert reponse.status_code == 401
    assert erreur(reponse)["details"]["raison"] == "signature_invalide"

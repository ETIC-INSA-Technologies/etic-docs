"""Requêtes signées de la carte HubSpot — AUTH-03, NFR-01, NFR-09.

La vérification de signature n'a **aucun mode de contournement** : elle a lieu avant tout
traitement métier, et `AUTH_MODE=mock` ne la désactive pas. Les tests le prouvent en visant
une route dont le traitement métier a une réponse *distincte* de 401 (un stub à 501, un
contexte à 200) : si la réponse était celle du métier, c'est que la garde aurait été franchie.

La signature vérifiée, il reste à ce qu'une requête ne serve qu'une fois : l'anti-rejeu des
actions non idempotentes de la carte (NFR-09) est éprouvé en fin de fichier, du critère
d'acceptation au contrôle structurel qui le tiendra sur les routes du Lot 2.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from datetime import UTC, datetime, timedelta
from typing import Annotated
from urllib.parse import urlencode

import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute, iter_route_contexts
from sqlalchemy.orm import Session
from starlette.requests import Request

from app.auth.deps import Principal, get_principal_carte, get_principal_carte_action
from app.auth.hubspot_signature import (
    EN_TETE_HORODATAGE,
    EN_TETE_SIGNATURE_V3,
    RETENTION_EMPREINTE_SECONDES,
    TOLERANCE_SECONDES,
    consigner_requete_non_rejouable,
    verifier_signature_v3,
)
from app.core.constants import PERMISSION_READ
from app.core.db import SessionLocal
from app.core.empreinte import empreinte_sha256
from app.core.errors import AppError
from app.core.horloge import en_utc
from app.models import EmpreinteRequeteCarte, JetonLiage, LiaisonCompte
from tests import BASE_TEST, PORTAIL_HUBSPOT, SECRET_HUBSPOT, SECRET_HUBSPOT_ETRANGER
from tests.aides import chemin_avec_params, erreur, evenements_audit, signer_v3
from tests.conftest import CHEMIN_CARTE_CONTEXTE, CHEMIN_CARTE_RESYNC

#: `details.raison` d'un refus pour rejeu — le front et la carte n'en voient que le message.
RAISON_REJEU = "requete_deja_traitee"

#: Méthodes HTTP d'écriture : ce sont elles qui font d'une route de carte une **action**.
METHODES_ECRITURE = frozenset({"POST", "PUT", "PATCH", "DELETE"})


#: Gardes de carte telles qu'une route les déclare — pour les applications factices qui
#: éprouvent les contrôles structurels ci-dessous (résolues par nom de module, d'où le niveau).
PrincipalCarteFactice = Annotated[Principal, Depends(get_principal_carte)]
PrincipalActionFactice = Annotated[Principal, Depends(get_principal_carte_action)]


def _gardes(dependant: Dependant) -> set[str]:
    """Noms des dépendances d'une route, à toute profondeur."""
    noms: set[str] = set()
    for dependance in dependant.dependencies:
        noms.add(getattr(dependance.call, "__name__", ""))
        noms |= _gardes(dependance)
    return noms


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


# --- Unicité : l'extension choisit sa query string, HubSpot y ajoute l'identité ----------


@pytest.mark.parametrize(
    "paires",
    [
        pytest.param(
            [("userId", "HS-INCONNU"), ("portalId", PORTAIL_HUBSPOT), ("userId", "HS-1")],
            id="userId_etranger_puis_reel",
        ),
        pytest.param(
            [("userId", "HS-1"), ("portalId", PORTAIL_HUBSPOT), ("userId", "HS-INCONNU")],
            id="userId_reel_puis_etranger",
        ),
        pytest.param(
            [("userId", "HS-1"), ("userId", "HS-1"), ("portalId", PORTAIL_HUBSPOT)],
            id="userId_identiques",
        ),
        pytest.param(
            [("userId", "HS-1"), ("portalId", "999999"), ("portalId", PORTAIL_HUBSPOT)],
            id="portalId_etranger_puis_etic",
        ),
        pytest.param(
            [("userId", "HS-1"), ("portalId", PORTAIL_HUBSPOT), ("portalId", "999999")],
            id="portalId_etic_puis_etranger",
        ),
        pytest.param(
            [
                ("userId", "HS-INCONNU"),
                ("portalId", PORTAIL_HUBSPOT),
                ("userEmail", "victime@etic-insa.com"),
                ("userEmail", "inconnu@exemple.fr"),
            ],
            id="userEmail",
        ),
    ],
)
def test_auth03_parametre_identite_en_double_refuse(
    client, entetes_carte, make_liaison, make_etude, db: Session, paires: list[tuple[str, str]]
) -> None:
    """AUTH-03 : un paramètre d'identité présent deux fois dans l'URI **signée** est refusé.

    L'extension peut poser son propre `userId` (ou `portalId`, `userEmail`) dans l'URL qu'elle
    appelle ; HubSpot signe le tout. Retenir l'une des valeurs ferait dépendre l'identité de
    l'ordre où HubSpot ajoute les siennes. Le refus précède la garde de portail et la liaison :
    ni jeton de liage, ni empreinte d'anti-rejeu, ni liaison, ni audit — et l'annuaire n'est pas
    consulté (aucune route `respx` déclarée : un appel échouerait bruyamment).
    """
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    avant = len(list(evenements_audit(db)))
    chemin = f"{CHEMIN_CARTE_RESYNC}?{urlencode(paires)}"
    corps = json.dumps({"hubspot_deal_id": etude.hubspot_deal_id}).encode()

    reponse = client.post(
        chemin,
        content=corps,
        headers={
            **entetes_carte(chemin, methode="POST", corps=corps),
            "Content-Type": "application/json",
        },
    )

    assert reponse.status_code == 401, reponse.text
    corps_erreur = erreur(reponse)
    assert corps_erreur["code"] == "unauthenticated"
    assert corps_erreur["details"]["raison"] == "identite_hubspot_ambigue"
    assert "url_liage" not in corps_erreur["details"]
    db.expire_all()
    assert db.query(JetonLiage).count() == 0
    assert db.query(EmpreinteRequeteCarte).count() == 0
    assert db.query(LiaisonCompte).count() == 1
    assert len(list(evenements_audit(db))) == avant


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


# --- NFR-09 : anti-rejeu des actions non idempotentes de la carte --------------------------


def test_nfr09_une_action_rejouee_est_refusee_sans_effet(
    client, entetes_carte, entetes_write, sources_externes, make_liaison, make_etude, db: Session
) -> None:
    """NFR-09, critère d'acceptation : la **même** requête signée présentée deux fois — la
    seconde `401`, et **sans effet**.

    Les en-têtes sont construits une fois et réémis tels quels : c'est exactement ce que fait
    un rejeu, là où `requete_carte` re-signe chaque appel et n'en produirait donc jamais.
    L'absence d'effet se lit dans le journal d'audit : une seule entrée pour deux requêtes.
    """
    sources_externes()
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    chemin = chemin_avec_params(CHEMIN_CARTE_RESYNC, userId="HS-1", portalId=PORTAIL_HUBSPOT)
    corps = json.dumps({"hubspot_deal_id": etude.hubspot_deal_id}).encode()
    entetes = {
        **entetes_carte(chemin, methode="POST", corps=corps),
        **entetes_write,
        "Content-Type": "application/json",
    }

    premiere = client.post(chemin, content=corps, headers=entetes)
    seconde = client.post(chemin, content=corps, headers=entetes)

    assert premiere.status_code == 200, premiere.text
    assert seconde.status_code == 401, seconde.text
    assert erreur(seconde)["code"] == "unauthenticated"
    assert erreur(seconde)["details"]["raison"] == RAISON_REJEU
    # Une seule resynchronisation pour deux requêtes : la seconde n'a rien déclenché.
    assert [entree.action for entree in evenements_audit(db)] == ["json.resynchronisation"]


def _resynchroniser_deux_fois(client, entetes_carte, entetes_write, etude, entre=lambda: None):
    """La même requête signée de resynchronisation présentée deux fois, comme la représente le
    proxy HubSpot ; `entre` s'exécute entre les deux présentations."""
    chemin = chemin_avec_params(CHEMIN_CARTE_RESYNC, userId="HS-1", portalId=PORTAIL_HUBSPOT)
    corps = json.dumps({"hubspot_deal_id": etude.hubspot_deal_id}).encode()
    entetes = {
        **entetes_carte(chemin, methode="POST", corps=corps),
        **entetes_write,
        "Content-Type": "application/json",
    }
    premiere = client.post(chemin, content=corps, headers=entetes)
    entre()
    return premiere, client.post(chemin, content=corps, headers=entetes)


def test_nfr09_le_rejeu_hubspot_d_une_action_en_panne_rend_la_panne(
    client, entetes_carte, entetes_write, transaction_hubspot, make_liaison, make_etude
) -> None:
    """NFR-09 : le proxy `hubspot.fetch()` retente une réponse 5xx avec la même requête signée.

    Le rejeu reçoit la panne d'origine, à l'identique, et non un `401` « déjà prise en compte »
    qui dirait à l'utilisateur qu'une action en échec a abouti. HubSpot n'est appelé qu'à la
    première présentation : le rejeu ne déclenche toujours rien.
    """
    route = transaction_hubspot(statut_http=503)
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    appels: list[int] = []

    premiere, seconde = _resynchroniser_deux_fois(
        client, entetes_carte, entetes_write, etude, entre=lambda: appels.append(route.call_count)
    )

    assert premiere.status_code >= 500, premiere.text
    assert seconde.status_code == premiere.status_code, seconde.text
    assert erreur(seconde)["message"] == erreur(premiere)["message"]
    assert erreur(seconde)["code"] == erreur(premiere)["code"]
    assert route.call_count == appels[0]


def test_nfr09_une_action_en_echec_metier_rejouee_reste_refusee(
    client, entetes_carte, entetes_write, transaction_hubspot, make_liaison, make_etude
) -> None:
    """NFR-09 : seule une réponse 5xx est rendue au rejeu — HubSpot ne retente pas un 4xx, et
    une requête 4xx représentée reste un rejeu refusé."""
    transaction_hubspot(type_contrat=None)
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    premiere, seconde = _resynchroniser_deux_fois(client, entetes_carte, entetes_write, etude)

    assert 400 <= premiere.status_code < 500, premiere.text
    assert seconde.status_code == 401, seconde.text
    assert erreur(seconde)["details"]["raison"] == RAISON_REJEU


def test_nfr09_une_action_signee_de_nouveau_passe(
    requete_carte, sources_externes, entetes_write, make_liaison, make_etude
) -> None:
    """NFR-09 : ce qui est consommé est **une requête**, pas un utilisateur ni une route.

    La même action signée de nouveau — ce que produit un second clic sur la carte — passe
    normalement : sans quoi l'anti-rejeu interdirait de resynchroniser deux fois.
    """
    sources_externes()
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    corps = {"hubspot_deal_id": etude.hubspot_deal_id}

    premiere = requete_carte(CHEMIN_CARTE_RESYNC, corps=corps, entetes_droits=entetes_write)
    seconde = requete_carte(CHEMIN_CARTE_RESYNC, corps=corps, entetes_droits=entetes_write)

    assert premiere.status_code == 200, premiere.text
    assert seconde.status_code == 200, seconde.text


def test_nfr09_une_lecture_rejouee_reste_servie_sans_rien_consigner(
    client, entetes_carte, transaction_hubspot, droits_carte, make_liaison, make_etude, db: Session
) -> None:
    """NFR-09 : une lecture ne paie pas d'écriture — ni refus au second passage, ni ligne.

    L'ouverture de la carte est la requête la plus fréquente de toutes : elle garde la garde
    simple. Rejouée, elle rend la même chose, ce qui est la définition d'une lecture.
    """
    transaction_hubspot()
    droits_carte("M-1", permissions=(PERMISSION_READ,))
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    chemin = chemin_avec_params(
        CHEMIN_CARTE_CONTEXTE,
        hubspot_deal_id=etude.hubspot_deal_id,
        userId="HS-1",
        portalId=PORTAIL_HUBSPOT,
    )
    entetes = entetes_carte(chemin)

    premiere = client.get(chemin, headers=entetes)
    seconde = client.get(chemin, headers=entetes)

    assert premiere.status_code == 200, premiere.text
    assert seconde.status_code == 200, seconde.text
    db.expire_all()
    assert db.query(EmpreinteRequeteCarte).count() == 0


def test_nfr09_rien_n_est_consigne_pour_une_signature_refusee(
    client, entetes_carte, make_etude, db: Session
) -> None:
    """NFR-09 : seule une requête **dont la signature est vérifiée** est consignée.

    Sinon un tiers remplirait la table à volonté — ou, plus grave, y poserait d'avance
    l'empreinte d'une requête légitime pour la faire refuser.
    """
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    chemin = chemin_avec_params(CHEMIN_CARTE_RESYNC, userId="HS-1", portalId=PORTAIL_HUBSPOT)
    corps = json.dumps({"hubspot_deal_id": etude.hubspot_deal_id}).encode()

    reponse = client.post(
        chemin,
        content=corps,
        headers={
            **entetes_carte(chemin, methode="POST", corps=corps, secret=SECRET_HUBSPOT_ETRANGER),
            "Content-Type": "application/json",
        },
    )

    assert reponse.status_code == 401
    assert erreur(reponse)["details"]["raison"] == "signature_invalide"
    db.expire_all()
    assert db.query(EmpreinteRequeteCarte).count() == 0


# --- NFR-09 : la primitive, et ce qu'elle stocke -------------------------------------------


def _requete_signee(*, signature: str = "signature-v3-de-test", horodatage_ms: int = 0) -> Request:
    """Requête minimale portant les deux en-têtes que lit l'anti-rejeu."""
    horodatage = str(horodatage_ms or int(time.time() * 1000))
    return Request(
        {
            "type": "http",
            "method": "POST",
            "scheme": "http",
            "server": ("testserver", 80),
            "root_path": "",
            "path": CHEMIN_CARTE_RESYNC,
            "query_string": b"",
            "headers": [
                (EN_TETE_SIGNATURE_V3.lower().encode(), signature.encode()),
                (EN_TETE_HORODATAGE.lower().encode(), horodatage.encode()),
            ],
        }
    )


def test_nfr09_la_base_tranche_entre_deux_consignations_identiques() -> None:
    """NFR-09 : c'est l'`INSERT` sous contrainte d'unicité qui départage, pas une lecture.

    Éprouvé sur la primitive, deux appels de suite : le second ne lit rien avant d'écrire, il
    tente l'écriture et la base la refuse. Deux workers concurrents ne font rien d'autre — les
    insertions vraiment simultanées sont exercées sur PostgreSQL avec la migration, pas ici où
    la suite tourne sur une base mémoire à connexion unique.
    """
    requete = _requete_signee()

    consigner_requete_non_rejouable(requete)

    with pytest.raises(AppError) as capture:
        consigner_requete_non_rejouable(requete)
    assert capture.value.http_status == 401
    assert capture.value.details["raison"] == RAISON_REJEU


def test_nfr09_la_signature_n_est_jamais_stockee_en_clair(db: Session) -> None:
    """NFR-09 : la table ne garde que l'empreinte — même règle que `jetons_liage.nonce_hash`."""
    consigner_requete_non_rejouable(_requete_signee(signature="signature-v3-secrete"))

    db.expire_all()
    lignes = db.query(EmpreinteRequeteCarte).all()

    assert [ligne.empreinte for ligne in lignes] == [empreinte_sha256("signature-v3-secrete")]
    assert "signature-v3-secrete" not in repr(lignes[0])


def test_nfr09_l_empreinte_vit_le_temps_ou_la_signature_reste_valable(db: Session) -> None:
    """NFR-09 : rétention = horodatage **signé** + deux tolérances, pas l'heure courante.

    Une requête signée « en avance » dans la tolérance reste valable plus tard que
    `maintenant + tolérance` : caler la rétention sur l'horloge locale rouvrirait cet écart.
    """
    horodatage_ms = int(time.time() * 1000) + (TOLERANCE_SECONDES - 10) * 1000

    consigner_requete_non_rejouable(_requete_signee(horodatage_ms=horodatage_ms))

    db.expire_all()
    ligne = db.query(EmpreinteRequeteCarte).one()
    attendu = datetime.fromtimestamp(horodatage_ms / 1000, UTC) + timedelta(
        seconds=RETENTION_EMPREINTE_SECONDES
    )
    assert abs((en_utc(ligne.expire_at) - attendu).total_seconds()) < 1


def test_nfr09_un_rejeu_en_bord_de_fenetre_reste_refuse(db: Session) -> None:
    """NFR-09 : la consignation suit la garde — l'empreinte doit lui survivre.

    Scénario : une requête signée est rejouée juste avant `horodatage + tolérance` ; la
    signature passe, puis la garde (liaison, droits auprès d'ETIC Members) prend quelques
    instants, et la consignation s'exécute **après** `horodatage + tolérance`. Ici, les deux
    consignations ont lieu à `horodatage + tolérance + 5 s`. Purgée à `horodatage +
    tolérance`, l'empreinte d'origine aurait disparu et l'action serait exécutée deux fois.
    """
    horodatage_ms = int(time.time() * 1000) - (TOLERANCE_SECONDES + 5) * 1000
    requete = _requete_signee(horodatage_ms=horodatage_ms)
    consigner_requete_non_rejouable(requete)

    with pytest.raises(AppError) as capture:
        consigner_requete_non_rejouable(requete)

    assert capture.value.http_status == 401
    assert capture.value.details["raison"] == RAISON_REJEU


def test_nfr09_les_empreintes_echues_sont_purgees_a_l_ecriture_suivante(db: Session) -> None:
    """NFR-09 : la purge se fait à chaque écriture sur la table — aucune tâche planifiée.

    Au-delà de son échéance, une empreinte ne protège plus de rien : la vérification de
    signature rejette déjà la requête sur son seul horodatage. La table ne contient donc
    jamais plus de quelques minutes d'actions.
    """
    with SessionLocal.begin() as ecriture:
        ecriture.add(
            EmpreinteRequeteCarte(
                empreinte=empreinte_sha256("signature-d-hier"),
                expire_at=datetime.now(UTC) - timedelta(hours=1),
            )
        )

    consigner_requete_non_rejouable(_requete_signee(signature="signature-du-jour"))

    db.expire_all()
    restantes = {ligne.empreinte for ligne in db.query(EmpreinteRequeteCarte).all()}
    assert restantes == {empreinte_sha256("signature-du-jour")}


# --- NFR-09, structurel : aucune action de carte sans anti-rejeu ---------------------------


def _ecarts_anti_rejeu(application: FastAPI) -> list[str]:
    """Routes d'écriture de la carte dont la garde ne porte pas l'anti-rejeu."""
    routes_carte = [
        (contexte.path, contexte.original_route)
        for contexte in iter_route_contexts(application.routes)
        if isinstance(contexte.original_route, APIRoute)
        and (contexte.path or "").startswith("/api/v1/carte")
    ]
    assert routes_carte, "aucune route de carte trouvée : le filtre ne voit plus l'API"

    return [
        f"{sorted(route.methods)} {chemin} : action de carte sans anti-rejeu"
        for chemin, route in routes_carte
        if route.methods & METHODES_ECRITURE
        and "get_principal_carte_action" not in _gardes(route.dependant)
    ]


def test_nfr09_aucune_action_de_carte_sans_anti_rejeu(application: FastAPI) -> None:
    """NFR-09, **structurel** : toute route d'écriture de la carte passe par la garde d'action.

    C'est la règle qui remplace l'analyse de convergence route par route du Lot 1 : elle ne se
    relit pas à chaque ajout. Les actions non idempotentes du Lot 2 — génération d'un document,
    dépôt et application d'un phasage, confirmation d'une rétribution — en héritent en étant
    simplement déclarées comme écritures de ce routeur.
    """
    assert _ecarts_anti_rejeu(application) == []


def test_nfr09_le_controle_structurel_voit_une_action_sans_anti_rejeu() -> None:
    """Garde-fou du test précédent : une écriture de carte gardée par le seul
    `get_principal_carte` est détectée, une lecture ne l'est pas."""
    routeur = APIRouter(prefix="/api/v1/carte")

    @routeur.post("/action-sans-anti-rejeu")
    async def action_sans_anti_rejeu(principal: PrincipalCarteFactice) -> None:
        return None

    @routeur.get("/lecture")
    async def lecture(principal: PrincipalCarteFactice) -> None:
        return None

    @routeur.post("/action")
    async def action_gardee(principal: PrincipalActionFactice) -> None:
        return None

    factice = FastAPI()
    factice.include_router(routeur)

    ecarts = _ecarts_anti_rejeu(factice)

    assert len(ecarts) == 1
    assert "action-sans-anti-rejeu" in ecarts[0]

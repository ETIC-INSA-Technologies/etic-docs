"""Liage de compte depuis la carte HubSpot — orchestration de service (AUTH-05).

Ce module ne réimplémente rien : la logique de liaison vit dans `auth/liaison.py` (AUTH-04
à AUTH-06) et la vérification de signature dans `auth/hubspot_signature.py` (AUTH-03). Il
existe pour une seule raison de couche : `POST /api/v1/carte/liaison` ne peut pas être gardé
par `get_principal_carte`, qui lève précisément `account_link_required` quand la liaison
manque — c'est-à-dire dans le seul cas où cet endpoint sert à quelque chose.

L'endpoint compose donc deux identités, et cette composition est du travail de service,
pas de routeur :

- **qui est l'utilisateur HubSpot** — lu dans la requête *signée* (AUTH-03), jamais dans le
  corps : accepter un `hubspot_user_id` fourni par le client permettrait à un membre
  authentifié de s'approprier l'identité HubSpot d'un autre ;
- **quel membre ETIC Members** — la session ouverte par la popup SSO (AUTH-05).
"""

from __future__ import annotations

from sqlalchemy.orm import Session
from starlette.requests import Request

from app.auth.deps import Principal
from app.auth.hubspot_signature import extraire_identite_hubspot, verifier_requete_carte
from app.auth.liaison import lier_par_sso
from app.models import LiaisonCompte


async def lier_apres_sso(
    db: Session,
    *,
    request: Request,
    principal_session: Principal,
) -> LiaisonCompte:
    """Persiste la liaison `hubspot_user_id ↔ membre` après la popup SSO (AUTH-05).

    Ordre strict : la **signature est vérifiée avant tout traitement métier** (AUTH-03,
    NFR-01), l'identité HubSpot n'est lue qu'ensuite et uniquement depuis une source
    couverte par cette signature. Le liage lui-même — idempotence, conflits, journalisation
    `compte.liage` (NFR-04) — est délégué à `auth/liaison.py`.

    Après succès, les requêtes suivantes du même `hubspot_user_id` sont attribuées au membre
    sans nouvelle interaction (critère d'acceptation AUTH-05).
    """
    corps = await verifier_requete_carte(request)
    identite = extraire_identite_hubspot(request, corps=corps)

    return lier_par_sso(
        db,
        hubspot_user_id=identite.hubspot_user_id,
        membre_id=principal_session.membre_id,
        request=request,
    )

"""Liaison `hubspot_user_id ↔ membre ETIC Members` (AUTH-04 à AUTH-06).

Schéma : `DATABASE.md` §4.6 (`liaisons_compte`). Trois chemins, dans cet ordre :

1. **Liaison connue** — la requête est attribuée au membre, `derniere_utilisation_at` est
   rafraîchi. Aucun re-liage n'est jamais demandé (AUTH-05).
2. **Rapprochement automatique** (AUTH-04) — à la *première* requête d'un utilisateur HubSpot
   inconnu, l'annuaire ETIC Members est interrogé par `hubspot_id` puis par e-mail exact, via
   `integrations/annuaire.py::AnnuaireClient` — **seul module de l'annuaire**
   (`ARCHITECTURE.md` §6). En cas de correspondance, la liaison est créée et persistée **sans
   aucune action de l'utilisateur** ; sa `methode` dit le critère qui l'a établie —
   `rapprochement_hubspot_id` ou `rapprochement_email` —, repris dans l'audit
   (`details.critere`). Elle est validée **dans sa propre transaction** : un refus de la
   requête (droits, statut) ne l'annule pas.
3. **Liage explicite** (AUTH-05) — à défaut, `account_link_required` (401) : la carte ouvre le
   SSO dans un onglet, et le « Lier » de la page de confirmation appelle `lier_par_sso`
   (`methode="sso"`, `services/liaisons_compte.py`).

**RGPD (NFR-05)** : l'e-mail n'est **jamais persisté** ici — ni en colonne, ni dans l'audit, ni
dans un log ; il ne sert que transitoirement au rapprochement. (Le liage explicite le garde
quelques minutes dans `jetons_liage`, pour sa page de confirmation : `auth/liage_carte.py`.)
Les permissions ne sont jamais stockées : elles sont résolues auprès d'ETIC Members à chaque
requête.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Final

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.requests import Request

from app.core.db import SessionLocal
from app.core.errors import AppError, conflict
from app.integrations.annuaire import AnnuaireClient
from app.integrations.base import IntegrationError, traduire_en_app_error
from app.models import LiaisonCompte
from app.services.audit import ACTION_COMPTE_LIAGE
from app.services.audit import enregistrer as enregistrer_audit

logger = logging.getLogger(__name__)

#: Valeurs autorisées par le `CHECK` de `liaisons_compte.methode` (`DATABASE.md` §4.6,
#: `models/liaison_compte.py::METHODES_LIAISON`).
METHODE_RAPPROCHEMENT_EMAIL: Final = "rapprochement_email"
METHODE_RAPPROCHEMENT_HUBSPOT_ID: Final = "rapprochement_hubspot_id"
METHODE_SSO: Final = "sso"

#: Critère de rapprochement (`_chercher_membre`) → méthode enregistrée sur la liaison.
METHODE_PAR_CRITERE: Final[dict[str, str]] = {
    "hubspot_id": METHODE_RAPPROCHEMENT_HUBSPOT_ID,
    "email": METHODE_RAPPROCHEMENT_EMAIL,
}

#: Vocabulaire d'action stable de l'audit (`DATABASE.md` §4.7).
#: Vocabulaire d'audit partagé (`DATABASE.md` §4.7) : importé, jamais redéclaré — deux
#: littéraux finiraient par diverger et l'écran d'audit filtrerait sur un seul des deux.
ACTION_LIAGE: Final = ACTION_COMPTE_LIAGE
CIBLE_LIAISON: Final = "liaison_compte"

MESSAGE_LIAGE_REQUIS: Final = (
    "Aucun compte ETIC Members n'est associé à votre utilisateur HubSpot. "
    "Connectez-vous à ETIC Members pour lier votre compte."
)


def _maintenant() -> datetime:
    return datetime.now(UTC)


def liaison_existante(db: Session, hubspot_user_id: str) -> LiaisonCompte | None:
    """Liaison enregistrée pour cet utilisateur HubSpot, ou `None`."""
    return db.execute(
        select(LiaisonCompte).where(LiaisonCompte.hubspot_user_id == hubspot_user_id)
    ).scalar_one_or_none()


def _liaison_du_membre(db: Session, membre_id: str) -> LiaisonCompte | None:
    return db.execute(
        select(LiaisonCompte).where(LiaisonCompte.membre_id == membre_id)
    ).scalar_one_or_none()


def marquer_utilisee(db: Session, liaison: LiaisonCompte) -> LiaisonCompte:
    """Rafraîchit `derniere_utilisation_at` — non journalisé (ce n'est pas un liage)."""
    liaison.derniere_utilisation_at = _maintenant()
    db.flush()
    return liaison


def _creer(
    db: Session,
    *,
    hubspot_user_id: str,
    membre_id: str,
    methode: str,
    critere: str,
    request: Request | None,
) -> LiaisonCompte:
    """Crée la liaison, la flush et journalise `compte.liage` (NFR-04).

    `flush` sans `commit` : l'entrée d'audit rejoint la transaction de l'appelant, donc une
    requête annulée n'écrit pas de liaison ni d'audit mensonger (`ARCHITECTURE.md` §10).
    """
    liaison = LiaisonCompte(
        hubspot_user_id=hubspot_user_id,
        membre_id=membre_id,
        methode=methode,
        derniere_utilisation_at=_maintenant(),
    )
    db.add(liaison)
    db.flush()

    enregistrer_audit(
        db,
        acteur_type="membre",
        acteur_id=membre_id,
        action=ACTION_LIAGE,
        cible_type=CIBLE_LIAISON,
        cible_id=str(liaison.id),
        # `critere` documente *comment* la correspondance a été établie ; l'e-mail utilisé
        # n'y figure jamais (NFR-05).
        details={
            "methode": methode,
            "critere": critere,
            "hubspot_user_id": hubspot_user_id,
        },
        request=request,
    )
    logger.info(
        "liaison de compte créée",
        extra={"methode": methode, "critere": critere, "membre_id": membre_id},
    )
    return liaison


def erreur_liage_requis(hubspot_user_id: str) -> AppError:
    """`account_link_required` (401, AUTH-05) — la carte proposera le liage par le SSO."""
    return AppError(
        "account_link_required",
        MESSAGE_LIAGE_REQUIS,
        http_status=401,
        details={"hubspot_user_id": hubspot_user_id},
    )


async def _chercher_membre(
    annuaire: AnnuaireClient, *, hubspot_user_id: str, email: str | None
) -> tuple[str, str] | None:
    """Cherche le membre correspondant et rend `(membre_id, critère)`, ou `None`.

    Ordre volontaire : `hubspot_id` d'abord — correspondance exacte, sans lecture de donnée de
    contact et donc **sans le scope `eticmembers.directory.contact`** (NFR-03, NFR-05) —, puis
    l'e-mail. Aucun repli permissif : `AnnuaireClient` ne rend une correspondance que si elle
    est **unique et stricte**, et l'e-mail n'est ni journalisé ni persisté (NFR-05).
    """
    membre = await annuaire.chercher_par_hubspot_id(hubspot_user_id)
    critere = "hubspot_id"
    if membre is None and email:
        # Second appel **seulement** si le premier n'a rien donné : la recherche par e-mail
        # coûte un scope supplémentaire et laisse une trace côté ETIC Members.
        membre = await annuaire.chercher_par_email(email)
        critere = "email"
    if membre is None:
        return None

    membre_id = str(membre.get("id") or "").strip()
    if not membre_id:
        # Réponse hors contrat : on ne devine pas d'identité (`DIRECTORY_API.md` §2).
        logger.warning("membre d'annuaire sans identifiant ignoré", extra={"critere": critere})
        return None
    return membre_id, critere


async def rapprocher_automatiquement(
    db: Session,
    *,
    hubspot_user_id: str,
    email: str | None = None,
    request: Request | None = None,
    annuaire: AnnuaireClient | None = None,
) -> LiaisonCompte | None:
    """Rapprochement automatique par annuaire (AUTH-04), ou `None` si aucun membre ne colle.

    L'annuaire est celui d'`integrations/annuaire.py` — **seul module de l'annuaire**
    (`ARCHITECTURE.md` §6). Un `annuaire` passé par l'appelant (tests) est utilisé tel quel et
    n'est pas fermé ; sinon un client est créé et refermé ici.

    Une défaillance de l'annuaire sort en `external_service_unavailable` (502, NFR-06) et non
    en `None` : « service indisponible » et « aucun membre ne correspond » ne doivent pas se
    confondre, sans quoi une panne d'ETIC Members se lirait comme un compte inconnu.
    """
    try:
        if annuaire is not None:
            trouve = await _chercher_membre(annuaire, hubspot_user_id=hubspot_user_id, email=email)
        else:
            async with AnnuaireClient() as client_annuaire:
                trouve = await _chercher_membre(
                    client_annuaire, hubspot_user_id=hubspot_user_id, email=email
                )
    except IntegrationError as exc:
        raise traduire_en_app_error(exc) from exc

    if trouve is None:
        return None
    membre_id, critere = trouve

    if not _persister_rapprochement(
        hubspot_user_id=hubspot_user_id, membre_id=membre_id, critere=critere, request=request
    ):
        return None
    # Relue dans la session de la requête : l'objet écrit appartient à une session refermée.
    return liaison_existante(db, hubspot_user_id)


def _persister_rapprochement(
    *, hubspot_user_id: str, membre_id: str, critere: str, request: Request | None
) -> bool:
    """Écrit la liaison rapprochée et son audit **dans leur propre transaction** ; `False` si
    le membre est déjà lié ailleurs.

    Pourquoi pas la transaction de la requête, comme toute mutation (`services/__init__.py`) :
    le rapprochement est un fait établi par l'annuaire, pas un effet de la requête qui l'a
    déclenché. Validé avec elle, il disparaissait dans le rollback d'un `403` (membre sans
    `read`, `disabled`, `alumni`) — et l'annuaire était réinterrogé, e-mail compris, à chaque
    ouverture de la carte. Même choix, pour la même raison, que
    `session.py::enregistrer_rafraichissement`. La liaison et son entrée d'audit restent
    **ensemble** : jamais l'une sans l'autre.

    Deux premières requêtes simultanées du même utilisateur se départagent sur les contraintes
    d'unicité : la seconde ne crée rien et relit la liaison de la première.
    """
    try:
        with SessionLocal.begin() as db_liage:
            if liaison_existante(db_liage, hubspot_user_id) is not None:
                return True
            # Un membre ETIC Members ne peut être lié qu'à un seul utilisateur HubSpot
            # (`membre_id` UNIQUE, `DATABASE.md` §4.6) : on ne vole pas une liaison existante.
            if _liaison_du_membre(db_liage, membre_id) is not None:
                logger.warning(
                    "rapprochement abandonné : le membre est déjà lié à un autre utilisateur "
                    "HubSpot",
                    extra={"membre_id": membre_id},
                )
                return False
            _creer(
                db_liage,
                hubspot_user_id=hubspot_user_id,
                membre_id=membre_id,
                methode=METHODE_PAR_CRITERE[critere],
                critere=critere,
                request=request,
            )
    except IntegrityError:
        logger.info(
            "rapprochement concurrent : liaison déjà écrite par une autre requête",
            extra={"membre_id": membre_id},
        )
    return True


async def resoudre_liaison(
    db: Session,
    *,
    hubspot_user_id: str,
    email: str | None = None,
    request: Request | None = None,
    annuaire: AnnuaireClient | None = None,
) -> LiaisonCompte:
    """Résout l'identité d'une requête de carte (AUTH-04 à AUTH-06).

    Lève `account_link_required` (401) si aucune liaison n'existe et qu'aucun rapprochement
    automatique n'aboutit.
    """
    liaison = liaison_existante(db, hubspot_user_id)
    if liaison is not None:
        return marquer_utilisee(db, liaison)

    liaison = await rapprocher_automatiquement(
        db, hubspot_user_id=hubspot_user_id, email=email, request=request, annuaire=annuaire
    )
    if liaison is not None:
        return liaison

    raise erreur_liage_requis(hubspot_user_id)


def lier_par_sso(
    db: Session,
    *,
    hubspot_user_id: str,
    membre_id: str,
    request: Request | None = None,
) -> LiaisonCompte:
    """Persiste la liaison confirmée après le SSO (AUTH-05, `methode="sso"`).

    Idempotent pour le même couple : rejouer le liage rafraîchit simplement la liaison. Un
    conflit (utilisateur HubSpot déjà lié à un autre membre, ou membre déjà lié à un autre
    utilisateur HubSpot) lève `conflict` (409) plutôt que d'écraser silencieusement une
    association existante — `DATABASE.md` §4.6 impose « un membre ↔ un utilisateur HubSpot ».
    """
    existante = liaison_existante(db, hubspot_user_id)
    if existante is not None:
        if existante.membre_id == membre_id:
            return marquer_utilisee(db, existante)
        raise conflict(
            "Cet utilisateur HubSpot est déjà lié à un autre compte ETIC Members.",
            raison="hubspot_user_deja_lie",
        )

    if _liaison_du_membre(db, membre_id) is not None:
        raise conflict(
            "Ce compte ETIC Members est déjà lié à un autre utilisateur HubSpot.",
            raison="membre_deja_lie",
        )

    return _creer(
        db,
        hubspot_user_id=hubspot_user_id,
        membre_id=membre_id,
        methode=METHODE_SSO,
        critere="sso",
        request=request,
    )

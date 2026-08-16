"""JSON d'étude — lecture et édition (réelles), resynchronisation HubSpot (stub §15.5).

Ce module est le seul chemin d'écriture du JSON d'étude (DATA-01). Toute écriture passe par
`schemas/etude_json.valider_payload()`, qui valide **et** recalcule (MET-06, MET-07), puis
est journalisée (NFR-04). Les colonnes dénormalisées `schema_version`, `sync_source` et
`sync_at` sont maintenues cohérentes avec le payload à chaque écriture (`DATABASE.md` §4.2).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import Principal
from app.core.errors import not_found, not_implemented
from app.models import EtudeJson
from app.schemas.etude import FraicheurOut
from app.schemas.etude_json import (
    SCHEMA_VERSION_COURANTE,
    EtudeJsonV1,
    payload_normalise,
    valider_payload,
)
from app.services import audit, etudes

SOURCE_ADMIN: Final[str] = "admin"
SOURCE_HUBSPOT: Final[str] = "hubspot"

#: Seuil de fraîcheur par défaut (MET-10) : 24 h. Le Lot 1 fournit le mécanisme ; le Lot 2
#: l'invoquera avant toute action sensible (génération, envoi en signature).
#:
#: TODO(Lot 1 — §15.7) : la resynchronisation automatique périodique n'est pas tranchée
#: (aucune, ou tâche planifiée) ; voir CAHIER_DES_CHARGES.md §15. Tant qu'elle n'existe pas,
#: ce seuil ne sert qu'à *signaler* une donnée périmée, jamais à la rafraîchir tout seul.
SEUIL_FRAICHEUR_SECONDES: Final[float] = 24 * 3600.0


# --- Lecture ----------------------------------------------------------------------------


def chercher(db: Session, etude_id: int) -> EtudeJson | None:
    """Ligne `etudes_json` d'une étude, ou `None` — ne lève pas."""
    return db.execute(select(EtudeJson).where(EtudeJson.etude_id == etude_id)).scalar_one_or_none()


def obtenir(db: Session, etude_id: int) -> EtudeJson:
    """Ligne `etudes_json` d'une étude, ou 404 explicite.

    L'étude est vérifiée d'abord : « étude inexistante » et « étude sans JSON » sont deux
    situations distinctes, et les confondre enverrait l'utilisateur chercher au mauvais
    endroit.
    """
    etudes.obtenir(db, etude_id)
    ligne = chercher(db, etude_id)
    if ligne is None:
        raise not_found("Cette étude n'a pas encore de JSON d'étude.", etude_id=etude_id)
    return ligne


def modele_valide(ligne: EtudeJson) -> EtudeJsonV1:
    """Relit le payload persisté avec le schéma de **sa** version (MET-07).

    Un payload en base non conforme produit `json_schema_invalid` (422) plutôt qu'une
    réponse tronquée ou un 500 : la corruption est visible et localisable.
    """
    return valider_payload(ligne.payload, version=ligne.schema_version)


def fraicheur(
    ligne: EtudeJson, *, seuil_secondes: float = SEUIL_FRAICHEUR_SECONDES
) -> FraicheurOut:
    """Fraîcheur du JSON (MET-08) et verdict de péremption (MET-10).

    Service dédié et sans effet de bord : le Lot 2 l'invoquera avant toute action sensible
    (génération de document, envoi en signature — risque 14.4), la carte l'affiche (HUB-04)
    et l'admin aussi (ADM-05).
    """
    sync_at = ligne.sync_at
    if sync_at.tzinfo is None:
        # SQLite restitue des horodatages naïfs ; la base de production est en `timestamptz`
        # et l'application travaille en UTC (`DATABASE.md` §1).
        sync_at = sync_at.replace(tzinfo=UTC)
    age = (datetime.now(UTC) - sync_at).total_seconds()
    return FraicheurOut(
        sync_at=sync_at,
        sync_source=ligne.sync_source,  # type: ignore[arg-type]
        age_secondes=age,
        perimee=age > seuil_secondes,
        seuil_secondes=seuil_secondes,
    )


# --- Écriture ---------------------------------------------------------------------------


def _appliquer_identite_serveur(payload: dict[str, Any], etude: Any) -> dict[str, Any]:
    """Réécrit le bloc `etude` du payload depuis la base (MET-13).

    Le numéro d'étude et l'identifiant de transaction appartiennent à la ligne `etudes` ;
    les recopier dans le payload le rend auto-portant pour l'export (MET-12), mais l'éditeur
    JSON ne doit surtout pas devenir une **seconde voie d'attribution du numéro**. Ce qui
    est fourni pour ces deux champs est donc ignoré et remplacé, exactement comme les champs
    calculés (MET-06).
    """
    fusionne = dict(payload)
    fusionne["etude"] = {"numero": etude.numero, "hubspot_deal_id": etude.hubspot_deal_id}
    return fusionne


def remplacer(
    db: Session,
    *,
    etude_id: int,
    payload: dict[str, Any],
    principal: Principal,
    source: str = SOURCE_ADMIN,
    request: Any = None,
) -> EtudeJson:
    """Valide, recalcule et persiste le JSON d'une étude (ADM-05, MET-06, MET-07).

    Séquence (`ARCHITECTURE.md` §2.1) : la permission est contrôlée par la garde du routeur,
    le travail se fait dans la transaction ouverte par `get_db`, l'audit la rejoint par
    `flush`. Un échec de validation lève **avant** toute écriture : pas d'écriture partielle.

    Crée la ligne `etudes_json` si l'étude n'en a pas encore : `PUT` pose l'état voulu,
    qu'il ait ou non un prédécesseur.
    """
    etude = etudes.obtenir(db, etude_id)

    charge = _appliquer_identite_serveur(payload, etude)
    # Métadonnées de fraîcheur (MET-08) posées par le serveur : une provenance déclarée par
    # le client ne prouverait rien.
    horodatage = datetime.now(UTC)
    charge["sync"] = {"updated_at": horodatage.isoformat(), "source": source}
    charge["schema_version"] = SCHEMA_VERSION_COURANTE

    modele = valider_payload(charge, version=SCHEMA_VERSION_COURANTE)
    charge_normalisee = payload_normalise(modele)

    ligne = chercher(db, etude_id)
    creation = ligne is None
    if ligne is None:
        ligne = EtudeJson(etude_id=etude_id)
        db.add(ligne)

    ligne.payload = charge_normalisee
    ligne.schema_version = SCHEMA_VERSION_COURANTE
    ligne.sync_source = source
    ligne.sync_at = horodatage
    db.flush()

    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_JSON_EDITION,
        cible_type=audit.CIBLE_ETUDE,
        cible_id=str(etude_id),
        details={
            "numero": etude.numero,
            "creation": creation,
            "source": source,
            "schema_version": SCHEMA_VERSION_COURANTE,
            # Empreinte du contenu plutôt que le contenu : le JSON d'étude porte des
            # identifiants de contacts (NFR-05) et pèse lourd. Ces compteurs suffisent à
            # reconstituer ce qui a changé d'une entrée d'audit à la suivante.
            "nb_phases": len(modele.phases),
            "nb_livrables": len(modele.livrables),
            "nb_intervenants": len(modele.personnes.intervenants),
            "prix_total": modele.totaux.prix_total,
            "nb_jeh_total": modele.totaux.nb_jeh_total,
        },
        request=request,
    )
    return ligne


def resynchroniser(
    db: Session,
    *,
    etude_id: int,
    principal: Principal,
    request: Any = None,
) -> EtudeJson:
    """Resynchronise le JSON d'étude depuis HubSpot (MET-09, HUB-04, ADM-05).

    TODO(Lot 1 — MET-09, §15.5) : la répartition **champ par champ** entre données
    synchronisées depuis HubSpot et données saisies dans ETIC Docs n'est pas tranchée ;
    voir CAHIER_DES_CHARGES.md §15. Sans cet arbitrage, toute implémentation choisit
    arbitrairement quels champs saisis à la main sont écrasés par HubSpot — c'est-à-dire
    quels devis perdent leurs phases à la première synchronisation. Un stub qui échoue
    franchement est préférable.

    Ce qui est **déjà acquis** : le bloc Personnes, les données de transaction et le numéro
    d'étude viennent de HubSpot ; le numéro est dérivé par
    `numero_etude.extraire_numero_etude(dealname)` (MET-13) ; un écart avec le numéro en
    base est signalé par `numero_etude.verifier_numero_inchange` **sans renumérotation**
    (MET-15) ; l'opération est journalisée (`json.resynchronisation`, NFR-04) ; une
    indisponibilité de HubSpot produit un état dégradé sans écriture partielle (NFR-06).
    """
    etudes.obtenir(db, etude_id)
    raise not_implemented(
        "La resynchronisation du JSON d'étude avec HubSpot n'est pas encore disponible : la "
        "répartition des champs entre HubSpot et ETIC Docs n'est pas arrêtée (cahier des "
        "charges §15.5).",
        exigence="MET-09",
        section_ouverte="§15.5",
        etude_id=etude_id,
    )

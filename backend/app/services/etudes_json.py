"""JSON d'étude — lecture, édition libre et resynchronisation HubSpot (ADM-05, MET-09, MET-17).

Ce module est le seul chemin d'écriture du JSON d'étude (DATA-01). Toute écriture passe par
`schemas/etude_json.valider_payload()`, qui valide **et** recalcule (MET-06, MET-07), puis
est journalisée (NFR-04). Les colonnes dénormalisées `schema_version`, `sync_source` et
`sync_at` sont maintenues cohérentes avec le payload à chaque écriture (`DATABASE.md` §4.2).

**Périmètre de la resynchronisation (MET-09).** Elle écrit ce que HubSpot détient et ne touche à
rien d'autre : l'identité de l'étude, le bloc Personnes (§5.4.5) et les blocs `transaction`
(montants) et `dates`. Les frais de gestion et l'éco-participation fixés depuis la carte
(`frais_saisis`) priment sur la propriété de la transaction ; à défaut des deux, le
**pourcentage par défaut** des Paramètres s'applique au prix total signé (§5.4.4, décision §15.8,
amendée le 2026-10-04). Les **taux de rétribution** des intervenants et les frais fixés sont
reportés : ils appartiennent à ETIC Docs (GEN-08, carte), pas au CRM. Synthèse, phases,
livrables et éléments client viennent du phasage (PHA-06) : les écraser depuis HubSpot ferait
perdre un devis à la première synchronisation.

**Édition libre (MET-17, ADM-05).** Un administrateur `eticdocs.manage` corrige **tout bloc**,
y compris ceux dont HubSpot fait foi ; seule l'identité de l'étude reste détenue par le serveur
(MET-13). Une correction vaut **jusqu'à la prochaine écriture du bloc par sa provenance**. Pour
un bloc dont HubSpot fait foi (`transaction`, `dates`, `personnes`), cette prochaine écriture
est la resynchronisation qui précède **toute** action (MET-10) : une correction de ces blocs
n'atteint donc jamais un document généré, elle ne vaut que pour la lecture et l'export. Seuls
les blocs du phasage et les taux de rétribution, que HubSpot ne porte pas, gardent une
correction jusqu'à la génération. Avant l'enregistrement, `simuler_edition` annonce les
incohérences que la modification créerait (`services/coherence_json.py`) ; l'écriture les
consigne, et une resynchronisation ultérieure les lève en rétablissant les blocs HubSpot.
HubSpot indisponible, l'édition reste possible : le contrôle est sauté et journalisé — une
donnée fausse ne doit pas bloquer une correction.

**Verrou optimiste.** L'édition remplace tout le payload par celui que l'administrateur a
chargé. Elle porte donc le `updated_at` qu'il a lu (`updated_at_lu`) ; si le JSON a été écrit
depuis par une autre voie, elle est refusée (`409`, raison `json_modifie_entre_temps`) plutôt
que d'effacer en silence un phasage appliqué ou une rétribution confirmée entre-temps.

**Fraîcheur (MET-08).** Le bloc `sync` et les colonnes `sync_at` / `sync_source` datent
la **dernière lecture de HubSpot**, pas la dernière écriture : une édition les conserve tels
quels. Sans quoi une simple correction de synthèse ferait paraître « à jour » une étude dont
les données HubSpot sont périmées. La date de la dernière écriture reste lisible dans
`etudes_json.updated_at` et dans l'audit. Seule exception : un JSON créé par l'admin avant
toute synchronisation porte `source = "admin"` et la date de sa création — il n'a rien lu de
HubSpot, et sa provenance le dit.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.orm import Session, object_session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core.constants import INCOHERENCE_TRANSACTION_INTROUVABLE
from app.core.errors import CODE_NOT_FOUND, AppError, champ_refuse, conflict, not_found
from app.core.horloge import en_utc
from app.integrations.base import SERVICE_HUBSPOT, IntegrationError
from app.integrations.hubspot import ContactAssocie, HubSpotClient
from app.models import Etude, EtudeJson
from app.schemas.etude import EtudeJsonOut, FraicheurOut
from app.schemas.etude_json import (
    SCHEMA_VERSION_COURANTE,
    EtudeJsonV3,
    payload_normalise,
    valider_payload,
)
from app.services import audit, coherence_json, etudes, incoherences, parametres

logger = logging.getLogger(__name__)

SOURCE_ADMIN: Final[str] = "admin"
SOURCE_HUBSPOT: Final[str] = "hubspot"

#: `details.raison` du `409` d'une édition faite sur une version périmée du JSON (verrou
#: optimiste) : chaîne machine stable, sur laquelle l'admin propose de recharger.
RAISON_JSON_MODIFIE_ENTRE_TEMPS: Final[str] = "json_modifie_entre_temps"

#: `details.errors[0].type` d'une édition sans `updated_at_lu` alors que l'étude a un JSON.
TYPE_VERSION_LUE_REQUISE: Final[str] = "version_lue_requise"

#: Seuil de fraîcheur **par défaut** (MET-08) : 24 h, réglable par le paramètre
#: `seuil.fraicheur_heures` (ADM-04, voir `seuil_fraicheur_secondes`).
#:
#: Ce seuil ne sert qu'à *signaler* une donnée périmée (HUB-04, ADM-05), jamais à la rafraîchir
#: tout seul : le JSON se resynchronise à l'action (MET-10) ou sur demande, jamais
#: automatiquement (§5.4.4).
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


def modele_valide(ligne: EtudeJson) -> EtudeJsonV3:
    """Relit le payload persisté avec le schéma de **sa** version (MET-07).

    Un payload en base non conforme produit `json_schema_invalid` (422) plutôt qu'une
    réponse tronquée ou un 500 : la corruption est visible et localisable.
    """
    return valider_payload(ligne.payload, version=ligne.schema_version)


def seuil_fraicheur_secondes(db: Session | None) -> float:
    """Seuil de péremption en secondes : le paramètre `seuil.fraicheur_heures`, sinon 24 h.

    Une valeur illisible en base (écrite hors API : `PUT /parametres` la refuse) est journalisée
    et remplacée par le défaut — le contrôle de fraîcheur ne doit pas tomber en panne pour un
    réglage.
    """
    if db is None:
        return SEUIL_FRAICHEUR_SECONDES
    heures = parametres.valeur(db, parametres.CLE_SEUIL_FRAICHEUR_HEURES)
    if heures is None:
        return SEUIL_FRAICHEUR_SECONDES
    if not parametres.seuil_heures_valide(heures):
        logger.warning(
            "seuil de fraîcheur paramétré illisible, repli sur 24 h",
            extra={"cle": parametres.CLE_SEUIL_FRAICHEUR_HEURES},
        )
        return SEUIL_FRAICHEUR_SECONDES
    return float(heures) * 3600.0


def fraicheur(ligne: EtudeJson, *, seuil_secondes: float | None = None) -> FraicheurOut:
    """Fraîcheur du JSON et verdict de péremption, pour l'affichage (MET-08).

    Service dédié et sans effet de bord : la carte l'affiche (HUB-04) et l'admin aussi
    (ADM-05). Il n'autorise aucune action — avant une action, le JSON est resynchronisé
    (MET-10, risque 14.4).

    L'âge est celui de la **dernière synchronisation HubSpot** (`sync_at`, qu'une édition ne
    fait pas avancer). Sans `seuil_secondes` explicite, le seuil est lu dans les paramètres par
    la session de la ligne (`seuil_fraicheur_secondes`) : les appelants n'ont pas à la passer.
    """
    if seuil_secondes is None:
        seuil_secondes = seuil_fraicheur_secondes(object_session(ligne))
    sync_at = en_utc(ligne.sync_at)
    age = (datetime.now(UTC) - sync_at).total_seconds()
    return FraicheurOut(
        sync_at=sync_at,
        sync_source=ligne.sync_source,  # type: ignore[arg-type]
        age_secondes=age,
        perimee=age > seuil_secondes,
        seuil_secondes=seuil_secondes,
    )


def sortie(ligne: EtudeJson, modele: EtudeJsonV3 | None = None) -> EtudeJsonOut:
    """JSON d'étude tel que le servent l'admin, la carte et le contexte : payload typé et
    fraîcheur (MET-07, MET-08).

    `modele` est le payload que l'appelant vient d'écrire, déjà validé et recalculé : le
    revalider pour répondre doublerait le coût de chaque écriture. Sans lui, le payload persisté
    est relu avec le schéma de sa version (`modele_valide`).
    """
    return EtudeJsonOut(
        etude_id=ligne.etude_id,
        schema_version=ligne.schema_version,
        payload=modele if modele is not None else modele_valide(ligne),
        fraicheur=fraicheur(ligne),
        updated_at=ligne.updated_at,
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
    fusionne["etude"] = {
        "numero": etude.numero,
        "hubspot_deal_id": etude.hubspot_deal_id,
        "type_contrat": etude.type_contrat,
        "titre": etude.titre,
    }
    return fusionne


@dataclass(frozen=True, slots=True)
class _Ecriture:
    """Écriture préparée : payload validé, recalculé et normalisé, prêt à être posé.

    Préparer et écrire sont deux étapes distinctes parce que l'édition (MET-17) doit **valider
    avant** d'appeler HubSpot : une saisie invalide se refuse sans dépendre du CRM, et la
    simulation la refuse exactement comme l'enregistrement le ferait.
    """

    charge: dict[str, Any]
    modele: EtudeJsonV3
    horodatage: datetime
    source_sync: str


def _preparer(
    *, etude: Etude, ligne: EtudeJson | None, payload: dict[str, Any], source: str
) -> _Ecriture:
    """Fusionne l'identité et la fraîcheur, valide et recalcule — **sans rien écrire** (MET-07).

    Lève `json_schema_invalid` (422) si le payload est invalide : l'appelant n'a alors rien
    écrit, et rien n'a été demandé à HubSpot.
    """
    charge = _appliquer_identite_serveur(payload, etude)
    # Métadonnées de fraîcheur (MET-08) posées par le serveur : une provenance déclarée par
    # le client ne prouverait rien. Elles datent la dernière lecture de HubSpot : une édition
    # conserve celles de la ligne (voir la docstring du module).
    if source != SOURCE_HUBSPOT and ligne is not None:
        horodatage, source_sync = ligne.sync_at, ligne.sync_source
        charge["sync"] = ligne.payload.get("sync")
    else:
        horodatage, source_sync = datetime.now(UTC), source
        charge["sync"] = {"synchronise_le": horodatage.isoformat(), "source": source}
    charge["schema_version"] = SCHEMA_VERSION_COURANTE

    modele = valider_payload(charge, version=SCHEMA_VERSION_COURANTE)
    return _Ecriture(
        charge=payload_normalise(modele),
        modele=modele,
        horodatage=horodatage,
        source_sync=source_sync,
    )


def _ecrire(
    db: Session, *, etude: Etude, ligne: EtudeJson | None, ecriture: _Ecriture
) -> tuple[EtudeJson, bool]:
    """Pose une écriture préparée — chemin d'écriture **unique** du JSON d'étude.

    Édition (ADM-05) et resynchronisation (MET-09) se distinguent par ce qu'elles mettent
    dans le payload et par l'entrée d'audit qu'elles produisent, jamais par la façon dont la
    ligne est écrite : une seconde implémentation finirait par valider moins, ou par oublier
    une colonne dénormalisée.
    """
    creation = ligne is None
    if ligne is None:
        ligne = EtudeJson(etude_id=etude.id)
        db.add(ligne)

    ligne.payload = ecriture.charge
    ligne.schema_version = SCHEMA_VERSION_COURANTE
    ligne.sync_source = ecriture.source_sync
    ligne.sync_at = ecriture.horodatage
    db.flush()
    return ligne, creation


def _persister(
    db: Session,
    *,
    etude: Etude,
    ligne: EtudeJson | None,
    payload: dict[str, Any],
    source: str,
) -> tuple[EtudeJson, EtudeJsonV3, bool]:
    """Valide, recalcule et écrit en une fois — pour les appelants qui n'ont rien à intercaler.

    `ligne` est la ligne actuelle de l'étude, `None` si elle n'a pas encore de JSON : l'appelant
    l'a déjà lue. Lève **avant** toute écriture si le payload est invalide (MET-07) : pas d'état
    partiel.
    """
    ecriture = _preparer(etude=etude, ligne=ligne, payload=payload, source=source)
    ligne, creation = _ecrire(db, etude=etude, ligne=ligne, ecriture=ecriture)
    return ligne, ecriture.modele, creation


def pourcentages_defauts(db: Session) -> dict[str, float]:
    """Pourcentages par défaut des frais (ADM-04), en % du prix total signé (§5.4.4).

    Appliqués aux frais du bloc `transaction` que ni la carte ni la transaction HubSpot ne
    fixent (décision §15.8, amendée le 2026-10-04). Indexé par les **champs du bloc**, pour que
    le repli soit une simple recherche côté `services/coherence_json.py`.
    """
    return {
        "montant_frais_gestion": parametres.pourcentage_frais_gestion_defaut(db),
        "montant_eco_participation": parametres.pourcentage_eco_participation_defaut(db),
    }


def _empreinte(modele: EtudeJsonV3) -> dict[str, Any]:
    """Compteurs décrivant le contenu écrit, pour l'audit.

    Empreinte plutôt que contenu : le JSON d'étude porte des identifiants de contacts
    (NFR-05) et pèse lourd. Ces compteurs suffisent à reconstituer ce qui a changé d'une
    entrée d'audit à la suivante.
    """
    return {
        "nb_phases": len(modele.phases),
        "nb_livrables": len(modele.livrables),
        "nb_intervenants": len(modele.personnes.intervenants),
        "nb_clients": len(modele.personnes.clients),
        "prix_total": modele.totaux.prix_total,
        "nb_jeh_total": modele.totaux.nb_jeh_total,
    }


# --- Édition libre par l'administrateur (MET-17, ADM-05) --------------------------------


@dataclass(frozen=True, slots=True)
class Simulation:
    """Ce que produirait l'enregistrement d'une édition, **sans rien écrire** (MET-17).

    L'admin l'affiche dans sa confirmation : le payload tel qu'il serait persisté, champs
    calculés compris (MET-06), et les incohérences que la modification créerait.
    """

    modele: EtudeJsonV3
    constats: list[incoherences.Constat] = field(default_factory=list)
    #: `["hubspot"]` quand la transaction n'a pas pu être relue : les incohérences n'ont pas
    #: pu être établies, et la liste est vide sans que cela veuille dire « aucune ».
    sources_indisponibles: list[str] = field(default_factory=list)


def _verifier_version_lue(
    ligne: EtudeJson | None, updated_at_lu: datetime | None, *, etude_id: int
) -> None:
    """Verrou optimiste : refuse une édition faite sur une autre version que la ligne actuelle.

    `updated_at` avance à chaque écriture effective, quelle qu'en soit la voie (`_ecrire`, par
    `onupdate`) : c'est le jeton de version. Les deux côtés passent par `en_utc`, la base
    pouvant rendre un horodatage naïf (SQLite) ou avec fuseau (PostgreSQL).
    """
    if ligne is None and updated_at_lu is None:
        return
    if ligne is not None and updated_at_lu is None:
        raise champ_refuse(
            "updated_at_lu",
            "La version du JSON sur laquelle porte la modification est requise.",
            type_=TYPE_VERSION_LUE_REQUISE,
            etude_id=etude_id,
        )
    actuel = None if ligne is None else en_utc(ligne.updated_at)
    lu = en_utc(updated_at_lu) if updated_at_lu is not None else None
    if actuel != lu:
        raise _conflit_version(etude_id=etude_id, lu=lu, actuel=actuel)


def _conflit_version(*, etude_id: int, lu: datetime | None, actuel: datetime | None) -> AppError:
    """`409` du verrou optimiste : le JSON a été écrit depuis la version lue."""
    return conflict(
        "Le JSON de cette étude a été modifié depuis son chargement : rechargez-le avant "
        "de reprendre la modification.",
        raison=RAISON_JSON_MODIFIE_ENTRE_TEMPS,
        etude_id=etude_id,
        updated_at_lu=None if lu is None else lu.isoformat(),
        updated_at_actuel=None if actuel is None else actuel.isoformat(),
    )


def _preparer_edition(
    db: Session, etude_id: int, payload: dict[str, Any], updated_at_lu: datetime | None
) -> tuple[Etude, EtudeJson | None, _Ecriture]:
    """Étude, ligne actuelle et écriture validée — avant tout appel à HubSpot (MET-07).

    Le verrou optimiste est vérifié ici aussi, pour refuser une version périmée dès la
    simulation ; `_ecrire_edition` le revérifie sous verrou de ligne, juste avant d'écrire.
    """
    etude = etudes.obtenir(db, etude_id)
    ligne = chercher(db, etude_id)
    _verifier_version_lue(ligne, updated_at_lu, etude_id=etude_id)
    return etude, ligne, _preparer(etude=etude, ligne=ligne, payload=payload, source=SOURCE_ADMIN)


async def _lire_pour_coherence(
    client: HubSpotClient, etude: Etude
) -> tuple[dict[str, Any], list[ContactAssocie]] | None:
    """Transaction et contacts de l'étude, ou `None` si la lecture n'a pas abouti.

    **Aucune lecture ratée ne refuse une édition** (MET-17) : corriger le JSON est précisément
    ce qu'on veut pouvoir faire quand le CRM est en panne ou que la transaction est fausse. Le
    contrôle d'incohérence est alors sauté et journalisé — « je ne sais pas » ne vaut ni
    « c'est cohérent » ni « c'est incohérent », et rien ne sera donc ni ouvert ni levé.
    """
    # `return_exceptions` : les deux lectures partent ensemble, et un échec de l'une ne doit pas
    # laisser l'autre en vol avec une exception que personne ne relit (« Task exception was never
    # retrieved »). Chaque résultat est jugé ici.
    objet, contacts = await asyncio.gather(
        etudes.lire_transaction(client, etude.hubspot_deal_id),
        client.contacts_associes(etude.hubspot_deal_id, proprietes=()),
        return_exceptions=True,
    )
    for resultat in (objet, contacts):
        if not isinstance(resultat, BaseException):
            continue
        if not isinstance(resultat, (IntegrationError, AppError)):
            raise resultat  # défaut du code, pas une indisponibilité : il doit se voir
        logger.warning(
            "cohérence du JSON d'étude non vérifiée : transaction illisible",
            extra={
                "etude_id": etude.id,
                "code": getattr(resultat, "code", "inconnu"),
                "service": getattr(resultat, "service", SERVICE_HUBSPOT),
            },
        )
        return None
    return etudes.proprietes_transaction(objet), contacts  # type: ignore[arg-type]


def _constats_coherence(
    db: Session,
    *,
    etude: Etude,
    charge: Mapping[str, Any],
    lecture: tuple[Mapping[str, Any], Sequence[ContactAssocie]],
) -> list[incoherences.Constat]:
    """Incohérences que porte ce payload, par le module qui tient aussi la référence HubSpot."""
    proprietes, contacts = lecture
    return coherence_json.constats(
        charge,
        etude=etude,
        proprietes=proprietes,
        contacts=contacts,
        pourcentages_defauts=pourcentages_defauts(db),
    )


def synchroniser_coherence(
    db: Session,
    *,
    etude: Etude,
    charge: Mapping[str, Any],
    lecture: tuple[Mapping[str, Any], Sequence[ContactAssocie]],
    request: Any,
) -> list[incoherences.Constat]:
    """Ouvre ou lève les incohérences du JSON d'après le payload **écrit** (MET-17).

    Les deux natures du JSON sont **entièrement** vérifiées ici : celles qui ne sont plus
    constatées sont levées, ce qui suffit à faire disparaître une correction corrigée. Sert à
    l'édition et à l'application d'une analyse de phasage, sur la lecture de HubSpot qui a
    servi à leur contrôle ; la resynchronisation, qui vérifie aussi d'autres natures, a la
    sienne. Rend les constats établis.
    """
    constats = _constats_coherence(db, etude=etude, charge=charge, lecture=lecture)
    incoherences.synchroniser(
        db,
        hubspot_deal_id=etude.hubspot_deal_id,
        natures_verifiees=coherence_json.NATURES_JSON,
        constats=constats,
        request=request,
    )
    return constats


async def simuler_edition(
    db: Session,
    *,
    etude_id: int,
    payload: dict[str, Any],
    updated_at_lu: datetime | None = None,
    hubspot: HubSpotClient | None = None,
) -> Simulation:
    """Simule une édition : valide, recalcule, annonce les incohérences — **sans écrire**.

    C'est ce que l'admin appelle avant d'afficher sa confirmation (MET-17). La validation est
    celle de l'enregistrement, au même appel près : une saisie invalide est donc refusée
    **avant** la confirmation, avec le même `json_schema_invalid` (422), et non après. Une
    version périmée (`updated_at_lu`) y est refusée de même, en `409`.
    """
    etude, ligne, ecriture = await run_in_threadpool(
        _preparer_edition, db, etude_id, payload, updated_at_lu
    )
    lecture = await _lire_pour_coherence(hubspot or HubSpotClient(), etude)
    if lecture is None:
        return Simulation(modele=ecriture.modele, sources_indisponibles=[SERVICE_HUBSPOT])
    constats = await run_in_threadpool(
        _constats_crees,
        db,
        etude=etude,
        precedent=None if ligne is None else ligne.payload,
        charge=ecriture.charge,
        lecture=lecture,
    )
    return Simulation(modele=ecriture.modele, constats=constats)


def _constats_crees(
    db: Session,
    *,
    etude: Etude,
    precedent: Mapping[str, Any] | None,
    charge: Mapping[str, Any],
    lecture: tuple[dict[str, Any], list[ContactAssocie]],
    apres: list[incoherences.Constat] | None = None,
) -> list[incoherences.Constat]:
    """Incohérences que l'édition **crée** (MET-17) : celles du payload édité, moins celles que
    le payload `precedent` porte déjà face à la même transaction (`constats_crees`).

    Commun à la simulation et à l'écriture, pour qu'elles annoncent la même chose. `apres` :
    les constats du payload édité, quand l'appelant vient de les établir (l'écriture).
    """
    avant = (
        []
        if precedent is None
        else _constats_coherence(db, etude=etude, charge=precedent, lecture=lecture)
    )
    if apres is None:
        apres = _constats_coherence(db, etude=etude, charge=charge, lecture=lecture)
    return coherence_json.constats_crees(avant, apres)


async def editer(
    db: Session,
    *,
    etude_id: int,
    payload: dict[str, Any],
    principal: Principal,
    updated_at_lu: datetime | None = None,
    hubspot: HubSpotClient | None = None,
    request: Any = None,
) -> tuple[EtudeJson, EtudeJsonV3]:
    """Valide, recalcule, persiste et journalise une édition **confirmée** (ADM-05, MET-17).

    Séquence (`ARCHITECTURE.md` §2.1) : la permission est contrôlée par la garde du routeur et
    la confirmation par le routeur aussi — une écriture qui arrive ici est confirmée. La
    validation lève **avant** toute écriture (MET-07) : pas d'écriture partielle.

    Les incohérences sont **recalculées ici**, jamais reprises de la simulation : la transaction
    a pu changer entre les deux, et un client ne peut pas décider de ce qui sera consigné.

    Crée la ligne `etudes_json` si l'étude n'en a pas encore : l'édition pose l'état voulu,
    qu'il ait ou non un prédécesseur. Rend la ligne écrite et son modèle validé (`sortie`).

    `updated_at_lu` est le verrou optimiste (`_verifier_version_lue`) : contrôlé avant la
    lecture de HubSpot, puis de nouveau sous verrou de ligne au moment d'écrire.
    """
    etude, ligne, ecriture = await run_in_threadpool(
        _preparer_edition, db, etude_id, payload, updated_at_lu
    )
    lecture = await _lire_pour_coherence(hubspot or HubSpotClient(), etude)
    return await run_in_threadpool(
        _ecrire_edition,
        db,
        etude=etude,
        ligne=ligne,
        ecriture=ecriture,
        lecture=lecture,
        updated_at_lu=updated_at_lu,
        principal=principal,
        request=request,
    )


def _ecrire_edition(
    db: Session,
    *,
    etude: Etude,
    ligne: EtudeJson | None,
    ecriture: _Ecriture,
    lecture: tuple[dict[str, Any], list[ContactAssocie]] | None,
    updated_at_lu: datetime | None,
    principal: Principal,
    request: Any,
) -> tuple[EtudeJson, EtudeJsonV3]:
    """Écriture d'une édition confirmée : payload, incohérences créées ou levées, audit.

    Synchrone — `editer` la passe par `run_in_threadpool`. Les incohérences rejoignent la
    transaction de l'édition (`flush`) : consignées si l'écriture aboutit, annulées avec elle
    sinon. L'entrée d'audit vient en dernier, pour citer les natures créées.

    La ligne lue avant la lecture de HubSpot est **relue sous verrou** (`FOR UPDATE` sur
    PostgreSQL) : une autre voie a pu écrire pendant l'attente, et la ligne gardée en session
    ne le montrerait pas. Le verrou tient jusqu'à la fin de la transaction, ce qui ferme la
    fenêtre entre ce contrôle et l'écriture. Si la version n'a pas changé, l'écriture préparée
    reste celle de la ligne actuelle.
    """
    if ligne is None:
        # Aucun JSON à la préparation : s'il en est apparu un depuis, c'est un conflit, pas
        # une version lue manquante.
        ligne = chercher(db, etude.id)
        if ligne is not None:
            raise _conflit_version(etude_id=etude.id, lu=None, actuel=en_utc(ligne.updated_at))
    else:
        db.refresh(ligne, with_for_update=True)
        _verifier_version_lue(ligne, updated_at_lu, etude_id=etude.id)

    # Payload remplacé par l'édition : l'audit ne cite que les incohérences qu'elle crée, comme
    # la simulation (`_constats_crees`), pas celles que le JSON portait déjà.
    precedent = None if ligne is None else ligne.payload
    ligne, creation = _ecrire(db, etude=etude, ligne=ligne, ecriture=ecriture)

    natures: list[str] = []
    if lecture is not None:
        constats = synchroniser_coherence(
            db, etude=etude, charge=ecriture.charge, lecture=lecture, request=request
        )
        crees = _constats_crees(
            db,
            etude=etude,
            precedent=precedent,
            charge=ecriture.charge,
            lecture=lecture,
            apres=constats,
        )
        natures = [constat.nature for constat in crees]

    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_JSON_EDITION,
        cible_type=audit.CIBLE_ETUDE,
        cible_id=str(etude.id),
        details={
            "numero": etude.numero,
            "creation": creation,
            "source": SOURCE_ADMIN,
            "schema_version": SCHEMA_VERSION_COURANTE,
            "incoherences": natures,
            "coherence_verifiee": lecture is not None,
            **_empreinte(ecriture.modele),
        },
        request=request,
    )
    return ligne, ecriture.modele


# --- Resynchronisation HubSpot (MET-09) -------------------------------------------------


@dataclass(frozen=True, slots=True)
class Resynchronisation:
    """Issue d'une resynchronisation : la ligne écrite et son modèle validé (`sortie`).

    L'appelant qui a encore besoin de la transaction — l'analyse du phasage (PHA-04), le
    contexte d'une génération (GEN-01) — la redemande au client HubSpot passé ici, qui l'a
    gardée en mémoire (`HubSpotClient`) : rien n'est relu.
    """

    ligne: EtudeJson
    modele: EtudeJsonV3


async def resynchroniser(
    db: Session,
    *,
    etude_id: int,
    principal: Principal,
    hubspot: HubSpotClient | None = None,
    transaction: dict[str, Any] | None = None,
    natures_levees: tuple[str, ...] = (),
    request: Any = None,
) -> Resynchronisation:
    """Resynchronise le JSON d'étude depuis HubSpot (MET-09, HUB-04, ADM-05, INT-01).

    Périmètre écrit : identité de l'étude, **bloc Personnes** (§5.4.5), blocs `transaction`
    et `dates` (§5.4.4). Synthèse, phases, livrables et éléments client viennent du
    phasage et sont **préservés tels quels** — les écraser depuis HubSpot ferait perdre un
    devis à chaque synchronisation —, de même que les **taux de rétribution** des intervenants
    encore associés, qui appartiennent à la génération de la proposition commerciale (GEN-08).

    Une correction d'administrateur portant sur ces blocs (MET-17) est donc reprise ici, et
    l'incohérence `json_divergent` qu'elle avait ouverte est **levée** par le contrôle qui suit
    l'écriture : c'est la même comparaison qui l'avait ouverte (`services/coherence_json.py`).

    Séquence : lecture et **contrôle de cohérence d'abord**, écriture ensuite. Une étude dont la
    transaction a été renommée ou dont le type de contrat ne correspond plus (§5.1.1, MET-15)
    n'est pas synchronisée : l'incohérence est consignée — et validée, puisque le refus annule
    la transaction — puis l'erreur correspondante est levée. Aucune écriture n'a eu lieu avant ;
    c'est ce qui rend ce `commit` anticipé sûr (`incoherences.consigner_avant_refus`).

    Une transaction **introuvable** — `404`, ou fusionnée dans une autre — est consignée de même
    (`transaction_introuvable`), sans rien conclure des autres natures, puis refusée. Quand
    l'appelant fournit `transaction`, il a pu écrire avant : rien n'est alors validé, le refus
    annule tout.

    `transaction` : la transaction lue par un appelant qui a déjà écrit (création, alignement,
    rattachement) — elle n'est pas relue, et suspend la validation anticipée ci-dessus.
    `natures_levees` : natures que l'appelant a vérifiées sans écart (la création : plus de
    doublon), levées avec celles de la resynchronisation, en une seule lecture des incohérences
    ouvertes. Rend la ligne écrite et son modèle validé (`Resynchronisation`) ; la transaction
    lue reste dans la mémoire du client (`HubSpotClient`).

    Les accès base passent par `run_in_threadpool` — SQLAlchemy est synchrone, et la boucle
    d'événements ne doit attendre que HubSpot : lecture de l'étude, puis toute l'écriture en une
    seule étape (`_ecrire_resynchronisation`).
    """
    etude = await run_in_threadpool(etudes.obtenir, db, etude_id)

    client = hubspot or HubSpotClient()
    # Les contacts sont lus **en même temps** que la transaction : les deux lectures sont
    # indépendantes, et les enchaîner faisait attendre l'une derrière l'autre à chaque
    # « Rafraîchir la synchro ». Si le contrôle de cohérence refuse, la lecture des contacts est
    # abandonnée sans effet — ce n'est qu'une lecture.
    # Seuls l'identifiant et les libellés d'association servent : `proprietes=()` épargne la
    # lecture groupée des contacts — un appel HubSpot, et des données personnelles sans usage.
    lecture_contacts = asyncio.ensure_future(
        client.contacts_associes(etude.hubspot_deal_id, proprietes=())
    )
    try:
        objet = (
            transaction
            if transaction is not None
            else await _lire_ou_consigner(db, client, etude=etude, request=request)
        )
        introuvable = etudes.constat_transaction_introuvable(etude, objet)
        if introuvable is not None:
            if transaction is None:
                await run_in_threadpool(
                    _consigner_introuvable, db, etude=etude, constat=introuvable, request=request
                )
            raise etudes.transaction_fusionnee(etude, introuvable)
        ecarts = etudes.ecarts_etude(etude, objet)
        if ecarts:
            await run_in_threadpool(
                incoherences.consigner_avant_refus,
                db,
                hubspot_deal_id=etude.hubspot_deal_id,
                natures_verifiees=incoherences.NATURES_ETUDE_EXISTANTE,
                constats=[
                    incoherences.Constat.depuis_ecart(ecart, etude_id=etude.id) for ecart in ecarts
                ],
                request=request,
            )
            logger.warning(
                "resynchronisation refusée : étude incohérente avec sa transaction",
                extra={"etude_id": etude.id, "natures": [ecart.nature for ecart in ecarts]},
            )
            raise ecarts[0].erreur
        contacts = await lecture_contacts
    finally:
        if not lecture_contacts.done():
            lecture_contacts.cancel()
        # Attendue dans tous les cas : une tâche abandonnée dont l'exception n'est jamais relue
        # finit en avertissement « Task exception was never retrieved » dans les logs.
        await asyncio.gather(lecture_contacts, return_exceptions=True)

    ligne, modele = await run_in_threadpool(
        _ecrire_resynchronisation,
        db,
        etude=etude,
        objet=objet,
        contacts=contacts,
        natures_levees=natures_levees,
        principal=principal,
        request=request,
    )
    return Resynchronisation(ligne=ligne, modele=modele)


def _consigner_introuvable(
    db: Session, *, etude: Etude, constat: incoherences.Constat, request: Any
) -> None:
    incoherences.consigner_avant_refus(
        db,
        hubspot_deal_id=etude.hubspot_deal_id,
        natures_verifiees=(INCOHERENCE_TRANSACTION_INTROUVABLE,),
        constats=[constat],
        request=request,
    )
    logger.warning(
        "resynchronisation refusée : transaction introuvable dans HubSpot",
        extra={"etude_id": etude.id, "raison": constat.details.get("raison")},
    )


async def _lire_ou_consigner(
    db: Session, client: HubSpotClient, *, etude: Etude, request: Any
) -> dict[str, Any]:
    """Transaction de l'étude ; un `404` est consigné en `transaction_introuvable`, puis levé."""
    try:
        return await etudes.lire_transaction(client, etude.hubspot_deal_id)
    except AppError as erreur:
        if erreur.code == CODE_NOT_FOUND:
            await run_in_threadpool(
                _consigner_introuvable,
                db,
                etude=etude,
                constat=etudes.constat_transaction_supprimee(etude),
                request=request,
            )
        raise


def _ecrire_resynchronisation(
    db: Session,
    *,
    etude: Etude,
    objet: dict[str, Any],
    contacts: list[ContactAssocie],
    natures_levees: tuple[str, ...],
    principal: Principal,
    request: Any,
) -> tuple[EtudeJson, EtudeJsonV3]:
    """Écriture d'une resynchronisation vérifiée sans écart : incohérences levées, identité,
    JSON d'étude et audit. Synchrone — `resynchroniser` la passe par `run_in_threadpool`.

    Les incohérences sont alignées **en une fois** : la vérification de l'étude a abouti sans
    écart (natures `NATURES_ETUDE_EXISTANTE` et `natures_levees` levées), et les natures du JSON
    sont établies sur la charge préparée, qui est exactement ce qui est écrit. Les blocs HubSpot
    valent alors de nouveau la transaction, donc `json_divergent` se lève ; le phasage, lui, n'a
    pas bougé et peut rester incohérent.
    """
    proprietes = etudes.proprietes_transaction(objet)
    defauts = pourcentages_defauts(db)
    # Sans écart, le nom se dérive : seul le libellé peut avoir changé, et HubSpot en fait foi.
    etude.titre = etudes.identifiant_transaction(objet).titre
    ligne_actuelle = chercher(db, etude.id)
    payload = dict(ligne_actuelle.payload) if ligne_actuelle is not None else {}
    payload.update(
        coherence_json.blocs_hubspot(
            proprietes, contacts, payload=payload, pourcentages_defauts=defauts
        )
    )

    ecriture = _preparer(etude=etude, ligne=ligne_actuelle, payload=payload, source=SOURCE_HUBSPOT)
    ligne, creation = _ecrire(db, etude=etude, ligne=ligne_actuelle, ecriture=ecriture)
    modele = ecriture.modele

    incoherences.synchroniser(
        db,
        hubspot_deal_id=etude.hubspot_deal_id,
        natures_verifiees=(
            *incoherences.NATURES_ETUDE_EXISTANTE,
            *natures_levees,
            *coherence_json.NATURES_JSON,
        ),
        constats=coherence_json.constats(
            ecriture.charge,
            etude=etude,
            proprietes=proprietes,
            contacts=contacts,
            pourcentages_defauts=defauts,
        ),
        request=request,
    )

    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_JSON_RESYNCHRONISATION,
        cible_type=audit.CIBLE_ETUDE,
        cible_id=str(etude.id),
        details={
            "numero": etude.numero,
            "type_contrat": etude.type_contrat,
            "creation": creation,
            "hubspot_deal_id": etude.hubspot_deal_id,
            "nb_contacts_associes": len(contacts),
            "montant_transaction": modele.transaction.montant,
            **_empreinte(modele),
        },
        request=request,
    )
    return ligne, modele


# --- Application d'une analyse de phasage confirmée (PHA-06) ----------------------------

#: Blocs du JSON d'étude dont le **phasage** fait foi (§5.4) : ceux qu'une application
#: confirmée remplace **intégralement**, et ceux-là seuls. Le bloc `phasage` (analyse
#: appliquée, date, fichier source) est écrit à part, depuis l'analyse elle-même.
BLOCS_PHASAGE: Final[tuple[str, ...]] = ("synthese", "phases", "livrables", "elements_client")


def payload_avec_phasage(
    ligne: EtudeJson | None, blocs: Mapping[str, Any], *, phasage: Mapping[str, Any]
) -> dict[str, Any]:
    """Payload courant dont les blocs de provenance phasage sont **intégralement** remplacés.

    Remplacement et non fusion (PHA-06) : une phase, un livrable ou un élément client qu'une
    analyse précédente avait posés et que la nouvelle ne cite plus doit disparaître. Une fusion
    laisserait des phases fantômes dans le devis. Les blocs dont HubSpot fait foi, eux, ne sont
    pas touchés — c'est la contrepartie exacte de MET-09, qui ne touche pas à ceux-ci.
    """
    charge = dict(ligne.payload) if ligne is not None else {}
    for bloc in BLOCS_PHASAGE:
        charge[bloc] = blocs[bloc]
    charge["phasage"] = dict(phasage)
    return charge


def projeter_phasage(
    db: Session, *, etude_id: int, blocs: Mapping[str, Any], phasage: Mapping[str, Any]
) -> tuple[Etude, EtudeJson | None, _Ecriture]:
    """Prépare l'application sans rien écrire : c'est **l'aperçu** de PHA-06.

    Aperçu et application passent par la même préparation, donc par la même validation
    (MET-07) et les mêmes recalculs (MET-06) : l'aperçu ne peut pas montrer des totaux que
    l'écriture ne produirait pas. La ligne peut être absente — une étude sans JSON — mais ne
    l'est pas en pratique : la resynchronisation qui précède l'action (MET-10) l'a créée.
    """
    etude = etudes.obtenir(db, etude_id)
    ligne = chercher(db, etude_id)
    charge = payload_avec_phasage(ligne, blocs, phasage=phasage)
    # `source` n'est lu que pour une ligne absente : une application conserve la fraîcheur
    # HubSpot de la ligne (MET-08), elle n'a rien relu du CRM.
    return etude, ligne, _preparer(etude=etude, ligne=ligne, payload=charge, source=SOURCE_ADMIN)


def appliquer_phasage(
    db: Session,
    *,
    etude_id: int,
    blocs: Mapping[str, Any],
    phasage: Mapping[str, Any],
    principal: Principal,
    request: Any = None,
) -> tuple[EtudeJson, EtudeJsonV3]:
    """Écrit les blocs de provenance phasage d'une analyse confirmée (PHA-06) et journalise.

    Synchrone : l'appelant l'a déjà fait précéder de la resynchronisation (MET-10) et du
    contrôle de cohérence (PHA-04), qui sont, eux, asynchrones. Rien n'est demandé à HubSpot
    ici : tout ce qu'il fallait en savoir a été lu avant, et refaire une lecture à l'écriture
    ferait dépendre l'application d'un CRM qui vient d'être interrogé.

    Passe par `_ecrire` comme l'édition et la resynchronisation : chemin d'écriture unique du
    JSON d'étude (DATA-01), donc mêmes colonnes dénormalisées et même validation.
    """
    etude, ligne, ecriture = projeter_phasage(db, etude_id=etude_id, blocs=blocs, phasage=phasage)
    ligne, creation = _ecrire(db, etude=etude, ligne=ligne, ecriture=ecriture)
    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_PHASAGE_APPLICATION,
        cible_type=audit.CIBLE_ETUDE,
        cible_id=str(etude.id),
        details={
            "numero": etude.numero,
            "creation": creation,
            "analyse_id": phasage.get("analyse_id"),
            "fichier": phasage.get("fichier"),
            **_empreinte(ecriture.modele),
        },
        request=request,
    )
    return ligne, ecriture.modele


# --- Confirmation des taux de rétribution (GEN-08) --------------------------------------


def payload_avec_retribution(
    ligne: EtudeJson | None, *, taux: Mapping[str, float]
) -> dict[str, Any]:
    """Payload courant dont **les seuls taux de rétribution** changent (GEN-08).

    Écriture chirurgicale, à la différence de l'application d'un phasage (PHA-06) qui remplace
    des blocs entiers : la fenêtre de rétribution ne connaît qu'une donnée par intervenant, et
    réécrire le bloc Personnes à partir d'elle effacerait les clients, que HubSpot alimente.

    Un intervenant **omis garde son taux** : la fenêtre ne remet pas à zéro ce qu'elle n'a pas
    montré. Un intervenant du bloc que `taux` ne cite pas est donc laissé tel quel, et un
    contact cité qui n'est pas dans le bloc est ignoré ici — l'appelant l'a déjà refusé
    (`services/generation.py::confirmer_retribution`), et inventer une personne dans le bloc
    Personnes serait pire que de ne rien écrire.
    """
    charge = dict(ligne.payload) if ligne is not None else {}
    personnes = dict(charge.get("personnes") or {})
    intervenants = []
    for brut in personnes.get("intervenants") or []:
        personne = dict(brut) if isinstance(brut, dict) else brut
        if isinstance(personne, dict) and personne.get("hubspot_contact_id") in taux:
            personne["taux_retribution"] = taux[str(personne["hubspot_contact_id"])]
        intervenants.append(personne)
    personnes["intervenants"] = intervenants
    charge["personnes"] = personnes
    return charge


def appliquer_retribution(
    db: Session,
    *,
    etude_id: int,
    taux: Mapping[str, float],
    inhabituels: Sequence[str] = (),
    principal: Principal,
    request: Any = None,
) -> tuple[EtudeJson, EtudeJsonV3]:
    """Écrit les taux de rétribution confirmés (GEN-08) et journalise (NFR-04).

    Troisième et dernière voie d'écriture du JSON hors de l'admin (MET-17), avec la
    resynchronisation (MET-09) et l'application d'un phasage (PHA-06) — et, comme elles, elle
    passe par `_ecrire` : chemin d'écriture unique, donc même validation (MET-07), mêmes
    recalculs (MET-06) et mêmes colonnes dénormalisées (DATA-01).

    Synchrone : l'appelant a déjà fait précéder l'écriture de la resynchronisation (MET-10),
    qui est, elle, asynchrone. Rien n'est demandé à HubSpot ici.

    `inhabituels` ne change **rien** à ce qui est écrit : un taux hors de l'intervalle usuel est
    accepté (GEN-08). Il n'est là que pour l'entrée d'audit — savoir qu'un taux inhabituel a été
    confirmé, et par qui, est précisément ce que l'avertissement de l'interface laisse passer.

    Rend la ligne écrite et son modèle validé, comme `appliquer_phasage` : l'appelant sert la
    fenêtre à jour sans rien relire, avec l'identifiant d'étude qu'il a déjà.
    """
    etude = etudes.obtenir(db, etude_id)
    ligne = chercher(db, etude_id)
    charge = payload_avec_retribution(ligne, taux=taux)
    # `source` n'est lu que pour une ligne absente : une confirmation conserve la fraîcheur
    # HubSpot de la ligne (MET-08), elle n'a rien relu du CRM.
    ecriture = _preparer(etude=etude, ligne=ligne, payload=charge, source=SOURCE_ADMIN)
    ligne, creation = _ecrire(db, etude=etude, ligne=ligne, ecriture=ecriture)

    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_RETRIBUTION_CONFIRMATION,
        cible_type=audit.CIBLE_ETUDE,
        cible_id=str(etude.id),
        details={
            "numero": etude.numero,
            "creation": creation,
            # Identifiants de contact et taux : aucune autre donnée de personne (MET-18, NFR-05).
            "taux_pourcent": {
                contact: round(valeur * 100) for contact, valeur in sorted(taux.items())
            },
            "inhabituels": list(inhabituels),
            **_empreinte(ecriture.modele),
        },
        request=request,
    )
    return ligne, ecriture.modele


# --- Frais fixés depuis la carte (§5.4.4) -----------------------------------------------


def appliquer_frais(
    db: Session,
    *,
    etude_id: int,
    montants: Mapping[str, float],
    saisies: Mapping[str, Any],
    principal: Principal,
    request: Any = None,
) -> tuple[EtudeJson, EtudeJsonV3]:
    """Fige les frais saisis dans la carte, en euros, et journalise la saisie (NFR-04).

    Écriture chirurgicale, comme la rétribution : `frais_saisis` reçoit les montants, et le
    bloc `transaction` les mêmes — le montant fixé depuis la carte y prime (§5.4.4), et le
    contrôle de cohérence qui suivra une resynchronisation compare donc les mêmes valeurs.
    `saisies` (mode et valeur, tels que saisis) ne sert qu'à l'audit : « 15 % » et « 182,93 € »
    ne disent pas la même intention.

    Synchrone : l'appelant a déjà fait précéder l'écriture de la resynchronisation (MET-10).
    """
    etude = etudes.obtenir(db, etude_id)
    ligne = chercher(db, etude_id)
    charge = dict(ligne.payload) if ligne is not None else {}
    charge["frais_saisis"] = {**(charge.get("frais_saisis") or {}), **montants}
    charge["transaction"] = {**(charge.get("transaction") or {}), **montants}
    # `source` n'est lu que pour une ligne absente : la saisie conserve la fraîcheur HubSpot.
    ecriture = _preparer(etude=etude, ligne=ligne, payload=charge, source=SOURCE_ADMIN)
    ligne, creation = _ecrire(db, etude=etude, ligne=ligne, ecriture=ecriture)

    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_FRAIS_FIXATION,
        cible_type=audit.CIBLE_ETUDE,
        cible_id=str(etude.id),
        details={
            "numero": etude.numero,
            "creation": creation,
            "saisies": dict(saisies),
            "montants": dict(montants),
        },
        request=request,
    )
    return ligne, ecriture.modele

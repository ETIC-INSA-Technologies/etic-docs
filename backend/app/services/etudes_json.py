"""JSON d'étude — lecture, édition libre et resynchronisation HubSpot (ADM-05, MET-09, MET-17).

Ce module est le seul chemin d'écriture du JSON d'étude (DATA-01). Toute écriture passe par
`schemas/etude_json.valider_payload()`, qui valide **et** recalcule (MET-06, MET-07), puis
est journalisée (NFR-04). Les colonnes dénormalisées `schema_version` et `sync_at` sont
maintenues cohérentes avec le payload à chaque écriture (`DATABASE.md` §4.2).

**Périmètre de la resynchronisation (MET-09).** Elle écrit ce que HubSpot détient et ne touche à
rien d'autre : l'identité de l'étude, le bloc Personnes (§5.4.5) et les blocs `transaction`
(montants, frais compris : HubSpot en est le seul stockage, §15.39) et `dates`. Les **taux de
rétribution** des intervenants sont reportés : ils appartiennent à ETIC Docs (GEN-08), pas au
CRM. Synthèse, phases,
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

**Identifiant des livrables (MET-20).** Toute écriture passe par `_preparer`, qui attribue un
identifiant à chaque livrable qui n'en a pas et refuse un identifiant que le JSON ne portait pas ;
la réapplication d'un phasage reprend celui d'un livrable reconnu à son nom
(`reprendre_identifiants`).

**Fraîcheur (MET-08).** Le bloc `sync` et la colonne `sync_at` datent la **dernière lecture de
HubSpot**, pas la dernière écriture : seule une resynchronisation les pose, toute autre écriture
les conserve tels quels. Sans quoi une simple correction de synthèse ferait paraître « à jour »
une étude dont les données HubSpot sont périmées. Un JSON créé avant toute synchronisation (par
l'admin, par une application de phasage) n'a ni bloc `sync` ni `sync_at` : il n'a rien lu de
HubSpot, et il est tenu pour périmé. La date de la dernière écriture reste lisible dans
`etudes_json.updated_at` et dans l'audit.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Final, NamedTuple

from sqlalchemy import select
from sqlalchemy.orm import Session, object_session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core.constants import (
    ECART_REPARTITION_A_SAISIR,
    INCOHERENCE_LIVRABLES_A_RATTACHER,
    INCOHERENCE_MONTANT_INCOHERENT,
    INCOHERENCE_PHASAGE_INCOHERENT,
    INCOHERENCE_TRANSACTION_INTROUVABLE,
)
from app.core.errors import (
    CODE_NOT_FOUND,
    RAISON_CORRECTION_INCOHERENTE,
    AppError,
    champ_refuse,
    conflict,
    not_found,
)
from app.core.horloge import en_utc
from app.core.logging import HORS_JOURNAL_ERREURS
from app.core.taux import en_pourcent
from app.integrations.base import SERVICE_HUBSPOT, IntegrationError
from app.integrations.hubspot import ContactAssocie, HubSpotClient
from app.models import Document, Etude, EtudeJson, Incoherence
from app.schemas.etude import EtudeJsonOut, FraicheurOut, VerificationMontantsOut
from app.schemas.etude_json import (
    MESSAGE_JSON_INVALIDE,
    SCHEMA_VERSION_COURANTE,
    EtudeJsonV7,
    ReglesFrais,
    erreur_schema,
    payload_normalise,
    valider_payload,
)
from app.services import (
    audit,
    coherence_json,
    etudes,
    incoherences,
    lignes_hubspot,
    parametres,
    phasage_resultat,
    redaction_incoherences,
)

logger = logging.getLogger(__name__)

#: `details.raison` du `409` d'une édition faite sur une version périmée du JSON (verrou
#: optimiste) : chaîne machine stable, sur laquelle l'admin propose de recharger.
RAISON_JSON_MODIFIE_ENTRE_TEMPS: Final[str] = "json_modifie_entre_temps"

#: `details.errors[0].type` d'une édition sans `updated_at_lu` alors que l'étude a un JSON.
TYPE_VERSION_LUE_REQUISE: Final[str] = "version_lue_requise"

#: Seuil de fraîcheur **par défaut** (MET-08), réglable par le paramètre
#: `seuil.fraicheur_heures` (ADM-04, voir `seuil_fraicheur_secondes`).
#:
#: Ce seuil ne sert qu'à *signaler* une donnée périmée (HUB-04, ADM-05), jamais à la rafraîchir
#: tout seul : le JSON se resynchronise à l'action (MET-10) ou sur demande, jamais
#: automatiquement (§5.4.4).
SEUIL_FRAICHEUR_SECONDES: Final[float] = (
    float(parametres.defauts()[parametres.CLE_SEUIL_FRAICHEUR_HEURES]) * 3600.0
)

# --- Lecture ----------------------------------------------------------------------------


def chercher(db: Session, etude_id: int, *, verrou: bool = False) -> EtudeJson | None:
    """Ligne `etudes_json` d'une étude, ou `None` — ne lève pas.

    `verrou` : relue en base (pas depuis la session) et verrouillée (`FOR UPDATE` sur
    PostgreSQL) jusqu'à la fin de la transaction, pour un appelant qui réécrit le payload à
    partir de celui qu'il lit.
    """
    requete = select(EtudeJson).where(EtudeJson.etude_id == etude_id)
    if verrou:
        requete = requete.with_for_update().execution_options(populate_existing=True)
    return db.execute(requete).scalar_one_or_none()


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


def modele_valide(ligne: EtudeJson) -> EtudeJsonV7:
    """Relit le payload persisté avec le schéma de **sa** version (MET-07).

    Un payload en base non conforme produit `json_schema_invalid` (422) plutôt qu'une
    réponse tronquée ou un 500 : la corruption est visible et localisable.
    """
    return valider_payload(ligne.payload, version=ligne.schema_version)


def modele_en_base(db: Session, etude_id: int) -> EtudeJsonV7 | None:
    """Le JSON d'étude en base, validé (`modele_valide`) ; `None` sans JSON d'étude."""
    ligne = chercher(db, etude_id)
    return None if ligne is None else modele_valide(ligne)


def seuil_fraicheur_secondes(db: Session | None) -> float:
    """Seuil de péremption en secondes : le paramètre `seuil.fraicheur_heures`, sinon son défaut.

    Une valeur illisible en base (écrite hors API : `PUT /parametres` la refuse) est journalisée
    et remplacée par le défaut (`parametres.seuil_fraicheur_heures`) — le contrôle de fraîcheur
    ne doit pas tomber en panne pour un réglage. Sans session (ligne détachée), le défaut.
    """
    if db is None:
        return SEUIL_FRAICHEUR_SECONDES
    return parametres.seuil_fraicheur_heures(db) * 3600.0


def fraicheur(ligne: EtudeJson, *, seuil_secondes: float | None = None) -> FraicheurOut:
    """Fraîcheur du JSON et verdict de péremption, pour l'affichage (MET-08).

    Service dédié et sans effet de bord : la carte l'affiche (HUB-04) et l'admin aussi
    (ADM-05). Il n'autorise aucune action — avant une action, le JSON est resynchronisé
    (MET-10, risque 14.4).

    L'âge est celui de la **dernière synchronisation HubSpot** (`sync_at`, qu'une édition ne
    fait pas avancer). Un JSON jamais synchronisé n'a pas d'âge et est **périmé** : rien de ce
    qu'il porte n'a été lu dans HubSpot. Sans `seuil_secondes` explicite, le seuil est lu dans
    les paramètres par la session de la ligne (`seuil_fraicheur_secondes`) : les appelants
    n'ont pas à la passer.
    """
    if seuil_secondes is None:
        seuil_secondes = seuil_fraicheur_secondes(object_session(ligne))
    sync_at = None if ligne.sync_at is None else en_utc(ligne.sync_at)
    age = None if sync_at is None else (datetime.now(UTC) - sync_at).total_seconds()
    return FraicheurOut(
        sync_at=sync_at,
        age_secondes=age,
        perimee=age is None or age > seuil_secondes,
        seuil_secondes=seuil_secondes,
    )


def sortie(ligne: EtudeJson, modele: EtudeJsonV7 | None = None) -> EtudeJsonOut:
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
        verification_montants=verification_montants(ligne.payload),
    )


def verification_montants(payload: Mapping[str, Any] | None) -> VerificationMontantsOut | None:
    """L'avertissement « vérification des montants impossible » du JSON d'étude (§15.37) —
    `None` si rien ne manque, sans JSON, et pour une convention cadre. Le même pour l'admin
    (`sortie`) et pour la carte (son contexte)."""
    if not payload:
        return None
    return redaction_incoherences.verification_montants(
        coherence_json.montants_non_renseignes(payload)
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
    modele: EtudeJsonV7


def _preparer(
    db: Session,
    *,
    etude: Etude,
    ligne: EtudeJson | None,
    payload: dict[str, Any],
    synchronisation: bool = False,
    documents_livrable: Sequence[coherence_json.DocumentLivrable] | None = None,
) -> _Ecriture:
    """Fusionne l'identité et la fraîcheur, valide et recalcule — **sans rien écrire** (MET-07).

    `synchronisation` : l'écriture vient d'une lecture de HubSpot (MET-09), qui seule pose le
    bloc `sync`. Toute autre écriture conserve celui de la ligne — ou son absence.
    `documents_livrable` : ceux de l'étude, quand l'appelant les a déjà lus pour son contrôle de
    cohérence (`lire_referentiel`) ; relus sinon.

    Lève `json_schema_invalid` (422) si le payload est invalide : l'appelant n'a alors rien
    écrit, et rien n'a été demandé à HubSpot.
    """
    charge = _appliquer_identite_serveur(payload, etude)
    # Métadonnées de fraîcheur (MET-08) posées par le serveur : un bloc `sync` envoyé par le
    # client ne prouverait rien. Elles datent la dernière lecture de HubSpot : une édition
    # conserve celles de la ligne (voir la docstring du module).
    if synchronisation:
        charge["sync"] = {"synchronise_le": datetime.now(UTC).isoformat()}
    else:
        charge["sync"] = None if ligne is None else ligne.payload.get("sync")
    charge["schema_version"] = SCHEMA_VERSION_COURANTE

    modele = valider_payload(charge, version=SCHEMA_VERSION_COURANTE)
    if documents_livrable is None:
        documents_livrable = documents_de_livrable(db, etude.id)
    _attribuer_identifiants(
        modele, connus=identifiants_livrables(ligne) | identifiants_cites(documents_livrable)
    )
    return _Ecriture(charge=payload_normalise(modele), modele=modele)


# --- Identifiant des livrables (MET-20) -------------------------------------------------

#: `details.errors[].type` d'un identifiant de livrable que le JSON ne portait pas.
TYPE_IDENTIFIANT_INCONNU: Final[str] = "identifiant_livrable_inconnu"


def identifiants_livrables(ligne: EtudeJson | None) -> set[str]:
    """Identifiants des livrables du JSON persisté — ceux qu'une écriture peut reprendre."""
    if ligne is None:
        return set()
    livrables = ligne.payload.get("livrables")
    if not isinstance(livrables, list):
        return set()
    return {
        str(livrable["id"])
        for livrable in livrables
        if isinstance(livrable, dict) and livrable.get("id")
    }


def identifiants_cites(documents_livrable: Sequence[coherence_json.DocumentLivrable]) -> set[str]:
    """Identifiants de livrable que citent les documents de l'étude (`documents_de_livrable`).

    Un livrable retiré du JSON reste cité par son PVFR (MET-20) : une écriture qui le restaure
    avec son identifiant — une ancienne version du JSON recollée — doit être acceptée, et c'est
    ce qui lève le signalement de l'orphelin.
    """
    return {document.livrable_id for document in documents_livrable}


def synchroniser_livrables(db: Session, *, etude: Etude, request: Any = None) -> None:
    """Ouvre, met à jour ou lève la seule incohérence `livrables_a_rattacher` de l'étude, d'après
    son JSON en base et ses documents de livrable — sans HubSpot, qu'elle ne compare pas.

    Pour un geste qui change un document sans écrire le JSON : le rattachement d'un document à
    un autre livrable (MET-20), qui lève le signalement de l'orphelin.
    """
    ligne = chercher(db, etude.id)
    payload = {} if ligne is None else ligne.payload
    incoherences.synchroniser(
        db,
        hubspot_deal_id=etude.hubspot_deal_id,
        natures_verifiees=(INCOHERENCE_LIVRABLES_A_RATTACHER,),
        constats=coherence_json.constats_livrables(
            payload, etude=etude, documents_livrable=documents_de_livrable(db, etude.id)
        ),
        request=request,
    )


def documents_de_livrable(db: Session, etude_id: int) -> list[coherence_json.DocumentLivrable]:
    """Documents de l'étude qui désignent un livrable (MET-20), pour le contrôle de l'orphelin
    (`coherence_json.constats_livrables`) et les identifiants qu'une écriture peut reprendre."""
    lignes = db.execute(
        select(Document.id, Document.nom_fichier, Document.livrable_id)
        .where(Document.etude_id == etude_id, Document.livrable_id.is_not(None))
        .order_by(Document.id)
    )
    return [
        coherence_json.DocumentLivrable(
            document_id=document_id, nom_fichier=nom_fichier, livrable_id=livrable_id
        )
        for document_id, nom_fichier, livrable_id in lignes
    ]


def _attribuer_identifiants(modele: EtudeJsonV7, *, connus: set[str]) -> None:
    """Attribue un identifiant à chaque livrable qui n'en a pas, et refuse un identifiant que le
    JSON ne portait pas (MET-20).

    Seul ETIC Docs attribue un identifiant : une écriture ne peut que **reprendre** ceux du JSON
    persisté ou ceux que citent les documents de l'étude (`identifiants_cites`) — l'édition
    libre (MET-17) qui renomme, déplace ou restaure un livrable, la réapplication d'un phasage
    qui reconnaît un livrable à son nom (`payload_avec_phasage`). Un identifiant neuf n'est
    jamais l'un de ceux-là : un PVFR orphelin ne se retrouve pas rattaché au hasard. Un identifiant
    inventé désignerait un livrable qu'aucun PVFR n'a pu citer, ou en volerait un autre : il est
    refusé, comme un doublon l'est par le schéma. Attribuer ici, et non par une fabrique du
    schéma : la validation tourne aussi à chaque lecture, qui en tirerait un nouveau à chaque
    fois.
    """
    erreurs = [
        {
            "champ": f"livrables.{rang}.id",
            "type": TYPE_IDENTIFIANT_INCONNU,
            "message": "identifiant de livrable inconnu : retirez-le, ETIC Docs l'attribue",
        }
        for rang, livrable in enumerate(modele.livrables)
        if livrable.id is not None and livrable.id not in connus
    ]
    if erreurs:
        raise erreur_schema(
            MESSAGE_JSON_INVALIDE, schema_version=SCHEMA_VERSION_COURANTE, erreurs=erreurs
        )
    pris = {livrable.id for livrable in modele.livrables if livrable.id is not None} | connus
    for livrable in modele.livrables:
        if livrable.id is None:
            livrable.id = _nouvel_identifiant(pris)
            pris.add(livrable.id)


def _nouvel_identifiant(pris: set[str]) -> str:
    """Identifiant court, aléatoire, absent de `pris` (`MOTIF_ID_LIVRABLE`)."""
    while True:
        identifiant = secrets.token_hex(4)
        if identifiant not in pris:
            return identifiant


def _cle_nom(nom: Any) -> str:
    """Nom d'un livrable comparé sans tenir compte de la casse ni des espaces (MET-20)."""
    return "".join(str(nom).split()).casefold()


def reprendre_identifiants(anciens: Sequence[Any], nouveaux: Sequence[Any]) -> list[dict[str, Any]]:
    """Livrables d'un phasage réappliqué, chacun avec l'identifiant de l'ancien livrable de même
    nom quand ce nom est **unique des deux côtés** (MET-20, PHA-06).

    Casse et espaces ignorés. Un nom reformulé, ou porté par deux livrables d'un côté, ne
    rapproche rien : le livrable reçoit un identifiant neuf à l'écriture, plutôt que celui d'un
    homonyme pris au hasard — un PVFR désignerait sinon un autre livrable que le sien.
    """

    def par_nom(livrables: Sequence[Any]) -> dict[str, list[Mapping[str, Any]]]:
        groupes: dict[str, list[Mapping[str, Any]]] = {}
        for livrable in livrables:
            if isinstance(livrable, Mapping):
                groupes.setdefault(_cle_nom(livrable.get("nom")), []).append(livrable)
        return groupes

    avant = par_nom(anciens)
    apres = par_nom(nouveaux)
    resultat: list[dict[str, Any]] = []
    for livrable in nouveaux:
        repris = dict(livrable) if isinstance(livrable, Mapping) else livrable
        if isinstance(repris, dict):
            cle = _cle_nom(repris.get("nom"))
            homologues = avant.get(cle, [])
            unique = len(homologues) == 1 and len(apres.get(cle, [])) == 1
            repris["id"] = homologues[0].get("id") if unique else None
        resultat.append(repris)
    return resultat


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
    # Colonne recopiée du bloc `sync` : le payload est la seule source de la fraîcheur.
    sync = ecriture.modele.sync
    ligne.sync_at = None if sync is None else sync.synchronise_le
    db.flush()
    return ligne, creation


def _persister(
    db: Session,
    *,
    etude: Etude,
    ligne: EtudeJson | None,
    payload: dict[str, Any],
    synchronisation: bool,
) -> tuple[EtudeJson, EtudeJsonV7, bool]:
    """Valide, recalcule et écrit en une fois — pour les appelants qui n'ont rien à intercaler.

    `ligne` est la ligne actuelle de l'étude, `None` si elle n'a pas encore de JSON : l'appelant
    l'a déjà lue. Lève **avant** toute écriture si le payload est invalide (MET-07) : pas d'état
    partiel.
    """
    ecriture = _preparer(
        db, etude=etude, ligne=ligne, payload=payload, synchronisation=synchronisation
    )
    ligne, creation = _ecrire(db, etude=etude, ligne=ligne, ecriture=ecriture)
    return ligne, ecriture.modele, creation


def _empreinte(modele: EtudeJsonV7) -> dict[str, Any]:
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

    modele: EtudeJsonV7
    constats: list[incoherences.Constat] = field(default_factory=list)
    #: `["hubspot"]` quand la transaction n'a pas pu être relue : seuls les contrôles internes
    #: du rattachement (GEN-16) ont été joués, et une liste vide ne veut pas dire « aucune ».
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
    # Le reflet des lignes de la transaction ne s'édite pas (MET-17, §15.41) : seul HubSpot le
    # change, et une phase corrigée se compare à lui pour annoncer l'écart.
    actuelles = (ligne.payload or {}).get("lignes") if ligne is not None else None
    charge = {**payload, "lignes": actuelles or []}
    return etude, ligne, _preparer(db, etude=etude, ligne=ligne, payload=charge)


async def _lire_pour_coherence(
    client: HubSpotClient, etude: Etude
) -> tuple[dict[str, Any], list[ContactAssocie]] | None:
    """Transaction et contacts de l'étude, ou `None` si la lecture n'a pas abouti.

    **Aucune lecture ratée ne refuse une édition** (MET-17) : corriger le JSON est précisément
    ce qu'on veut pouvoir faire quand le CRM est en panne ou que la transaction est fausse. Le
    contrôle avec HubSpot est alors sauté et journalisé — « je ne sais pas » ne vaut ni
    « c'est cohérent » ni « c'est incohérent ». Seuls les contrôles qui ne dépendent que du
    payload — rattachement à une phase (GEN-16), montant (§15.37) — restent joués
    (`_internes_sans_hubspot`).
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


@dataclass(frozen=True, slots=True)
class ReferentielCoherence:
    """Ce que le contrôle de cohérence du JSON lit en base : les documents de livrable de
    l'étude (MET-20). Lu **une fois** par écriture, et passé aux contrôles du payload précédent
    comme du payload écrit."""

    documents_livrable: list[coherence_json.DocumentLivrable]


def lire_referentiel(db: Session, etude_id: int) -> ReferentielCoherence:
    return ReferentielCoherence(documents_livrable=documents_de_livrable(db, etude_id))


def _constats_coherence(
    *,
    etude: Etude,
    charge: Mapping[str, Any],
    lecture: tuple[Mapping[str, Any], Sequence[ContactAssocie]],
    referentiel: ReferentielCoherence,
) -> list[incoherences.Constat]:
    """Incohérences que porte ce payload, par le module qui tient aussi la référence HubSpot."""
    proprietes, contacts = lecture
    return coherence_json.constats(
        charge,
        etude=etude,
        proprietes=proprietes,
        contacts=contacts,
        documents_livrable=referentiel.documents_livrable,
    )


def synchroniser_coherence(
    db: Session,
    *,
    etude: Etude,
    charge: Mapping[str, Any],
    lecture: tuple[Mapping[str, Any], Sequence[ContactAssocie]],
    request: Any,
    referentiel: ReferentielCoherence | None = None,
) -> list[incoherences.Constat]:
    """Ouvre ou lève les incohérences du JSON d'après le payload **écrit** (MET-17).

    Les deux natures du JSON sont **entièrement** vérifiées ici : celles qui ne sont plus
    constatées sont levées, ce qui suffit à faire disparaître une correction corrigée. Sert à
    l'édition et à l'application d'une analyse de phasage, sur la lecture de HubSpot qui a
    servi à leur contrôle ; la resynchronisation, qui vérifie aussi d'autres natures, a la
    sienne. Rend les constats établis. `referentiel` : déjà lu par l'appelant, ou lu ici.
    """
    constats = _constats_coherence(
        etude=etude,
        charge=charge,
        lecture=lecture,
        referentiel=referentiel or lire_referentiel(db, etude.id),
    )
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
        # Sans la transaction, les seuls contrôles qui s'en passent (rattachement, montant),
        # comme l'écriture qui suivrait (`_ecrire_edition`).
        _, crees = _internes_crees(
            etude=etude,
            precedent=None if ligne is None else ligne.payload,
            charge=ecriture.charge,
        )
        return Simulation(
            modele=ecriture.modele, constats=crees, sources_indisponibles=[SERVICE_HUBSPOT]
        )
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
    referentiel: ReferentielCoherence | None = None,
    apres: list[incoherences.Constat] | None = None,
) -> list[incoherences.Constat]:
    """Incohérences que l'édition **crée** (MET-17) : celles du payload édité, moins celles que
    le payload `precedent` porte déjà face à la même transaction (`constats_crees`).

    Commun à la simulation et à l'écriture, pour qu'elles annoncent la même chose. `apres` :
    les constats du payload édité, quand l'appelant vient de les établir (l'écriture), avec le
    `referentiel` qui a servi à les établir — lu ici sinon, une fois pour les deux payloads.
    """
    referentiel = referentiel or lire_referentiel(db, etude.id)
    avant = (
        []
        if precedent is None
        else _constats_coherence(
            etude=etude, charge=precedent, lecture=lecture, referentiel=referentiel
        )
    )
    if apres is None:
        apres = _constats_coherence(
            etude=etude, charge=charge, lecture=lecture, referentiel=referentiel
        )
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
) -> tuple[EtudeJson, EtudeJsonV7]:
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
) -> tuple[EtudeJson, EtudeJsonV7]:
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

    if lecture is not None:
        referentiel = lire_referentiel(db, etude.id)
        constats = synchroniser_coherence(
            db,
            etude=etude,
            charge=ecriture.charge,
            lecture=lecture,
            request=request,
            referentiel=referentiel,
        )
        crees = _constats_crees(
            db,
            etude=etude,
            precedent=precedent,
            charge=ecriture.charge,
            lecture=lecture,
            referentiel=referentiel,
            apres=constats,
        )
    else:
        # Transaction illisible : les contrôles qui s'en passent restent joués, comme pour la
        # correction de la fenêtre de génération.
        crees = _internes_sans_hubspot(
            db, etude=etude, precedent=precedent, charge=ecriture.charge, request=request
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

    Une écriture qui suit la resynchronisation — la correction ou l'acompte de la fenêtre de
    génération — en reconstruit une à partir de la ligne et du modèle qu'elle a écrits : l'aperçu
    qui suit travaille sur eux, sans seconde resynchronisation.
    """

    ligne: EtudeJson
    modele: EtudeJsonV7
    #: Incohérences ouvertes que l'action a tolérées (MET-10,
    #: `synchronisation_action.resynchroniser_avant`) ; vide hors de ce contrôle.
    incoherences_tolerees: tuple[Incoherence, ...] = ()


async def resynchroniser(
    db: Session,
    *,
    etude_id: int,
    principal: Principal,
    hubspot: HubSpotClient | None = None,
    transaction: dict[str, Any] | None = None,
    natures_levees: tuple[str, ...] = (),
    liaisons: Mapping[int, str] | None = None,
    request: Any = None,
) -> Resynchronisation:
    """Resynchronise le JSON d'étude depuis HubSpot (MET-09, HUB-04, ADM-05, INT-01).

    Périmètre écrit : identité de l'étude, **bloc Personnes** (§5.4.5), blocs `transaction`,
    `dates` (§5.4.4) et `lignes`, puis les champs des phases que portent leurs lignes
    (`lignes_hubspot.phases_suivant_lignes`, §15.41). Synthèse, livrables, éléments client,
    intervenants des phases et phases optionnelles viennent du phasage et sont **préservés
    tels quels**, de même que les **taux de rétribution** des intervenants encore associés, qui
    appartiennent à la fenêtre de rétribution (GEN-08). `liaisons` : les lignes qu'une écriture
    vient de créer, par numéro de phase (`montants_hubspot.ecrire`).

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
    # Les lignes de la transaction (§15.41) sont lues avec eux.
    lecture_contacts = asyncio.ensure_future(
        asyncio.gather(
            client.contacts_associes(etude.hubspot_deal_id, proprietes=()),
            client.lignes_transaction(etude.hubspot_deal_id),
        )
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
            # Hors du journal des erreurs, comme le refus suivant : rendu à l'utilisateur,
            # l'incohérence consignée se traite depuis sa page.
            logger.warning(
                "resynchronisation refusée : étude incohérente avec sa transaction",
                extra={
                    "etude_id": etude.id,
                    "natures": [ecart.nature for ecart in ecarts],
                    HORS_JOURNAL_ERREURS: True,
                },
            )
            raise ecarts[0].erreur
        contacts, lignes = await lecture_contacts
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
        lignes=lignes,
        liaisons=liaisons,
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
        extra={
            "etude_id": etude.id,
            "raison": constat.details.get("raison"),
            HORS_JOURNAL_ERREURS: True,
        },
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
    lignes: Sequence[Mapping[str, Any]],
    liaisons: Mapping[int, str] | None,
    natures_levees: tuple[str, ...],
    principal: Principal,
    request: Any,
) -> tuple[EtudeJson, EtudeJsonV7]:
    """Écriture d'une resynchronisation vérifiée sans écart : incohérences levées, identité,
    JSON d'étude et audit. Synchrone — `resynchroniser` la passe par `run_in_threadpool`.

    Les incohérences sont alignées **en une fois** : la vérification de l'étude a abouti sans
    écart (natures `NATURES_ETUDE_EXISTANTE` et `natures_levees` levées), et les natures du JSON
    sont établies sur la charge préparée, qui est exactement ce qui est écrit. Les blocs HubSpot
    valent alors de nouveau la transaction, donc `json_divergent` se lève ; le phasage, lui, n'a
    pas bougé et peut rester incohérent.
    """
    proprietes = etudes.proprietes_transaction(objet)
    referentiel = lire_referentiel(db, etude.id)
    # Le payload est réécrit à partir de celui-ci : relu sous verrou, sans quoi une édition
    # validée pendant la lecture de HubSpot serait écrasée. Verrouillé avant que l'étude ne
    # change : l'édition et la correction ne verrouillent que le JSON, et la génération ne
    # verrouille l'étude (numérotation) qu'après sa resynchronisation — même ordre partout.
    ligne_actuelle = chercher(db, etude.id, verrou=True)
    # Sans écart, le nom se dérive : seul le libellé peut avoir changé, et HubSpot en fait foi.
    etude.titre = etudes.identifiant_transaction(objet).titre
    payload = dict(ligne_actuelle.payload) if ligne_actuelle is not None else {}
    payload.update(coherence_json.blocs_hubspot(proprietes, contacts, payload=payload))
    payload["lignes"] = lignes_hubspot.reflet(lignes)
    payload["phases"] = lignes_hubspot.phases_suivant_lignes(payload, liaisons=liaisons)

    ecriture = _preparer(
        db,
        etude=etude,
        ligne=ligne_actuelle,
        payload=payload,
        synchronisation=True,
        documents_livrable=referentiel.documents_livrable,
    )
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
        constats=_constats_coherence(
            etude=etude,
            charge=ecriture.charge,
            lecture=(proprietes, contacts),
            referentiel=referentiel,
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

#: Blocs qu'une analyse remplace **quand le document les donne** (PHA-09) : l'acompte et le type
#: de client d'une PC, d'une CE ou d'un BC. Absents des blocs, l'étude garde les siens.
BLOCS_ANALYSE_FACULTATIFS: Final[tuple[str, ...]] = ("acompte", "type_client")


def payload_avec_phasage(
    ligne: EtudeJson | None,
    blocs: Mapping[str, Any],
    *,
    phasage: Mapping[str, Any],
    pourcentage_acompte_defaut: float | None = None,
) -> dict[str, Any]:
    """Payload courant dont les blocs de provenance phasage sont **intégralement** remplacés.

    Remplacement et non fusion (PHA-06) : une phase, un livrable ou un élément client qu'une
    analyse précédente avait posés et que la nouvelle ne cite plus doit disparaître. Une fusion
    laisserait des phases fantômes dans le devis. Les blocs dont HubSpot fait foi, eux, ne sont
    pas touchés — c'est la contrepartie exacte de MET-09, qui ne touche pas à ceux-ci.

    L'acompte et le type de client (`BLOCS_ANALYSE_FACULTATIFS`) ne sont remplacés que si les
    blocs les portent. Un acompte sans pourcentage garde celui de l'étude, à défaut
    `pourcentage_acompte_defaut` (ADM-04) : le bloc en exige un (GEN-18).
    """
    charge = dict(ligne.payload) if ligne is not None else {}
    anciens = charge.get("livrables")
    acompte_actuel = charge.get("acompte")
    for bloc in BLOCS_PHASAGE:
        charge[bloc] = blocs[bloc]
    for bloc in BLOCS_ANALYSE_FACULTATIFS:
        if blocs.get(bloc) is not None:
            charge[bloc] = blocs[bloc]
    if isinstance(acompte := blocs.get("acompte"), Mapping) and acompte.get("pourcentage") is None:
        repris = acompte_actuel.get("pourcentage") if isinstance(acompte_actuel, Mapping) else None
        charge["acompte"] = {
            **acompte,
            "pourcentage": repris if repris is not None else pourcentage_acompte_defaut,
        }
    # Un livrable reconnu à son nom garde son identifiant (MET-20) : un PVFR qui le désigne
    # continue de le désigner. Les autres en reçoivent un neuf à l'écriture (`_preparer`).
    charge["livrables"] = reprendre_identifiants(
        anciens if isinstance(anciens, list) else [], charge["livrables"] or []
    )
    charge["phasage"] = dict(phasage)
    return charge


class ProjectionPhasage(NamedTuple):
    """L'application d'un phasage préparée sans rien écrire (`projeter_phasage`) : l'étude, la
    ligne du JSON en vigueur, et l'écriture validée — que `appliquer_phasage` pose telle
    quelle."""

    etude: Etude
    ligne: EtudeJson | None
    ecriture: _Ecriture


def projeter_phasage(
    db: Session, *, etude_id: int, blocs: Mapping[str, Any], phasage: Mapping[str, Any]
) -> ProjectionPhasage:
    """Prépare l'application sans rien écrire : c'est **l'aperçu** de PHA-06.

    Aperçu et application passent par la même préparation, donc par la même validation
    (MET-07) et les mêmes recalculs (MET-06) : l'aperçu ne peut pas montrer des totaux que
    l'écriture ne produirait pas. La ligne peut être absente — une étude sans JSON — mais ne
    l'est pas en pratique : la resynchronisation qui précède l'action (MET-10) l'a créée.
    """
    etude = etudes.obtenir(db, etude_id)
    ligne = chercher(db, etude_id)
    acompte = blocs.get("acompte")
    defaut = (
        parametres.pourcentage_acompte_defaut(db)
        if isinstance(acompte, Mapping) and acompte.get("pourcentage") is None
        else None
    )
    charge = payload_avec_phasage(ligne, blocs, phasage=phasage, pourcentage_acompte_defaut=defaut)
    # Une application conserve la fraîcheur HubSpot de la ligne (MET-08) : elle n'a rien relu.
    return ProjectionPhasage(etude, ligne, _preparer(db, etude=etude, ligne=ligne, payload=charge))


def projeter_convention_cadre(
    db: Session,
    *,
    etude_id: int,
    description: str | None,
    objectifs: Sequence[str],
    type_client: str | None,
    phasage: Mapping[str, Any],
) -> ProjectionPhasage:
    """L'aperçu de l'application d'une analyse de convention cadre (§5.6), sans rien écrire —
    `appliquer_phasage` pose ensuite la même projection.

    Écriture chirurgicale, comme la fenêtre de GEN-20 (`appliquer_synthese_cc`) : la description
    et les objectifs du bloc `synthese` sont remplacés — un objectif par ligne, `limites`
    conservé —, le type de client aussi, et le bloc `phasage` dit l'analyse. Ce que le document
    ne dit pas — description `None`, aucun objectif, type de client `None` — garde la valeur du
    JSON (PHA-09). Ni phase, ni livrable, ni élément client, ni montant : une CC n'en a pas."""
    etude = etudes.obtenir(db, etude_id)
    ligne = chercher(db, etude_id)
    remplacements: dict[str, str | None] = {}
    if description is not None:
        remplacements["description"] = description
    if objectifs:
        remplacements["objectifs"] = objectifs_en_texte(objectifs)
    charge = _synthese_cc(ligne, remplacements)
    if type_client is not None:
        charge["type_client"] = type_client
    charge["phasage"] = dict(phasage)
    # Une CC n'a pas de livrable : rien à confronter aux PVFR de l'étude.
    return ProjectionPhasage(
        etude, ligne, _preparer(db, etude=etude, ligne=ligne, payload=charge, documents_livrable=())
    )


def appliquer_phasage(
    db: Session,
    *,
    projection: ProjectionPhasage,
    phasage: Mapping[str, Any],
    principal: Principal,
    request: Any = None,
    details: Mapping[str, Any] | None = None,
) -> tuple[EtudeJson, EtudeJsonV7]:
    """Écrit les blocs de provenance phasage d'une analyse confirmée (PHA-06) et journalise.

    `projection` : celle que `projeter_phasage` a préparée, avec le même bloc `phasage` —
    l'appelant y a lu ce qu'il journalise (le montant imprimé, PHA-09) sans projeter deux
    fois. `details` complète l'entrée d'audit : le prix du JEH par défaut appliqué (PHA-04).

    Synchrone : l'appelant l'a déjà fait précéder de la resynchronisation (MET-10) et du
    contrôle de cohérence (PHA-04), qui sont, eux, asynchrones. Rien n'est demandé à HubSpot
    ici : tout ce qu'il fallait en savoir a été lu avant, et refaire une lecture à l'écriture
    ferait dépendre l'application d'un CRM qui vient d'être interrogé.

    Passe par `_ecrire` comme l'édition et la resynchronisation : chemin d'écriture unique du
    JSON d'étude (DATA-01), donc mêmes colonnes dénormalisées et même validation.
    """
    etude, ligne, ecriture = projection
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
            **dict(details or {}),
        },
        request=request,
    )
    return ligne, ecriture.modele


# --- Correction des phases et des livrables à la génération (GEN-17) --------------------


def payload_avec_correction(
    ligne: EtudeJson | None,
    *,
    phases: Sequence[Mapping[str, Any]] | None,
    livrables: Sequence[Mapping[str, Any]] | None,
    elements_client: Sequence[Mapping[str, Any]] | None = None,
    synthese: Mapping[str, Any] | None = None,
    phases_modulables: bool = False,
    prix_jeh_defaut: int | None = None,
) -> dict[str, Any]:
    """Payload courant dont les phases, les livrables, les éléments client et la synthèse sont
    corrigés (GEN-17). La synthèse envoyée remplace le bloc en entier, comme dans l'aperçu
    d'une analyse : un champ vidé l'efface.

    `phases_modulables` (onglet « Contenu », les trois listes envoyées — l'appelant en décide ;
    sinon les origines sont ignorées et les phases corrigées en place) : les phases portent leur
    `origine` et s'ajoutent, se retirent et se renumérotent comme dans l'aperçu d'une analyse
    (`phasage_resultat.phases_reconstruites`) — livrables et éléments client envoyés avec
    elles, qui désignent les numéros nouveaux. Une phase garde sa ligne HubSpot tant que ses
    valeurs ne changent pas ; celles d'une phase retirée sont supprimées à l'écriture. Le
    **prix du JEH** s'y corrige aussi : envoyé, il est pris — `None` sur un prix connu, le prix
    par défaut des Paramètres (`prix_jeh_defaut`) — ; omis, ou `None` sur un prix inconnu, la
    phase garde le sien ; une phase ajoutée prend le prix par défaut. Une liste vide, une phase
    ajoutée sans semaines sont refusées en `422` sur `phases`, comme sur une analyse.

    La fusion est celle de l'aperçu d'une analyse (`phasage_resultat.appliquer_corrections`) :
    phases à leur place, livrables remplacés dans leur nouvel ordre. Chaque livrable garde
    l'identifiant que l'éditeur a renvoyé, un livrable ajouté en reçoit un à l'écriture
    (`_preparer`, MET-20). Une étude à un seul intervenant le voit recevoir tous les JEH d'une
    phase renvoyée sans répartition (PHA-05) : l'éditeur ne la saisit qu'à plusieurs. Une phase
    renvoyée sans nombre de JEH — le champ vidé — est refusée en `422`
    (`phasage_resultat.refuser_phases_non_chiffrees`) ; une phase à 0 JEH est admise (GEN-16).
    """
    charge = dict(ligne.payload) if ligne is not None else {}
    personnes = charge.get("personnes") or {}
    intervenants = [
        str(intervenant["hubspot_contact_id"])
        for intervenant in personnes.get("intervenants") or []
        if isinstance(intervenant, Mapping) and intervenant.get("hubspot_contact_id")
    ]
    modulables = phases is not None and phases_modulables
    if modulables:
        if not phases:
            raise champ_refuse("phases", phasage_resultat.MESSAGE_AUCUNE_PHASE, type_="value_error")
        charge["phases"] = phasage_resultat.phases_reconstruites(charge.get("phases") or [], phases)
    corrige = phasage_resultat.appliquer_corrections(
        charge,
        phases=phases,
        livrables=livrables,
        elements_client=elements_client,
        intervenants=intervenants,
    )
    if modulables:
        for phase, envoyee in zip(corrige["phases"], phases, strict=True):
            ajoutee = envoyee.get("origine") is None
            # Une phase ajoutée doit être située : elle n'a pas de dates en place.
            if ajoutee and envoyee.get("semaine_debut") is None:
                raise champ_refuse(
                    "phases",
                    phasage_resultat.MESSAGE_PHASE_NON_SITUEE.format(numero=phase["numero"]),
                    type_="value_error",
                )
            # `phase` porte encore le prix en place (`appliquer_corrections` ne le touche pas).
            en_place = phase.get("prix_jeh")
            prix = envoyee.get(phasage_resultat.CHAMP_PRIX_JEH, en_place)
            # Une phase ajoutée, ou au prix vidé, prend le prix par défaut ; une phase en place
            # garde le sien quand rien ne change, même inconnu (l'éditeur le renvoie vide).
            vide = prix is None and en_place is not None
            phase["prix_jeh"] = prix_jeh_defaut if prix is None and (ajoutee or vide) else prix
    if phases is not None:
        phasage_resultat.refuser_phases_non_chiffrees(corrige["phases"])
        corrige["phases"] = lignes_hubspot.delier_modifiees(corrige)
    if synthese is not None:
        corrige["synthese"] = dict(synthese)
    return corrige


#: Refus d'une correction de la fenêtre dont la répartition ne couvre pas la transaction relue.
MESSAGE_REPARTITION_NON_COUVRANTE: Final[str] = (
    "Les intervenants de la transaction HubSpot ont changé : rien n'a été enregistré. "
    "Reprenez la répartition des JEH."
)


def refuser_repartition_non_couvrante(
    phases: Sequence[Mapping[str, Any]], contacts: Sequence[ContactAssocie]
) -> None:
    """Refuse **avant d'écrire** une correction dont la répartition ne couvre pas la
    transaction relue (`contacts`) — GEN-17, décision de Lino du 2026-10-21.

    Exception assumée à « enregistrer, puis bloquer », limitée à ce cas : un intervenant ajouté
    dans HubSpot pendant que la fenêtre était ouverte, que la répartition ne cite pas, serait
    écrit à 0 JEH partout **en silence** — le JSON ne garde pas les zéros et ne pourrait plus
    voir l'oubli. L'omission est celle de l'aperçu d'une analyse
    (`phasage_resultat.intervenants_omis`), jugée sur les phases fusionnées, 0 JEH compris : à
    plusieurs intervenants, un intervenant omis refuse en `409 correction_incoherente` (écart
    `repartition_a_saisir`). Le reste suit la règle commune : une phase qui ne tombe pas juste,
    ou des JEH donnés à un contact qui n'est plus intervenant, sont enregistrés puis signalés
    (MET-17, `intervenant_non_associe`). Sans intervenant, l'incohérence de phasage le dit.
    """
    intervenants = set(coherence_json.identifiants_par_role(contacts)["intervenants"])
    if len(intervenants) < 2:
        return
    repartition = phasage_resultat.repartition_du_payload(phases)
    if phasage_resultat.intervenants_omis(repartition, intervenants):
        raise conflict(
            MESSAGE_REPARTITION_NON_COUVRANTE,
            raison=RAISON_CORRECTION_INCOHERENTE,
            ecarts=[ECART_REPARTITION_A_SAISIR],
        )


@dataclass(frozen=True, slots=True)
class Correction:
    """Issue d'une correction (GEN-17) : la ligne écrite, son modèle, et les incohérences que
    l'écriture a **créées** — annoncées, jamais bloquantes (MET-17)."""

    ligne: EtudeJson
    modele: EtudeJsonV7
    constats_crees: list[incoherences.Constat]


async def corriger(
    db: Session,
    *,
    etude: Etude,
    phases: Sequence[Mapping[str, Any]] | None,
    livrables: Sequence[Mapping[str, Any]] | None,
    principal: Principal,
    hubspot: HubSpotClient,
    contexte_audit: Mapping[str, Any],
    elements_client: Sequence[Mapping[str, Any]] | None = None,
    synthese: Mapping[str, Any] | None = None,
    phases_modulables: bool = False,
    request: Any = None,
) -> Correction:
    """Écrit les corrections de la fenêtre de génération et de l'onglet « Contenu » (GEN-17) —
    la synthèse, de ce dernier seulement — et journalise.

    Seconde voie d'écriture des blocs de provenance phasage (exception à §5.4, 2026-10-19) :
    une correction vaut jusqu'à la prochaine application d'un phasage. Même chemin que
    l'édition (MET-17) — validation (MET-07), recalcul (MET-06), incohérences ouvertes ou
    levées sur le payload écrit — à ceci près qu'elle ne touche que les listes corrigées.
    Seule exception à « enregistrer, puis bloquer » (décision du 2026-10-21) : une répartition
    qui ne couvre pas la transaction relue est refusée avant d'écrire
    (`refuser_repartition_non_couvrante`, `409 correction_incoherente`) ; la transaction
    illisible, ce contrôle est sauté comme les autres (MET-17).

    L'appelant a resynchronisé avec `hubspot` (MET-10) : la transaction confrontée est celle
    qu'il a lue, sans seconde lecture. `etude` : celle que l'appelant a lue en contrôlant le
    type. `contexte_audit` complète l'entrée d'audit (le type de document dont la fenêtre est
    ouverte).
    """
    lecture = await _lire_pour_coherence(hubspot, etude)
    return await run_in_threadpool(
        _ecrire_correction,
        db,
        etude=etude,
        phases=phases,
        livrables=livrables,
        elements_client=elements_client,
        synthese=synthese,
        phases_modulables=phases_modulables,
        lecture=lecture,
        principal=principal,
        contexte_audit=contexte_audit,
        request=request,
    )


def _ecrire_correction(
    db: Session,
    *,
    etude: Etude,
    phases: Sequence[Mapping[str, Any]] | None,
    livrables: Sequence[Mapping[str, Any]] | None,
    elements_client: Sequence[Mapping[str, Any]] | None,
    synthese: Mapping[str, Any] | None,
    phases_modulables: bool,
    lecture: tuple[dict[str, Any], list[ContactAssocie]] | None,
    principal: Principal,
    contexte_audit: Mapping[str, Any],
    request: Any,
) -> Correction:
    """Écriture d'une correction : payload, incohérences créées ou levées, audit. Synchrone."""
    # Une autre voie a pu écrire depuis la resynchronisation : la correction s'applique à la
    # ligne actuelle, relue sous verrou jusqu'à la fin de la transaction.
    ligne = chercher(db, etude.id, verrou=True)
    precedent = None if ligne is None else ligne.payload
    charge = payload_avec_correction(
        ligne,
        phases=phases,
        livrables=livrables,
        elements_client=elements_client,
        synthese=synthese,
        phases_modulables=phases_modulables,
        prix_jeh_defaut=parametres.prix_jeh_defaut(db) if phases_modulables else None,
    )
    if phases is not None and lecture is not None:
        refuser_repartition_non_couvrante(charge["phases"], lecture[1])
    # Lu une fois : les identifiants repris par l'écriture, puis les contrôles du payload
    # précédent et du payload écrit.
    referentiel = lire_referentiel(db, etude.id)
    # Une correction conserve la fraîcheur HubSpot de la ligne (MET-08) : elle n'a rien relu.
    ecriture = _preparer(
        db,
        etude=etude,
        ligne=ligne,
        payload=charge,
        documents_livrable=referentiel.documents_livrable,
    )
    ligne, creation = _ecrire(db, etude=etude, ligne=ligne, ecriture=ecriture)

    crees: list[incoherences.Constat] = []
    if lecture is not None:
        constats = synchroniser_coherence(
            db,
            etude=etude,
            charge=ecriture.charge,
            lecture=lecture,
            request=request,
            referentiel=referentiel,
        )
        crees = _constats_crees(
            db,
            etude=etude,
            precedent=precedent,
            charge=ecriture.charge,
            lecture=lecture,
            referentiel=referentiel,
            apres=constats,
        )
    else:
        crees = _internes_sans_hubspot(
            db, etude=etude, precedent=precedent, charge=ecriture.charge, request=request
        )

    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_JSON_CORRECTION,
        cible_type=audit.CIBLE_ETUDE,
        cible_id=str(etude.id),
        details={
            "numero": etude.numero,
            "creation": creation,
            **dict(contexte_audit),
            "listes": [
                liste
                for liste, valeur in (
                    ("phases", phases),
                    ("livrables", livrables),
                    ("elements_client", elements_client),
                    ("synthese", synthese),
                )
                if valeur is not None
            ],
            "incoherences": [constat.nature for constat in crees],
            "coherence_verifiee": lecture is not None,
            **_empreinte(ecriture.modele),
        },
        request=request,
    )
    return Correction(ligne=ligne, modele=ecriture.modele, constats_crees=crees)


def _internes_sans_hubspot(
    db: Session,
    *,
    etude: Etude,
    precedent: Mapping[str, Any] | None,
    charge: Mapping[str, Any],
    request: Any,
) -> list[incoherences.Constat]:
    """Contrôles qui ne dépendent pas de HubSpot (`coherence_json.constats_sans_hubspot`), joués
    quand la transaction ne s'est pas relue. Rend les constats créés, à annoncer.

    Le rattachement à une phase (GEN-16) est asymétrique, comme `_lire_pour_coherence` le veut :
    en échec, il ouvre ou met à jour `phasage_incoherent` — dont les `details` ne portent alors
    que les contrôles internes, jusqu'à la prochaine resynchronisation —, mais réparé, il ne lève
    rien, la part HubSpot du contrôle restant inconnue. Le montant (§15.37), lui, se décide
    entier sur le payload : il s'ouvre et se lève ici comme à toute écriture.
    """
    apres, crees = _internes_crees(etude=etude, precedent=precedent, charge=charge)
    rattachement = [c for c in apres if c.nature == INCOHERENCE_PHASAGE_INCOHERENT]
    if rattachement:
        incoherences.synchroniser(
            db,
            hubspot_deal_id=etude.hubspot_deal_id,
            natures_verifiees=(INCOHERENCE_PHASAGE_INCOHERENT,),
            constats=rattachement,
            request=request,
        )
    incoherences.synchroniser(
        db,
        hubspot_deal_id=etude.hubspot_deal_id,
        natures_verifiees=(INCOHERENCE_MONTANT_INCOHERENT,),
        constats=[c for c in apres if c.nature == INCOHERENCE_MONTANT_INCOHERENT],
        request=request,
    )
    return crees


def _internes_crees(
    *, etude: Etude, precedent: Mapping[str, Any] | None, charge: Mapping[str, Any]
) -> tuple[list[incoherences.Constat], list[incoherences.Constat]]:
    """Les constats sans HubSpot du payload écrit, et ceux qu'il crée face au `precedent` — ce
    que la simulation d'une édition annonce sans HubSpot, et que l'écriture consigne
    (`_internes_sans_hubspot`)."""
    apres = coherence_json.constats_sans_hubspot(charge, etude=etude)
    avant = (
        [] if precedent is None else coherence_json.constats_sans_hubspot(precedent, etude=etude)
    )
    return apres, coherence_json.constats_crees(avant, apres)


# --- Confirmation des taux de rétribution (GEN-08) --------------------------------------


def payload_avec_retribution(
    ligne: EtudeJson | None, *, taux: Mapping[str, float]
) -> dict[str, Any]:
    """Payload courant dont **les seuls taux de rétribution** changent (GEN-08).

    Écriture chirurgicale, à la différence de l'application d'un phasage (PHA-06) qui remplace
    des blocs entiers : la fenêtre de rétribution ne connaît qu'une donnée par intervenant, et
    réécrire le bloc Personnes à partir d'elle effacerait les clients, que HubSpot alimente.

    Un intervenant **omis garde son taux** : la fenêtre ne remet pas à zéro ce qu'elle n'a pas
    changé. Un intervenant du bloc que `taux` ne cite pas est donc laissé tel quel, et un
    contact cité qui n'est pas dans le bloc est ignoré ici — l'appelant l'a déjà refusé
    (`services/retribution.py::confirmer`), et inventer une personne dans le bloc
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
) -> tuple[EtudeJson, EtudeJsonV7]:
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
    # Une confirmation conserve la fraîcheur HubSpot de la ligne (MET-08) : elle n'a rien relu.
    ecriture = _preparer(db, etude=etude, ligne=ligne, payload=charge)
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
                contact: en_pourcent(valeur) for contact, valeur in sorted(taux.items())
            },
            "inhabituels": list(inhabituels),
            **_empreinte(ecriture.modele),
        },
        request=request,
    )
    return ligne, ecriture.modele


# --- Acompte choisi à la génération d'une PC, CE ou BC (GEN-18) ---------------------------


def appliquer_acompte(
    db: Session,
    *,
    etude_id: int,
    actif: bool,
    pourcentage: float,
    type_code: str | None,
    principal: Principal,
    request: Any = None,
) -> tuple[EtudeJson, EtudeJsonV7]:
    """Écrit le choix de la fenêtre d'acompte dans le bloc `acompte` et journalise (NFR-04).

    Écriture chirurgicale, comme les taux de rétribution : le bloc `acompte` est remplacé, rien
    d'autre. Sa seule provenance est cette fenêtre, ou l'onglet Trésorerie de la carte (§5.4) :
    une resynchronisation le conserve, une application de phasage aussi. `type_code` (PC, CE,
    BC ; `None` depuis l'onglet Trésorerie) ne sert qu'à l'audit.

    Synchrone : l'appelant a déjà fait précéder l'écriture de la resynchronisation (MET-10).
    """
    etude = etudes.obtenir(db, etude_id)
    ligne = chercher(db, etude_id)
    charge = dict(ligne.payload) if ligne is not None else {}
    charge["acompte"] = {"actif": actif, "pourcentage": pourcentage}
    # L'enregistrement conserve la fraîcheur HubSpot de la ligne (MET-08).
    ecriture = _preparer(db, etude=etude, ligne=ligne, payload=charge)
    ligne, creation = _ecrire(db, etude=etude, ligne=ligne, ecriture=ecriture)

    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_ACOMPTE_CONFIRMATION,
        cible_type=audit.CIBLE_ETUDE,
        cible_id=str(etude.id),
        details={
            "numero": etude.numero,
            "creation": creation,
            "type_code": type_code,
            "actif": actif,
            "pourcentage": pourcentage,
        },
        request=request,
    )
    return ligne, ecriture.modele


# --- Règles des frais fixées dans l'onglet Trésorerie (§15.39) -----------------------------


def appliquer_regles_frais(
    db: Session, *, ligne: EtudeJson, modele: EtudeJsonV7, regles: ReglesFrais
) -> EtudeJsonV7 | None:
    """Écrit les règles des frais dans le bloc `regles_frais` ; rend le modèle qui les porte, ou
    `None` si elles ne changent pas.

    `ligne` et `modele` : ceux que la resynchronisation qui précède vient d'écrire et de
    valider. Écriture chirurgicale, comme l'acompte, par le chemin d'écriture unique
    (`_preparer`, `_ecrire`) : le bloc est remplacé, rien d'autre. Sa seule provenance est la
    fixation des frais (HUB-11) : une resynchronisation le conserve — celle qui suit
    l'écriture dans HubSpot le reprend de la ligne —, une application de phasage aussi. **Ni
    validation de la transaction, ni audit** : la fixation des frais (`services/frais.py`)
    l'écrit dans la transaction de la base qui précède l'écriture dans HubSpot, et ne la
    valide — journalisée — qu'une fois HubSpot écrit.
    """
    if modele.regles_frais == regles:
        return None
    etude = etudes.obtenir(db, ligne.etude_id)
    charge = {**ligne.payload, "regles_frais": regles.model_dump(mode="json")}
    # L'enregistrement conserve la fraîcheur HubSpot de la ligne (MET-08).
    ecriture = _preparer(db, etude=etude, ligne=ligne, payload=charge)
    _ecrire(db, etude=etude, ligne=ligne, ecriture=ecriture)
    return ecriture.modele


# --- Type de client choisi à la génération (GEN-14) ---------------------------------------


def appliquer_type_client(
    db: Session,
    *,
    etude_id: int,
    type_client: str,
    type_code: str | None,
    principal: Principal,
    request: Any = None,
) -> tuple[EtudeJson, EtudeJsonV7]:
    """Écrit le type de client choisi dans la fenêtre de génération et journalise (NFR-04).

    Écriture chirurgicale, comme l'acompte : le champ `type_client` est remplacé, rien d'autre.
    Sa seule provenance est cette fenêtre, ou l'onglet Trésorerie de la carte (§5.4) : une
    resynchronisation le conserve, une application de phasage aussi. `type_code` (`None` depuis
    l'onglet Trésorerie) ne sert qu'à l'audit.

    Synchrone : l'appelant a déjà fait précéder l'écriture de la resynchronisation (MET-10).
    """
    etude = etudes.obtenir(db, etude_id)
    ligne = chercher(db, etude_id)
    charge = dict(ligne.payload) if ligne is not None else {}
    charge["type_client"] = type_client
    ecriture = _preparer(db, etude=etude, ligne=ligne, payload=charge)
    ligne, creation = _ecrire(db, etude=etude, ligne=ligne, ecriture=ecriture)

    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_TYPE_CLIENT_CONFIRMATION,
        cible_type=audit.CIBLE_ETUDE,
        cible_id=str(etude.id),
        details={
            "numero": etude.numero,
            "creation": creation,
            "type_code": type_code,
            "type_client": type_client,
        },
        request=request,
    )
    return ligne, ecriture.modele


# --- Synthèse d'une convention cadre, saisie à la génération (GEN-20) ------------------------


def objectifs_en_lignes(objectifs: str | None) -> list[str]:
    """Les objectifs du bloc `synthese` d'une CC, un par ligne, sans les lignes vides — la
    lecture de `objectifs_en_texte`, et elle seule : un objectif écrit ne revient jamais coupé
    en deux."""
    return [ligne.strip() for ligne in (objectifs or "").split("\n") if ligne.strip()]


def objectifs_en_texte(objectifs: Sequence[str]) -> str | None:
    """Les objectifs d'une CC tels que le bloc `synthese` les porte : un par ligne — la zone du
    template, à puces, en fait une puce chacun ; `None` s'il n'y en a aucun."""
    return "\n".join(objectifs) or None


def _synthese_cc(
    ligne: EtudeJson | None, remplacements: Mapping[str, str | None]
) -> dict[str, Any]:
    """Le payload de l'étude, sa synthèse réécrite par une CC : les champs de `remplacements`
    (description, objectifs un par ligne) remplacés, les autres — `limites` toujours —
    conservés. L'écriture de GEN-20 comme l'application d'une analyse."""
    charge = dict(ligne.payload) if ligne is not None else {}
    charge["synthese"] = {**charge.get("synthese", {}), **remplacements}
    return charge


def appliquer_synthese_cc(
    db: Session,
    *,
    etude_id: int,
    description: str,
    objectifs: list[str],
    type_code: str,
    principal: Principal,
    request: Any = None,
) -> tuple[EtudeJson, EtudeJsonV7]:
    """Écrit la description et les objectifs d'une convention cadre dans le bloc `synthese` et
    journalise (NFR-04).

    Une CC n'a pas de phasage (§5.6) : cette fenêtre est la seule voie, hors édition du JSON
    (MET-17), de sa synthèse. Les objectifs s'écrivent un par ligne — la zone du template, à
    puces, en fait une puce chacun ; `limites` est conservé. `type_code` ne sert qu'à l'audit.

    Synchrone : l'appelant a déjà fait précéder l'écriture de la resynchronisation (MET-10).
    """
    etude = etudes.obtenir(db, etude_id)
    ligne = chercher(db, etude_id)
    charge = _synthese_cc(
        ligne, {"description": description, "objectifs": objectifs_en_texte(objectifs)}
    )
    ecriture = _preparer(db, etude=etude, ligne=ligne, payload=charge)
    ligne, creation = _ecrire(db, etude=etude, ligne=ligne, ecriture=ecriture)

    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_SYNTHESE_CC_CONFIRMATION,
        cible_type=audit.CIBLE_ETUDE,
        cible_id=str(etude.id),
        details={
            "numero": etude.numero,
            "creation": creation,
            "type_code": type_code,
            "objectifs": len(objectifs),
        },
        request=request,
    )
    return ligne, ecriture.modele

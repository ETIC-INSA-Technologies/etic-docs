"""JSON d'étude — lecture, édition et resynchronisation HubSpot (ADM-05, MET-09).

Ce module est le seul chemin d'écriture du JSON d'étude (DATA-01). Toute écriture passe par
`schemas/etude_json.valider_payload()`, qui valide **et** recalcule (MET-06, MET-07), puis
est journalisée (NFR-04). Les colonnes dénormalisées `schema_version`, `sync_source` et
`sync_at` sont maintenues cohérentes avec le payload à chaque écriture (`DATABASE.md` §4.2).

**Périmètre de la resynchronisation (MET-09).** Elle écrit ce que HubSpot détient et ne
touche à rien d'autre : l'identité de l'étude, le bloc Personnes (§5.4.5) et les blocs
`transaction` (montants) et `dates`, lus dans les propriétés de la transaction. Phases,
livrables, éléments client, synthèse et taux sont **saisis dans ETIC Docs** — les écraser
depuis HubSpot ferait perdre un devis à la première synchronisation.

Les blocs détenus par HubSpot ne s'éditent pas : une édition (ADM-05) conserve leur valeur en
place, exactement comme le bloc `etude`. Ils se corrigent dans HubSpot, puis se resynchronisent.

TODO(Lot 2 — MET-17, §5.4) : blocs techniques issus du phasage (PHA-06), taux lus dans HubSpot
avec repli sur les paramètres, et édition libre de tout bloc par l'admin.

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
import math
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Final

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, object_session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core.constants import INCOHERENCE_TRANSACTION_INTROUVABLE
from app.core.errors import CODE_NOT_FOUND, AppError, not_found
from app.core.horloge import en_utc
from app.integrations.hubspot import ContactAssocie, HubSpotClient
from app.models import Etude, EtudeJson
from app.schemas.etude import EtudeJsonOut, FraicheurOut
from app.schemas.etude_json import (
    SCHEMA_VERSION_COURANTE,
    DateISO,
    EtudeJsonV1,
    arrondir_montant,
    payload_normalise,
    valider_payload,
)
from app.services import audit, etudes, incoherences, parametres, roles_hubspot

logger = logging.getLogger(__name__)

SOURCE_ADMIN: Final[str] = "admin"
SOURCE_HUBSPOT: Final[str] = "hubspot"

#: Seuil de fraîcheur **par défaut** (MET-08) : 24 h, réglable par le paramètre
#: `seuil.fraicheur_heures` (ADM-04, voir `seuil_fraicheur_secondes`).
#:
#: Ce seuil ne sert qu'à *signaler* une donnée périmée (HUB-04, ADM-05), jamais à la rafraîchir
#: tout seul : le JSON se resynchronise à l'action (MET-10) ou sur demande, jamais
#: automatiquement (§5.4.4).
SEUIL_FRAICHEUR_SECONDES: Final[float] = 24 * 3600.0

#: Champ du bloc `transaction` → propriété HubSpot de la transaction (montants en euros).
_PROPRIETES_MONTANTS: Final[dict[str, str]] = {
    "montant": "amount",
    "montant_frais_gestion": "frais_de_gestion",
    "montant_eco_participation": "eco_participation",
}

#: Champ du bloc `dates` → propriété HubSpot de la transaction.
_PROPRIETES_DATES: Final[dict[str, str]] = {
    "signature": "date_signature",
    "fin_etude": "date_de_fin",
}

_ADAPTATEUR_DATE: Final[TypeAdapter[Any]] = TypeAdapter(DateISO)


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


def sortie(ligne: EtudeJson, modele: EtudeJsonV1 | None = None) -> EtudeJsonOut:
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


def _persister(
    db: Session,
    *,
    etude: Etude,
    ligne: EtudeJson | None,
    payload: dict[str, Any],
    source: str,
) -> tuple[EtudeJson, EtudeJsonV1, bool]:
    """Valide, recalcule et écrit le JSON d'une étude — chemin d'écriture **unique**.

    Édition (ADM-05) et resynchronisation (MET-09) se distinguent par ce qu'elles mettent
    dans `payload` et par l'entrée d'audit qu'elles produisent, jamais par la façon dont la
    ligne est écrite : une seconde implémentation finirait par valider moins, ou par oublier
    une colonne dénormalisée.

    `ligne` est la ligne actuelle de l'étude, `None` si elle n'a pas encore de JSON : l'appelant
    l'a déjà lue. Lève **avant** toute écriture si le payload est invalide (MET-07) : pas d'état
    partiel.
    """
    if source != SOURCE_HUBSPOT:
        payload = _conserver_blocs_hubspot(payload, ligne)
    charge = _appliquer_identite_serveur(payload, etude)
    # Métadonnées de fraîcheur (MET-08) posées par le serveur : une provenance déclarée par
    # le client ne prouverait rien. Elles datent la dernière lecture de HubSpot : une édition
    # conserve celles de la ligne (voir la docstring du module).
    if source != SOURCE_HUBSPOT and ligne is not None:
        horodatage, source_sync = ligne.sync_at, ligne.sync_source
        charge["sync"] = ligne.payload.get("sync")
    else:
        horodatage, source_sync = datetime.now(UTC), source
        charge["sync"] = {"updated_at": horodatage.isoformat(), "source": source}
    charge["schema_version"] = SCHEMA_VERSION_COURANTE

    modele = valider_payload(charge, version=SCHEMA_VERSION_COURANTE)
    charge_normalisee = payload_normalise(modele)

    creation = ligne is None
    if ligne is None:
        ligne = EtudeJson(etude_id=etude.id)
        db.add(ligne)

    ligne.payload = charge_normalisee
    ligne.schema_version = SCHEMA_VERSION_COURANTE
    ligne.sync_source = source_sync
    ligne.sync_at = horodatage
    db.flush()
    return ligne, modele, creation


def _empreinte(modele: EtudeJsonV1) -> dict[str, Any]:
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


def _montant_hubspot(proprietes: dict[str, Any], nom: str) -> float | None:
    """Montant d'une propriété HubSpot (`"13790"`, `"9170.0"`), ou `None` si vide ou illisible.

    HubSpot sert les nombres sous forme de chaînes, vides quand la propriété n'est pas
    renseignée. Une valeur illisible est journalisée et laissée vide plutôt que de bloquer la
    synchronisation des autres blocs : rien n'est inventé à sa place.
    """
    brut = proprietes.get(nom)
    if brut is None or (isinstance(brut, str) and not brut.strip()):
        return None
    try:
        valeur: float | None = float(brut)
    except (TypeError, ValueError):
        valeur = None
    if valeur is None or not math.isfinite(valeur):
        logger.warning("propriété HubSpot numérique illisible", extra={"propriete": nom})
        return None
    return arrondir_montant(valeur)


def _date_hubspot(proprietes: dict[str, Any], nom: str) -> str | None:
    """Date d'une propriété HubSpot (`"2026-01-07"`), ou `None` si vide ou illisible.

    Une propriété de type date est servie en `AAAA-MM-JJ` ; un horodatage ISO complet est
    ramené à sa date. Validée par le type du schéma, pour qu'une valeur inattendue côté CRM
    laisse le champ vide au lieu de faire échouer la resynchronisation.
    """
    brut = proprietes.get(nom)
    if not isinstance(brut, str) or not brut.strip():
        return None
    texte = brut.strip()[:10]
    try:
        _ADAPTATEUR_DATE.validate_python(texte)
    except ValidationError:
        logger.warning("propriété HubSpot de date illisible", extra={"propriete": nom})
        return None
    return texte


#: Blocs du payload dont HubSpot fait foi, avec leur lecture : écrits par la resynchronisation,
#: conservés par l'édition. Le bloc `etude` est à part : il vient de la ligne `etudes` (MET-13).
_BLOCS_HUBSPOT: Final[dict[str, tuple[Callable[[dict[str, Any], str], Any], dict[str, str]]]] = {
    "transaction": (_montant_hubspot, _PROPRIETES_MONTANTS),
    "dates": (_date_hubspot, _PROPRIETES_DATES),
}


def _blocs_depuis_transaction(proprietes: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Blocs détenus par HubSpot, lus dans les propriétés de la transaction.

    Une fin d'étude antérieure à la signature ne passerait pas la validation du bloc `dates` et
    ferait échouer toute la resynchronisation — Personnes compris — sans recours dans l'éditeur,
    qui conserve ces blocs. Rien ne dit laquelle des deux dates est fausse : les deux restent
    vides jusqu'à correction dans HubSpot, et l'écart est journalisé.
    """
    blocs = {
        bloc: {champ: lire(proprietes, nom) for champ, nom in champs.items()}
        for bloc, (lire, champs) in _BLOCS_HUBSPOT.items()
    }
    dates = blocs["dates"]
    if dates["signature"] and dates["fin_etude"] and dates["fin_etude"] < dates["signature"]:
        logger.warning(
            "dates HubSpot incohérentes : fin d'étude antérieure à la signature",
            extra={"signature": dates["signature"], "fin_etude": dates["fin_etude"]},
        )
        blocs["dates"] = dict.fromkeys(dates)
    return blocs


def _conserver_blocs_hubspot(
    payload: dict[str, Any], ligne_actuelle: EtudeJson | None
) -> dict[str, Any]:
    """Remet dans un payload édité les blocs détenus par HubSpot tels qu'ils sont en base.

    Même règle que le bloc `etude` : l'éditeur JSON ne doit pas devenir une seconde source de
    ces données, que la resynchronisation suivante écraserait sans prévenir. Une étude sans
    JSON n'a encore rien reçu de HubSpot : ces blocs restent vides.
    """
    actuel = ligne_actuelle.payload if ligne_actuelle is not None else {}
    fusionne = dict(payload)
    for bloc in _BLOCS_HUBSPOT:
        if bloc in actuel:
            fusionne[bloc] = actuel[bloc]
        else:
            fusionne.pop(bloc, None)
    return fusionne


def remplacer(
    db: Session,
    *,
    etude_id: int,
    payload: dict[str, Any],
    principal: Principal,
    source: str = SOURCE_ADMIN,
    request: Any = None,
) -> tuple[EtudeJson, EtudeJsonV1]:
    """Valide, recalcule et persiste le JSON d'une étude (ADM-05, MET-06, MET-07).

    Séquence (`ARCHITECTURE.md` §2.1) : la permission est contrôlée par la garde du routeur,
    le travail se fait dans la transaction ouverte par `get_db`, l'audit la rejoint par
    `flush`. Un échec de validation lève **avant** toute écriture : pas d'écriture partielle.

    Crée la ligne `etudes_json` si l'étude n'en a pas encore : `PUT` pose l'état voulu,
    qu'il ait ou non un prédécesseur. Rend la ligne écrite et son modèle validé (`sortie`).
    """
    etude = etudes.obtenir(db, etude_id)
    ligne, modele, creation = _persister(
        db, etude=etude, ligne=chercher(db, etude_id), payload=payload, source=source
    )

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
            **_empreinte(modele),
        },
        request=request,
    )
    return ligne, modele


# --- Resynchronisation HubSpot (MET-09) -------------------------------------------------


def _personnes_depuis_contacts(contacts: list[ContactAssocie]) -> dict[str, list[dict[str, str]]]:
    """Bloc Personnes reconstruit depuis les associations de la transaction (§5.2, §5.4.5).

    Les libellés d'association sont traduits **exclusivement** par
    `roles_hubspot.role_metier_connu` (MET-03) : `signataire` côté HubSpot désigne le
    *client*, et le signataire des documents porte `signataire_decideur`. Confondre les deux
    enverrait une convention au mauvais contact — d'où l'interdiction d'interpréter un
    libellé ailleurs que dans ce module de mapping.

    Un libellé hors périmètre ETIC Docs est **ignoré** et non une erreur (NFR-06) : HubSpot
    peut porter d'autres associations sans que la synchronisation en pâtisse. Un contact
    portant plusieurs libellés apparaît dans chacune des listes correspondantes — c'est le
    cas d'un client également payeur.
    """
    listes: dict[str, list[dict[str, str]]] = {"intervenants": [], "clients": []}
    #: Seuls ces deux rôles ont une liste dans le bloc Personnes (§5.4.5). `signataire` et
    #: `payeur` désignent des destinataires de documents, résolus à la génération (Lot 2).
    par_role = {
        roles_hubspot.ROLE_INTERVENANT: "intervenants",
        roles_hubspot.ROLE_CLIENT: "clients",
    }

    deja_vus: dict[str, set[str]] = {"intervenants": set(), "clients": set()}
    for contact in contacts:
        for libelle in contact.libelles:
            liste = par_role.get(roles_hubspot.role_metier_connu(libelle) or "")
            if liste is None or contact.contact_id in deja_vus[liste]:
                continue
            deja_vus[liste].add(contact.contact_id)
            listes[liste].append({"hubspot_contact_id": contact.contact_id})
    return listes


async def resynchroniser(
    db: Session,
    *,
    etude_id: int,
    principal: Principal,
    hubspot: HubSpotClient | None = None,
    transaction: dict[str, Any] | None = None,
    natures_levees: tuple[str, ...] = (),
    request: Any = None,
) -> tuple[EtudeJson, EtudeJsonV1]:
    """Resynchronise le JSON d'étude depuis HubSpot (MET-09, HUB-04, ADM-05, INT-01).

    Périmètre écrit : identité de l'étude, **bloc Personnes** (§5.4.5), blocs `transaction`
    et `dates`. Phases, livrables, éléments client, synthèse et taux sont saisis dans ETIC
    Docs et **préservés tels quels** — les écraser depuis HubSpot ferait perdre un devis à
    chaque synchronisation.

    TODO(Lot 2 — §5.4.1, NFR-05) : l'étape du pipeline ne fait pas partie du JSON ; lue pour
    la seule empreinte d'audit, elle cessera d'être lue.

    Séquence : lecture et **contrôle de cohérence d'abord**, écriture ensuite. Une étude dont la
    transaction a été renommée ou dont le type de contrat ne correspond plus (§5.1.1, MET-15)
    n'est pas synchronisée : l'incohérence est consignée — et validée, puisque le refus annule
    la transaction — puis l'erreur correspondante est levée. Aucune écriture n'a eu lieu avant ;
    c'est ce qui rend ce `commit` anticipé sûr (`incoherences.consigner_avant_refus`).

    Une transaction **introuvable** — `404`, ou fusionnée dans une autre — est consignée de même
    (`transaction_introuvable`), sans rien conclure des autres natures, puis refusée. Quand
    l'appelant fournit `transaction`, il a pu écrire avant : rien n'est alors validé, le refus
    annule tout.

    `transaction` évite de relire une transaction que l'appelant vient de lire (création).
    `natures_levees` : natures que l'appelant a vérifiées sans écart (la création : plus de
    doublon), levées avec celles de la resynchronisation, en une seule lecture des incohérences
    ouvertes. Rend la ligne écrite et son modèle validé (`sortie`).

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

    return await run_in_threadpool(
        _ecrire_resynchronisation,
        db,
        etude=etude,
        objet=objet,
        contacts=contacts,
        natures_levees=natures_levees,
        principal=principal,
        request=request,
    )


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
) -> tuple[EtudeJson, EtudeJsonV1]:
    """Écriture d'une resynchronisation vérifiée sans écart : incohérences levées, identité,
    JSON d'étude et audit. Synchrone — `resynchroniser` la passe par `run_in_threadpool`."""
    # La vérification a abouti sans écart : une incohérence restée ouverte est levée ici.
    incoherences.synchroniser(
        db,
        hubspot_deal_id=etude.hubspot_deal_id,
        natures_verifiees=(*incoherences.NATURES_ETUDE_EXISTANTE, *natures_levees),
        constats=[],
        request=request,
    )

    proprietes = etudes.proprietes_transaction(objet)
    # Sans écart, le nom se dérive : seul le libellé peut avoir changé, et HubSpot en fait foi.
    etude.titre = etudes.identifiant_transaction(objet).titre
    ligne_actuelle = chercher(db, etude.id)
    payload = dict(ligne_actuelle.payload) if ligne_actuelle is not None else {}
    payload["personnes"] = _personnes_depuis_contacts(contacts)
    payload.update(_blocs_depuis_transaction(proprietes))

    ligne, modele, creation = _persister(
        db, etude=etude, ligne=ligne_actuelle, payload=payload, source=SOURCE_HUBSPOT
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
            # Propriété lue mais hors du JSON (§5.4.1) : voir le TODO de la docstring.
            "dealstage": proprietes.get("dealstage"),
            "montant_transaction": modele.transaction.montant,
            **_empreinte(modele),
        },
        request=request,
    )
    return ligne, modele

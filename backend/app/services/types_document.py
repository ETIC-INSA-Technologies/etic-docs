"""Référentiel des types de documents et de leurs balises — ADM-03 (cahier §8.3).

Le référentiel est **entièrement administré** : aucun type n'est créé au démarrage, et aucun
code n'attend l'existence d'un type particulier (décision du 2026-10-05, cahier §15.13). Ce
module en livre l'administration : lecture, création, modification, archivage, suppression,
association d'un template Drive et choix des balises employées.

Trois invariants tiennent tout le module :

- la `famille` (`commercial`, `contractuel`, `intervenant`, `tresorerie`, `autre`) décide
  du comportement, pas le code : c'est la famille `intervenant` qui fait qu'un document
  désigne un intervenant (MET-16), et un administrateur peut rattacher un type à une autre
  famille (§5.3) ;
- `role_destinataire` est une **clé de rôle métier** (`client`, `intervenant`, `signataire`,
  `payeur`), jamais un nom interne HubSpot : la traduction appartient exclusivement à
  `services/roles_hubspot.py` (MET-03, `DATABASE.md` §2). Le contrat d'entrée
  (`schemas/type_document.py`) n'accepte que ces quatre clés, et le `CHECK` de la table les
  redit côté base ;
- la famille d'un type qui a déjà des documents **ne change plus** : ses documents ont été
  classés selon elle (un document intervenant désigne un intervenant, MET-16), et la changer
  rendrait ces documents incohérents avec leur type ;
- un type **archivé** (`archive=True`) n'est plus proposé à la génération ni à l'import, mais
  reste lisible et filtrable ;
- un type qu'au moins un document utilise **ne se supprime pas** (`409`, qui propose
  l'archivage) ; la FK `ON DELETE RESTRICT` de `documents.type_document_id` le refuserait de
  toute façon (`DATABASE.md` §4.3). Ses balises partent avec lui, son template reste sur le
  Drive ;
- toute modification est journalisée (`type.modification`, NFR-04), y compris l'édition des
  balises — c'est la même surface d'administration ; la suppression l'est sous
  `type.suppression` ;
- un template associé est **un Google Docs ou un Google Slides de `ETIC Docs/Templates`**
  (ADM-03, INT-03) : le serveur en propose la liste (`lister_templates`) et n'accepte que ce
  qu'il propose (`verifier_template`, avant toute écriture) — jamais un identifiant libre que
  la génération découvrirait invalide bien après la saisie ;
- un type qu'ETIC Docs ne génère jamais — une facture (`est_generable`) — ne reçoit **pas de
  template** : la génération le refuserait, template ou non.

Les balises se définissent **une fois**, dans leur référentiel (`services/balises.py`, §15.15) :
un type choisit seulement celles que ses documents remplissent (`remplacer_balises`), et ce
module refuse celles qui ne pourraient pas l'être (une balise d'intervenant hors de la famille
`intervenant`). Il ne les résout pas : c'est le rôle de `services/resolution_balises.py`.

Création et modification attendent Drive : leur écriture en base, synchrone, passe par
`run_in_threadpool` pour ne pas bloquer la boucle d'événements.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any, Final

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, selectinload
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core.constants import FAMILLE_INTERVENANT, FAMILLE_TRESORERIE
from app.core.db import conflit_si_doublon
from app.core.errors import AppError, champ_refuse, conflict, invalid_request, not_found
from app.integrations.docs_slides import (
    MIMES_TEMPLATE_SUPPORTES,
    DocsSlidesClient,
    client_docs_slides_partage,
    est_template_supporte,
)
from app.integrations.drive import (
    MIME_DOSSIER,
    DriveClient,
    FichierDrive,
    client_drive_partage,
)
from app.models import Balise, Document, TypeDocument, TypeDocumentBalise
from app.schemas.type_document import (
    TypeDocumentCreationIn,
    TypeDocumentMajIn,
    TypeDocumentOut,
)
from app.services import audit, resolution_balises

#: Opérations portées dans `details` de l'entrée d'audit. L'action reste `type.modification`
#: (vocabulaire figé, `DATABASE.md` §4.7) : c'est `details.operation` qui distingue les cas,
#: pour ne pas multiplier les actions à filtrer dans l'écran d'audit.
OPERATION_CREATION: Final[str] = "creation"
OPERATION_MODIFICATION: Final[str] = "modification"
OPERATION_BALISES: Final[str] = "balises"

#: `details.raison` des refus d'une modification de type (`409`) : chaînes machine stables.
RAISON_FAMILLE_TYPE_UTILISE: Final[str] = "famille_type_utilise"
RAISON_BALISES_HORS_FAMILLE: Final[str] = "balises_hors_famille"
#: Des balises lisent le document d'origine d'un avenant sur un type qui n'en est pas un (`422`
#: au rattachement, `409` quand le type cesse d'être un avenant).
RAISON_BALISES_HORS_AVENANT: Final[str] = "balises_hors_avenant"
RAISON_FAMILLE_TYPE_LIE: Final[str] = "famille_type_lie"
#: `details.raison` du refus de supprimer un type que des documents utilisent (`409`).
RAISON_TYPE_UTILISE: Final[str] = "type_utilise"

#: `details.errors[0].type` d'un template rattaché à un type jamais généré (`422`).
RAISON_TEMPLATE_TYPE_NON_GENERABLE: Final[str] = "template_type_non_generable"

#: `details.raison` d'un template inexploitable à l'usage (`409`, `template_remplissable`).
RAISON_TEMPLATE_ABSENT: Final[str] = "template_absent"
RAISON_TEMPLATE_INTROUVABLE: Final[str] = "template_introuvable"
RAISON_TEMPLATE_NON_REMPLISSABLE: Final[str] = "template_non_remplissable"


def _normaliser_code(code: str) -> str:
    """Code court, sans espace et en majuscules (`ce ` → `CE`).

    Le référentiel livré est en majuscules et `uq_types_document_code` est sensible à la
    casse : sans normalisation, « ce » créerait un second type que l'unicité laisserait
    passer et que l'explorateur filtrerait à vide (ADM-01 filtre par `code`).
    """
    normalise = code.strip().upper()
    if not normalise:
        raise invalid_request("Le code d'un type de document ne peut pas être vide.", code=code)
    return normalise


def _template_refuse(message: str, *, raison: str, file_id: str) -> AppError:
    """`422` sur le champ `template_drive_file_id`, que l'écran signale comme fautif."""
    return champ_refuse(
        "template_drive_file_id", message, type_=raison, template_drive_file_id=file_id
    )


def est_generable(*, famille: str) -> bool:
    """Le type est-il de ceux qu'ETIC Docs peut générer, template ou non ?

    Non pour une **facture** (famille trésorerie) : « ETIC Docs ne génère aucune facture »
    (§3.3). Règle unique : la génération la consulte pour refuser un tel type, et le
    rattachement d'un template pour le refuser dès l'enregistrement (ADM-03). Le phasage
    technique, jamais généré non plus, n'est pas un type de document (§15.11).
    """
    return famille != FAMILLE_TRESORERIE


def est_proposable(type_document: TypeDocument | TypeDocumentOut) -> bool:
    """La génération accepterait-elle ce type ? Non archivé, générable, doté d'un template.

    **Le** prédicat « générable » : le menu de génération (`generation.types_generables`), les
    avenants proposés sur un document (`avenants.types_possibles`) et le champ `generable` servi
    à l'admin (`TypeDocumentOut`) le lisent tous. La génération elle-même
    (`generation._verifier_type`) refuse dans le détail ce qu'il écarte. Ne lit que des
    attributs du type : il s'applique au modèle comme à sa sortie.
    """
    return (
        not type_document.archive
        and est_generable(famille=type_document.famille)
        and bool((type_document.template_drive_file_id or "").strip())
    )


def _refuser_template_non_generable(*, code: str, famille: str, file_id: str | None) -> None:
    """`422` si un template est rattaché à un type qu'ETIC Docs ne génère jamais (ADM-03).

    Refus **avant** la vérification dans Drive, comme les autres refus métier : le template ne
    servirait à rien, inutile de dépendre de Drive pour le dire.
    """
    if file_id and not est_generable(famille=famille):
        raise _template_refuse(
            f"Le type « {code} » ne se génère pas : il ne reçoit pas de template. Ses "
            "documents s'importent depuis le Drive.",
            raison=RAISON_TEMPLATE_TYPE_NON_GENERABLE,
            file_id=file_id,
        )


async def lister_templates(*, drive: DriveClient | None = None) -> list[FichierDrive]:
    """Templates proposables pour un type de document : `ETIC Docs/Templates` (ADM-03, INT-03).

    **Le Drive fait autorité** sur cette liste : les templates y sont déposés et retirés par
    les membres, sans qu'ETIC Docs en soit informé — la servir depuis PostgreSQL proposerait
    des fichiers disparus et cacherait les nouveaux. C'est le seul endroit du référentiel qui
    lit Drive en consultation ; l'association, elle, reste une donnée de la base (INT-04).

    Seuls les **Google Docs et Google Slides** sont rendus : ce sont les formats que la
    génération sait remplir (`MIMES_TEMPLATE_SUPPORTES`, GEN-03), et ceux que le cahier
    désigne. Le filtre est posé côté Drive, en un seul appel (§14.3). Le dossier `Templates`
    est créé s'il n'existe pas, comme partout : il fait partie de l'arborescence imposée.

    Drive indisponible : `IntegrationError`, donc `502 service=drive` (NFR-06) — l'écran garde
    alors le reste du formulaire utilisable, il ne peut simplement pas proposer de choix.
    """
    client = drive or client_drive_partage()
    dossier = await client.dossier_templates()
    return await client.lister(dossier_id=dossier, mime_types=sorted(MIMES_TEMPLATE_SUPPORTES))


async def verifier_template(file_id: str, *, drive: DriveClient | None = None) -> None:
    """Vérifie qu'un template est un fichier utilisable de `ETIC Docs/Templates` (ADM-03).

    C'est la contrepartie de `lister_templates` : le serveur n'accepte que ce qu'il propose.
    Refus `422` explicite si le fichier est inconnu du Drive partagé (identifiant faux, ou
    hors de portée du compte de service, INT-05), à la corbeille, s'il s'agit d'un dossier,
    s'il n'est pas **directement** dans `Templates` — l'emplacement que le cahier donne aux
    templates (ADM-03, INT-03, glossaire) —, ou s'il n'est ni un Google Docs ni un Google
    Slides, les deux seuls formats que la génération remplit (GEN-03). Le dossier `Templates`
    est créé s'il n'existe pas : il fait partie de l'arborescence imposée. Drive indisponible :
    `IntegrationError`, donc `502 service=drive` (NFR-06), comme ailleurs.
    """
    client = drive or client_drive_partage()
    fichier = await client.fichier(file_id)
    if fichier is None:
        raise _template_refuse(
            "Template introuvable dans le Drive partagé « ETIC Docs » : vérifiez l'identifiant.",
            raison="template_introuvable",
            file_id=file_id,
        )
    if fichier.corbeille:
        raise _template_refuse(
            "Ce template est dans la corbeille du Drive : restaurez-le ou choisissez-en un autre.",
            raison="template_a_la_corbeille",
            file_id=file_id,
        )
    if fichier.mime_type == MIME_DOSSIER:
        raise _template_refuse(
            "Cet identifiant désigne un dossier : un template est un fichier.",
            raison="template_n_est_pas_un_fichier",
            file_id=file_id,
        )
    if await client.dossier_templates() not in fichier.parents:
        raise _template_refuse(
            "Un template doit être rangé dans le dossier « Templates » du Drive « ETIC Docs ».",
            raison="template_hors_dossier_templates",
            file_id=file_id,
        )
    if not est_template_supporte(fichier.mime_type):
        # Refusé ici plutôt qu'à la génération, où le même fichier donnerait un `409` après
        # qu'un membre a demandé un document : c'est une erreur de configuration, et elle se
        # voit au rattachement.
        raise _template_refuse(
            "Un template est un Google Docs ou un Google Slides : seuls ces deux formats se "
            "remplissent.",
            raison="template_non_remplissable",
            file_id=file_id,
        )


def journaliser(
    db: Session,
    principal: Principal,
    *,
    type_document: TypeDocument,
    operation: str,
    request: Any = None,
    **details: Any,
) -> None:
    """Une modification du type au journal (`type.modification`, NFR-04) — `operation`
    distingue les cas ; partagé avec les liens d'avenant (`avenants.configurer_avenants`)."""
    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_TYPE_MODIFICATION,
        cible_type=audit.CIBLE_TYPE_DOCUMENT,
        cible_id=str(type_document.id),
        details={"operation": operation, "code": type_document.code, **details},
        request=request,
    )


def lister(db: Session, *, archive: bool | None = None) -> Sequence[TypeDocument]:
    """Liste le référentiel des types de documents (ADM-03, MET-04).

    Tri par `code` : c'est l'ordre sous lequel les membres connaissent le référentiel, et il
    rend la liste stable d'un appel à l'autre.

    `archive` filtre : `False` sert les écrans de **saisie** (import, génération), `True` les
    seuls types archivés ; `None` liste tout — l'écran d'administration, sans quoi un
    archivage serait irréversible depuis l'interface.
    """
    # Liens d'avenant et balises sont servis avec chaque type (`TypeDocumentOut`) : chargés avec
    # la liste, une requête par relation.
    requete = select(TypeDocument).options(
        selectinload(TypeDocument.types_parents),
        selectinload(TypeDocument.types_avenant),
        selectinload(TypeDocument.balises),
    )
    if archive is not None:
        requete = requete.where(TypeDocument.archive.is_(archive))
    return db.execute(requete.order_by(TypeDocument.code)).scalars().all()


def obtenir(db: Session, type_document_id: int) -> TypeDocument:
    """Type de document par identifiant, ou 404 explicite (ADM-03)."""
    type_document = db.get(TypeDocument, type_document_id)
    if type_document is None:
        raise not_found("Type de document introuvable.", type_document_id=type_document_id)
    return type_document


async def creer(
    db: Session,
    *,
    donnees: TypeDocumentCreationIn,
    principal: Principal,
    drive: DriveClient | None = None,
    request: Any = None,
) -> TypeDocument:
    """Crée un type de document (ADM-03).

    Séquence : permission (garde du routeur) → vérification du template dans Drive, s'il y en
    a un → écriture en transaction → audit. Le doublon de code est refusé en `409` par
    `conflit_si_doublon`, jamais en `500`.
    """
    _refuser_template_non_generable(
        code=_normaliser_code(donnees.code),
        famille=donnees.famille,
        file_id=donnees.template_drive_file_id,
    )
    if donnees.template_drive_file_id:
        await verifier_template(donnees.template_drive_file_id, drive=drive)
    return await run_in_threadpool(
        _inserer, db, donnees=donnees, principal=principal, request=request
    )


def _inserer(
    db: Session, *, donnees: TypeDocumentCreationIn, principal: Principal, request: Any
) -> TypeDocument:
    type_document = TypeDocument(
        code=_normaliser_code(donnees.code),
        libelle=donnees.libelle,
        famille=donnees.famille,
        role_destinataire=donnees.role_destinataire,
        template_drive_file_id=donnees.template_drive_file_id,
        archive=False,
        accepte_avenants=donnees.accepte_avenants,
    )
    db.add(type_document)
    with conflit_si_doublon("Un type de document porte déjà ce code.", code=type_document.code):
        db.flush()

    journaliser(
        db,
        principal,
        type_document=type_document,
        operation=OPERATION_CREATION,
        request=request,
        famille=type_document.famille,
        role_destinataire=type_document.role_destinataire,
        accepte_avenants=type_document.accepte_avenants,
    )
    return type_document


async def modifier(
    db: Session,
    *,
    type_document_id: int,
    donnees: TypeDocumentMajIn,
    principal: Principal,
    drive: DriveClient | None = None,
    request: Any = None,
) -> TypeDocument:
    """Modifie un type de document, archivage compris (ADM-03).

    `exclude_unset` : seuls les champs **présents dans la requête** sont touchés. C'est ce
    qui distingue « je ne parle pas du template » de « je détache le template »
    (`template_drive_file_id: null`) — un `PATCH` qui ne ferait pas cette différence
    effacerait à chaque appel ce qu'il ne mentionne pas.

    `code` n'est pas modifiable (absent du schéma d'entrée) : le changer romprait la lecture
    des documents déjà classés, qui désignent leur type par son code dans l'explorateur et
    la carte. Les refus métier (`_type_modifiable`) précèdent toute lecture de Drive.

    Le template n'est vérifié dans Drive que s'il **change** : l'écran renvoie tout le
    formulaire, et renommer un type ne doit ni dépendre de la disponibilité de Drive ni
    échouer parce qu'un template déjà associé a été déplacé depuis.
    """
    champs = donnees.model_dump(exclude_unset=True)
    if not champs:
        raise invalid_request("Aucune modification demandée.", type_document_id=type_document_id)
    type_document = await run_in_threadpool(_type_modifiable, db, type_document_id, champs)
    template = champs.get("template_drive_file_id")
    if template and template != type_document.template_drive_file_id:
        await verifier_template(template, drive=drive)
    return await run_in_threadpool(
        _appliquer_modification,
        db,
        type_document,
        champs=champs,
        principal=principal,
        request=request,
    )


def _nb_documents(db: Session, type_document_id: int) -> int:
    """Nombre de documents classés sous ce type."""
    return db.execute(
        select(func.count())
        .select_from(Document)
        .where(Document.type_document_id == type_document_id)
    ).scalar_one()


def _type_modifiable(db: Session, type_document_id: int, champs: dict[str, Any]) -> TypeDocument:
    """Le type, s'il accepte la modification demandée — `409` explicite sinon (ADM-03).

    - la famille d'un type qui a déjà des documents ne change pas (MET-16) : un RM passé
      `contractuel` garderait son intervenant, une CE passée `intervenant` n'en aurait pas ;
    - un type qu'ETIC Docs ne génère pas n'a pas de template, jugé sur l'état **après**
      modification : un type passé en trésorerie avec son template est refusé comme un
      template rattaché à une facture (`_refuser_template_non_generable`, `422`) ;
    - un type qui sort de la famille `intervenant` ne garde pas de balise dont la source est
      un intervenant : elle ne pourrait plus être remplie.
    """
    type_document = obtenir(db, type_document_id)
    famille = champs.get("famille", type_document.famille)
    change_de_famille = famille != type_document.famille

    _refuser_template_non_generable(
        code=type_document.code,
        famille=famille,
        file_id=champs.get("template_drive_file_id", type_document.template_drive_file_id),
    )
    if not change_de_famille:
        return type_document

    nb_documents = _nb_documents(db, type_document_id)
    if nb_documents:
        raise conflict(
            "Des documents sont déjà classés sous ce type : sa famille ne peut plus changer. "
            "Créez un nouveau type si besoin.",
            raison=RAISON_FAMILLE_TYPE_UTILISE,
            type_document_id=type_document_id,
            nb_documents=nb_documents,
        )
    # Un lien d'avenant n'unit que des types tous deux de la famille `intervenant`, ou tous deux
    # hors d'elle (§15.14, `avenants.configurer_avenants`) : y entrer ou en sortir romprait
    # la règle.
    lies = sorted(t.code for t in [*type_document.types_parents, *type_document.types_avenant])
    if lies and (famille == FAMILLE_INTERVENANT) != (type_document.famille == FAMILLE_INTERVENANT):
        raise conflict(
            "Ce type est lié à des avenants : retirez ces liens avant de le faire entrer dans la "
            "famille « intervenant » ou d'en sortir.",
            raison=RAISON_FAMILLE_TYPE_LIE,
            type_document_id=type_document_id,
            types_lies=lies,
        )
    if balises := cles_hors_famille(famille, type_document.balises):
        raise conflict(
            "Des balises de ce type désignent l'intervenant : retirez-les avant de le sortir de "
            "la famille « intervenant ».",
            raison=RAISON_BALISES_HORS_FAMILLE,
            type_document_id=type_document_id,
            balises=balises,
        )
    return type_document


# --- Ce qu'un type peut remplir --------------------------------------------------------
#
# Deux règles, lues partout où un type et une balise se rencontrent — rattachement, changement
# de famille ou de place parmi les avenants d'un type, changement de source d'une balise :
# une donnée de l'intervenant n'existe que sur un document intervenant (GEN-07), une donnée du
# document d'origine que sur un avenant (§15.14). Refusées dès là, plutôt qu'à la génération.


def est_type_avenant(type_document: TypeDocument) -> bool:
    """Le type complète-t-il un autre type ? C'est le lien qui le dit, pas la famille."""
    return bool(type_document.types_parents)


def remplit_intervenant(famille: str, source: str) -> bool:
    """Un type de cette famille remplit-il une balise de cette source, côté intervenant ?"""
    return famille == FAMILLE_INTERVENANT or not resolution_balises.source_intervenant(source)


def remplit_avenant(est_avenant: bool, source: str) -> bool:
    """Un type (avenant ou non) remplit-il une balise de cette source, côté avenant ?"""
    return est_avenant or not resolution_balises.source_avenant(source)


def cles_hors_famille(famille: str, balises: Iterable[Balise]) -> list[str]:
    """Clés, triées, des balises d'intervenant qu'un type de cette famille ne remplirait pas."""
    return sorted(
        balise.cle for balise in balises if not remplit_intervenant(famille, balise.source)
    )


def cles_hors_avenant(est_avenant: bool, balises: Iterable[Balise]) -> list[str]:
    """Clés, triées, des balises d'avenant qu'un type qui n'en est pas un ne remplirait pas."""
    return sorted(
        balise.cle for balise in balises if not remplit_avenant(est_avenant, balise.source)
    )


def refuser_avenants_perdus(
    type_document: TypeDocument, gardes: Iterable[TypeDocument] = ()
) -> None:
    """`409 balises_hors_avenant` si un avenant que ce type cesse de recevoir (hors `gardes`),
    sans autre type d'origine, ne serait plus un avenant alors que des balises y lisent le
    document d'origine — `details.avenants` : par code, les clés de ces balises.
    """
    gardes = set(gardes)
    if perdus := {
        avenant.code: cles
        for avenant in type_document.types_avenant
        if avenant not in gardes
        and all(parent.id == type_document.id for parent in avenant.types_parents)
        and (cles := cles_hors_avenant(False, avenant.balises))
    }:
        raise conflict(
            "Ces avenants ne compléteraient plus aucun type alors que des balises y lisent le "
            "document d'origine : retirez-les d'abord de ces avenants.",
            raison=RAISON_BALISES_HORS_AVENANT,
            type_document_id=type_document.id,
            avenants=perdus,
        )


def _appliquer_modification(
    db: Session,
    type_document: TypeDocument,
    *,
    champs: dict[str, Any],
    principal: Principal,
    request: Any,
) -> TypeDocument:
    avant = {champ: getattr(type_document, champ) for champ in champs}
    modifies = sorted(champ for champ, valeur in champs.items() if avant[champ] != valeur)
    for champ, valeur in champs.items():
        setattr(type_document, champ, valeur)
    db.flush()

    journaliser(
        db,
        principal,
        type_document=type_document,
        operation=OPERATION_MODIFICATION,
        request=request,
        champs_modifies=modifies,
        archive=type_document.archive,
    )
    return type_document


def supprimer(
    db: Session, *, type_document_id: int, principal: Principal, request: Any = None
) -> None:
    """Supprime un type de document (ADM-03), puis journalise (NFR-04).

    Refus `409` tant qu'au moins un document l'utilise : ses documents perdraient leur type.
    Le contrôle précède la FK `ON DELETE RESTRICT`, qui ne dirait ni pourquoi ni quoi faire.
    Refus `409 balises_hors_avenant` si un de ses avenants, sans autre type d'origine, cesserait
    d'en être un alors que des balises y lisent le document d'origine.
    Ses balises restent au référentiel, seuls leurs liens partent ; le template reste sur le
    Drive : ETIC Docs ne fait que cesser de l'associer.
    """
    type_document = obtenir(db, type_document_id)
    nb_documents = _nb_documents(db, type_document_id)
    if nb_documents:
        raise conflict(
            "Des documents utilisent encore ce type : il ne peut pas être supprimé. "
            "Archivez-le pour qu'il ne soit plus proposé.",
            raison=RAISON_TYPE_UTILISE,
            type_document_id=type_document_id,
            nb_documents=nb_documents,
        )
    refuser_avenants_perdus(type_document)

    # Journalisé avant la suppression : code et libellé ne se relisent plus ensuite.
    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_TYPE_SUPPRESSION,
        cible_type=audit.CIBLE_TYPE_DOCUMENT,
        cible_id=str(type_document.id),
        details={
            "code": type_document.code,
            "libelle": type_document.libelle,
            "famille": type_document.famille,
            "balises": len(type_document.balises),
        },
        request=request,
    )
    db.delete(type_document)
    db.flush()


def lister_balises(db: Session, *, type_document_id: int) -> Sequence[Balise]:
    """Balises qu'un type de document emploie, triées par clé (ADM-03, §15.15).

    Passe par `obtenir` : un type inexistant donne 404, et non une liste vide qui laisserait
    croire à un type sans balise. Les types de chaque balise, servis avec elle
    (`BaliseOut.types_document_ids`), sont chargés en une requête.
    """
    obtenir(db, type_document_id)
    return _avec_types(
        db,
        select(Balise)
        .join(TypeDocumentBalise, TypeDocumentBalise.balise_id == Balise.id)
        .where(TypeDocumentBalise.type_document_id == type_document_id),
    )


def _avec_types(db: Session, requete: Select[tuple[Balise]]) -> list[Balise]:
    """Les balises de la requête, triées par clé, leurs types chargés d'avance."""
    requete = requete.options(selectinload(Balise.types_document)).order_by(Balise.cle)
    return list(db.execute(requete).scalars())


def remplacer_balises(
    db: Session,
    *,
    type_document_id: int,
    balise_ids: Sequence[int],
    principal: Principal,
    request: Any = None,
) -> Sequence[Balise]:
    """Remplace intégralement les balises qu'un type emploie (ADM-03, §15.15).

    Les balises se **définissent** dans leur référentiel (`services/balises.py`) ; un type ne
    fait que choisir celles que ses documents remplissent. Remplacement plutôt qu'ajout et
    retrait unitaires : l'écran édite une sélection, et un remplacement atomique évite les états
    intermédiaires.

    Refus `422` sur `balise_ids`, avant toute écriture : une balise inconnue, une balise qui
    désigne l'intervenant sur un type qui n'est pas de la famille `intervenant` (GEN-07), ou une
    balise qui lit le document d'origine d'un avenant sur un type qui n'est pas un avenant —
    elles n'y seraient jamais remplies.
    """
    type_document = obtenir(db, type_document_id)
    demandees = list(dict.fromkeys(balise_ids))
    # Types chargés d'avance : la réponse les sert avec chaque balise.
    trouvees = {
        balise.id: balise
        for balise in _avec_types(db, select(Balise).where(Balise.id.in_(demandees)))
    }
    inconnues = [balise_id for balise_id in demandees if balise_id not in trouvees]
    if inconnues:
        raise champ_refuse(
            "balise_ids",
            "Une balise demandée n'existe pas (ou plus) : rechargez la liste.",
            type_="balise_inconnue",
            balises_inconnues=inconnues,
        )
    balises = list(trouvees.values())
    if hors_famille := cles_hors_famille(type_document.famille, balises):
        raise champ_refuse(
            "balise_ids",
            "Ces balises désignent l'intervenant : elles ne se remplissent que sur un document "
            f"de la famille « intervenant » ({', '.join(hors_famille)}).",
            type_=RAISON_BALISES_HORS_FAMILLE,
            balises_hors_famille=hors_famille,
        )
    if hors_avenant := cles_hors_avenant(est_type_avenant(type_document), balises):
        raise champ_refuse(
            "balise_ids",
            "Ces balises lisent le document d'origine d'un avenant : elles ne se remplissent que "
            f"sur un type d'avenant ({', '.join(hors_avenant)}).",
            type_=RAISON_BALISES_HORS_AVENANT,
            balises_hors_avenant=hors_avenant,
        )

    avant = {balise.cle for balise in type_document.balises}
    apres = {balise.cle for balise in balises}
    type_document.balises = balises
    db.flush()
    journaliser(
        db,
        principal,
        type_document=type_document,
        operation=OPERATION_BALISES,
        request=request,
        ajoutees=sorted(apres - avant),
        retirees=sorted(avant - apres),
    )
    return balises


def refuser_sans_template(type_document: TypeDocument) -> None:
    """`409 template_absent` si le type n'a pas de template associé."""
    if not (type_document.template_drive_file_id or "").strip():
        raise conflict(
            f"Le type « {type_document.code} » n'a pas de template : associez-en un dans la "
            "configuration des types de documents.",
            raison=RAISON_TEMPLATE_ABSENT,
            type_document_id=type_document.id,
            code=type_document.code,
        )


async def template_remplissable(
    type_document: TypeDocument, *, drive: DriveClient | None = None
) -> FichierDrive:
    """Le template du type, s'il existe encore et se remplit — `409` explicite sinon.

    **La** lecture d'un template avant usage, partagée par la génération (avant toute copie) et
    la comparaison du template aux balises du type : les deux disent la même chose d'un même
    fichier. Trois refus : pas de template ; template disparu du Drive partagé — supprimé,
    déplacé, **ou à la corbeille**, où il reste lisible par son identifiant mais n'est plus
    utilisable (`verifier_template` le refuse déjà au rattachement) ; ni Google Docs ni Google
    Slides. Drive indisponible : `IntegrationError`, donc `502 service=drive` (NFR-06).
    """
    refuser_sans_template(type_document)
    fichier = await (drive or client_drive_partage()).fichier(
        str(type_document.template_drive_file_id)
    )
    if fichier is None or fichier.corbeille:
        raise conflict(
            f"Le template du type « {type_document.code} » n'est plus dans le Drive partagé : "
            "réassociez-en un dans la configuration des types de documents.",
            raison=RAISON_TEMPLATE_INTROUVABLE,
            type_document_id=type_document.id,
            code=type_document.code,
        )
    if not est_template_supporte(fichier.mime_type or ""):
        raise conflict(
            f"Le template du type « {type_document.code} » n'est ni un Google Docs ni un "
            "Google Slides : seuls ces deux formats se remplissent.",
            raison=RAISON_TEMPLATE_NON_REMPLISSABLE,
            type_document_id=type_document.id,
            code=type_document.code,
        )
    return fichier


async def cles_du_template(
    type_document: TypeDocument,
    *,
    drive: DriveClient | None = None,
    docs_slides: DocsSlidesClient | None = None,
) -> list[str]:
    """Clés des balises `{{…}}` écrites dans le template du type, dans l'ordre du texte.

    Ce que l'écran confronte aux balises du type pour proposer d'ajouter celles qui manquent :
    la lecture de la génération (`template_remplissable`, `resolution_balises.cles_du_texte`),
    sans rien créer.
    """
    fichier = await template_remplissable(type_document, drive=drive)
    client_docs = docs_slides or client_docs_slides_partage()
    texte = await client_docs.texte(file_id=fichier.id, mime_type=str(fichier.mime_type))
    return resolution_balises.cles_du_texte(texte)

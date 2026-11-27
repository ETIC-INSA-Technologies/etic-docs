"""Référentiel des types de documents et de leurs balises — ADM-03 (cahier §8.3).

Le référentiel compte deux sortes de types (MET-04 amendée, §15.13 révisée) : les **types de
référence**, un par nature (`core/natures.py`), semés au démarrage (`seeds/seed.py`), et les
**types libres**, entièrement administrés. Ce module en livre l'administration : lecture,
création, modification, archivage, suppression, association des templates Drive et choix des
balises employées.

Les invariants qui tiennent le module :

- la **cible** d'un type (`core/natures.py::cible`) décide du comportement, pas le code ni la
  famille : c'est la cible `intervenant` qui fait qu'un document désigne un intervenant
  (MET-16). Celle d'un type de référence vient de sa nature ; celle d'un type libre, de sa
  famille. La famille, elle, ne fait plus que classer le type à l'affichage ;
- un **type de référence** garde le code, la famille et la cible de sa nature : sa famille ne
  change pas (`409 famille_type_reference`), et il ne se supprime pas (`409 type_reference`) —
  il s'archive. Le code d'une nature est refusé à un type libre (`409 code_reserve`). Libellé,
  rôle destinataire (MET-05), templates, balises et liens d'avenant restent réglables ;
- `role_destinataire` est une **clé de rôle métier** (`client`, `intervenant`, `signataire`,
  `payeur`), jamais un nom interne HubSpot : la traduction appartient exclusivement à
  `services/roles_hubspot.py` (MET-03, `DATABASE.md` §2). Le contrat d'entrée
  (`schemas/type_document.py`) n'accepte que ces quatre clés, et le `CHECK` de la table les
  redit côté base ;
- la famille d'un type libre qui a déjà des documents **ne change plus** : ses documents ont été
  classés selon sa cible (un document intervenant désigne un intervenant, MET-16), et la changer
  rendrait ces documents incohérents avec leur type ;
- un type **archivé** (`archive=True`) n'est plus proposé à la génération ni à l'import, mais
  reste lisible et filtrable ;
- un type qu'au moins un document utilise **ne se supprime pas** (`409`, qui propose
  l'archivage) ; la FK `ON DELETE RESTRICT` de `documents.type_document_id` le refuserait de
  toute façon (`DATABASE.md` §4.3). Ses balises partent avec lui, son template reste sur le
  Drive ;
- un type porte un template, et peut porter en plus un **template par type de contrat**
  d'étude (CE, CC, BC ; MET-04 amendée) : à la génération, celui du type de contrat de l'étude
  est retenu s'il existe, sinon celui du type (`template_pour`) ;
- toute modification est journalisée (`type.modification`, NFR-04), y compris l'édition des
  balises — c'est la même surface d'administration ; la suppression l'est sous
  `type.suppression` ;
- un template associé est **un Google Docs ou un Google Slides de `ETIC Docs/Templates`**
  (ADM-03, INT-03) : le serveur en propose la liste (`lister_templates`) et n'accepte que ce
  qu'il propose (`verifier_template`, avant toute écriture) — jamais un identifiant libre que
  la génération découvrirait invalide bien après la saisie ;
- un type qu'ETIC Docs ne génère jamais — une facture (`est_generable`) — ne reçoit **pas de
  template**, ni le sien ni un par contrat : la génération le refuserait, template ou non.

Les balises se définissent **une fois**, dans leur référentiel (`services/balises.py`, §15.15) :
un type choisit seulement celles que ses documents remplissent (`remplacer_balises`), et ce
module refuse celles qui ne pourraient pas l'être (une balise d'intervenant sur un type qui n'a
pas l'intervenant pour cible), ou dont le retrait priverait un de ses templates
(`choisir_balises`). Il ne les résout pas : c'est le rôle de `services/resolution_balises.py`.
Les balises d'un type valent pour tous ses templates.

Création et modification attendent Drive : leur écriture en base, synchrone, passe par
`run_in_threadpool` pour ne pas bloquer la boucle d'événements.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Any, Final

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, selectinload
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core import natures
from app.core.asynchrone import ensemble
from app.core.constants import FAMILLE_TRESORERIE, TYPES_CONTRAT
from app.core.db import conflit_si_doublon
from app.core.errors import AppError, champ_refuse, conflict, invalid_request, not_found
from app.integrations.base import CacheCourt
from app.integrations.docs_slides import (
    MIMES_TEMPLATE_SUPPORTES,
    DocsSlidesClient,
    LectureEntiere,
    client_docs_slides_partage,
    est_template_supporte,
)
from app.integrations.docs_slides_structure import StructureDocument, StructurePresentation
from app.integrations.drive import (
    MIME_DOCUMENT,
    MIME_DOSSIER,
    MIME_PRESENTATION,
    DriveClient,
    FichierDrive,
    client_drive_partage,
)
from app.models import Balise, Document, TypeDocument, TypeDocumentBalise, TypeDocumentTemplate
from app.schemas.type_document import (
    TypeDocumentCreationIn,
    TypeDocumentMajIn,
    TypeDocumentOut,
)
from app.services import audit, resolution_balises
from app.services.rendus import marqueurs
from app.services.rendus.marqueurs import (
    AnalyseDocs,
    AnalysePresentation,
    Constat,
)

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
#: Des balises lisent le livrable désigné sur un type qui n'a pas le livrable pour cible (`422`
#: au rattachement, MET-20).
RAISON_BALISES_HORS_LIVRABLE: Final[str] = "balises_hors_livrable"
#: L'autre document (§15.59) ne se génère pas : il n'emploie aucune balise.
RAISON_BALISES_HORS_CATEGORIE: Final[str] = "balises_hors_categorie"
RAISON_FAMILLE_TYPE_LIE: Final[str] = "famille_type_lie"
#: `details.raison` du refus de supprimer un type que des documents utilisent (`409`).
RAISON_TYPE_UTILISE: Final[str] = "type_utilise"
#: `details.raison` des refus propres aux types de référence (MET-04 amendée, `409`) : sa
#: suppression, le changement de sa famille, et le code d'une nature demandé pour un type libre.
RAISON_TYPE_REFERENCE: Final[str] = "type_reference"
RAISON_FAMILLE_TYPE_REFERENCE: Final[str] = "famille_type_reference"
RAISON_CODE_RESERVE: Final[str] = "code_reserve"

#: `details.errors[0].type` d'un template rattaché à un type jamais généré (`422`).
RAISON_TEMPLATE_TYPE_NON_GENERABLE: Final[str] = "template_type_non_generable"

#: `details.raison` d'un template inexploitable à l'usage (`409`, `template_remplissable`).
RAISON_TEMPLATE_ABSENT: Final[str] = "template_absent"
RAISON_TEMPLATE_INTROUVABLE: Final[str] = "template_introuvable"
RAISON_TEMPLATE_NON_REMPLISSABLE: Final[str] = "template_non_remplissable"
#: Les marqueurs de rendu du template ne se lisent pas (GEN-09) : refus avant toute copie.
RAISON_TEMPLATE_MAL_FORME: Final[str] = "template_mal_forme"
#: `details.raison` du refus de retirer d'un type une balise qu'un de ses templates écrit.
RAISON_BALISES_ECRITES: Final[str] = "balises_ecrites_dans_template"
#: Les balises du type ont changé pendant ce contrôle : un retrait non contrôlé est refusé.
RAISON_SELECTION_CHANGEE: Final[str] = "selection_changee"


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


def _template_refuse(
    message: str, *, raison: str, file_id: str, champ: str = "template_drive_file_id"
) -> AppError:
    """`422` sur le champ du template (`template_drive_file_id`, ou `templates_contrat.BC` pour
    un template par contrat), que l'écran signale comme fautif."""
    return champ_refuse(champ, message, type_=raison, template_drive_file_id=file_id)


def est_generable(*, famille: str, nature: str | None) -> bool:
    """Le type est-il de ceux qu'ETIC Docs peut générer, template ou non ?

    Non pour une **facture** (famille trésorerie) : « ETIC Docs ne génère aucune facture »
    (§3.3) ; non pour l'**autre document** (§15.59), qui ne fait que s'importer. Règle unique :
    la génération la consulte pour refuser un tel type, et le rattachement d'un template pour le
    refuser dès l'enregistrement (ADM-03). Le phasage
    technique, jamais généré non plus, n'est pas un type de document (§15.11).
    """
    return famille != FAMILLE_TRESORERIE and not natures.hors_categorie(nature)


@dataclass(frozen=True, slots=True)
class TemplateRetenu:
    """Template retenu pour une étude (`template_pour`)."""

    file_id: str
    #: Type de contrat dont c'est le template propre ; `None` : le template du type.
    type_contrat: str | None


def template_pour(
    type_document: TypeDocument | TypeDocumentOut, type_contrat: str | None
) -> TemplateRetenu | None:
    """Template retenu pour une étude de ce type de contrat (MET-04 amendée) : celui du type de
    contrat s'il existe, sinon celui du type ; `None` s'il n'y en a aucun.

    Sans type de contrat, le template du type. Ne lit que des attributs du type : il s'applique
    au modèle comme à sa sortie.
    """
    if type_contrat is not None and (
        propre := (type_document.templates_contrat.get(type_contrat) or "").strip()
    ):
        return TemplateRetenu(propre, type_contrat)
    if file_id := (type_document.template_drive_file_id or "").strip():
        return TemplateRetenu(file_id, None)
    return None


def est_proposable(
    type_document: TypeDocument | TypeDocumentOut, type_contrat: str | None = None
) -> bool:
    """La génération accepterait-elle ce type ? Non archivé, générable, admis sous ce type de
    contrat par sa nature — une CE, une CC, un BC et leurs avenants sous leur seul contrat
    (`natures.contrats_admis`) — et doté d'un template qui s'applique : le sien pour ce
    contrat, ou celui du type. Sans type de contrat (référentiel, admin) : pour l'un au moins
    des contrats admis.

    **Le** prédicat « générable » : le menu de génération (`generation.types_generables`), les
    avenants proposés sur un document (`avenants.types_possibles`) et le champ `generable` servi
    à l'admin (`TypeDocumentOut`, sans type de contrat : un template quelconque ; et
    `contrats_generables`, contrat par contrat) le lisent tous.
    La génération elle-même (`generation.preparation._verifier_type`) refuse dans le détail ce
    qu'il écarte.
    Ne lit que des attributs du type : il s'applique au modèle comme à sa sortie.
    """
    admis = natures.contrats_admis(type_document.nature)
    if type_contrat is None:
        return any(est_proposable(type_document, contrat) for contrat in admis)
    return (
        not type_document.archive
        and est_generable(famille=type_document.famille, nature=type_document.nature)
        and type_contrat in admis
        and template_pour(type_document, type_contrat) is not None
    )


def _refuser_template_non_generable(
    *,
    code: str,
    famille: str,
    nature: str | None,
    file_id: str | None,
    champ: str = "template_drive_file_id",
) -> None:
    """`422` si un template est rattaché à un type qu'ETIC Docs ne génère jamais (ADM-03).

    Refus **avant** la vérification dans Drive, comme les autres refus métier : le template ne
    servirait à rien, inutile de dépendre de Drive pour le dire.
    """
    if file_id and not est_generable(famille=famille, nature=nature):
        raise _template_refuse(
            f"Le type « {code} » ne se génère pas : il ne reçoit pas de template. Ses "
            "documents s'importent depuis le Drive.",
            raison=RAISON_TEMPLATE_TYPE_NON_GENERABLE,
            file_id=file_id,
            champ=champ,
        )


async def lister_templates(*, drive: DriveClient | None = None) -> list[FichierDrive]:
    """Templates proposables pour un type de document : `ETIC Docs/Templates` (ADM-03, INT-03).

    **Le Drive fait autorité** sur cette liste : les templates y sont déposés et retirés par
    les membres, sans qu'ETIC Docs en soit informé — la servir depuis PostgreSQL proposerait
    des fichiers disparus et cacherait les nouveaux. Avec `dossier_templates`, c'est le seul
    endroit du référentiel qui lit Drive en consultation ; l'association, elle, reste une
    donnée de la base (INT-04).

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


async def dossier_templates(*, drive: DriveClient | None = None) -> str:
    """Identifiant de `ETIC Docs/Templates`, créé s'il n'existe pas (INT-03).

    L'écran l'ouvre pour qu'un membre y dépose ou retouche un template : sans ce lien, il
    devrait le chercher dans le Drive partagé. Drive indisponible : `502 service=drive`.
    """
    return await (drive or client_drive_partage()).dossier_templates()


async def verifier_template(
    file_id: str, *, drive: DriveClient | None = None, champ: str = "template_drive_file_id"
) -> None:
    """Vérifie qu'un template est un fichier utilisable de `ETIC Docs/Templates` (ADM-03).

    `champ` : le champ que le refus désigne — `templates_contrat.BC` pour un template par
    contrat, vérifié exactement comme celui du type.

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
            champ=champ,
        )
    if fichier.corbeille:
        raise _template_refuse(
            "Ce template est dans la corbeille du Drive : restaurez-le ou choisissez-en un autre.",
            raison="template_a_la_corbeille",
            file_id=file_id,
            champ=champ,
        )
    if fichier.mime_type == MIME_DOSSIER:
        raise _template_refuse(
            "Cet identifiant désigne un dossier : un template est un fichier.",
            raison="template_n_est_pas_un_fichier",
            file_id=file_id,
            champ=champ,
        )
    if await client.dossier_templates() not in fichier.parents:
        raise _template_refuse(
            "Un template doit être rangé dans le dossier « Templates » du Drive « ETIC Docs ».",
            raison="template_hors_dossier_templates",
            file_id=file_id,
            champ=champ,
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
            champ=champ,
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
        selectinload(TypeDocument.templates_par_contrat),
    )
    if archive is not None:
        requete = requete.where(TypeDocument.archive.is_(archive))
    return db.execute(requete.order_by(TypeDocument.code)).scalars().all()


def obtenir(db: Session, type_document_id: int) -> TypeDocument:
    """Type de document par identifiant, ou 404 explicite (ADM-03).

    Ses templates par contrat viennent avec lui : `template_pour` les lit, parfois depuis du
    code asynchrone (`cles_du_template`), où un chargement paresseux bloquerait la boucle
    d'événements le temps d'une requête. Un `db.get` n'y suffirait pas : il rend tel quel un type
    déjà présent dans la session (chargé par un document ou un lien d'avenant) sans appliquer
    l'option — d'où `populate_existing`."""
    type_document = db.execute(
        select(TypeDocument)
        .where(TypeDocument.id == type_document_id)
        .options(selectinload(TypeDocument.templates_par_contrat))
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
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
    """Crée un **type libre** (ADM-03) ; les types de référence, eux, sont semés au démarrage.

    Séquence : permission (garde du routeur) → refus métier → vérification du template dans
    Drive, s'il y en a un → écriture en transaction → audit. Le code d'une nature est refusé en
    `409 code_reserve` (MET-04 amendée) : il appartient à son type de référence, qui existe
    déjà. Le doublon de code est refusé en `409` par `conflit_si_doublon`, jamais en `500`.
    Comme les refus voisins, ces refus ne sont pas journalisés : rien n'a eu lieu.
    """
    code = _normaliser_code(donnees.code)
    if code in natures.NATURES:
        raise conflict(
            f"Le code « {code} » est celui d'un type de référence : choisissez-en un autre.",
            raison=RAISON_CODE_RESERVE,
            code=code,
        )
    _refuser_template_non_generable(
        code=code,
        famille=donnees.famille,
        nature=None,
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
    actuels = type_document.templates_contrat
    for type_contrat, propre in (champs.get("templates_contrat") or {}).items():
        if propre and propre != actuels.get(type_contrat):
            await verifier_template(propre, drive=drive, champ=_champ_contrat(type_contrat))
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

    - la famille d'un **type de référence** ne change pas (MET-04 amendée) : sa nature la fixe,
      avec son code et sa cible (`409 famille_type_reference`) ;
    - la famille d'un type libre qui a déjà des documents ne change pas (MET-16) : un type passé
      hors de la famille `intervenant` garderait l'intervenant de ses documents ;
    - un type qu'ETIC Docs ne génère pas n'a pas de template — ni le sien, ni un par contrat —,
      jugé sur l'état **après** modification : un type passé en trésorerie avec son template
      est refusé comme un template rattaché à une facture (`_refuser_template_non_generable`,
      `422`) ;
    - un type libre dont la cible cesse d'être l'intervenant ne garde pas de balise dont la
      source est un intervenant : elle ne pourrait plus être remplie.

    Comme les autres refus d'écriture du référentiel, aucun n'est journalisé : rien n'a eu lieu.
    """
    type_document = obtenir(db, type_document_id)
    famille = champs.get("famille", type_document.famille)
    change_de_famille = famille != type_document.famille
    if change_de_famille and type_document.reference:
        raise conflict(
            f"« {type_document.code_affiche} » est un type de référence : sa famille est celle "
            "de sa nature et ne change pas.",
            raison=RAISON_FAMILLE_TYPE_REFERENCE,
            type_document_id=type_document_id,
            code=type_document.code,
        )

    _refuser_template_non_generable(
        code=type_document.code_affiche,
        famille=famille,
        nature=type_document.nature,
        file_id=champs.get("template_drive_file_id", type_document.template_drive_file_id),
    )
    propres = {**type_document.templates_contrat, **(champs.get("templates_contrat") or {})}
    for type_contrat, propre in sorted(propres.items()):
        _refuser_template_non_generable(
            code=type_document.code_affiche,
            famille=famille,
            nature=type_document.nature,
            file_id=propre,
            champ=_champ_contrat(type_contrat),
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
    # Un lien d'avenant n'unit que des types qui ont tous deux l'intervenant pour cible, ou
    # aucun des deux (§15.14, `avenants.configurer_avenants`) : changer de cible romprait la
    # règle. Seul un type libre arrive ici, dont la famille décide de la cible.
    cible = natures.cible(nature=type_document.nature, famille=famille)
    lies = sorted(t.code for t in [*type_document.types_parents, *type_document.types_avenant])
    intervenant_avant = type_document.cible == natures.CIBLE_INTERVENANT
    intervenant_apres = cible == natures.CIBLE_INTERVENANT
    if lies and intervenant_apres != intervenant_avant:
        raise conflict(
            "Ce type est lié à des avenants : retirez ces liens avant de le faire entrer dans la "
            "famille « intervenant » ou d'en sortir.",
            raison=RAISON_FAMILLE_TYPE_LIE,
            type_document_id=type_document_id,
            types_lies=lies,
        )
    if balises := cles_hors_cible(cible, type_document.balises):
        raise conflict(
            "Des balises de ce type désignent l'intervenant : retirez-les avant de le sortir de "
            "la famille « intervenant ».",
            raison=RAISON_BALISES_HORS_FAMILLE,
            type_document_id=type_document_id,
            balises=balises,
        )
    return type_document


def _champ_contrat(type_contrat: str) -> str:
    """Champ d'un template par contrat, tel qu'un refus le désigne : `templates_contrat.BC`."""
    return f"templates_contrat.{type_contrat}"


# --- Ce qu'un type peut remplir --------------------------------------------------------
#
# Deux règles, lues partout où un type et une balise se rencontrent — rattachement, changement
# de famille ou de place parmi les avenants d'un type, changement de source d'une balise :
# une donnée de l'intervenant n'existe que sur un type qui a l'intervenant pour cible (GEN-07,
# MET-04 amendée), une donnée du document d'origine que sur un avenant (§15.14). Refusées dès
# là, plutôt qu'à la génération.


def est_type_avenant(type_document: TypeDocument) -> bool:
    """Le type complète-t-il un autre type ? C'est le lien qui le dit, pas la famille."""
    return bool(type_document.types_parents)


def remplit_intervenant(cible: str, source: str) -> bool:
    """Un type de cette cible remplit-il une balise de cette source, côté intervenant ?"""
    return cible == natures.CIBLE_INTERVENANT or not resolution_balises.source_intervenant(source)


def remplit_avenant(est_avenant: bool, source: str) -> bool:
    """Un type (avenant ou non) remplit-il une balise de cette source, côté avenant ?"""
    return est_avenant or not resolution_balises.source_avenant(source)


def remplit_livrable(cible: str, source: str) -> bool:
    """Un type de cette cible remplit-il une balise de cette source, côté livrable (MET-20) ?"""
    return cible == natures.CIBLE_LIVRABLE or not resolution_balises.source_livrable(source)


def cles_hors_cible(cible: str, balises: Iterable[Balise]) -> list[str]:
    """Clés, triées, des balises d'intervenant qu'un type de cette cible ne remplirait pas."""
    return sorted(balise.cle for balise in balises if not remplit_intervenant(cible, balise.source))


def cles_hors_livrable(cible: str, balises: Iterable[Balise]) -> list[str]:
    """Clés, triées, des balises de livrable qu'un type de cette cible ne remplirait pas."""
    return sorted(balise.cle for balise in balises if not remplit_livrable(cible, balise.source))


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
    """Écrit les champs demandés, puis journalise ceux qui changent (`type.modification`).

    Un template par contrat se journalise comme le template du type : par son champ,
    `templates_contrat.BC` parmi `champs_modifies`, sans l'identifiant Drive.
    """
    propres = champs.pop("templates_contrat", None) or {}
    avant = {champ: getattr(type_document, champ) for champ in champs}
    modifies = [champ for champ, valeur in champs.items() if avant[champ] != valeur]
    for champ, valeur in champs.items():
        setattr(type_document, champ, valeur)
    lignes = {ligne.type_contrat: ligne for ligne in type_document.templates_par_contrat}
    for type_contrat, propre in propres.items():
        ligne = lignes.get(type_contrat)
        if ligne is not None and propre is None:
            type_document.templates_par_contrat.remove(ligne)
        elif ligne is not None and propre != ligne.template_drive_file_id:
            ligne.template_drive_file_id = propre
        elif ligne is None and propre is not None:
            type_document.templates_par_contrat.append(
                TypeDocumentTemplate(type_contrat=type_contrat, template_drive_file_id=propre)
            )
        else:
            continue
        modifies.append(_champ_contrat(type_contrat))
    db.flush()

    journaliser(
        db,
        principal,
        type_document=type_document,
        operation=OPERATION_MODIFICATION,
        request=request,
        champs_modifies=sorted(modifies),
        archive=type_document.archive,
    )
    return type_document


def supprimer(
    db: Session, *, type_document_id: int, principal: Principal, request: Any = None
) -> None:
    """Supprime un type de document (ADM-03), puis journalise (NFR-04).

    Refus `409 type_reference` pour un type de référence (MET-04 amendée) : il s'archive, mais
    ne se supprime pas — le seed le recréerait d'ailleurs au démarrage suivant.
    Refus `409` tant qu'au moins un document l'utilise : ses documents perdraient leur type.
    Le contrôle précède la FK `ON DELETE RESTRICT`, qui ne dirait ni pourquoi ni quoi faire.
    Refus `409 balises_hors_avenant` si un de ses avenants, sans autre type d'origine, cesserait
    d'en être un alors que des balises y lisent le document d'origine. Aucun refus n'est
    journalisé.
    Ses balises restent au référentiel, seuls leurs liens partent ; ses templates restent sur le
    Drive : ETIC Docs ne fait que cesser de les associer.
    """
    type_document = obtenir(db, type_document_id)
    if type_document.reference:
        raise conflict(
            f"« {type_document.code_affiche} » est un type de référence : il ne peut pas être "
            "supprimé. Archivez-le pour qu'il ne soit plus proposé.",
            raison=RAISON_TYPE_REFERENCE,
            type_document_id=type_document_id,
            code=type_document.code,
        )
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


def balises_du_type(db: Session, type_document: TypeDocument) -> list[Balise]:
    """Balises qu'un type **déjà chargé** emploie, triées par clé — la lecture de la génération.

    Une requête, sans relire le type ni charger les types de chaque balise : la résolution ne
    lit d'une balise que sa clé, sa source et son format (`resolution_balises.DefinitionBalise`).
    """
    requete = (
        select(Balise)
        .join(TypeDocumentBalise, TypeDocumentBalise.balise_id == Balise.id)
        .where(TypeDocumentBalise.type_document_id == type_document.id)
        .order_by(Balise.cle)
    )
    return list(db.execute(requete).scalars())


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
    retraits_controles: Collection[str] | None = None,
) -> Sequence[Balise]:
    """Remplace intégralement les balises qu'un type emploie (ADM-03, §15.15).

    **Sans** le contrôle des templates, qui demande Google : la route passe par
    `choisir_balises`, qui le fait d'abord et passe ici les clés contrôlées
    (`retraits_controles`). Un retrait de plus — une balise ajoutée au type entre-temps par un
    autre membre — est refusé (`409 selection_changee`) plutôt que fait sans contrôle.

    Les balises se **définissent** dans leur référentiel (`services/balises.py`) ; un type ne
    fait que choisir celles que ses documents remplissent. Remplacement plutôt qu'ajout et
    retrait unitaires : l'écran édite une sélection, et un remplacement atomique évite les états
    intermédiaires.

    Refus `422` sur `balise_ids`, avant toute écriture : une balise inconnue, une balise qui
    désigne l'intervenant sur un type qui n'a pas l'intervenant pour cible (GEN-07, MET-04
    amendée), ou une balise qui lit le document d'origine d'un avenant sur un type qui n'est
    pas un avenant — elles n'y seraient jamais remplies.
    """
    type_document = obtenir(db, type_document_id)
    balises = _balises_demandees(db, type_document, balise_ids)
    avant = {balise.cle for balise in type_document.balises}
    apres = {balise.cle for balise in balises}
    if retraits_controles is not None and (avant - apres) - set(retraits_controles):
        raise conflict(
            "Les balises de ce type ont changé entre-temps : rechargez la page, puis recommencez.",
            raison=RAISON_SELECTION_CHANGEE,
            type_document_id=type_document.id,
        )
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


def _balises_demandees(
    db: Session, type_document: TypeDocument, balise_ids: Sequence[int]
) -> list[Balise]:
    """Les balises de `balise_ids`, ou le `422` sur `balise_ids` de `remplacer_balises`."""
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
    refuser_inemployables(type_document, balises)
    return balises


async def choisir_balises(
    db: Session,
    *,
    type_document_id: int,
    balise_ids: Sequence[int],
    principal: Principal,
    request: Any = None,
    drive: DriveClient | None = None,
    docs_slides: DocsSlidesClient | None = None,
) -> Sequence[Balise]:
    """`remplacer_balises`, après avoir vérifié qu'aucune balise retirée n'est écrite dans un
    template du type : `409 balises_ecrites_dans_template` sinon, qui les nomme avec leurs
    templates (`details.balises`, clé → templates).

    Retirée, une telle balise ferait refuser la génération de ce template (GEN-04) : c'est au
    template de la perdre d'abord. Les templates ne sont lus que si la sélection perd une
    balise — un ajout ne coûte aucun appel à Google —, et Google indisponible refuse le retrait
    (`502`) plutôt que de le laisser passer sans contrôle.
    """
    type_document, retirees = await run_in_threadpool(
        _balises_retirees, db, type_document_id, balise_ids
    )
    if ecrites := await templates_ecrivant(
        type_document, retirees, drive=drive, docs_slides=docs_slides
    ):
        raise conflict(
            "Ces balises sont écrites dans un template du type : retirez-les d'abord du "
            "template, puis du type ("
            + nommer_templates({resolution_balises.marqueur(c): t for c, t in ecrites.items()})
            + ").",
            raison=RAISON_BALISES_ECRITES,
            type_document_id=type_document.id,
            balises=ecrites,
        )
    return await run_in_threadpool(
        remplacer_balises,
        db,
        type_document_id=type_document_id,
        balise_ids=balise_ids,
        principal=principal,
        request=request,
        retraits_controles=retirees,
    )


def _balises_retirees(
    db: Session, type_document_id: int, balise_ids: Sequence[int]
) -> tuple[TypeDocument, list[str]]:
    """Le type, et les clés des balises qu'il emploie et que `balise_ids` ne garde pas. Les
    refus `422` de `remplacer_balises` passent d'abord : une demande invalide ne lit rien."""
    type_document = obtenir(db, type_document_id)
    _balises_demandees(db, type_document, balise_ids)
    gardees = set(balise_ids)
    return type_document, [b.cle for b in type_document.balises if b.id not in gardees]


def nommer_templates(templates: dict[str, list[str]]) -> str:
    """« {{a}} : template du type ; {{b}} : template CE » — ce qu'un refus nomme, par balise
    ou par type (`balises.supprimer`)."""
    return " ; ".join(f"{objet} : {', '.join(noms)}" for objet, noms in templates.items())


def refuser_inemployables(type_document: TypeDocument, balises: Sequence[Balise]) -> None:
    """`422` sur `balise_ids` si une de ces balises ne se remplirait jamais sur ce type : elle
    désigne l'intervenant, le livrable ou le document d'origine d'un avenant, et le type n'en a
    pas, ou le type est l'autre document (§15.59), qui ne se génère jamais. Partagée avec
    l'import des balises de référence (`services/import_balises.py`)."""
    if type_document.hors_categorie and balises:
        raise champ_refuse(
            "balise_ids",
            f"« {type_document.libelle} » ne se génère pas : il n'emploie aucune balise.",
            type_=RAISON_BALISES_HORS_CATEGORIE,
        )
    if hors_famille := cles_hors_cible(type_document.cible, balises):
        raise champ_refuse(
            "balise_ids",
            "Ces balises désignent l'intervenant : elles ne se remplissent que sur un document "
            f"qui désigne un intervenant ({', '.join(hors_famille)}).",
            type_=RAISON_BALISES_HORS_FAMILLE,
            balises_hors_famille=hors_famille,
        )
    if hors_livrable := cles_hors_livrable(type_document.cible, balises):
        raise champ_refuse(
            "balise_ids",
            "Ces balises lisent le livrable désigné : elles ne se remplissent que sur un document "
            f"qui désigne un livrable ({', '.join(hors_livrable)}).",
            type_=RAISON_BALISES_HORS_LIVRABLE,
            balises_hors_livrable=hors_livrable,
        )
    if hors_avenant := cles_hors_avenant(est_type_avenant(type_document), balises):
        raise champ_refuse(
            "balise_ids",
            "Ces balises lisent le document d'origine d'un avenant : elles ne se remplissent que "
            f"sur un type d'avenant ({', '.join(hors_avenant)}).",
            type_=RAISON_BALISES_HORS_AVENANT,
            balises_hors_avenant=hors_avenant,
        )


def _sous_contrat(type_contrat: str | None) -> str:
    """« pour une étude sous BC », ou rien : ce qu'un refus ajoute au nom du type."""
    return "" if type_contrat is None else f" pour une étude sous {type_contrat}"


def _template_absent(type_document: TypeDocument, type_contrat: str | None) -> AppError:
    """`409 template_absent` : aucun template ne s'applique à une étude de `type_contrat`."""
    return conflict(
        f"Le type « {type_document.code_affiche} » n'a pas de "
        f"template{_sous_contrat(type_contrat)} :"
        " associez-en un dans la configuration des types de documents.",
        raison=RAISON_TEMPLATE_ABSENT,
        type_document_id=type_document.id,
        code=type_document.code,
        type_contrat=type_contrat,
    )


def refuser_sans_template(type_document: TypeDocument, type_contrat: str | None = None) -> None:
    """`409 template_absent` si aucun template ne s'applique à une étude de `type_contrat`
    (`template_pour`) — la garde de la génération, avant toute lecture de Drive."""
    if template_pour(type_document, type_contrat) is None:
        raise _template_absent(type_document, type_contrat)


async def template_remplissable(
    type_document: TypeDocument,
    *,
    type_contrat: str | None = None,
    drive: DriveClient | None = None,
) -> FichierDrive:
    """Le template retenu pour une étude de `type_contrat` — le sien s'il en a un, sinon celui
    du type (`template_pour`) —, s'il existe encore et se remplit ; `409` explicite sinon.

    **La** lecture d'un template avant usage, partagée par la génération (avant toute copie) et
    la comparaison du template aux balises du type : les deux disent la même chose d'un même
    fichier. Trois refus : pas de template ; template disparu du Drive partagé — supprimé,
    déplacé, **ou à la corbeille**, où il reste lisible par son identifiant mais n'est plus
    utilisable (`verifier_template` le refuse déjà au rattachement) ; ni Google Docs ni Google
    Slides. Drive indisponible : `IntegrationError`, donc `502 service=drive` (NFR-06).
    """
    retenu = template_pour(type_document, type_contrat)
    if retenu is None:
        raise _template_absent(type_document, type_contrat)
    fichier = await (drive or client_drive_partage()).fichier(retenu.file_id)
    if fichier is None or fichier.corbeille:
        raise conflict(
            f"Le template du type « {type_document.code_affiche} »"
            f"{_sous_contrat(retenu.type_contrat)} n'est plus dans le Drive partagé : "
            "réassociez-en un dans la configuration des types de documents.",
            raison=RAISON_TEMPLATE_INTROUVABLE,
            type_document_id=type_document.id,
            code=type_document.code,
            type_contrat=retenu.type_contrat,
        )
    if not est_template_supporte(fichier.mime_type or ""):
        raise conflict(
            f"Le template du type « {type_document.code_affiche} »"
            f"{_sous_contrat(retenu.type_contrat)} n'est ni un Google Docs ni un Google Slides : "
            "seuls ces deux formats se remplissent.",
            raison=RAISON_TEMPLATE_NON_REMPLISSABLE,
            type_document_id=type_document.id,
            code=type_document.code,
            type_contrat=retenu.type_contrat,
        )
    return fichier


@dataclass(frozen=True, slots=True)
class TemplateExamine:
    """Un template lu pour la génération ou pour le contrôle à l'association (GEN-09)."""

    fichier: FichierDrive
    #: Balises **ordinaires** : clé → formes littérales, canonique comprise, dans l'ordre du
    #: texte. Ni directives, ni balises d'élément d'une ligne modèle ; les balises que les
    #: conditions `is` interrogent y figurent, sans forme à remplacer.
    formes: dict[str, tuple[str, ...]]
    #: Rendus du template (Docs ou Slides), `None` s'il n'en porte pas.
    rendus: AnalyseDocs | AnalysePresentation | None
    constats: tuple[Constat, ...]
    #: Signataires dont le texte porte la directive de signature (`marqueurs.roles_signature`,
    #: SIG-03) : relevés sur le texte entier, que le template ait ou non d'autres marqueurs.
    signatures: frozenset[str] = frozenset()


#: Durée de vie d'une analyse de template en cache (`examiner_template`). La révision est dans
#: la clé : un template modifié est relu dès l'examen suivant, quelle que soit la durée.
#: Celle-ci ne borne que la mémoire, et couvre un parcours de la fenêtre de génération (type,
#: désignation, acompte, correction, génération), qui examine 4 à 5 fois le même template.
TTL_CACHE_TEMPLATES_SECONDES: Final[float] = 300.0

#: Plafond d'entrées du cache : un template par type et par type de contrat, une cible chacun
#: — quelques dizaines en tout. Au-delà, les plus anciennes partent (`CacheCourt`).
TAILLE_CACHE_TEMPLATES: Final[int] = 64

#: Cache **par processus** de l'examen d'un template : balises ordinaires, rendus et constats,
#: jamais le fichier (relu à chaque examen) ni la réponse brute de l'API. Clé :
#: `<file_id>|<révision>|<type MIME>|<cible>`, soit tout ce dont l'examen dépend — le contenu du
#: fichier (sa révision, `DocsSlidesClient.revision`), l'API qui le lit et la cible du type,
#: que l'analyse des marqueurs reçoit. Un paramètre de plus passé à `formes_du_texte` ou à
#: `_analyser` entre dans la clé. Les entrées ne sortent jamais telles quelles :
#: `examiner_template` en rend une copie.
_cache_templates: CacheCourt[TemplateExamine] = CacheCourt(TAILLE_CACHE_TEMPLATES)


def vider_cache_templates() -> None:
    """Purge le cache de l'analyse des templates — à appeler entre deux tests."""
    _cache_templates.vider()


def _cle_cache_template(fichier: FichierDrive, revision: str | None, cible: str) -> str | None:
    """Clé du cache de l'examen de `fichier`, ou `None` sans révision connue : pas de cache."""
    if not revision:
        return None
    return f"{fichier.id}|{revision}|{fichier.mime_type}|{cible}"


def _analyser(
    structure: StructureDocument | StructurePresentation, cible: str
) -> AnalyseDocs | AnalysePresentation:
    """Les marqueurs d'un Google Docs ou d'un Google Slides (`rendus.marqueurs`)."""
    if isinstance(structure, StructureDocument):
        return marqueurs.analyser_document(structure, cible=cible)
    return marqueurs.analyser_presentation(structure, cible=cible)


async def analyser_structure(
    client: DocsSlidesClient, file_id: str, mime_type: str, cible: str
) -> AnalyseDocs | AnalysePresentation:
    """Lit la structure d'un fichier (`lire_structure`) et en analyse les marqueurs — la copie
    d'un template, relue avant sa composition (`generation/ecriture.py`). `cible` : celle du
    type, comme pour le template. L'analyse, du calcul pur sur une réponse de Google qui peut
    peser plusieurs centaines de kilo-octets, tourne hors de la boucle d'événements."""
    structure = await client.lire_structure(file_id=file_id, mime_type=mime_type)
    return await run_in_threadpool(_analyser, structure, cible)


async def examiner_template(
    type_document: TypeDocument,
    *,
    type_contrat: str | None = None,
    drive: DriveClient | None = None,
    docs_slides: DocsSlidesClient | None = None,
) -> TemplateExamine:
    """Le template retenu pour une étude de `type_contrat` (`template_remplissable`), ses
    balises et ses marqueurs de rendu (GEN-02, GEN-09).

    Le template est lu **une fois**, entier (`DocsSlidesClient.lire_entier`) : son texte donne
    les balises, et la même réponse sa structure quand il faut l'analyser. Un template **sans
    marqueur** suit le chemin de toujours. Un Google Docs dont le texte annonce des marqueurs
    (`rendus.marqueurs.porte_des_marqueurs`) est analysé **structuré**, pour situer ses lignes
    modèles et ses blocs ; ses directives et ses balises d'élément sortent alors des balises
    ordinaires — la résolution ne les refuse pas comme des clés que le type n'emploie pas —, et
    les balises que ses conditions interrogent y entrent. La cible du type est passée aux
    analyses : dans un document qui désigne un intervenant ou un livrable, les balises de cet
    élément restent ordinaires (`marqueurs.LISTE_DESIGNEE_PAR_CIBLE`).

    Un **Google Slides** est toujours analysé structuré : ses directives sont dans les notes du
    présentateur, que le relevé du texte ignore, et une diapositive conditionnelle n'a parfois
    aucune autre marque.

    L'analyse est **mise en cache** sur la révision du fichier (`_cache_templates`) : un
    template inchangé depuis l'examen précédent ne coûte que le `files.get` de
    `template_remplissable`, qui a lieu de toute façon — présence, corbeille, type —, et la
    lecture de sa révision, sous masque (`INTEGRATIONS.md` §3.3). Une modification change la
    révision dès son enregistrement, et le template est relu dès l'examen suivant. Relu, il est
    rangé sous la révision de **sa** lecture, pas sous celle lue juste avant : un
    enregistrement entre les deux ne range pas un contenu sous une révision qui n'est pas la
    sienne. Ce qui est rendu est une copie : le fichier est celui du `files.get` qui vient
    d'avoir lieu, et les balises un dictionnaire neuf, qu'un appelant peut modifier sans
    toucher à l'entrée.
    """
    fichier = await template_remplissable(type_document, type_contrat=type_contrat, drive=drive)
    client_docs = docs_slides or client_docs_slides_partage()
    mime_type = str(fichier.mime_type)
    cible = type_document.cible
    revision = await client_docs.revision(file_id=fichier.id, mime_type=mime_type)
    cle = _cle_cache_template(fichier, revision, cible)
    examine = None if cle is None else _cache_templates.lire(cle)
    if examine is None:
        lu = await client_docs.lire_entier(file_id=fichier.id, mime_type=mime_type)
        examine = await run_in_threadpool(_examiner_lecture, fichier, cible, lu)
        if (cle := _cle_cache_template(fichier, lu.revision, cible)) is not None:
            _cache_templates.ecrire(cle, examine, TTL_CACHE_TEMPLATES_SECONDES)
    return replace(examine, fichier=fichier, formes=dict(examine.formes))


def _examiner_lecture(fichier: FichierDrive, cible: str, lu: LectureEntiere) -> TemplateExamine:
    """Balises ordinaires et marqueurs de rendu d'un template lu entier (`examiner_template`).
    Du calcul pur, qui tourne hors de la boucle d'événements."""
    mime_type = str(fichier.mime_type)
    formes = resolution_balises.formes_du_texte(lu.texte)
    signatures = marqueurs.roles_signature(formes)
    if not (
        mime_type == MIME_PRESENTATION
        or (mime_type == MIME_DOCUMENT and marqueurs.porte_des_marqueurs(formes, cible=cible))
    ):
        return TemplateExamine(
            fichier=fichier, formes=formes, rendus=None, constats=(), signatures=signatures
        )
    structure = lu.structure()
    analyse = _analyser(structure, cible)
    ordinaires = {
        cle: valeur for cle, valeur in formes.items() if cle not in analyse.cles_composition
    }
    for cle in analyse.cles_conditions:
        ordinaires.setdefault(cle, ())
    if isinstance(structure, StructurePresentation):
        # Balises du texte alternatif d'une image : la photo d'un membre (GEN-19). Rien à
        # remplacer dans le texte ; la génération pose la photo à la place de l'image.
        for cle in marqueurs.balises_des_images(structure):
            ordinaires.setdefault(cle, ())
    return TemplateExamine(
        fichier=fichier,
        formes=ordinaires,
        rendus=analyse if analyse.porte_des_rendus else None,
        constats=analyse.constats,
        signatures=signatures,
    )


def refus_template_mal_forme(type_document: TypeDocument, constats: Sequence[Constat]) -> AppError:
    """`409 template_mal_forme` : les marqueurs du template ne se lisent pas (GEN-09)."""
    return conflict(
        f"Le template du type « {type_document.code_affiche} » porte des marqueurs mal formés : "
        f"{constats[0].message} Corrigez le template, puis relancez la génération.",
        raison=RAISON_TEMPLATE_MAL_FORME,
        type_document_id=type_document.id,
        code=type_document.code,
        constats=[{"code": c.code.value, "message": c.message} for c in constats],
    )


async def lire_template(
    type_document: TypeDocument,
    *,
    type_contrat: str | None = None,
    drive: DriveClient | None = None,
    docs_slides: DocsSlidesClient | None = None,
) -> tuple[FichierDrive, dict[str, tuple[str, ...]], AnalyseDocs | AnalysePresentation | None]:
    """Le template retenu pour une étude de `type_contrat`, ses balises ordinaires (clé →
    formes littérales, canonique comprise, dans l'ordre du texte) et ses rendus, Docs ou Slides
    (`examiner_template`).

    **La** lecture d'un template par la génération, avant toute copie : elle y prend les clés à
    résoudre, les formes à remplacer puis contrôler, et les rendus à composer. Un template aux
    marqueurs mal formés est refusé ici (`409 template_mal_forme`) — sans fichier créé.
    """
    examine = await examiner_template(
        type_document, type_contrat=type_contrat, drive=drive, docs_slides=docs_slides
    )
    if examine.constats:
        raise refus_template_mal_forme(type_document, examine.constats)
    return examine.fichier, examine.formes, examine.rendus


async def controler_template(
    type_document: TypeDocument,
    *,
    type_contrat: str | None = None,
    drive: DriveClient | None = None,
    docs_slides: DocsSlidesClient | None = None,
) -> tuple[list[str], tuple[Constat, ...], tuple[Constat, ...]]:
    """Clés des balises ordinaires écrites dans le template du type — celui qu'une étude de
    `type_contrat` retiendrait —, dans l'ordre du texte, les **constats** de ses marqueurs, et
    ceux de ses **directives de signature**.

    Ce que l'écran confronte aux balises du type pour proposer d'ajouter celles qui manquent,
    template par template : les balises du type valent pour tous (MET-04 amendée). Les
    constats nomment ce qui manque ou est mal formé dans les marqueurs de rendu (GEN-09) — un
    template sans rendu n'en a aucun, et rien n'est refusé ici : l'association reste libre.
    Les constats de signature disent quelle directive manque au template d'un type signable
    (SIG-03) ; eux ne refusent pas même la génération, seulement l'envoi en signature.
    """
    examine = await examiner_template(
        type_document,
        type_contrat=type_contrat,
        drive=drive,
        docs_slides=docs_slides,
    )
    cles = [cle for cle in examine.formes if not marqueurs.est_signature(cle)]
    signatures = marqueurs.constats_signature(
        examine.signatures, signable=natures.nature_signable(type_document.nature)
    )
    return cles, examine.constats, signatures


def _templates_du_type(type_document: TypeDocument) -> dict[str | None, str]:
    """Chaque template du type, une fois par fichier (`template_pour`) : le type de contrat qui
    le désigne à `examiner_template` (`None` : celui du type) → son nom dans un refus. Même
    regroupement et même ordre que l'écran (`templatesAComparer`)."""
    par_fichier: dict[str, tuple[str | None, list[str]]] = {}
    for type_contrat in (None, *TYPES_CONTRAT):
        if (retenu := template_pour(type_document, type_contrat)) is None:
            continue
        _, contrats = par_fichier.setdefault(retenu.file_id, (retenu.type_contrat, []))
        if retenu.type_contrat is not None:
            contrats.append(retenu.type_contrat)
    return {
        designe: "template du type" if designe is None else f"template {', '.join(contrats)}"
        for designe, contrats in par_fichier.values()
    }


async def templates_ecrivant(
    type_document: TypeDocument,
    cles: Iterable[str],
    *,
    drive: DriveClient | None = None,
    docs_slides: DocsSlidesClient | None = None,
) -> dict[str, list[str]]:
    """Celles de `cles` qu'écrit un template du type (le sien, ceux de ses contrats), chacune
    avec les templates qui l'écrivent — ce que leur retrait du type priverait.

    Les templates sont lus ensemble, par l'examen de la génération et son cache. Un template
    disparu du Drive, à la corbeille, ou ni Docs ni Slides ne se génère plus : il ne retient
    rien. Google indisponible : `IntegrationError`, donc `502 service=drive` (NFR-06).
    """
    cherchees = set(cles)
    if not cherchees:
        return {}
    templates = _templates_du_type(type_document)
    examens = await ensemble(
        *(
            _examen_utilisable(type_document, type_contrat, drive, docs_slides)
            for type_contrat in templates
        )
    )
    ecrivant: dict[str, list[str]] = {}
    for nom, examine in zip(templates.values(), examens, strict=True):
        for cle in examine.formes if examine is not None else ():
            if cle in cherchees:
                ecrivant.setdefault(cle, []).append(nom)
    return ecrivant


async def _examen_utilisable(
    type_document: TypeDocument,
    type_contrat: str | None,
    drive: DriveClient | None,
    docs_slides: DocsSlidesClient | None,
) -> TemplateExamine | None:
    """`examiner_template`, ou `None` pour un template que la génération ne peut plus lire."""
    try:
        return await examiner_template(
            type_document, type_contrat=type_contrat, drive=drive, docs_slides=docs_slides
        )
    except AppError as erreur:
        if erreur.details.get("raison") in (
            RAISON_TEMPLATE_INTROUVABLE,
            RAISON_TEMPLATE_NON_REMPLISSABLE,
        ):
            return None
        raise

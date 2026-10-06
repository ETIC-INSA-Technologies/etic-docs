"""Génération des documents — GEN-03 à GEN-08 (cahier §5.5).

Ce module **orchestre** ; il n'invente rien. Tout ce qu'il enchaîne existe déjà :
la resynchronisation à l'action (`synchronisation_action`, MET-10), l'agrégation du contexte
(`contexte_etude`, GEN-01 et GEN-07), la résolution des balises (`resolution_balises`, GEN-02),
la copie et la corbeille du Drive (`integrations/drive`), le remplissage d'un template
(`integrations/docs_slides`), l'écriture du JSON (`etudes_json`) et le journal (`audit`). Sa
seule matière propre est l'**ordre** de ces gestes, et ce qu'il faut défaire quand l'un échoue.

------------------------------------------------------------------------------------------
L'ordre, et pourquoi il est celui-là (NFR-06)
------------------------------------------------------------------------------------------

Tout ce qui peut refuser la génération est fait **avant** la copie du template : MET-10, le
type et son template, l'invariant des documents intervenants (MET-16), le contexte, la
résolution des balises (GEN-04) et la confirmation d'une régénération (GEN-06). C'est la
contrainte explicite du cahier : « Le refus intervient avant la copie : aucun fichier créé. »

Après la copie, il ne reste que des pannes et deux refus qui ne se constatent qu'à ce moment
(une balise que Google n'a pas pu remplacer, un brouillon changé entre-temps) — et chacun est
**compensé** : la copie part à la corbeille du Drive (`drive.supprimer`, idempotent) et la
transaction est annulée. C'est vrai du remplissage des balises, du référencement en base et
du `commit` lui-même, que ce service fait **explicitement** plutôt que de le laisser à la
dépendance de requête : sans cela, un `commit` refusé surviendrait après le retour du
service, hors de portée de toute compensation, et laisserait sur le Drive un document que
rien ne référence.

La mise à la corbeille du **fichier remplacé** (GEN-06) vient, elle, **après** le `commit` :
tant que la nouvelle référence n'est pas validée, l'ancien fichier est le seul que le document
possède, et le mettre à la corbeille avant reviendrait à faire dépendre son sort d'un `commit`
qui peut encore échouer. Dans cet ordre, un `commit` refusé ne laisse rien du tout — ni copie,
ni ligne, ni fichier perdu. Reste un résidu, borné et journalisé : si la corbeille échoue
*après* le `commit`, l'ancien fichier survit dans le dossier de l'étude sans être référencé.
C'est une panne Drive survenant juste après une copie Drive réussie, et le geste qui reste dû
est réversible : l'échec est journalisé avec l'identifiant du fichier, et la génération, elle,
a bien eu lieu. La faire échouer serait pire — l'utilisateur relancerait, et produirait une
copie de plus.

------------------------------------------------------------------------------------------
Données personnelles (MET-18, NFR-05)
------------------------------------------------------------------------------------------

Le contexte intervenant (GEN-07) porte une adresse, une date de naissance, une nationalité et
un numéro de sécurité sociale. **Rien n'en est écrit ni journalisé** : ni en base, ni dans
l'entrée d'audit, ni dans les logs. Le prénom et le nom ne servent qu'à nommer le dossier
Drive de l'intervenant (INT-03) et sont lus dans le contexte déjà agrégé, sans second appel au
CRM. Le **nom du fichier** généré n'en porte rien non plus : il est composé de l'identifiant
de l'étude et du type de document, et c'est le dossier qui désigne la personne — un nom de
fichier se recopie dans `documents.nom_fichier` et dans l'audit, conservés sans limite de
durée (`DATABASE.md` §10).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core import libelles
from app.core.constants import (
    FAMILLE_COMMERCIAL,
    ORIGINE_DOCUMENT_GENERE,
    ORIGINE_DONNEE_HUBSPOT,
    TAUX_RETRIBUTION_USUEL_MAX_POURCENT,
    TAUX_RETRIBUTION_USUEL_MIN_POURCENT,
)
from app.core.db import conflit_si_doublon
from app.core.errors import (
    TYPE_CONFIRMATION_REQUISE,
    AppError,
    champ_refuse,
    conflict,
    external_service_unavailable,
    invalid_request,
)
from app.integrations.base import SERVICE_HUBSPOT
from app.integrations.docs_slides import (
    DocsSlidesClient,
    client_docs_slides_partage,
    est_template_supporte,
)
from app.integrations.drive import (
    DriveClient,
    FichierDrive,
    client_drive_partage,
    nom_dossier_intervenant,
)
from app.integrations.hubspot import HubSpotClient
from app.models import Balise, Document, Etude, TypeDocument
from app.schemas.contexte import ContexteEtude, ContexteIntervenant
from app.schemas.document import TypeAvenantOut
from app.schemas.etude_json import EtudeJsonV4
from app.schemas.generation import (
    ApercuGenerationOut,
    DocumentConcerneOut,
    DonneeManquanteOut,
    FenetreRetributionOut,
    RegenerationOut,
    TauxRetributionOut,
    TypeGenerableOut,
)
from app.services import (
    audit,
    avenants,
    contexte_etude,
    documents,
    etudes,
    etudes_json,
    resolution_balises,
    statuts_document,
    synchronisation_action,
    types_document,
)
from app.services.resolution_balises import ContexteAvenant, DonneeManquante, Resolution

logger = logging.getLogger(__name__)

#: `details.raison` d'une génération refusée faute de données (GEN-04) : chaîne machine stable,
#: sur laquelle l'admin et la carte branchent leur écran. Le code d'erreur reste `conflict` —
#: l'état de l'étude contredit l'action demandée, comme pour une analyse non prête.
RAISON_DONNEES_MANQUANTES: Final[str] = "donnees_manquantes"

#: `details.raison` d'une génération demandée pour un type qu'ETIC Docs ne génère jamais :
#: une facture (famille trésorerie, §3.3).
RAISON_TYPE_NON_GENERABLE: Final[str] = "type_non_generable"

#: `details.raison` d'une régénération dont le brouillon a changé pendant la génération —
#: passé `envoye`, ou déjà remplacé par une génération concurrente (GEN-06).
RAISON_BROUILLON_MODIFIE: Final[str] = "brouillon_modifie"

#: `details.raison` d'un avenant dont le rang a été pris par une génération concurrente.
RAISON_AVENANT_CONCURRENT: Final[str] = "avenant_concurrent"

#: `details.raison` d'une génération refusée faute de template exploitable (ADM-03).
RAISON_TEMPLATE_ABSENT: Final[str] = "template_absent"
RAISON_TEMPLATE_INTROUVABLE: Final[str] = "template_introuvable"
RAISON_TEMPLATE_NON_REMPLISSABLE: Final[str] = "template_non_remplissable"

#: Une balise relevée dans le template n'a pas été remplacée par Google : le document
#: porterait son `{{…}}` en clair. Refusé après la copie, donc compensé (NFR-06).
RAISON_BALISE_NON_REMPLACEE: Final[str] = "balise_non_remplacee"

#: `details.raison` d'un export PDF refusé sur un document qu'ETIC Docs n'a pas produit (GEN-05).
RAISON_EXPORT_IMPOSSIBLE: Final[str] = "export_impossible"

#: `details.raison` d'un export PDF dont le document a disparu du Drive partagé (NFR-06).
RAISON_DOCUMENT_ABSENT_DU_DRIVE: Final[str] = "document_absent_du_drive"


# --------------------------------------------------------------------------------------
# Ce que la génération ferait — partagé par l'aperçu et l'écriture
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Regeneration:
    """Le document de même type déjà présent, et ce qui l'attend (GEN-06)."""

    document: Document
    #: `remplacement` (brouillon généré) | `confirmation` (envoyé ou signé).
    issue: str
    #: Type d'avenant que la confirmation suggère plutôt qu'une nouvelle version ; `None` sinon.
    avenant: TypeDocument | None
    message: str

    @property
    def confirmation_requise(self) -> bool:
        return self.issue == "confirmation"


@dataclass(frozen=True, slots=True)
class Preparation:
    """Tout ce qui précède la copie du template — aperçu et génération le partagent.

    Les deux passent par la même préparation, donc par les mêmes contrôles : l'aperçu ne peut
    pas annoncer une génération que l'écriture refuserait, ni l'inverse. C'est le principe de
    `projeter_phasage` (PHA-06), appliqué ici.
    """

    etude: Etude
    type_document: TypeDocument
    modele: EtudeJsonV4
    hubspot_contact_id: str | None
    contexte: ContexteEtude
    intervenant: ContexteIntervenant | None
    resolution: Resolution
    template: FichierDrive
    #: Clé → formes littérales sous lesquelles le template l'écrit, canonique comprise
    #: (`resolution_balises.formes_du_texte`). Le remplacement les vise toutes, et une forme
    #: de cette table qui n'a été remplacée nulle part refuse la génération.
    formes_template: dict[str, tuple[str, ...]]
    nom_fichier: str
    #: Nom du dossier Drive de l'intervenant (INT-03), calculé une fois à la préparation ;
    #: `None` pour un document d'étude, ou pour un intervenant sans nom — alors donnée
    #: manquante, et la génération est refusée avant la copie.
    nom_dossier: str | None
    regeneration: Regeneration | None
    #: Document d'origine d'un avenant (§15.14) ; `None` pour tout autre document.
    parent: Document | None = None
    #: Rang de l'avenant (AV1, AV2…) décidé à la préparation et porté par `nom_fichier`.
    rang_avenant: int | None = None

    @property
    def donnees_manquantes(self) -> tuple[DonneeManquante, ...]:
        return self.resolution.manquantes

    @property
    def generation_possible(self) -> bool:
        return self.resolution.complete


def types_generables(db: Session) -> list[TypeGenerableOut]:
    """Types de documents que la génération accepte : **non archivés, générables et dotés d'un
    template** (GEN-03) — et qui ne sont pas des types d'avenant.

    Un type d'avenant (§15.14) ne se génère que depuis le document signé qu'il complète : il
    est proposé sur ce document (`types_avenant_possibles`), pas dans le menu général, où la
    génération le refuserait faute de document d'origine.

    Servi avec le contexte de la carte (HUB-08, HUB-09) : le référentiel complet est réservé à
    `eticdocs.manage` (ADM-03), et un utilisateur `eticdocs.write` n'a aucun autre moyen de
    savoir quels types lui sont proposables. Les conditions sont celles que `_verifier_type`
    oppose ensuite à la génération : proposer un type que la génération refuserait serait
    proposer un bouton qui échoue.
    """
    return [
        TypeGenerableOut.model_validate(type_document)
        for type_document in types_document.lister(db, archive=False)
        if types_document.est_proposable(type_document)
        and not avenants.est_type_avenant(type_document)
    ]


def retribution_attendue(type_document: TypeDocument) -> bool:
    """La génération de ce type ouvre-t-elle la fenêtre de rétribution ? (GEN-08).

    Décidé sur la **famille**, jamais sur le code : c'est la famille qui décide du comportement
    d'un type (§5.3, `models/type_document.py`), et un administrateur peut rattacher un second
    document commercial à la famille commerciale (ADM-03). Le cahier parle de « la proposition
    commerciale » parce qu'elle est, aujourd'hui, le seul type de cette famille.
    """
    return type_document.famille == FAMILLE_COMMERCIAL


# --------------------------------------------------------------------------------------
# Nom du fichier déposé (INT-03, MET-18)
# --------------------------------------------------------------------------------------


def nom_fichier_genere(etude: Etude, type_document: TypeDocument, rang: int | None = None) -> str:
    """Nom du fichier généré : `<identifiant> - <code> - <libellé du type>`.

    Un avenant porte son **rang** parmi les avenants de son document d'origine (§15.14) :
    `3732 - AV1 - Avenant`, `3732 - AV2 - Avenant`.

    Aucune donnée personnelle, **y compris pour un document intervenant** : c'est le dossier
    `…/Intervenants/<Prénom Nom>` qui désigne la personne (INT-03), et lui seul. Un nom de
    fichier, contrairement à un nom de dossier, se recopie dans `documents.nom_fichier` puis
    dans l'entrée d'audit, conservés sans limite de durée (MET-18, NFR-05, `DATABASE.md` §10).

    Pas d'extension : un Google Docs et un Google Slides n'en portent pas sur le Drive. Le PDF
    exporté, lui, en porte une (`nom_fichier_pdf`).
    """
    code = type_document.code if rang is None else f"{type_document.code}{rang}"
    return f"{etude.numero} - {code} - {type_document.libelle}"


def nom_fichier_pdf(document: Document) -> str:
    """Nom du PDF exporté : celui du document, suivi de `.pdf` (GEN-05).

    Le PDF se pose **à côté** du document, dans le même dossier : deux fichiers de même nom
    seraient indiscernables dans le Drive, et Drive les tolère tous les deux.
    """
    return f"{document.nom_fichier}.pdf"


# --------------------------------------------------------------------------------------
# Préparation (tout ce qui peut refuser, avant la copie)
# --------------------------------------------------------------------------------------


def _verifier_type(db: Session, type_document_id: int) -> TypeDocument:
    """Type non archivé, générable (§3.3, §5.3) et **doté d'un template** (GEN-03) — la règle de
    `types_document.est_proposable`, dont chaque condition manquée a ici son refus."""
    type_document = types_document.obtenir(db, type_document_id)
    if types_document.est_proposable(type_document):
        return type_document
    if type_document.archive:
        raise invalid_request(
            "Ce type de document est archivé : choisissez-en un autre.",
            type_document_id=type_document_id,
            code=type_document.code,
        )
    if not types_document.est_generable(famille=type_document.famille):
        raise conflict(
            f"Le type « {type_document.code} » ne se génère pas : importez le document "
            "déposé sur le Drive.",
            raison=RAISON_TYPE_NON_GENERABLE,
            type_document_id=type_document_id,
            code=type_document.code,
        )
    if not (type_document.template_drive_file_id or "").strip():
        raise conflict(
            f"Le type « {type_document.code} » n'a pas de template : associez-en un dans la "
            "configuration des types de documents avant de générer.",
            raison=RAISON_TEMPLATE_ABSENT,
            type_document_id=type_document_id,
            code=type_document.code,
        )
    return type_document


async def _template(type_document: TypeDocument, *, drive: DriveClient) -> FichierDrive:
    """Le template du type, son type MIME et les balises qu'il porte réellement.

    Trois refus, tous **avant** la copie :

    - le template a disparu du Drive partagé — un membre l'a supprimé ou déplacé hors du Drive
      (`404` traduit ici en `409` : c'est la configuration du type qui est en cause, pas l'URL
      demandée) — **ou il est à la corbeille**, où il reste lisible par son identifiant mais
      n'est plus utilisable : le rattachement le refuse déjà (`types_document.verifier_template`)
      et l'écran des types le donne pour disparu, la génération doit dire la même chose ;
    - il n'est ni un Google Docs ni un Google Slides, donc non remplissable ;
    - il porte un `{{…}}` que le référentiel ne déclare pas — décidé plus loin, par la
      résolution, à qui les clés relevées ici sont passées (GEN-04).

    Le texte est lu sur le **template**, pas sur sa copie : c'est ce qui permet de refuser sans
    avoir rien créé.
    """
    file_id = str(type_document.template_drive_file_id)
    fichier = await drive.fichier(file_id)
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


async def _balises_du_template(
    fichier: FichierDrive, *, docs_slides: DocsSlidesClient
) -> dict[str, tuple[str, ...]]:
    """Balises `{{…}}` réellement présentes dans le template (GEN-04) : clé → formes écrites.

    Les **clés**, dans l'ordre du texte, sont ce que la résolution confronte au référentiel ;
    les **formes littérales**, canonique comprise, ce que le remplacement vise puis contrôle
    (`resolution_balises.formes_du_texte`).
    """
    texte = await docs_slides.texte(file_id=fichier.id, mime_type=str(fichier.mime_type))
    return resolution_balises.formes_du_texte(texte)


def _est_brouillon_genere(document: Document) -> bool:
    """Un brouillon **qu'ETIC Docs a produit** : le seul qu'une régénération remplace (GEN-06).

    Les deux conditions comptent. Un brouillon **importé** est le fichier d'un membre : le
    mettre à la corbeille parce qu'on régénère son type serait détruire son travail. Un document
    généré mais déjà `envoye` ou `signe` est un engagement : il est conservé, et sa régénération
    exige une confirmation.
    """
    return (
        document.statut == statuts_document.STATUT_BROUILLON
        and document.origine == ORIGINE_DOCUMENT_GENERE
    )


def _document_de_meme_type(
    db: Session,
    *,
    etude_id: int,
    type_document_id: int,
    hubspot_contact_id: str | None,
    document_parent_id: int | None = None,
) -> Document | None:
    """Le document à régénérer : même étude, même type et, pour un intervenant, même personne.

    Requête filtrée plutôt que parcours de `Etude.documents` : le filtre est exactement celui
    de GEN-06, et charger tous les documents d'une étude pour en garder un serait payer la
    liste entière à chaque génération.

    Priorité au **brouillon généré**, qui se remplace sans confirmation, avant un document
    envoyé ou signé, qui en exige une : une étude peut porter les deux — une CE signée et le
    brouillon de sa refonte —, et c'est bien le brouillon que la régénération reprend.
    Un brouillon **importé** n'est jamais candidat : ETIC Docs ne met pas à la corbeille le
    fichier qu'un membre a déposé (`origine`, `DATABASE.md` §4.5).

    À égalité, le plus récent : c'est celui que la carte et l'explorateur montrent en tête.

    Un **avenant** (§15.14) ne se compare qu'aux avenants du même document d'origine, et seul
    un brouillon généré l'attend : un avenant déjà envoyé ou signé n'appelle aucune
    confirmation — en refaire un, c'est faire le suivant (AV2 après AV1).
    """
    requete = select(Document).where(
        Document.etude_id == etude_id,
        Document.type_document_id == type_document_id,
        # `== None` est compilé en `IS NULL` par SQLAlchemy : un document d'étude, qui ne
        # désigne personne, se retrouve donc bien — un `= NULL` littéral n'aurait jamais
        # rien rendu, et aucune CE ne se serait jamais régénérée.
        Document.hubspot_contact_id == hubspot_contact_id,
        Document.document_parent_id == document_parent_id,
    )
    lignes = list(
        db.execute(requete.order_by(Document.created_at.desc(), Document.id.desc())).scalars()
    )
    brouillons = [ligne for ligne in lignes if _est_brouillon_genere(ligne)]
    if brouillons:
        return brouillons[0]
    if document_parent_id is not None:
        return None
    engages = [ligne for ligne in lignes if ligne.statut != statuts_document.STATUT_BROUILLON]
    return engages[0] if engages else None


def _regeneration(document: Document | None) -> Regeneration | None:
    """Ce qui attend un document de même type déjà présent (GEN-06)."""
    if document is None:
        return None
    if _est_brouillon_genere(document):
        return Regeneration(
            document=document,
            issue="remplacement",
            avenant=None,
            message=(
                f"Un brouillon de ce type existe déjà ({document.nom_fichier}) : il sera "
                "remplacé, et son fichier mis à la corbeille du Drive."
            ),
        )

    # Suggestion tirée des liens du référentiel (§15.14) : les avenants générables sur ce
    # document, qui ne le sont que s'il est signé.
    possibles = avenants.types_possibles(document)
    suggestion = (
        f" Un avenant ({', '.join(type_avenant.code for type_avenant in possibles)}) est en "
        "général préférable à une nouvelle version."
        if possibles
        else ""
    )
    return Regeneration(
        document=document,
        issue="confirmation",
        avenant=possibles[0] if possibles else None,
        message=(
            "Ce document a déjà été "
            f"{libelles.libelle(libelles.STATUTS_DOCUMENT, document.statut).lower()} "
            f"({document.nom_fichier}). Il sera conservé, et un nouveau document sera créé."
            + suggestion
        ),
    )


@dataclass(frozen=True, slots=True)
class _ControlesBase:
    """Ce que la base a à dire sur une génération, lu en une fois."""

    etude: Etude
    type_document: TypeDocument
    hubspot_contact_id: str | None
    balises: Sequence[Balise]
    existant: Document | None
    parent: Document | None
    #: Avenant à produire (§15.14) — son rang (`numero`, AV1, AV2…) et son document d'origine ;
    #: `None` hors avenant.
    avenant: ContexteAvenant | None


def _controles_base(
    db: Session,
    *,
    etude_id: int,
    type_document_id: int,
    hubspot_contact_id: str | None,
    document_parent_id: int | None = None,
) -> _ControlesBase:
    """Tout ce que la génération lit ou décide en base, en **une seule** étape.

    Étude, type non archivé doté d'un template, invariant du document intervenant (MET-16),
    balises déclarées pour le type (GEN-02) et document de même type déjà présent (GEN-06) : cinq
    lectures qui ne dépendent que des identifiants reçus, donc un seul passage dans
    l'exécuteur. Ce module est asynchrone de bout en bout (`api/v1/generation.py`) : chaque
    accès synchrone laissé sur la boucle d'événements la bloquerait le temps d'un aller-retour
    PostgreSQL.

    L'ordre des refus est celui de `preparer` : l'étude, puis le type, puis l'intervenant. Les
    deux dernières lectures ne refusent rien — elles rendent ce que la suite interprète.
    """
    etude = etudes.obtenir(db, etude_id)
    type_document = _verifier_type(db, type_document_id)
    # Avenant (§15.14) : le document d'origine d'abord — un ARM reprend l'intervenant de son
    # RM —, puis l'invariant de MET-16, partagé avec l'import.
    parent, intervenant = documents.verifier_parent_et_intervenant(
        db,
        etude=etude,
        type_document=type_document,
        document_parent_id=document_parent_id,
        hubspot_contact_id=hubspot_contact_id,
    )
    existant = _document_de_meme_type(
        db,
        etude_id=etude.id,
        type_document_id=type_document.id,
        hubspot_contact_id=intervenant,
        document_parent_id=None if parent is None else parent.id,
    )
    return _ControlesBase(
        etude=etude,
        type_document=type_document,
        hubspot_contact_id=intervenant,
        balises=types_document.lister_balises(db, type_document_id=type_document.id),
        existant=existant,
        parent=parent,
        avenant=None
        if parent is None
        else ContexteAvenant(
            numero=avenants.rang(parent, remplace=existant),
            code_origine=parent.type_document.code,
            type_origine=parent.type_document.libelle,
            fichier_origine=parent.nom_fichier,
        ),
    )


async def preparer(
    db: Session,
    *,
    etude_id: int,
    type_document_id: int,
    hubspot_contact_id: str | None,
    principal: Principal,
    document_parent_id: int | None = None,
    drive: DriveClient | None = None,
    docs_slides: DocsSlidesClient | None = None,
    request: Any = None,
) -> Preparation:
    """Tout ce qui précède la copie du template — **sans rien créer** (GEN-03, GEN-04, GEN-06).

    `document_parent_id` : document signé qu'un **avenant** complète (§15.14) — obligatoire
    pour un type d'avenant, refusé pour les autres (`services/avenants.py::verifier_parent`).

    Séquence, dans cet ordre strict :

    1. **resynchronisation** du JSON d'étude, ou refus de l'action (MET-10) — `502` si HubSpot
       est indisponible, `409` si l'étude reste incohérente avec sa transaction ;
    2. tout ce qui se lit en base, en une étape (`_controles_base`) : étude, **type non archivé
       doté d'un template**, invariant du document intervenant (MET-16), balises déclarées pour le
       type, et document de même type déjà présent ;
    3. template lu dans le Drive — présent, remplissable, et ses balises relevées — et, **en
       même temps**, **contexte d'étude** (GEN-01) ;
    4. pour un document intervenant, contexte de la personne (GEN-07) ;
    5. **résolution des balises** (GEN-02) : ce qui manque, et où le corriger (GEN-04) ;
    6. l'issue qui attend le document déjà présent (GEN-06).

    HubSpot indisponible **après** la resynchronisation — il vient de répondre, il ne répond
    plus — sort en `502`, pas en liste de données manquantes : « le CRM est en panne » et « la
    donnée n'est pas renseignée » ne se corrigent pas au même endroit (NFR-06). L'annuaire,
    lui, reste dans `sources_indisponibles` : la résolution a déjà rédigé le message qui va
    avec, et une génération peut légitimement échouer sur un poste non pourvu.

    La resynchronisation est **validée aussitôt**, avant tout ce qui peut encore refuser : son
    JSON rafraîchi et son entrée d'audit (MET-09) survivent ainsi à n'importe quel refus ou
    panne qui suit — dans la préparation comme après la copie —, une seule règle, comme
    `synchronisation_action._refuser_si_incoherente`. La génération, elle, n'a encore rien
    écrit.
    """
    # Un client HubSpot pour toute la préparation : le contexte reprend la transaction et les
    # associations que la resynchronisation vient de lire — rien ne les a écrites depuis.
    hubspot = HubSpotClient()
    resynchronisation = await synchronisation_action.resynchroniser_avant(
        db,
        etude_id=etude_id,
        action=synchronisation_action.ACTION_GENERATION,
        principal=principal,
        hubspot=hubspot,
        request=request,
    )
    await run_in_threadpool(db.commit)
    base = await run_in_threadpool(
        _controles_base,
        db,
        etude_id=etude_id,
        type_document_id=type_document_id,
        hubspot_contact_id=hubspot_contact_id,
        document_parent_id=document_parent_id,
    )
    etude, type_document, intervenant_id = base.etude, base.type_document, base.hubspot_contact_id

    client_drive = drive or client_drive_partage()
    client_docs = docs_slides or client_docs_slides_partage()

    async def _lire_template() -> tuple[FichierDrive, dict[str, tuple[str, ...]]]:
        fichier = await _template(type_document, drive=client_drive)
        return fichier, await _balises_du_template(fichier, docs_slides=client_docs)

    # Template et contexte sont indépendants : lus **ensemble**. `return_exceptions` : un échec
    # n'abandonne pas l'autre lecture en vol ; celui du template est relevé en premier, le refus
    # d'un template absent passant avant tout le reste, comme lorsqu'il était lu d'abord.
    lu_template, lu_contexte = await asyncio.gather(
        _lire_template(),
        contexte_etude.agreger(db, etude_id=etude.id, hubspot=hubspot),
        return_exceptions=True,
    )
    for resultat in (lu_template, lu_contexte):
        if isinstance(resultat, BaseException):
            raise resultat
    template, formes_template = lu_template  # type: ignore[misc]
    contexte: ContexteEtude = lu_contexte  # type: ignore[assignment]
    if SERVICE_HUBSPOT in contexte.sources_indisponibles:
        # HubSpot répondait il y a un instant — la resynchronisation en dépendait. Qu'il ne
        # réponde plus est une panne, pas une donnée non renseignée : les deux ne se corrigent
        # pas au même endroit (NFR-06).
        raise external_service_unavailable(service=SERVICE_HUBSPOT)

    intervenant: ContexteIntervenant | None = None
    if intervenant_id is not None:
        intervenant = await contexte_etude.agreger_intervenant(
            contexte, hubspot_contact_id=intervenant_id, hubspot=hubspot
        )

    resolution = resolution_balises.resoudre(
        contexte,
        base.balises,
        intervenant=intervenant,
        avenant=base.avenant,
        cles_template=list(formes_template),
    )
    nom_dossier: str | None = None
    if intervenant is not None:
        nom_dossier = _nom_dossier(intervenant)
        if nom_dossier is None:
            resolution = Resolution(
                valeurs=resolution.valeurs,
                manquantes=(*resolution.manquantes, _MANQUANTE_INTERVENANT_SANS_NOM),
            )
    return Preparation(
        etude=etude,
        type_document=type_document,
        modele=resynchronisation.modele,
        hubspot_contact_id=intervenant_id,
        contexte=contexte,
        intervenant=intervenant,
        resolution=resolution,
        template=template,
        formes_template=formes_template,
        nom_fichier=nom_fichier_genere(
            etude, type_document, None if base.avenant is None else base.avenant.numero
        ),
        nom_dossier=nom_dossier,
        regeneration=_regeneration(base.existant),
        parent=base.parent,
        rang_avenant=None if base.avenant is None else base.avenant.numero,
    )


# --------------------------------------------------------------------------------------
# Aperçu (GEN-04, GEN-06, GEN-08) — rien n'est créé
# --------------------------------------------------------------------------------------


async def apercu(
    db: Session,
    *,
    etude_id: int,
    type_document_id: int,
    hubspot_contact_id: str | None = None,
    principal: Principal,
    document_parent_id: int | None = None,
    drive: DriveClient | None = None,
    docs_slides: DocsSlidesClient | None = None,
    request: Any = None,
) -> Preparation:
    """Ce que la génération produirait, sans copier le template (HUB-08, ADM-06).

    La **resynchronisation a lieu** (MET-10) : l'aperçu annonce ce que la génération ferait
    maintenant, pas ce qu'elle aurait fait sur un JSON périmé. Elle est donc validée — par
    `preparer`, comme pour la génération —, même si l'aperçu ne crée rien.
    """
    return await preparer(
        db,
        etude_id=etude_id,
        type_document_id=type_document_id,
        hubspot_contact_id=hubspot_contact_id,
        principal=principal,
        document_parent_id=document_parent_id,
        drive=drive,
        docs_slides=docs_slides,
        request=request,
    )


# --------------------------------------------------------------------------------------
# Génération (GEN-03, GEN-06) — la seule qui écrive
# --------------------------------------------------------------------------------------


def donnee_manquante_out(manquante: DonneeManquante) -> DonneeManquanteOut:
    """Conversion **unique** d'une donnée manquante vers sa forme publique (GEN-04).

    L'aperçu la sert telle quelle, le refus de la génération la sert en `details` après
    `model_dump()` : une seule conversion pour les deux, parce que GEN-04 veut que le refus
    porte exactement ce que l'aperçu annonçait. Deux recopies champ par champ divergeraient au
    premier champ ajouté à la résolution.
    """
    return DonneeManquanteOut.model_validate(manquante)


def _refus_donnees_manquantes(preparation: Preparation) -> AppError:
    """Refus de GEN-04 : la liste des données manquantes, et où corriger chacune.

    Les messages viennent de la résolution, mot pour mot : elle seule sait pourquoi une donnée
    manque — propriété vide, rôle tenu par personne ou par plusieurs, taux non fixé.
    """
    manquantes = preparation.donnees_manquantes
    return conflict(
        f"Ce document ne peut pas être généré : {len(manquantes)} donnée(s) manquante(s). "
        "Corrigez-les, puis relancez la génération.",
        raison=RAISON_DONNEES_MANQUANTES,
        type_code=preparation.type_document.code,
        donnees_manquantes=[
            donnee_manquante_out(manquante).model_dump() for manquante in manquantes
        ],
    )


def _refus_confirmation(regeneration: Regeneration) -> AppError:
    """Refus de GEN-06 : régénérer un document envoyé ou signé demande une confirmation."""
    avenant = _avenant_out(regeneration)
    return champ_refuse(
        "confirmation",
        regeneration.message,
        type_=TYPE_CONFIRMATION_REQUISE,
        document_id=regeneration.document.id,
        statut=regeneration.document.statut,
        avenant=None if avenant is None else avenant.model_dump(),
    )


def _avenant_out(regeneration: Regeneration) -> TypeAvenantOut | None:
    """Le type d'avenant suggéré, tel qu'il sort de l'API (aperçu, refus de confirmation)."""
    if regeneration.avenant is None:
        return None
    return TypeAvenantOut.model_validate(regeneration.avenant)


#: Un intervenant sans prénom ni nom n'a pas de dossier Drive possible (INT-03, GEN-07) :
#: donnée manquante constatée **à la préparation**, donc annoncée par l'aperçu et refusée par
#: GEN-04 avant toute copie — jamais un refus au clic après un aperçu favorable.
_MANQUANTE_INTERVENANT_SANS_NOM: Final[DonneeManquante] = DonneeManquante(
    cle="intervenant.dossier",
    source=None,
    libelle="Nom de l'intervenant",
    origine=ORIGINE_DONNEE_HUBSPOT,
    message=documents.message_intervenant_sans_nom("de générer"),
)


def _nom_dossier(intervenant: ContexteIntervenant) -> str | None:
    """Nom du dossier Drive de l'intervenant (INT-03), ou `None` s'il n'a ni prénom ni nom.

    Le nom vient du contexte déjà agrégé : rien n'en est journalisé (MET-18, NFR-05).
    """
    try:
        return nom_dossier_intervenant(intervenant.prenom, intervenant.nom)
    except ValueError:
        return None


def _formes_relevees(preparation: Preparation) -> set[str]:
    """Formes littérales **lues dans le template** pour les balises résolues, canonique comprise.

    Une forme de cet ensemble que `replaceAllText` ne trouve nulle part est restée en clair
    dans le document : le texte la contenait. Une forme canonique **non relevée**, elle, est
    banale — le référentiel déclare une balise que le template ne porte pas, ou la balise n'est
    que dans une note de présentateur, que le relevé ne lit pas et que le remplacement atteint
    quand même.
    """
    return {
        forme
        for cle in preparation.resolution.valeurs
        for forme in preparation.formes_template.get(cle, ())
    }


def _remplacements(preparation: Preparation) -> dict[str, str]:
    """Remplacements envoyés à Google : la forme canonique `{{cle}}` **et** les formes relevées.

    Les deux sont nécessaires, pour deux raisons opposées :

    - la **canonique**, toujours envoyée, atteint ce que le relevé ne lit pas et que
      `replaceAllText` remplace malgré tout — les notes du présentateur d'un Slides
      (`integrations/docs_slides.DocsSlidesClient.texte`) ;
    - les **formes relevées** atteignent `{{ cle }}`, que le relevé reconnaît (les espaces sont
      tolérés) et que la recherche littérale de `replaceAllText` manquerait.
    """
    remplacements = preparation.resolution.remplacements()
    for cle, valeur in preparation.resolution.valeurs.items():
        for forme in preparation.formes_template.get(cle, ()):
            remplacements[forme] = valeur
    return remplacements


async def _dossier_de_depot(preparation: Preparation, *, drive: DriveClient) -> str:
    """Dossier Drive du document : celui de l'étude, ou celui de l'intervenant (INT-03).

    Le nom du dossier de l'intervenant a été établi à la préparation, depuis le contexte
    **déjà agrégé** (GEN-07) : aucun second appel au CRM, et un intervenant sans nom n'arrive
    jamais ici — GEN-04 l'a refusé avant la copie.
    """
    etude = preparation.etude
    if preparation.nom_dossier is None:
        return await drive.dossier_etude(etude.numero, etude.type_contrat)
    return await drive.dossier_intervenant(
        etude.numero, etude.type_contrat, nom_intervenant=preparation.nom_dossier
    )


def _verrouiller_brouillon(db: Session, document_id: int, *, drive_file_id: str) -> None:
    """S'assure, **en base**, que le brouillon à remplacer l'est encore (GEN-06).

    La régénération est décidée à la préparation ; la copie et le remplissage prennent ensuite
    plusieurs secondes, pendant lesquelles un `manage` peut passer le document à `envoye`, ou
    une génération concurrente le remplacer. Réécrire la ligne sans condition ferait pointer
    un document envoyé vers le nouveau fichier, et mettrait à la corbeille celui qui a été
    réellement envoyé. Même technique que `documents.changer_statut` : un `UPDATE` conditionnel
    sur l'état lu, qui pose aussi le verrou de ligne jusqu'au `commit`. Le refus est levé après
    la copie, donc compensé (NFR-06).
    """
    resultat = db.execute(
        update(Document)
        .where(
            Document.id == document_id,
            Document.statut == statuts_document.STATUT_BROUILLON,
            Document.drive_file_id == drive_file_id,
        )
        .values(statut=statuts_document.STATUT_BROUILLON)
        .execution_options(synchronize_session=False)
    )
    if resultat.rowcount != 1:  # type: ignore[attr-defined]
        raise conflict(
            "Ce brouillon a changé pendant la génération (envoyé, ou déjà régénéré) : "
            "rouvrez l'étude, puis relancez la génération.",
            raison=RAISON_BROUILLON_MODIFIE,
            document_id=document_id,
        )


def _verrouiller_rang(db: Session, parent_id: int, *, rang: int) -> None:
    """S'assure que le rang décidé à la préparation est toujours le suivant (§15.14).

    Le nom du fichier porte le rang (`AV2`) dès la copie ; une génération concurrente d'un
    avenant du même document l'aurait pris entre-temps, et deux fichiers porteraient `AV2`.
    Même technique que `_verrouiller_brouillon` : un `UPDATE` sans effet pose le verrou de ligne
    du document d'origine jusqu'au `commit`, puis les avenants sont recomptés. Le refus est levé
    après la copie, donc compensé (NFR-06).
    """
    db.execute(
        update(Document)
        .where(Document.id == parent_id)
        .values(document_parent_id=Document.document_parent_id)
        .execution_options(synchronize_session=False)
    )
    existants = db.execute(
        select(func.count()).select_from(Document).where(Document.document_parent_id == parent_id)
    ).scalar_one()
    if existants + 1 != rang:
        raise conflict(
            "Un autre avenant de ce document a été créé pendant la génération : relancez-la.",
            raison=RAISON_AVENANT_CONCURRENT,
            document_parent_id=parent_id,
        )


def _referencer(
    db: Session,
    *,
    preparation: Preparation,
    fichier: FichierDrive,
    remplace: Document | None,
    principal: Principal,
    request: Any,
) -> Document:
    """Référence le document généré (INT-04) et journalise la génération (NFR-04).

    Un brouillon remplacé **garde sa ligne** : `drive_file_id` et `nom_fichier` passent au
    nouveau fichier, le PDF exporté de l'ancien est oublié — il ne reflète plus rien —, et
    l'identifiant du document ne change pas. « Le nouveau prend sa place » (GEN-06) au sens
    littéral : la carte et l'explorateur gardent la même entrée, et l'historique d'audit du
    document reste rattaché à un seul identifiant.

    L'entrée d'audit nomme le **choix fait** (NFR-04) : `remplacement`, `nouveau` après
    confirmation, ou `creation`. De l'intervenant, seul son identifiant de contact est écrit
    (MET-18).
    """
    etude, type_document = preparation.etude, preparation.type_document
    ancien_fichier: str | None = None
    pdf_remplace: str | None = None
    if remplace is not None:
        ancien_fichier = remplace.drive_file_id
        pdf_remplace = remplace.pdf_drive_file_id
        _verrouiller_brouillon(db, remplace.id, drive_file_id=ancien_fichier)
        document = remplace
        document.drive_file_id = fichier.id
        document.nom_fichier = fichier.nom or preparation.nom_fichier
        document.pdf_drive_file_id = None
        choix = "remplacement"
    else:
        if preparation.parent is not None and preparation.rang_avenant is not None:
            _verrouiller_rang(db, preparation.parent.id, rang=preparation.rang_avenant)
        document = Document(
            etude_id=etude.id,
            type_document_id=type_document.id,
            drive_file_id=fichier.id,
            nom_fichier=fichier.nom or preparation.nom_fichier,
            statut=statuts_document.statut_initial(),
            hubspot_contact_id=preparation.hubspot_contact_id,
            origine=ORIGINE_DOCUMENT_GENERE,
            document_parent_id=None if preparation.parent is None else preparation.parent.id,
        )
        db.add(document)
        choix = "nouveau" if preparation.regeneration is not None else "creation"

    with conflit_si_doublon(
        "Ce fichier Drive est déjà référencé dans ETIC Docs.", drive_file_id=fichier.id
    ):
        db.flush()

    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_DOCUMENT_GENERATION,
        cible_type=audit.CIBLE_DOCUMENT,
        cible_id=str(document.id),
        details={
            "etude_id": etude.id,
            "etude_numero": etude.numero,
            "type_code": type_document.code,
            "nom_fichier": document.nom_fichier,
            "drive_file_id": document.drive_file_id,
            "template_drive_file_id": preparation.template.id,
            "statut": document.statut,
            "hubspot_contact_id": document.hubspot_contact_id,
            "document_parent_id": document.document_parent_id,
            "choix": choix,
            "drive_file_id_remplace": ancien_fichier,
            "pdf_drive_file_id_remplace": pdf_remplace,
            "nb_balises": len(preparation.resolution.valeurs),
        },
        request=request,
    )
    return document


async def _mettre_a_la_corbeille(
    drive: DriveClient, *, file_id: str, etude_id: int, raison: str
) -> None:
    """Met à la corbeille un fichier que plus rien ne référence, sans faire échouer l'action.

    Deux usages, un seul geste. **Compensation** d'un échec survenu après la copie (NFR-06) :
    la copie orpheline part à la corbeille, et une panne de la compensation elle-même ne doit
    pas **masquer** l'erreur d'origine — c'est elle que l'utilisateur doit lire. **Après le
    `commit`** (GEN-06, GEN-05) : la base est déjà cohérente, et l'échec de ce dernier geste ne
    doit pas faire répondre en erreur une génération qui a eu lieu — l'utilisateur relancerait,
    et produirait une copie de plus.

    Idempotente et silencieuse : `drive.supprimer` rend `False` si le fichier n'y est plus. Le
    fichier resté sur le Drive est journalisé avec son identifiant et la `raison` du geste dû,
    pour qu'il soit retrouvable (NFR-06, NFR-08).
    """
    try:
        await drive.supprimer(file_id)
    except Exception:
        logger.error(
            "fichier non mis à la corbeille : à traiter sur le Drive",
            extra={"drive_file_id": file_id, "etude_id": etude_id, "raison": raison},
        )


async def generer(
    db: Session,
    *,
    etude_id: int,
    type_document_id: int,
    hubspot_contact_id: str | None = None,
    confirmation: bool = False,
    principal: Principal,
    document_parent_id: int | None = None,
    drive: DriveClient | None = None,
    docs_slides: DocsSlidesClient | None = None,
    request: Any = None,
) -> Document:
    """Génère un document et le référence au statut `brouillon` (GEN-03, GEN-04, GEN-06).

    Refus, tous **avant** la copie du template, donc sans qu'aucun fichier n'ait été créé :

    - `502` / `409` de MET-10 (HubSpot indisponible, étude incohérente) ;
    - `404` type ou étude introuvable, `400` type archivé, `409` type jamais généré
      (facture), `409` template absent, disparu ou non remplissable ;
    - `422` sur `hubspot_contact_id` — intervenant absent d'un RM, posé sur un autre type, ou
      étranger à l'étude (MET-16) ;
    - `409 donnees_manquantes` — la liste de GEN-04, avec l'endroit où corriger chacune ;
    - `422` sur `confirmation` — régénération d'un document envoyé ou signé (GEN-06) ;
    - pour un avenant (§15.14) : `422` sur `document_parent_id`, `404` parent hors de l'étude,
      `409 document_parent_non_signe` (`services/avenants.py::verifier_parent`).

    Après la copie, deux refus seulement, compensés comme une panne (voir l'en-tête de
    module) : `409 balise_non_remplacee` — une balise relevée dans le template est restée en
    clair — et `409 brouillon_modifie` — le brouillon à remplacer a changé entre-temps.
    """
    preparation = await preparer(
        db,
        etude_id=etude_id,
        type_document_id=type_document_id,
        hubspot_contact_id=hubspot_contact_id,
        principal=principal,
        document_parent_id=document_parent_id,
        drive=drive,
        docs_slides=docs_slides,
        request=request,
    )

    regeneration = preparation.regeneration
    # Les deux refus qui restent, dans l'ordre du cahier : ce qui manque d'abord (GEN-04), la
    # confirmation ensuite (GEN-06) — inutile de faire confirmer une régénération qui serait de
    # toute façon refusée faute de données.
    refus: AppError | None = None
    if not preparation.generation_possible:
        refus = _refus_donnees_manquantes(preparation)
    elif regeneration is not None and regeneration.confirmation_requise and not confirmation:
        refus = _refus_confirmation(regeneration)
    if refus is not None:
        # La resynchronisation est déjà validée (`preparer`) ; la génération, elle, n'a rien
        # écrit — elle n'a pas commencé.
        raise refus

    remplace = (
        regeneration.document
        if regeneration is not None and regeneration.issue == "remplacement"
        else None
    )
    client_drive = drive or client_drive_partage()
    client_docs = docs_slides or client_docs_slides_partage()

    # Lus **avant** le référencement, qui réécrit les deux colonnes de la ligne remplacée.
    ancien_fichier = None if remplace is None else remplace.drive_file_id
    ancien_pdf = None if remplace is None else remplace.pdf_drive_file_id

    dossier_id = await _dossier_de_depot(preparation, drive=client_drive)
    copie = await client_drive.copier(
        file_id=preparation.template.id, dossier_id=dossier_id, nom=preparation.nom_fichier
    )

    # Lu **avant** le `try` : `rollback()` expire les instances, `expire_on_commit=False` ou
    # non. Le relire dans la compensation déclencherait un `SELECT` synchrone sur la boucle —
    # et, si le `commit` a échoué parce que la connexion est tombée, ce rafraîchissement
    # lèverait **avant** la mise à la corbeille : la copie resterait orpheline sur le Drive et
    # l'erreur d'origine serait masquée par la sienne.
    etude_id = preparation.etude.id

    # À partir d'ici, tout échec met la copie à la corbeille et annule la transaction.
    try:
        remplacements = _remplacements(preparation)
        occurrences = await client_docs.remplacer_balises(
            file_id=copie.id,
            mime_type=str(copie.mime_type or preparation.template.mime_type),
            remplacements=remplacements,
        )
        jamais_remplacees = sorted(
            forme for forme in _formes_relevees(preparation) if occurrences.get(forme, 0) == 0
        )
        if jamais_remplacees:
            # Une forme **lue dans le template**, canonique comprise, que `replaceAllText` n'a
            # trouvée nulle part : Google a découpé le paragraphe en `textRun` au milieu de la
            # balise (une lettre en gras suffit), et `integrations/docs_slides.texte` recolle les
            # fragments là où le remplacement ne le fait pas. Le document porterait son `{{…}}`
            # en clair dans une pièce contractuelle : c'est un refus, pas un journal. La copie
            # part à la corbeille.
            raise conflict(
                f"{len(jamais_remplacees)} balise(s) du template n'ont pas pu être remplacées, "
                "probablement parce qu'un changement de mise en forme les coupe en deux : "
                "réécrivez-les d'un seul trait dans le template, puis régénérez.",
                raison=RAISON_BALISE_NON_REMPLACEE,
                type_document_id=preparation.type_document.id,
                code=preparation.type_document.code,
                balises=jamais_remplacees,
            )
        absentes = sorted(
            cle
            for cle in preparation.resolution.valeurs
            if cle not in preparation.formes_template
            and occurrences.get(resolution_balises.marqueur(cle), 0) == 0
        )
        if absentes:
            # Le référentiel déclare une balise que le template ne porte pas — ni dans son
            # texte relevé, ni dans une note de présentateur que la forme canonique aurait
            # atteinte : le document est complet, la configuration est bavarde. Ce n'est pas un
            # refus (GEN-04 protège l'inverse : un `{{…}}` sans valeur), mais l'écart mérite
            # d'être visible. Journalisé **par clé** : une balise écrite seulement `{{ cle }}`
            # n'y figure pas, elle a été remplacée.
            logger.info(
                "balises déclarées et absentes du template",
                extra={
                    "etude_id": preparation.etude.id,
                    "type_code": preparation.type_document.code,
                    "balises": absentes,
                },
            )

        document = await run_in_threadpool(
            _referencer,
            db,
            preparation=preparation,
            fichier=copie,
            remplace=remplace,
            principal=principal,
            request=request,
        )
        await run_in_threadpool(db.commit)
    except BaseException:
        await run_in_threadpool(db.rollback)
        await _mettre_a_la_corbeille(
            client_drive,
            file_id=copie.id,
            etude_id=etude_id,
            raison="génération interrompue : copie du template",
        )
        raise

    # Le `commit` est passé : le document désigne le nouveau fichier, et l'ancien n'est plus
    # référencé. C'est seulement maintenant qu'il peut partir à la corbeille (GEN-06). Son PDF
    # exporté le suit : il ne reflète plus le document, et le garder tromperait celui qui
    # l'ouvre.
    for file_id, raison in ((ancien_fichier, "brouillon remplacé"), (ancien_pdf, "PDF périmé")):
        if file_id:
            await _mettre_a_la_corbeille(
                client_drive, file_id=file_id, etude_id=etude_id, raison=raison
            )
    return document


# --------------------------------------------------------------------------------------
# Export PDF (GEN-05)
# --------------------------------------------------------------------------------------


async def exporter_pdf(
    db: Session,
    *,
    document_id: int,
    principal: Principal,
    drive: DriveClient | None = None,
    request: Any = None,
) -> Document:
    """Exporte un document généré en PDF, **à côté de lui**, et le rattache à lui (GEN-05).

    « À la demande » : rien n'est exporté à la génération, et un document peut être exporté
    plusieurs fois — après une correction manuelle du Google Docs, par exemple.

    **Un second export ne laisse pas deux PDF.** Drive tolère les homonymes : sans cette
    précaution, le dossier de l'étude accumulerait des `… .pdf` indiscernables, dont un seul
    serait référencé. Le nouveau est produit, la colonne le désigne, le `commit` passe, **puis**
    l'ancien part à la corbeille — même ordre que le remplacement d'un brouillon, et pour la
    même raison.

    Refus : `404` document introuvable ; `409 export_impossible` sur un document **importé** —
    un `.docx` ou un PDF déposé par un membre n'est pas un document natif Google, et l'API
    Drive répondrait `403 fileNotExportable` ; `409 document_absent_du_drive` si le fichier a
    disparu du Drive partagé depuis son référencement ; `502` si le Drive est indisponible
    (NFR-06).

    Pas de resynchronisation (MET-10) : un export ne lit ni n'écrit le JSON d'étude, il rend
    une autre forme d'un fichier déjà produit.
    """
    document = await run_in_threadpool(_document_exportable, db, document_id)
    ancien_pdf = document.pdf_drive_file_id
    client = drive or client_drive_partage()

    try:
        fichier = await client.exporter_pdf(
            file_id=document.drive_file_id, nom=nom_fichier_pdf(document)
        )
    except ValueError as exc:
        # Le fichier a été supprimé du Drive depuis son référencement, mis à sa corbeille ou
        # sorti du Drive partagé. Ce n'est pas une panne du Drive, qui répond très bien : c'est
        # la référence en base qui ne désigne plus rien, et cela se corrige sur le Drive, pas en
        # réessayant.
        raise conflict(
            "Le fichier de ce document n'est plus dans le Drive partagé : il a été supprimé, "
            "mis à la corbeille ou déplacé. Restaurez-le, régénérez-le, ou réimportez-le.",
            raison=RAISON_DOCUMENT_ABSENT_DU_DRIVE,
            document_id=document_id,
            drive_file_id=document.drive_file_id,
        ) from exc
    # Lu **avant** le `try`, pour la même raison qu'en génération : `rollback()` expire les
    # instances, et relire `document.etude_id` dans la compensation lèverait avant la mise à la
    # corbeille si la connexion est tombée — laissant le PDF orphelin sur le Drive.
    etude_id = document.etude_id
    try:
        await run_in_threadpool(
            _referencer_pdf,
            db,
            document=document,
            fichier=fichier,
            principal=principal,
            request=request,
        )
        await run_in_threadpool(db.commit)
    except BaseException:
        await run_in_threadpool(db.rollback)
        await _mettre_a_la_corbeille(
            client,
            file_id=fichier.id,
            etude_id=etude_id,
            raison="export interrompu : PDF produit et non référencé",
        )
        raise

    if ancien_pdf and ancien_pdf != fichier.id:
        await _mettre_a_la_corbeille(
            client, file_id=ancien_pdf, etude_id=etude_id, raison="PDF remplacé"
        )
    return document


def _document_exportable(db: Session, document_id: int) -> Document:
    """Document existant et **généré** : les deux conditions de l'export (GEN-05)."""
    document = documents.obtenir(db, document_id)
    if document.origine != ORIGINE_DOCUMENT_GENERE:
        raise conflict(
            "Ce document n'a pas été généré par ETIC Docs : seuls les documents générés "
            "s'exportent en PDF.",
            raison=RAISON_EXPORT_IMPOSSIBLE,
            document_id=document_id,
            origine=document.origine,
        )
    return document


def _referencer_pdf(
    db: Session,
    *,
    document: Document,
    fichier: FichierDrive,
    principal: Principal,
    request: Any,
) -> None:
    """Rattache le PDF au document (GEN-05) et journalise l'export (NFR-04)."""
    ancien = document.pdf_drive_file_id
    document.pdf_drive_file_id = fichier.id
    with conflit_si_doublon(
        "Ce fichier Drive est déjà le PDF d'un autre document.", pdf_drive_file_id=fichier.id
    ):
        db.flush()

    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_DOCUMENT_EXPORT_PDF,
        cible_type=audit.CIBLE_DOCUMENT,
        cible_id=str(document.id),
        details={
            "etude_id": document.etude_id,
            "nom_fichier": document.nom_fichier,
            "drive_file_id": document.drive_file_id,
            "pdf_drive_file_id": fichier.id,
            "pdf_remplace": ancien,
        },
        request=request,
    )


# --------------------------------------------------------------------------------------
# Rétribution des intervenants (GEN-08)
# --------------------------------------------------------------------------------------


def taux_inhabituel(taux_pourcent: int) -> bool:
    """Un taux hors de l'intervalle usuel : l'interface avertit, le serveur accepte (GEN-08)."""
    return not (
        TAUX_RETRIBUTION_USUEL_MIN_POURCENT <= taux_pourcent <= TAUX_RETRIBUTION_USUEL_MAX_POURCENT
    )


def pourcentage(taux: float | None) -> int | None:
    """Fraction du JSON d'étude (`0.55`) → pourcentage de la fenêtre (`55`).

    Arrondi : la fenêtre se règle par pas de 1 %, et un taux corrigé à la main dans le JSON
    (MET-17) peut porter une fraction plus fine. C'est le contrôle qui arrondit, pas le JSON —
    la valeur persistée reste celle qui a été écrite.
    """
    return None if taux is None else round(taux * 100)


def fenetre_retribution_out(etude_id: int, modele: EtudeJsonV4) -> FenetreRetributionOut:
    """La fenêtre de GEN-08 : un contrôle par intervenant, pré-rempli avec les taux enregistrés.

    L'ordre est celui du bloc Personnes, donc celui de HubSpot : la fenêtre ne réordonne rien,
    et deux ouvertures successives montrent les mêmes contrôles dans le même ordre.

    `nb_jeh` est le total calculé de l'intervenant (MET-06) — ce que le taux rétribue ; `null`
    quand aucune phase ne le cite encore. `inhabituel` ne porte que sur un taux **déjà fixé** :
    un contrôle vide n'a rien d'inhabituel, il est à remplir.
    """
    jeh = {entree.hubspot_contact_id: entree.nb_jeh for entree in modele.totaux.jeh_par_intervenant}
    return FenetreRetributionOut(
        etude_id=etude_id,
        taux=[
            TauxRetributionOut(
                hubspot_contact_id=intervenant.hubspot_contact_id,
                taux_pourcent=taux,
                nb_jeh=jeh.get(intervenant.hubspot_contact_id),
                inhabituel=taux is not None and taux_inhabituel(taux),
            )
            for intervenant in modele.personnes.intervenants
            for taux in [pourcentage(intervenant.taux_retribution)]
        ],
    )


def apercu_out(preparation: Preparation) -> ApercuGenerationOut:
    """L'aperçu servi aux deux surfaces (HUB-08, ADM-06) — une seule construction.

    Tout y est déjà rédigé : les données manquantes viennent de la résolution avec leur phrase
    d'action (GEN-04), la régénération avec la sienne (GEN-06), et la fenêtre de rétribution est
    servie pour les seuls types de la famille commerciale (GEN-08).
    """
    type_document = preparation.type_document
    regeneration = preparation.regeneration
    return ApercuGenerationOut(
        etude_id=preparation.etude.id,
        type_document_id=type_document.id,
        type_code=type_document.code,
        type_libelle=type_document.libelle,
        famille=type_document.famille,
        famille_libelle=libelles.libelle(libelles.FAMILLES_DOCUMENT, type_document.famille),
        hubspot_contact_id=preparation.hubspot_contact_id,
        nom_fichier=preparation.nom_fichier,
        generation_possible=preparation.generation_possible,
        donnees_manquantes=[
            donnee_manquante_out(manquante) for manquante in preparation.donnees_manquantes
        ],
        regeneration=None
        if regeneration is None
        else RegenerationOut(
            document=DocumentConcerneOut(
                id=regeneration.document.id,
                nom_fichier=regeneration.document.nom_fichier,
                statut=regeneration.document.statut,  # type: ignore[arg-type]
                statut_libelle=libelles.libelle(
                    libelles.STATUTS_DOCUMENT, regeneration.document.statut
                ),
                lien_drive=documents.lien_drive(regeneration.document.drive_file_id),
            ),
            issue=regeneration.issue,  # type: ignore[arg-type]
            confirmation_requise=regeneration.confirmation_requise,
            avenant=_avenant_out(regeneration),
            message=regeneration.message,
        ),
        retribution=fenetre_retribution_out(preparation.etude.id, preparation.modele)
        if retribution_attendue(type_document)
        else None,
        sources_indisponibles=list(preparation.contexte.sources_indisponibles),
    )


async def confirmer_retribution(
    db: Session,
    *,
    etude_id: int,
    taux: Sequence[tuple[str, int]],
    confirmation: bool,
    principal: Principal,
    request: Any = None,
) -> EtudeJsonV4:
    """Écrit dans le JSON d'étude les taux confirmés (GEN-08) et les journalise.

    C'est l'une des **trois seules voies** d'écriture du JSON hors de l'admin (MET-17), avec la
    resynchronisation et l'application d'un phasage : elle passe donc par `etudes_json`, comme
    les deux autres, et n'écrit que le taux de chaque intervenant — aucun autre bloc.

    `confirmation` est exigée **ici**, avant toute lecture de HubSpot et toute écriture, comme
    `generer` exige celle de GEN-06 : les deux surfaces (admin et carte) appellent ce service,
    et un refus écrit dans chaque routeur serait la même phrase à deux endroits — donc deux
    endroits à corriger, et un risque que l'un des deux oublie la garde.

    Un taux **inhabituel** (< 50 % ou > 60 %) est **accepté et journalisé** : l'avertissement
    est affaire d'interface (GEN-08), et refuser ici un taux que le cahier dit possible
    bloquerait une négociation légitime.

    Refus : `422` sur `confirmation` si elle manque ; `502` / `409` de MET-10 ; `422` sur `taux`
    si un identifiant de contact n'est pas intervenant de l'étude — fixer le taux de quelqu'un
    qui n'y intervient pas n'a pas de sens, et le bloc Personnes est la seule liste qui fasse
    foi (MET-11).

    Rend le **modèle validé** de ce qui vient d'être écrit, et lui seul : l'appelant sert la
    fenêtre à jour sans rien relire, avec l'identifiant d'étude qu'il a déjà.
    """
    if not confirmation:
        raise champ_refuse(
            "confirmation",
            "Les taux de rétribution doivent être confirmés avant d'être enregistrés.",
            type_=TYPE_CONFIRMATION_REQUISE,
        )
    resynchronisation = await synchronisation_action.resynchroniser_avant(
        db,
        etude_id=etude_id,
        action=synchronisation_action.ACTION_RETRIBUTION,
        principal=principal,
        request=request,
    )
    demandes = dict(taux)
    connus = {
        intervenant.hubspot_contact_id
        for intervenant in resynchronisation.modele.personnes.intervenants
    }
    if inconnus := sorted(set(demandes) - connus):
        await run_in_threadpool(db.commit)
        raise champ_refuse(
            "taux",
            "Un taux a été fourni pour un contact qui n'est pas intervenant de l'étude : "
            "rouvrez la fenêtre de rétribution, la liste vient d'être resynchronisée.",
            type_="intervenant_hors_etude",
            hubspot_contact_ids=inconnus,
        )

    return await run_in_threadpool(
        _ecrire_retribution,
        db,
        etude_id=etude_id,
        demandes=demandes,
        principal=principal,
        request=request,
    )


def _ecrire_retribution(
    db: Session,
    *,
    etude_id: int,
    demandes: Mapping[str, int],
    principal: Principal,
    request: Any,
) -> EtudeJsonV4:
    inhabituels = sorted(
        contact for contact, pourcent in demandes.items() if taux_inhabituel(pourcent)
    )
    if inhabituels:
        logger.warning(
            "taux de rétribution inhabituels confirmés",
            extra={
                "etude_id": etude_id,
                "nb_inhabituels": len(inhabituels),
                "taux_pourcent": sorted(demandes.values()),
            },
        )
    # La ligne écrite ne sert pas ici : la fenêtre de rétribution se sert du modèle validé.
    _, modele = etudes_json.appliquer_retribution(
        db,
        etude_id=etude_id,
        taux={contact: pourcent / 100 for contact, pourcent in demandes.items()},
        inhabituels=inhabituels,
        principal=principal,
        request=request,
    )
    return modele

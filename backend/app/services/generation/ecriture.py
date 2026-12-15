"""Écriture d'une génération (GEN-03, GEN-06) — la seule étape qui crée quelque chose.

Refus restants après la préparation, dossier de dépôt, copie du template, remplacement des
balises et vérifications qui le suivent, référencement en base, compensation de tout échec
après la copie (NFR-06), puis mise à la corbeille de ce que le document ne référence plus. L'ordre
de ces gestes, et pourquoi il est celui-là, est dit dans l'en-tête du paquet.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core.constants import ORIGINE_DOCUMENT_GENERE, PERMISSION_MANAGE
from app.core.db import conflit_si_doublon, nom_contrainte
from app.core.errors import (
    TYPE_CONFIRMATION_REQUISE,
    AppError,
    champ_refuse,
    conflict,
    forbidden,
)
from app.integrations.docs_slides import DocsSlidesClient, client_docs_slides_partage
from app.integrations.drive import (
    DriveClient,
    FichierDrive,
    client_drive_partage,
)
from app.models import Document
from app.models.document import INDEX_BROUILLON_GENERE
from app.services import (
    audit,
    avenants,
    documents,
    nommage,
    noms_membres,
    resolution_balises,
    statuts_document,
    types_document,
)
from app.services.generation.photos import poser_photos
from app.services.generation.preparation import (
    Preparation,
    Regeneration,
    conditions_meme_cible,
    manquante_condition,
    preparer,
    refus_zone_trop_petite,
)
from app.services.generation.sorties import (
    avenant_out,
    donnee_manquante_out,
    donnees_manquantes_out,
)
from app.services.rendus.commun import GeometrieImpossibleError
from app.services.rendus.conditions import DonneeConditionManquanteError
from app.services.rendus.elements import ElementManquantError
from app.services.rendus.executeur_docs import composer_docs
from app.services.rendus.executeur_slides import (
    Avertissement,
    BalisesElementNonRemplaceesError,
    composer_slides,
)
from app.services.rendus.marqueurs import AnalysePresentation
from app.services.resolution_balises import DonneeManquante

logger = logging.getLogger(__name__)

#: `details.raison` d'une génération refusée faute de données (GEN-04) : chaîne machine stable,
#: sur laquelle l'admin et la carte branchent leur écran. Le code d'erreur reste `conflict` —
#: l'état de l'étude contredit l'action demandée, comme pour une analyse non prête.
RAISON_DONNEES_MANQUANTES: Final[str] = "donnees_manquantes"

#: `details.raison` d'une régénération dont le brouillon a changé pendant la génération —
#: passé `envoye`, ou déjà remplacé par une génération concurrente (GEN-06).
RAISON_BROUILLON_MODIFIE: Final[str] = "brouillon_modifie"

#: `details.raison` d'une première génération dont le brouillon a été créé, pendant la copie,
#: par une génération concurrente du même type pour la même cible (`INDEX_BROUILLON_GENERE`).
RAISON_BROUILLON_CONCURRENT: Final[str] = "brouillon_concurrent"

#: `details.raison` d'un avenant dont le rang a été pris par une génération concurrente.
RAISON_AVENANT_CONCURRENT: Final[str] = "avenant_concurrent"

#: Une balise relevée dans le template n'a pas été remplacée par Google : le document
#: porterait son `{{…}}` en clair. Refusé après la copie, donc compensé (NFR-06).
RAISON_BALISE_NON_REMPLACEE: Final[str] = "balise_non_remplacee"


# --------------------------------------------------------------------------------------
# Refus d'avant la copie
# --------------------------------------------------------------------------------------


def _refus_donnees_manquantes(
    preparation: Preparation, manquantes: Sequence[DonneeManquante] | None = None
) -> AppError:
    """Refus de GEN-04 : la liste des données manquantes, et où corriger chacune.

    Les messages viennent de la résolution, mot pour mot : elle seule sait pourquoi une donnée
    manque — propriété vide, rôle tenu par personne ou par plusieurs, taux non fixé.
    `manquantes` omis : celles de la préparation ; donné : celles que la composition a
    rencontrées (un élément de liste sans valeur, une liste obligatoire vide).
    """
    if manquantes is None:
        manquantes = preparation.donnees_manquantes
    sorties = donnees_manquantes_out(manquantes)
    return conflict(
        f"Ce document ne peut pas être généré : {len(sorties)} donnée(s) manquante(s). "
        "Corrigez-les, puis relancez la génération.",
        raison=RAISON_DONNEES_MANQUANTES,
        type_code=preparation.type_document.code,
        donnees_manquantes=[sortie.model_dump() for sortie in sorties],
    )


def _refus_confirmation(regeneration: Regeneration) -> AppError:
    """Refus de GEN-06 : régénérer un document envoyé ou signé demande une confirmation."""
    avenant = avenant_out(regeneration)
    return champ_refuse(
        "confirmation",
        regeneration.message,
        type_=TYPE_CONFIRMATION_REQUISE,
        document_id=regeneration.document.id,
        statut=regeneration.document.statut,
        avenant=None if avenant is None else avenant.model_dump(),
    )


def _refuser_si_signature_en_cours(db: Session, preparation: Preparation) -> None:
    """`409 signature_en_cours` si un document de la même cible — mêmes étude, type, intervenant,
    livrable et document d'origine que la régénération (GEN-06) — attend ses signatures.

    Un dossier ouvert ne finit pas toujours signé : refusé, expiré ou annulé, son document
    revient en brouillon. Un brouillon généré entre-temps pour la même cible heurterait alors
    `uq_documents_brouillon_genere` au retour ; la génération attend donc la fin du dossier.

    Contrôlé avant la copie seulement : un dossier ne s'ouvre que sur un brouillon généré de la
    cible, que la préparation aurait retenu pour le remplacer — s'il s'ouvre pendant la copie,
    `_verrouiller_brouillon` refuse au référencement (`brouillon_modifie`).
    """
    parent = preparation.parent
    document_id = documents.document_en_signature(
        db,
        *conditions_meme_cible(
            etude_id=preparation.etude.id,
            type_document_id=preparation.type_document.id,
            hubspot_contact_id=preparation.hubspot_contact_id,
            document_parent_id=None if parent is None else parent.id,
            livrable_id=preparation.livrable_id,
        ),
    )
    if document_id is not None:
        raise documents.refus_signature_en_cours(document_id)


def _refus_sans_photo(preparation: Preparation) -> AppError:
    """Refus de GEN-19 : le template attend une photo que la fiche du membre n'a pas."""
    return champ_refuse(
        "sans_photo",
        "Une photo manque sur une fiche ETIC Members : ajoutez-la, ou confirmez la génération "
        "sans elle - l'image du template restera.",
        type_=TYPE_CONFIRMATION_REQUISE,
        photos=[donnee_manquante_out(photo).model_dump() for photo in preparation.photos_absentes],
    )


def _refuser_avant_copie(
    preparation: Preparation, *, confirmation: bool, sans_photo: bool, forcer: bool
) -> None:
    """Les refus qui restent après la préparation, dans l'ordre du cahier : ce qui manque
    d'abord (GEN-04) — sauf génération forcée qui peut l'être —, l'accord pour une photo absente
    (GEN-19), la confirmation ensuite (GEN-06) — inutile de faire confirmer une génération qui
    serait de toute façon refusée faute de données.

    La resynchronisation est déjà validée (`preparer`) ; la génération, elle, n'a rien écrit —
    elle n'a pas commencé.
    """
    if not preparation.generation_possible and not (forcer and preparation.forcable):
        raise _refus_donnees_manquantes(preparation)
    if preparation.photos_absentes and not sans_photo:
        raise _refus_sans_photo(preparation)
    regeneration = preparation.regeneration
    if regeneration is not None and regeneration.confirmation_requise and not confirmation:
        raise _refus_confirmation(regeneration)


# --------------------------------------------------------------------------------------
# Remplissage de la copie
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Remplissage:
    """Ce que le remplissage envoie à Google, et ce qu'il contrôle ensuite — établi en **un**
    parcours des valeurs résolues et de leurs formes relevées (`_remplacements`)."""

    #: Remplacements envoyés à Google : la forme canonique `{{cle}}` **et** les formes relevées.
    remplacements: dict[str, str]
    #: Formes **lues dans le template** pour les balises résolues, canonique comprise.
    relevees: frozenset[str]
    #: Clés résolues que le relevé du template n'a pas trouvées.
    non_relevees: tuple[str, ...]


def _remplacements(preparation: Preparation) -> Remplissage:
    """Remplacements envoyés à Google, et formes à contrôler après le remplacement.

    Les remplacements visent la forme canonique `{{cle}}` **et** les formes relevées, pour deux
    raisons opposées :

    - la **canonique**, toujours envoyée, atteint ce que le relevé ne lit pas et que
      `replaceAllText` remplace malgré tout — les notes du présentateur d'un Slides
      (`integrations/docs_slides.DocsSlidesClient.texte`) ;
    - les **formes relevées** atteignent `{{ cle }}`, que le relevé reconnaît (les espaces sont
      tolérés) et que la recherche littérale de `replaceAllText` manquerait.

    Une forme **relevée** que `replaceAllText` ne trouve nulle part est restée en clair dans le
    document : le texte la contenait. Une forme canonique **non relevée**, elle, est banale — le
    référentiel déclare une balise que le template ne porte pas, ou la balise n'est que dans une
    note de présentateur, que le relevé ne lit pas et que le remplacement atteint quand même.
    """
    remplacements: dict[str, str] = {}
    relevees: set[str] = set()
    non_relevees: list[str] = []
    for cle, valeur in preparation.resolution.valeurs.items():
        remplacements[resolution_balises.marqueur(cle)] = valeur
        formes = preparation.formes_template.get(cle)
        if formes is None:
            non_relevees.append(cle)
            continue
        for forme in formes:
            remplacements[forme] = valeur
            relevees.add(forme)
    return Remplissage(
        remplacements=remplacements,
        relevees=frozenset(relevees),
        non_relevees=tuple(non_relevees),
    )


def _refus_balises_non_remplacees(preparation: Preparation, balises: Sequence[str]) -> AppError:
    """`409 balise_non_remplacee` : des balises que Google n'a trouvées nulle part, coupées par
    un changement de mise en forme — balises ordinaires (`_remplir`) ou balises d'élément d'une
    diapositive répétée (`_composer_slides`). Levé après la copie, compensé par l'appelant."""
    return conflict(
        f"{len(balises)} balise(s) du template n'ont pas pu être remplacées, "
        "probablement parce qu'un changement de mise en forme les coupe en deux : "
        "réécrivez-les d'un seul trait dans le template, puis régénérez.",
        raison=RAISON_BALISE_NON_REMPLACEE,
        type_document_id=preparation.type_document.id,
        code=preparation.type_document.code,
        balises=list(balises),
    )


async def _remplir(
    preparation: Preparation,
    copie: FichierDrive,
    *,
    docs_slides: DocsSlidesClient,
    composees: frozenset[str] | None = None,
    forcee: bool = False,
) -> None:
    """Remplace les balises de la copie, puis contrôle que rien n'est resté en clair.

    `forcee` : une génération forcée laisse en clair les balises sans valeur — c'est ce qu'elle
    demande ; une balise **qui a une valeur** et que Google n'a pas trouvée reste un refus.

    Une forme **lue dans le template**, canonique comprise, que `replaceAllText` n'a trouvée
    nulle part : Google a découpé le paragraphe en `textRun` au milieu de la balise (une lettre
    en gras suffit), et `integrations/docs_slides.texte` recolle les fragments là où le
    remplacement ne le fait pas. Le document porterait son `{{…}}` en clair dans une pièce
    contractuelle : c'est un refus (`409 balise_non_remplacee`), pas un journal. Levé après la
    copie, il est compensé par l'appelant.

    `composees` : les formes que porte encore la copie **composée** (`_composer`), quand un
    bloc a pu en retirer. Une forme relevée dans le template et emportée avec son bloc (GEN-14)
    n'est plus à remplacer ; une forme encore présente que Google ne trouve pas reste un refus.
    """
    remplissage = _remplacements(preparation)
    occurrences = await docs_slides.remplacer_balises(
        file_id=copie.id,
        mime_type=str(copie.mime_type or preparation.template.mime_type),
        remplacements=remplissage.remplacements,
    )
    jamais_remplacees = sorted(
        {
            forme
            for forme in remplissage.relevees
            if occurrences.get(forme, 0) == 0 and (composees is None or forme in composees)
        }
        # Écartées à la préparation, parce que seuls des blocs retirés les portaient (GEN-14) :
        # une qui reste dans la copie — le template a changé depuis — y serait en clair.
        | {
            forme
            for cle, formes in preparation.formes_template.items()
            if cle not in preparation.resolution.valeurs and not forcee
            for forme in formes
            if composees is None or forme in composees
        }
    )
    if jamais_remplacees:
        raise _refus_balises_non_remplacees(preparation, jamais_remplacees)
    absentes = sorted(
        cle
        for cle in remplissage.non_relevees
        if occurrences.get(resolution_balises.marqueur(cle), 0) == 0
    )
    if absentes:
        # Le référentiel déclare une balise que le template ne porte pas — ni dans son texte
        # relevé, ni dans une note de présentateur que la forme canonique aurait atteinte : le
        # document est complet, la configuration est bavarde. Ce n'est pas un refus (GEN-04
        # protège l'inverse : un `{{…}}` sans valeur), mais l'écart mérite d'être visible.
        # Journalisé **par clé** : une balise écrite seulement `{{ cle }}` n'y figure pas, elle
        # a été remplacée.
        logger.info(
            "balises déclarées et absentes du template",
            extra={
                "etude_id": preparation.etude.id,
                "type_code": preparation.type_document.code,
                "balises": absentes,
            },
        )


# --------------------------------------------------------------------------------------
# Composition des rendus (§5.7)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Composee:
    """Ce que la composition laisse au remplissage et à la réponse."""

    #: Formes de balise que porte encore la copie composée, quand un retrait (bloc, diapositive,
    #: groupe) a pu en emporter ; `None` : toutes celles du template y sont.
    formes: frozenset[str] | None = None
    #: Ce que la génération signale sans refuser : une diapositive à reprendre (GEN-12).
    avertissements: tuple[Avertissement, ...] = ()


async def _formes_de_la_copie(
    docs_slides: DocsSlidesClient, copie: FichierDrive, mime_type: str
) -> frozenset[str]:
    """Les formes de balise que porte la copie composée — relevées hors de la boucle."""
    texte = await docs_slides.texte(file_id=copie.id, mime_type=mime_type)
    return await run_in_threadpool(_formes_du_texte, texte)


def _formes_du_texte(texte: str) -> frozenset[str]:
    return frozenset(
        forme for formes in resolution_balises.formes_du_texte(texte).values() for forme in formes
    )


async def _composer(
    preparation: Preparation,
    copie: FichierDrive,
    *,
    docs_slides: DocsSlidesClient,
    forcee: bool = False,
) -> Composee:
    """Compose les rendus de la copie, Google Docs ou Google Slides, avant le remplacement des
    balises. Les échéanciers se dessinent avec `Preparation.echeancier`, lu à la préparation.

    `forcee` : composition tolérante (`resolution_balises.ElementsTolerants`) — ce qui manque
    reste en clair au lieu de refuser. Ce qu'elle laisse est la liste de la préparation, qui a
    rejoué la même composition à blanc (`preparation.relever_a_blanc`).

    La copie est **relue** (`types_document.analyser_structure`) plutôt que de reprendre ce qui
    a été lu sur le template avant la copie : un template retouché entre-temps décalerait des
    suppressions, et une suppression décalée effacerait en silence un paragraphe d'une pièce
    contractuelle. Une lecture de plus, pour les seuls templates à rendus.

    Les éléments des listes sont ceux de la résolution (`Resolution.fournisseur`), lus dans la
    vue où les balises ordinaires ont été résolues — même contexte, aucun appel réseau, mêmes
    textes que `phases[2].titre`.

    Quand un retrait a pu emporter des balises ordinaires — un bloc, une diapositive ou un
    groupe conditionnel —, le texte de la copie composée est relu, pour que `_remplir` n'attende
    plus celles qui sont parties.

    Levé après la copie, donc compensé par l'appelant (NFR-06) : `409 template_mal_forme` si la
    copie ne se lit plus comme le template, `409 balise_non_remplacee` pour une balise d'élément
    d'une diapositive répétée coupée par la mise en forme. Les refus de données — un élément de
    liste sans valeur, une liste obligatoire vide, une étude trop longue pour la zone de son
    échéancier — ont déjà été prononcés avant la copie, la préparation ayant rejoué cette
    composition à blanc sur le template (`preparation.composer_a_blanc`) ; ils ne restent ici
    qu'en garde-fou, pour un template retouché entre-temps.
    """
    mime_type = str(copie.mime_type or preparation.template.mime_type)
    type_document = preparation.type_document
    analyse = await types_document.analyser_structure(
        docs_slides, copie.id, mime_type, type_document.cible
    )
    if analyse.constats:
        raise types_document.refus_template_mal_forme(type_document, analyse.constats)
    resolution = preparation.resolution
    fournisseur = resolution.fournisseur_tolerant() if forcee else resolution.fournisseur()
    donnees = resolution.valeurs
    avertissements: tuple[Avertissement, ...] = ()
    try:
        if isinstance(analyse, AnalysePresentation):
            # Tableaux à lignes répétées, grilles de cartes, diapositives répétées, échéanciers,
            # diapositives et groupes conditionnels, puis pagination (GEN-10 à GEN-15).
            slides = await composer_slides(
                docs_slides,
                file_id=copie.id,
                analyse=analyse,
                fournisseur=fournisseur,
                donnees=donnees,
                parametres=preparation.echeancier,
            )
            retraits, avertissements = slides.retraits, slides.avertissements
        else:
            # Tableaux à lignes répétées et blocs conditionnels (GEN-10, GEN-14).
            docs = await composer_docs(
                docs_slides,
                file_id=copie.id,
                analyse=analyse,
                fournisseur=fournisseur,
                donnees=donnees,
            )
            retraits = docs.retraits
    except ElementManquantError as erreur:
        # `manquante` est une `DonneeManquante` de la résolution (`rendus/elements.py`).
        manquante: Any = erreur.manquante
        raise _refus_donnees_manquantes(preparation, [manquante]) from erreur
    except DonneeConditionManquanteError as erreur:
        raise _refus_donnees_manquantes(preparation, [manquante_condition(erreur)]) from erreur
    except BalisesElementNonRemplaceesError as erreur:
        raise _refus_balises_non_remplacees(preparation, erreur.formes) from erreur
    except GeometrieImpossibleError as erreur:
        raise refus_zone_trop_petite(preparation.type_document, erreur) from erreur
    formes = await _formes_de_la_copie(docs_slides, copie, mime_type) if retraits else None
    return Composee(formes=formes, avertissements=avertissements)


# --------------------------------------------------------------------------------------
# Dépôt et référencement
# --------------------------------------------------------------------------------------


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


def _verrouiller_rang(db: Session, parent_id: int, type_document_id: int, *, rang: int) -> None:
    """S'assure que le rang décidé à la préparation est toujours le suivant (§15.14).

    Le nom du fichier porte le rang (`CE AV2`) dès la copie ; une génération concurrente d'un
    avenant du même type au même document l'aurait pris entre-temps, et deux fichiers
    porteraient `CE AV2`. Les avenants sont comptés par type, comme `avenants.rang` (§15.27).
    Même technique que `_verrouiller_brouillon` : un `UPDATE` sans effet pose le verrou de ligne
    du document d'origine jusqu'au `commit` (`avenants.verrouiller_parent`), puis les avenants
    sont recomptés. Le refus est levé après la copie, donc compensé (NFR-06).
    """
    avenants.verrouiller_parent(db, parent_id)
    existants = db.execute(
        select(func.count())
        .select_from(Document)
        .where(
            Document.document_parent_id == parent_id,
            Document.type_document_id == type_document_id,
        )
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
    non_remplacees: Sequence[DonneeManquante] = (),
) -> Document:
    """Référence le document généré (INT-04) et journalise la génération (NFR-04).

    `non_remplacees` : une génération forcée journalise les balises laissées en clair.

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
        document.signataire_contact_id = preparation.signataire_contact_id
        # Le fichier est désormais le sien ; l'auteur précédent reste dans le journal d'audit.
        document.cree_par = principal.membre_id
        choix = "remplacement"
    else:
        if preparation.parent is not None and preparation.rang_avenant is not None:
            _verrouiller_rang(
                db, preparation.parent.id, type_document.id, rang=preparation.rang_avenant
            )
        document = Document(
            etude_id=etude.id,
            type_document_id=type_document.id,
            drive_file_id=fichier.id,
            nom_fichier=fichier.nom or preparation.nom_fichier,
            statut=statuts_document.statut_initial(),
            hubspot_contact_id=preparation.hubspot_contact_id,
            livrable_id=preparation.livrable_id,
            signataire_contact_id=preparation.signataire_contact_id,
            origine=ORIGINE_DOCUMENT_GENERE,
            document_parent_id=None if preparation.parent is None else preparation.parent.id,
            cree_par=principal.membre_id,
        )
        db.add(document)
        choix = "nouveau" if preparation.regeneration is not None else "creation"
    # Le nom de l'auteur est celui de sa session : la réponse le porte sans appel à l'annuaire.
    noms_membres.retenir(principal.membre_id, principal.nom_affichage)

    try:
        db.flush()
    except IntegrityError as exc:
        # Une copie neuve n'a qu'une unicité à heurter : le brouillon d'une génération
        # concurrente du même document (`0035`).
        if nom_contrainte(exc) == INDEX_BROUILLON_GENERE:
            raise conflict(
                "Ce document vient d'être généré par une autre requête : actualisez la page.",
                raison=RAISON_BROUILLON_CONCURRENT,
                contrainte=INDEX_BROUILLON_GENERE,
            ) from exc
        with conflit_si_doublon(
            "Ce fichier Drive est déjà référencé dans ETIC Docs.", drive_file_id=fichier.id
        ):
            raise
    # Le numéro d'intervenant d'un RM, déjà imprimé dans le document et son nom (§15.29).
    nommage.attribuer(db, document, type_document, attendu=preparation.numero_intervenant)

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
            "livrable_id": document.livrable_id,
            "signataire_contact_id": document.signataire_contact_id,
            "document_parent_id": document.document_parent_id,
            "choix": choix,
            "drive_file_id_remplace": ancien_fichier,
            "pdf_drive_file_id_remplace": pdf_remplace,
            "nb_balises": len(preparation.resolution.valeurs),
            "forcee": bool(non_remplacees),
            "balises_non_remplacees": [manquante.cle for manquante in non_remplacees],
        },
        request=request,
    )
    return document


# --------------------------------------------------------------------------------------
# Corbeille : compensation et fichiers remplacés
# --------------------------------------------------------------------------------------


async def mettre_a_la_corbeille(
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


async def _corbeille_apres_commit(
    drive: DriveClient, *, ancien_fichier: str | None, ancien_pdf: str | None, etude_id: int
) -> None:
    """Le `commit` est passé : le document désigne le nouveau fichier, et l'ancien n'est plus
    référencé. C'est seulement maintenant qu'il peut partir à la corbeille (GEN-06). Son PDF
    exporté le suit : il ne reflète plus le document, et le garder tromperait celui qui
    l'ouvre. Les deux gestes sont indépendants, et chacun tolère son échec
    (`mettre_a_la_corbeille`) : lancés ensemble."""
    dus = ((ancien_fichier, "brouillon remplacé"), (ancien_pdf, "PDF périmé"))
    await asyncio.gather(
        *(
            mettre_a_la_corbeille(drive, file_id=file_id, etude_id=etude_id, raison=raison)
            for file_id, raison in dus
            if file_id
        )
    )


# --------------------------------------------------------------------------------------
# Génération
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Generation:
    """Une génération aboutie : le document référencé, et ce qui est à reprendre à la main."""

    document: Document
    avertissements: tuple[Avertissement, ...] = ()
    #: Génération forcée : les données manquantes dont la balise est restée en clair.
    balises_non_remplacees: tuple[DonneeManquante, ...] = ()


async def generer(
    db: Session,
    *,
    etude_id: int,
    type_document_id: int,
    hubspot_contact_id: str | None = None,
    confirmation: bool = False,
    sans_photo: bool = False,
    forcer: bool = False,
    principal: Principal,
    document_parent_id: int | None = None,
    livrable_id: str | None = None,
    signataire_contact_id: str | None = None,
    drive: DriveClient | None = None,
    docs_slides: DocsSlidesClient | None = None,
    request: Any = None,
) -> Generation:
    """Génère un document et le référence au statut `brouillon` (GEN-03, GEN-04, GEN-06).

    Rend le document et les **avertissements** de la composition : une diapositive dont le
    texte déborde encore à la taille minimale est produite telle quelle, et nommée (GEN-12).

    `livrable_id` : le livrable que désigne un document de livrable (MET-20) — obligatoire pour
    un type qui a le livrable pour cible, refusé pour les autres (`422` sur ce champ,
    `documents.verifier_livrable`).

    `forcer` (GEN-21, `eticdocs.manage` seul — `403` sinon, avant toute lecture) : les données
    manquantes ne refusent plus, leurs balises restent en clair dans le document, et la
    génération les rend (`Generation.balises_non_remplacees`). Une donnée sans laquelle le
    document n'a pas de dossier (`preparation.CLES_NON_FORCABLES`) refuse toujours ; les autres
    refus sont inchangés.

    Refus, tous **avant** la copie du template, donc sans qu'aucun fichier n'ait été créé :

    - `502` / `409` de MET-10 (HubSpot indisponible, étude incohérente) ;
    - `404` type ou étude introuvable, `400` type archivé, `409` type jamais généré
      (facture), `409` template absent, disparu ou non remplissable, `409 template_mal_forme`
      (marqueurs de rendu illisibles) ;
    - `422` sur `hubspot_contact_id` — intervenant absent d'un RM, posé sur un autre type, ou
      étranger à l'étude (MET-16) ;
    - `422` sur `signataire_contact_id` — plusieurs contacts portent le libellé « Signataire »
      et aucun n'est choisi (`signataire_obligatoire`, même forcée), ou le contact choisi ne le
      porte pas (`signataire_inconnu`) ;
    - `409 donnees_manquantes` — la liste de GEN-04, avec l'endroit où corriger chacune, y
      compris ce que les éléments des listes laissent manquer à la composition, rejouée à blanc
      sur le template (`preparation.composer_a_blanc`) ;
    - `409 signature_en_cours` — un document de la même cible attend ses signatures
      électroniques (`_refuser_si_signature_en_cours`) ;
    - `422` sur `sans_photo` — une photo que le template attend manque sur la fiche ETIC
      Members de son membre (GEN-19, `details.photos`) ;
    - `422` sur `confirmation` — régénération d'un document envoyé ou signé (GEN-06) ;
    - pour un avenant (§15.14) : `422` sur `document_parent_id`, `404` parent hors de l'étude,
      `409 document_parent_non_signe` (`services/avenants.py::verifier_parent`).

    Après la copie, des refus compensés comme une panne (voir l'en-tête du paquet) :
    `409 balise_non_remplacee` — une balise relevée dans le template est restée en clair —,
    `409 brouillon_modifie` — le brouillon à remplacer a changé entre-temps —, et, en garde-fou
    pour un template retouché depuis sa lecture, ceux de la composition (`_composer`).

    Étapes : préparation (`preparer`), refus restants (`_refuser_avant_copie`), copie dans le
    dossier de dépôt, composition des rendus d'un template Docs ou Slides qui en porte
    (`_composer`),
    remplissage (`_remplir`), pose des photos des membres (`photos.poser_photos`, GEN-19 : une
    photo que Google ne lit pas est un avertissement), référencement et `commit` — compensés —,
    puis corbeille des
    fichiers remplacés (`_corbeille_apres_commit`). Un template sans rendu ne passe pas par
    `_composer` : son chemin est celui d'avant la génération composée.
    """
    if forcer and not principal.a_permission(PERMISSION_MANAGE):
        raise forbidden(
            "Seul un compte autorisé à gérer ETIC Docs peut générer malgré des données manquantes.",
            required_permission=PERMISSION_MANAGE,
        )
    preparation = await preparer(
        db,
        etude_id=etude_id,
        type_document_id=type_document_id,
        hubspot_contact_id=hubspot_contact_id,
        principal=principal,
        document_parent_id=document_parent_id,
        livrable_id=livrable_id,
        signataire_contact_id=signataire_contact_id,
        drive=drive,
        docs_slides=docs_slides,
        request=request,
    )
    await run_in_threadpool(_refuser_si_signature_en_cours, db, preparation)
    _refuser_avant_copie(
        preparation, confirmation=confirmation, sans_photo=sans_photo, forcer=forcer
    )
    forcee = forcer and not preparation.generation_possible

    regeneration = preparation.regeneration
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

    # Lu **avant** le `try` : `rollback()` expire les instances, `expire_on_commit=False` ou
    # non. Le relire dans la compensation déclencherait un `SELECT` synchrone sur la boucle —
    # et, si le `commit` a échoué parce que la connexion est tombée, ce rafraîchissement
    # lèverait **avant** la mise à la corbeille : la copie resterait orpheline sur le Drive et
    # l'erreur d'origine serait masquée par la sienne.
    etude_id = preparation.etude.id

    # À partir d'ici, tout échec met la copie à la corbeille et annule la transaction. La copie
    # elle-même est sous la compensation : un échec qui ne dit pas si Google l'a faite (délai
    # dépassé, `5xx`) est compensé par `copier`, qui la retrouve par sa marque ; un échec après
    # elle, par `mettre_a_la_corbeille`.
    copie: FichierDrive | None = None
    try:
        copie = await client_drive.copier(
            file_id=preparation.template.id, dossier_id=dossier_id, nom=preparation.nom_fichier
        )
        composee = Composee()
        if preparation.rendus is not None:
            composee = await _composer(preparation, copie, docs_slides=client_docs, forcee=forcee)
        await _remplir(
            preparation, copie, docs_slides=client_docs, composees=composee.formes, forcee=forcee
        )
        photos_non_posees = await poser_photos(preparation, copie, docs_slides=client_docs)
        non_remplacees = preparation.donnees_manquantes if forcee else ()
        document = await run_in_threadpool(
            _referencer,
            db,
            preparation=preparation,
            fichier=copie,
            remplace=remplace,
            principal=principal,
            request=request,
            non_remplacees=non_remplacees,
        )
        await run_in_threadpool(db.commit)
    except BaseException:
        await run_in_threadpool(db.rollback)
        if copie is not None:
            await mettre_a_la_corbeille(
                client_drive,
                file_id=copie.id,
                etude_id=etude_id,
                raison="génération interrompue : copie du template",
            )
        raise

    await _corbeille_apres_commit(
        client_drive, ancien_fichier=ancien_fichier, ancien_pdf=ancien_pdf, etude_id=etude_id
    )
    return Generation(
        document=document,
        avertissements=composee.avertissements + photos_non_posees,
        balises_non_remplacees=non_remplacees,
    )

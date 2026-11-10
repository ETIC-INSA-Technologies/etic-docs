"""Analyse du phasage technique — page de dépôt (AUTH-09) et admin (ADM-06, cahier §5.6).

Deux surfaces dans un seul routeur, parce qu'elles servent le même parcours :

- **la page de dépôt** (`POST /phasage/depot`), authentifiée par le **seul jeton de dépôt**
  (AUTH-09). Ni session admin, ni signature HubSpot : le lien est sa seule preuve, et il ne
  donne accès à rien d'autre — aucune autre action, et de l'étude, son seul contexte commun
  (`POST /phasage/depot/contexte`, qui ne consomme pas le jeton) ;
- **l'admin** (le reste), gardée par `eticdocs.manage`, qui dispose des mêmes actions que la
  carte (ADM-06). Les actions de la carte, elles, vivent dans `api/v1/carte.py` : leur garde
  est la signature v3 et l'anti-rejeu, pas la session.

**Chemins statiques pour les dépôts.** Les deux routes qui reçoivent un fichier ont un chemin
sans paramètre (`/phasage`, `/phasage/depot`), l'étude voyageant dans le formulaire : le
plafond de taille du corps est indexé par `(méthode, chemin)` exact (`main.py::ROUTES_IMPORT`),
et un chemin paramétré retomberait au plafond du JSON d'administration — 1 Mo, soit moins
qu'un phasage courant, ce qui est précisément ce que §4.5 cherche à éviter.

Toutes les routes rendent la **même** forme (`AnalyseOut`, `EtatPhasageOut`) : un écran qui
sait afficher l'état après un dépôt sait l'afficher après une revérification.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Body, File, Form, Path, Request, UploadFile
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth import depot_phasage
from app.auth.deps import Gestion, Principal, resoudre_droits_carte
from app.core.constants import PERMISSION_WRITE
from app.core.db import SessionDb
from app.core.errors import forbidden
from app.integrations.drive import client_drive_partage
from app.models import AnalysePhasage
from app.schemas.corrections import CorrectionAnalyseIn
from app.schemas.phasage import (
    AnalyseOut,
    ContexteDepotOut,
    ContexteIn,
    EtatPhasageOut,
    JetonDepotIn,
    LancementDocumentIn,
    RepartitionIn,
    SourceAnalyse,
    analyse_out,
)
from app.services import analyse_phasage, etat_phasage, etudes
from app.services.generation.ecriture import mettre_a_la_corbeille

router = APIRouter(prefix="/phasage", tags=["phasage"])

IdEtude = Annotated[int, Path(ge=1, description="Identifiant de l'étude.")]

#: Champ `contexte` des deux dépôts. Sans borne déclarée au formulaire : vide ou blanc, il
#: efface le contexte, et sa longueur se juge sans les blancs — `analyse_phasage.contexte_de_depot`.
DESCRIPTION_CONTEXTE = (
    "Contexte commun de l'étude (PHA-01), 4000 caractères au plus : il remplace le contexte "
    "de l'analyse remplacée et accompagne la première analyse. Vide ou blanc, il l'efface."
)
DESCRIPTION_FICHIER = "Document à analyser, au format PDF : phasage technique, PC, CE ou BC."
DESCRIPTION_NATURE = (
    "Nature du document déposé (PHA-08), choisie sans valeur présélectionnée : `phasage`, `PC`, "
    "`CE` (étude CE seulement) ou `BC` (étude BC seulement)."
)


@router.post(
    "/depot", summary="Dépose un document à analyser depuis la page de dépôt (PHA-01, AUTH-09)"
)
async def deposer_depuis_lien(
    db: SessionDb,
    request: Request,
    taches: BackgroundTasks,
    jeton: Annotated[str, Form(description="Jeton du lien de dépôt, à usage unique.")],
    fichier: Annotated[UploadFile, File(description=DESCRIPTION_FICHIER)],
    nature: Annotated[SourceAnalyse, Form(description=DESCRIPTION_NATURE)],
    contexte: Annotated[str | None, Form(description=DESCRIPTION_CONTEXTE)] = None,
) -> AnalyseOut:
    """Dépose le PDF du phasage et lance son analyse, au nom du membre du lien (AUTH-09).

    Le jeton est **réclamé d'abord** : il fixe l'étude et le membre, et il est consommé avant
    que quoi que ce soit ne soit déposé. Un lien expiré, déjà utilisé ou altéré reçoit `401`
    (`details.raison`), sans qu'aucune donnée d'étude ne filtre.

    Le lien est consommé même si le dépôt échoue ensuite (fichier refusé, HubSpot
    indisponible) : c'est la contrepartie de l'usage unique tenu par la base. L'utilisateur en
    redemande un depuis la carte.

    **Les droits du membre sont relus au dépôt** : le lien a été émis pour un `write`, mais un
    droit retiré, ou un compte passé `disabled` ou `alumni`, dans ETIC Members entre l'émission
    et le dépôt doit refuser le dépôt — comme la carte le refuse au plus tard 30 s après le
    retrait (cache des droits). La relecture suit
    la consommation : un lien refusé pour droit retiré ne reste pas utilisable, et un refus
    pour panne d'ETIC Members (`502`) se règle en redemandant un lien.

    Refus possibles, tous **avant** tout dépôt sur le Drive : `401` (lien), `403`
    (`forbidden` avec `required_permission`, `account_disabled`, `account_alumni`), `502`
    (ETIC Members indisponible), `400` (`format_non_accepte`, `fichier_trop_volumineux`), `409`
    (`analyse_deja_ouverte`, `type_contrat_sans_phasage`), `404` (clé API du fournisseur d'IA
    non enregistrée), plus ceux de MET-10 (`502` HubSpot, `409 etude_incoherente`). Le PDF est
    rangé dans le dossier Drive de l'étude, sans devenir un document d'étude : l'analyse le
    désigne (`lien_drive`).

    **Le contexte facultatif est contrôlé avant le jeton** (décision de Lino du 2026-10-28) :
    trop long, `422` sur `contexte` et le lien n'est pas consommé — l'utilisateur raccourcit
    son texte et redépose avec le même lien. Ce contrôle ne lit rien de l'étude ni du membre :
    le jeton reste la première chose qui ouvre l'accès à une donnée. La `nature` (PHA-08) l'est
    aussi : absente ou inconnue, `422` du schéma, lien intact ; non admise par l'étude — un BC
    sous une étude CE —, `422` sur `nature` après le jeton, qui seul dit l'étude.
    """
    # Garde seule : le service, qui reçoit le texte brut comme depuis l'admin, le normalise.
    analyse_phasage.contexte_de_depot(contexte)
    autorisation = await run_in_threadpool(depot_phasage.consommer_jeton, jeton)
    principal = await _principal_du_lien(request, autorisation)
    return await _deposer(
        db,
        request=request,
        taches=taches,
        etude_id=autorisation.etude_id,
        fichier=fichier,
        nature=nature,
        principal=principal,
        contexte=contexte,
    )


@router.post(
    "/depot/contexte", summary="Contexte de l'étude pour la page de dépôt (PHA-01, AUTH-09)"
)
async def contexte_du_lien(
    db: SessionDb, request: Request, corps: Annotated[JetonDepotIn, Body()]
) -> ContexteDepotOut:
    """Rend le contexte commun de l'étude du lien, pour pré-remplir le dépôt (PHA-01).

    Le jeton est **vérifié sans être consommé** : le lien sert encore au dépôt. Mêmes refus que
    le dépôt, avant toute lecture d'étude : `401` (lien illisible, inconnu, échu ou déjà
    utilisé), `403` (droit `write` retiré depuis l'émission, compte `disabled` ou `alumni`),
    `502` (ETIC Members indisponible). Le contexte et les natures que l'étude admet (PHA-08) sont
    les seules données d'étude servies à la page.
    """
    autorisation = await run_in_threadpool(depot_phasage.lire_jeton, corps.jeton)
    await _principal_du_lien(request, autorisation)

    def _lire() -> ContexteDepotOut:
        etude = etudes.obtenir(db, autorisation.etude_id)
        return ContexteDepotOut(
            contexte=analyse_phasage.contexte_commun(db, etude.id),
            natures=analyse_phasage.natures_admises(etude.type_contrat),
        )

    return await run_in_threadpool(_lire)


async def _principal_du_lien(
    request: Request, autorisation: depot_phasage.DepotAutorise
) -> Principal:
    """L'identité du lien, droits **relus** dans ETIC Members ; `403` sans `eticdocs.write`."""
    permissions, is_superadmin = await resoudre_droits_carte(request, autorisation.membre_id)
    principal = replace(
        autorisation.principal, permissions=permissions, is_superadmin=is_superadmin
    )
    if not principal.a_permission(PERMISSION_WRITE):
        raise forbidden(required_permission=PERMISSION_WRITE)
    return principal


@router.post("", summary="Dépose un document à analyser depuis l'admin (PHA-01, ADM-06)")
async def deposer_depuis_admin(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    taches: BackgroundTasks,
    fichier: Annotated[UploadFile, File(description=DESCRIPTION_FICHIER)],
    etude_id: Annotated[int, Form(ge=1, description="Étude qui reçoit le document.")],
    nature: Annotated[SourceAnalyse, Form(description=DESCRIPTION_NATURE)],
    reprise: Annotated[
        bool,
        Form(description="Remplace l'analyse ouverte par une nouvelle (PHA-05, §15.40)."),
    ] = False,
    contexte: Annotated[str | None, Form(description=DESCRIPTION_CONTEXTE)] = None,
) -> AnalyseOut:
    """Même dépôt que depuis la page, pour un `eticdocs.manage` qui agit depuis l'admin.

    `reprise` est la « reprise de zéro » de PHA-05 : sans elle, un dépôt sur une étude qui a
    déjà une analyse ouverte est refusé (`409 analyse_deja_ouverte`) ; avec elle, l'analyse
    ouverte est supprimée et la nouvelle commence, dans la même transaction (§15.40). Une
    analyse close est remplacée sans reprise.

    `nature` (PHA-08) est obligatoire, sans valeur par défaut : `422` si elle manque, et sur
    `nature` si l'étude ne l'admet pas (un BC sous une étude CE). Le fichier est rangé sous
    `<identifiant> - Phasage - <titre>.pdf`, ou `<identifiant> - <PC|CE|BC> (source) -
    <titre>.pdf`.
    """
    return await _deposer(
        db,
        request=request,
        taches=taches,
        etude_id=etude_id,
        fichier=fichier,
        nature=nature,
        principal=principal,
        reprise=reprise,
        contexte=contexte,
    )


async def _deposer(
    db: Session,
    *,
    request: Request,
    taches: BackgroundTasks,
    etude_id: int,
    fichier: UploadFile,
    nature: str,
    principal: Principal,
    reprise: bool = False,
    contexte: str | None = None,
) -> AnalyseOut:
    """Dépôt commun aux deux surfaces : lire le fichier, déposer, lancer l'analyse.

    Le contenu est lu **en mémoire** : PHA-01 borne sa taille, et le contrôler avant le dépôt
    suppose de l'avoir lu.
    """
    contenu = await fichier.read()
    depot = await analyse_phasage.deposer(
        db,
        etude_id=etude_id,
        nom_fichier=fichier.filename,
        contenu=contenu,
        nature=nature,
        principal=principal,
        reprise=reprise,
        contexte=contexte,
        request=request,
    )
    ligne = await lancer(db, taches, depot)
    return await run_in_threadpool(analyse_out, ligne)


async def lancer(
    db: Session, taches: BackgroundTasks, depot: analyse_phasage.DepotPhasage
) -> AnalysePhasage:
    """Valide le lancement d'une analyse et planifie ce qui le suit — commun au dépôt et au
    lancement depuis un document, de l'admin comme de la carte.

    La tâche de fond n'est ajoutée qu'une fois la transaction validée — une analyse `en_cours`
    désigne toujours une tâche qui existe. Elle reçoit le PDF lu au lancement, qu'elle n'a pas à
    relire sur le Drive. Le fichier **déposé** de l'analyse remplacée part à la corbeille au
    même moment, et pour la même raison (§15.40) — jamais un document de l'étude (PHA-08).
    """
    await run_in_threadpool(db.commit)
    ligne = depot.analyse
    await run_in_threadpool(db.refresh, ligne)
    taches.add_task(analyse_phasage.traiter, ligne.id, document=depot.contenu)
    # Après l'analyse, que les tâches enchaînées ne retardent pas : un Drive lent ferait vieillir
    # l'analyse `en_cours` avant même son début (`echouer_si_interrompue`). Un échec est
    # journalisé sans défaire le dépôt, déjà validé.
    if depot.pdf_remplace is not None:
        taches.add_task(
            mettre_a_la_corbeille,
            client_drive_partage(),
            file_id=depot.pdf_remplace,
            etude_id=ligne.etude_id,
            raison="document remplacé",
        )
    return ligne


@router.post(
    "/{etude_id}/document",
    summary="Lance l'analyse d'un document de l'étude — PC, CE ou BC (PHA-08, ADM-06)",
)
async def lancer_depuis_document(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    taches: BackgroundTasks,
    etude_id: IdEtude,
    corps: Annotated[LancementDocumentIn, Body()],
) -> AnalyseOut:
    """Analyse un document de l'étude choisi dans `documents_analysables` de l'état : un Google
    Docs ou Slides exporté en PDF pour la seule analyse, **sans fichier déposé**, ou un PDF
    importé lu tel quel. Le document n'est jamais modifié, déplacé ni mis à la corbeille.

    Refus, sans rien créer : `404` (document d'une autre étude), `409 document_non_analysable`
    (ni PC, ni CE, ni BC admis sous l'étude), `409 format_non_analysable`, `409
    document_absent_du_drive`, `400 export_trop_volumineux` (au-delà de 10 Mo : le message dit
    d'exporter le document en PDF et de le déposer), `400 fichier_trop_volumineux`, `422` sur
    `contexte`, `409 analyse_deja_ouverte` sans `reprise`, `409 type_contrat_sans_phasage`, ceux
    de MET-10. Le contexte suit la règle du dépôt.
    """
    depot = await analyse_phasage.lancer_depuis_document(
        db,
        etude_id=etude_id,
        document_id=corps.document_id,
        principal=principal,
        reprise=corps.reprise,
        contexte=corps.contexte,
        request=request,
    )
    ligne = await lancer(db, taches, depot)
    return await run_in_threadpool(analyse_out, ligne)


@router.get("/{etude_id}", summary="État de l'analyse d'une étude (PHA-03, ADM-06)")
async def etat(db: SessionDb, principal: Gestion, etude_id: IdEtude) -> EtatPhasageOut:
    """État courant, manques, écarts et — si l'analyse est `prete` — l'aperçu (PHA-06).

    `analyse: null` quand l'étude n'en a jamais eu : ce n'est pas une erreur. Aucune lecture
    externe : l'aperçu, construit dans l'état `prete` seulement, repose sur le complément
    conservé au dernier contrôle.
    """
    return await etat_phasage.etat(db, etude_id=etude_id)


@router.post("/{etude_id}/reverifier", summary="Revérifie une analyse sans appeler l'IA (PHA-05)")
async def reverifier(
    db: SessionDb, principal: Gestion, request: Request, etude_id: IdEtude
) -> AnalyseOut:
    """Recontrôle la cohérence du **résultat conservé** après correction de HubSpot (PHA-05).

    Aucun appel au fournisseur d'IA : le travail déjà fait est re-jugé, pas refait. La
    resynchronisation préalable suit MET-10 (`502` HubSpot, `409 etude_incoherente`).
    """
    ligne = await analyse_phasage.reverifier(
        db, etude_id=etude_id, principal=principal, request=request
    )
    return await etat_phasage.analyse_servie(db, ligne)


@router.post("/{etude_id}/repartir", summary="Répartit les JEH entre les intervenants (PHA-05)")
async def repartir(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    etude_id: IdEtude,
    corps: Annotated[RepartitionIn, Body()],
) -> AnalyseOut:
    """Range la répartition des JEH de chaque phase, puis recontrôle sans appeler l'IA.

    `422` sur le champ `phases` si une phase ne somme pas à ses JEH, en nommant la phase.
    La resynchronisation préalable suit MET-10, comme pour une revérification.
    """
    ligne = await analyse_phasage.repartir(
        db,
        etude_id=etude_id,
        repartition=corps.phases,
        principal=principal,
        request=request,
    )
    return await etat_phasage.analyse_servie(db, ligne)


@router.post(
    "/{etude_id}/corriger",
    summary="Corrige les phases et les livrables d'une analyse prête, avant confirmation (PHA-06)",
)
async def corriger(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    etude_id: IdEtude,
    corps: Annotated[CorrectionAnalyseIn, Body()],
) -> AnalyseOut:
    """Corrige le résultat de l'analyse prête — l'aperçu servi en retour est recalculé.

    Les phases se corrigent à leur place, avec la répartition de leurs JEH quand la transaction
    a plusieurs intervenants ; les livrables et les éléments à fournir par le client sont
    remplacés dans leur nouvel ordre, ces derniers avec leurs phases ; la synthèse est remplacée
    en entier (PHA-10). Une analyse de convention cadre ne prend que `convention_cadre` (§5.6).
    Rien n'est écrit au JSON d'étude : la confirmation reste celle de PHA-06.

    Refus, sans rien enregistrer : `409 analyse_non_prete` ; `422` sur `phases` (nombre changé,
    phase qui ne tombe pas juste) ; `409 correction_incoherente` si la transaction contredit la
    correction (PHA-04, écarts nommés) ; `502` / `409` de MET-10.
    """
    ligne = await analyse_phasage.corriger(
        db, etude_id=etude_id, corrections=corps, principal=principal, request=request
    )
    return await etat_phasage.analyse_servie(db, ligne)


@router.post("/{etude_id}/completer", summary="Relance l'analyse avec un contexte (PHA-05)")
async def completer(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    taches: BackgroundTasks,
    etude_id: IdEtude,
    corps: Annotated[ContexteIn, Body()],
) -> AnalyseOut:
    """Renvoie au fournisseur le résultat conservé et le document, éclairés par un contexte.

    Le contexte remplace celui de l'étude. Il est limité à 4000 caractères : au-delà, `422`
    sur le champ `contexte`, avant tout traitement. L'analyse repasse `en_cours` et la tâche de
    fond reprend.
    """
    ligne = await analyse_phasage.completer(
        db, etude_id=etude_id, contexte=corps.contexte, principal=principal, request=request
    )
    await run_in_threadpool(db.commit)
    await run_in_threadpool(db.refresh, ligne)
    taches.add_task(analyse_phasage.traiter, ligne.id)
    return await run_in_threadpool(analyse_out, ligne)


@router.post("/{etude_id}/appliquer", summary="Applique une analyse prête au JSON (PHA-06)")
async def appliquer(
    db: SessionDb, principal: Gestion, request: Request, etude_id: IdEtude
) -> AnalyseOut:
    """Écrit les blocs de provenance phasage du JSON d'étude — **c'est la confirmation**.

    Refusée (`409 analyse_non_prete`) si l'analyse n'est pas `prete`, ou si un écart est
    apparu depuis : l'analyse retourne alors `en_attente` et rien n'est écrit. La
    resynchronisation préalable suit MET-10. Les lignes et les montants du phasage sont écrits
    dans HubSpot avant que l'application ne soit validée (§15.39) : un refus de HubSpot refuse
    l'application (`502`, rien d'appliqué, l'analyse reste prête). `avertissement` dit une
    resynchronisation en échec après l'écriture.
    """
    application = await analyse_phasage.appliquer(
        db, etude_id=etude_id, principal=principal, request=request
    )
    sortie = await run_in_threadpool(analyse_out, application.ligne)
    return sortie.model_copy(update={"avertissement": application.avertissement})


@router.post("/{etude_id}/abandonner", summary="Abandonne l'analyse ouverte (PHA-03)")
async def abandonner(
    db: SessionDb, principal: Gestion, request: Request, etude_id: IdEtude
) -> AnalyseOut:
    """Ferme l'analyse sans rien écrire : l'étude peut de nouveau en recevoir une.

    Le résultat et le document restent jusqu'au dépôt suivant, qui les remplace (§15.40).
    """
    ligne = await analyse_phasage.abandonner(
        db, etude_id=etude_id, principal=principal, request=request
    )
    return await run_in_threadpool(analyse_out, ligne)

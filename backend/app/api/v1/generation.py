"""Génération des documents depuis l'admin — GEN-03 à GEN-07, ADM-06 (cahier §5.5).

La rétribution des intervenants (GEN-08) et les frais (HUB-11) se règlent sur l'étude
(`api/v1/etudes.py`, `/etudes/{id}/retribution` et `/etudes/{id}/frais`), comme sur la carte.

Routeur mince : chemin, permission, schémas, appel de service. Toute la règle vit dans
`services/generation/`. Les actions de la carte, elles, sont dans `api/v1/carte.py` : leur
garde est la signature v3 et l'anti-rejeu (NFR-09), pas la session — mais elles appellent, à
l'identique, les mêmes services et rendent les mêmes formes (ADM-06 : « les mêmes actions que
la carte »).

**Chemins sans paramètre d'étude.** L'étude voyage dans le corps, comme pour les dépôts de
phasage : la génération n'est pas une sous-ressource d'une étude mais une action qui en désigne
une, et un `POST /etudes/{id}/documents` laisserait croire qu'on crée une ligne à partir du
corps. Ici, le serveur produit le document ; le corps ne dit que lequel.

L'**export PDF** (GEN-05), lui, n'est pas ici mais dans `api/v1/documents.py` : il agit sur un
document qui existe déjà, désigné par son identifiant, et il se lit à côté du changement de
statut plutôt qu'à côté d'une création. La liste des types générables n'a pas de route propre :
l'admin lit le référentiel complet (`GET /types-document`, qui porte `archive` et
`template_drive_file_id`), et la carte la reçoit avec son contexte (HUB-08).

Chaque route est `async` : ses services attendent HubSpot, le Drive et les API Docs/Slides, et
passent leurs accès base par `run_in_threadpool` — construction de la réponse comprise, les
relations d'un document se chargeant en base à la lecture.
"""

from __future__ import annotations

from fastapi import APIRouter, Request, status
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Gestion
from app.core.db import SessionDb
from app.schemas.generation import (
    AcompteGenerationIn,
    ApercuGenerationOut,
    AvertissementGenerationOut,
    CorrectionGenerationIn,
    CorrectionGenerationOut,
    DocumentGenereOut,
    GenerationConfirmeeIn,
    GenerationIn,
    RecettesGenerationIn,
    SyntheseCcGenerationIn,
    TypeClientGenerationIn,
)
from app.services import documents, generation
from app.services.generation import correction

router = APIRouter(prefix="/generation", tags=["generation"])


@router.post(
    "/correction",
    summary="Enregistre la correction des phases et des livrables, avant la génération (GEN-17)",
)
async def corriger_avant_generation(
    db: SessionDb, principal: Gestion, request: Request, donnees: CorrectionGenerationIn
) -> CorrectionGenerationOut:
    """Écrit dans le JSON d'étude les phases ou les livrables corrigés dans la fenêtre de
    génération, puis rend l'aperçu recalculé (§5.7 : une fenêtre qui écrit le JSON s'enregistre
    à part, avant la génération).

    Les phases se corrigent à leur place (autant que le JSON en porte) ; les livrables sont
    remplacés dans leur nouvel ordre, chacun avec l'identifiant servi par l'aperçu — un
    livrable ajouté n'en a pas, ETIC Docs l'attribue (MET-20). Les champs calculés sont
    recalculés (MET-06) et l'écriture est journalisée (`json.correction`).

    Les incohérences créées sont enregistrées avec la correction et **annoncées**
    (`incoherences_creees`) ; un contenu incohérent rend ensuite l'aperçu non générable, avec
    son motif, et la génération le refuse (MET-10) tant que JSON et transaction ne concordent
    pas. Une correction qui rétablit la concordance le lève.

    Refus, tous avant l'écriture, dans cet ordre : `422` sur `confirmation` ; `404`, `400`,
    `409` du type comme à la génération ; `422` sur une liste que l'aperçu ne demande pas
    (`liste_non_corrigee` : hors de la nature du type, ou étude sans phase) ; ceux du document
    d'origine d'un avenant
    (`document_parent_id`, le BC d'un BC rectificatif) comme à la génération — type et document
    d'origine sont contrôlés avant HubSpot ; `502` / `409
    etude_incoherente` (MET-10 — un contenu incohérent seul n'en est pas : c'est la correction
    qui le répare) ; `422` sur `phases` si leur nombre a changé (`nombre_de_phases`) ; `409
    correction_incoherente` (`ecarts = ["repartition_a_saisir"]`) si, à plusieurs
    intervenants, la répartition en omet un de la transaction relue — seule incohérence
    refusée avant d'écrire : à relancer l'aperçu, qui sert les intervenants actuels ; des JEH
    donnés à un contact qui n'est plus intervenant sont enregistrés puis signalés ; `422
    json_schema_invalid` pour un identifiant de livrable inconnu.
    """
    enregistrement = await correction.enregistrer(
        db,
        etude_id=donnees.etude_id,
        type_document_id=donnees.type_document_id,
        phases=donnees.phases,
        livrables=donnees.livrables,
        elements_client=donnees.elements_client,
        hubspot_contact_id=donnees.hubspot_contact_id,
        livrable_id=donnees.livrable_id,
        signataire_contact_id=donnees.signataire_contact_id,
        document_parent_id=donnees.document_parent_id,
        confirmation=donnees.confirmation,
        principal=principal,
        request=request,
    )
    return await run_in_threadpool(correction.sortie, enregistrement)


@router.post("/simulation", summary="Aperçu d'une génération, sans rien créer (GEN-04, GEN-06)")
async def simuler_generation(
    db: SessionDb, principal: Gestion, request: Request, donnees: GenerationIn
) -> ApercuGenerationOut:
    """Ce que la génération produirait : demandes de la fenêtre, données manquantes et
    régénération.

    À appeler **avant** de générer : les refus de la génération sont ceux de cette route, à
    ceci près qu'elle les **rend** au lieu de les lever. Les `demandes` disent ce que la
    fenêtre doit demander, dans l'ordre (§5.7) : un intervenant ou un livrable à désigner —
    l'aperçu s'arrête alors là, sans rien lire d'autre —, puis la confirmation d'une
    régénération. Une donnée manquante arrive avec sa
    provenance et la phrase qui dit où la corriger (GEN-04) — un taux de rétribution manquant
    renvoie à la fenêtre « Rétribution » de la carte (GEN-08) ; un document de même type déjà
    présent arrive avec l'issue qui l'attend et l'avenant suggéré (GEN-06).

    Aucun fichier n'est créé, aucun document référencé. La **resynchronisation a lieu**
    (MET-10) : l'aperçu annonce ce que la génération ferait maintenant, pas ce qu'elle aurait
    fait sur un JSON périmé — d'où les mêmes `502` et `409 etude_incoherente` qu'elle, sauf
    pour un contenu incohérent seul : l'aperçu sert alors la correction qui le répare (GEN-17)
    et le rend dans `incoherences_ouvertes`, génération impossible. `cible` est ce que la
    génération renvoie, telle quelle.
    """
    apercu = await generation.apercu(
        db,
        etude_id=donnees.etude_id,
        **donnees.cible,
        principal=principal,
        request=request,
    )
    return await run_in_threadpool(generation.apercu_out, apercu)


@router.post("/acompte", summary="Enregistre l'acompte d'une PC, CE ou BC (GEN-18)")
async def enregistrer_acompte(
    db: SessionDb, principal: Gestion, request: Request, donnees: AcompteGenerationIn
) -> ApercuGenerationOut:
    """Écrit dans le JSON d'étude le choix de la fenêtre d'acompte — actif ou non, et son
    pourcentage du montant total HT de l'étude, frais compris — et rend **l'aperçu recalculé**
    de la même cible : l'écran remplace le sien par celui-là.

    S'enregistre avant la génération, qui n'en porte rien : un échec de la génération ne perd
    pas le choix. Journalisé (`acompte.confirmation`), précédé d'une resynchronisation (MET-10).

    Refus, avant toute écriture : `422` sur `pourcentage` (`pourcentage_hors_plage`, hors de 1
    à 99 ; `pourcentage_au_centieme`) ;
    `404`, `400`, `409` du type comme la génération, et `422` sur `type_document_id`
    (`acompte_non_attendu` : ni PC, ni CE, ni BC), avant HubSpot ; `502` / `409 etude_incoherente`
    (MET-10). Puis ceux de la simulation.
    """
    apercu = await generation.enregistrer_acompte(
        db,
        etude_id=donnees.etude_id,
        **donnees.cible,
        actif=donnees.actif,
        pourcentage=donnees.pourcentage,
        principal=principal,
        request=request,
    )
    return await run_in_threadpool(generation.apercu_out, apercu)


@router.post("/type-client", summary="Enregistre le type de client de l'étude (GEN-14)")
async def enregistrer_type_client(
    db: SessionDb, principal: Gestion, request: Request, donnees: TypeClientGenerationIn
) -> ApercuGenerationOut:
    """Écrit dans le JSON d'étude le type de client choisi dans la fenêtre — particulier ou
    entreprise — et rend **l'aperçu recalculé** de la même cible : l'écran remplace le sien
    par celui-là, blocs conditionnels et données manquantes compris.

    S'enregistre avant la génération, qui n'en porte rien. Journalisé
    (`type_client.confirmation`), précédé d'une resynchronisation (MET-10). Refus, avant toute
    écriture : `422` sur `type_client` ; `404`, `400`, `409` du type comme la génération,
    `409 template_mal_forme`, et `422` sur `type_document_id` (`type_client_non_attendu` : le
    template du type n'interroge pas le type de client, l'aperçu ne le demande pas), avant
    HubSpot ; `502` / `409 etude_incoherente` (MET-10). Puis ceux de la simulation.
    """
    apercu = await generation.enregistrer_type_client(
        db,
        etude_id=donnees.etude_id,
        **donnees.cible,
        type_client=donnees.type_client,
        principal=principal,
        request=request,
    )
    return await run_in_threadpool(generation.apercu_out, apercu)


@router.post("/recettes", summary="Enregistre les lignes de recette de l'échéancier (GEN-13)")
async def enregistrer_recettes(
    db: SessionDb, principal: Gestion, request: Request, donnees: RecettesGenerationIn
) -> ApercuGenerationOut:
    """Écrit sur l'étude si l'échéancier dessine les lignes de recette, et rend **l'aperçu
    recalculé** de la même cible. Le choix vaut pour l'étude et pré-remplit la génération
    suivante ; sans recettes, la durée de l'étude s'arrête à la fin de la dernière phase.

    S'enregistre avant la génération, qui n'en porte rien. Journalisé
    (`recettes.confirmation`), précédé d'une resynchronisation (MET-10). Refus, avant toute
    écriture : `404`, `400`, `409` du type comme la génération, `409 template_mal_forme`, et
    `422` sur `type_document_id` (`recettes_non_attendues` : le template du type n'a pas
    d'échéancier), avant HubSpot ; `502` / `409 etude_incoherente` (MET-10). Puis ceux de la
    simulation.
    """
    apercu = await generation.enregistrer_recettes(
        db,
        etude_id=donnees.etude_id,
        **donnees.cible,
        recettes=donnees.recettes,
        principal=principal,
        request=request,
    )
    return await run_in_threadpool(generation.apercu_out, apercu)


@router.post("/synthese-cc", summary="Enregistre la synthèse d'une convention cadre (GEN-20)")
async def enregistrer_synthese_cc(
    db: SessionDb, principal: Gestion, request: Request, donnees: SyntheseCcGenerationIn
) -> ApercuGenerationOut:
    """Écrit dans le bloc `synthese` du JSON d'étude la description et les objectifs d'une
    convention cadre, qui n'a pas de phasage, et rend **l'aperçu recalculé** de la même cible.

    S'enregistre avant la génération, qui n'en porte rien. Journalisé
    (`synthese_cc.confirmation`), précédé d'une resynchronisation (MET-10). Refus, avant toute
    écriture : `422` sur `description` ou `objectifs` (vides, objectif sur plusieurs lignes) ;
    `404`, `400`, `409` du type comme la génération, `409 template_mal_forme`, et `422` sur
    `type_document_id` (`synthese_cc_non_attendue` : l'étude n'est pas une CC, ou son template
    n'imprime ni description ni objectifs), avant HubSpot ; `502` / `409 etude_incoherente`
    (MET-10). Puis ceux de la simulation.
    """
    apercu = await generation.enregistrer_synthese_cc(
        db,
        etude_id=donnees.etude_id,
        **donnees.cible,
        description=donnees.description,
        objectifs=donnees.objectifs,
        principal=principal,
        request=request,
    )
    return await run_in_threadpool(generation.apercu_out, apercu)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Génère un document et le référence au statut brouillon (GEN-03)",
)
async def generer_document(
    db: SessionDb, principal: Gestion, request: Request, donnees: GenerationConfirmeeIn
) -> DocumentGenereOut:
    """Copie le template dans le dossier de l'étude — ou de l'intervenant (INT-03) —, remplace
    ses balises et référence le document (GEN-03, MET-16).

    Refus, tous **avant** la copie, donc sans qu'aucun fichier n'ait été créé : `502` HubSpot
    indisponible et `409 etude_incoherente` (MET-10) ; `404` étude ou type introuvable ; `400`
    type archivé ; `409` (`details.raison` : `type_non_generable` pour une facture,
    `contrat_incompatible` pour une CE, une CC, un BC ou l'un de leurs avenants hors de son
    type de contrat, `template_absent`, `template_introuvable`,
    `template_non_remplissable`) ; `422` sur `hubspot_contact_id` (MET-16) ; `422` sur
    `livrable_id` (MET-20 : `livrable_obligatoire`, `livrable_non_attendu`, `livrable_inconnu`,
    `livrable_disparu` — la régénération d'un document dont le livrable a quitté le JSON) ;
    `409 donnees_manquantes` avec `details.donnees_manquantes` (GEN-04) ; `422` sur `sans_photo`
    (`confirmation_requise`, `details.photos`) quand une photo que le template attend manque sur
    une fiche ETIC Members (GEN-19) ; `422` sur
    `confirmation` (`details.errors[0].type = "confirmation_requise"`) pour la régénération d'un
    document envoyé ou signé (GEN-06).

    Un **avenant** (§5.3, §15.14) se génère avec `document_parent_id`, le document signé qu'il
    complète — l'un des `types_avenant_possibles` de ce document pour type. Son fichier porte
    son rang (`3732 - CE AV2 - …`), sauf une rupture (`3732 - CE RU - …`) ; un RMAV reprend
    l'intervenant de son RM. Refus propres : `422` sur `document_parent_id`, `404` si le
    document n'est pas de l'étude, `409 document_parent_non_signe`, `409 rupture_deja_engagee`
    (une seule rupture par document, §15.29). Un avenant n'attend jamais de confirmation : seul son
    brouillon généré se remplace, sinon c'est l'avenant suivant.

    `confirmation: true` ne sert qu'à ce dernier cas : le remplacement d'un brouillon généré n'en
    demande pas, et la poser sans qu'elle soit due ne change rien.

    Après la copie, deux refus seulement — `409 balise_non_remplacee` (une balise du template
    coupée par la mise en forme, nommée dans `details.balises`) et `409 brouillon_modifie` (le
    brouillon à remplacer a changé entre-temps) — et des pannes : chacun met la copie à la
    corbeille du Drive et annule l'écriture (NFR-06).

    `avertissements` : ce qu'une génération aboutie laisse à reprendre à la main — une
    diapositive dont le texte déborde de son cadre (GEN-12), une photo que Google n'a pas pu
    lire (GEN-19) ; vide le plus souvent.

    `forcer: true` (GEN-21) : les données manquantes ne refusent plus — sauf le nom d'un
    intervenant, sans lequel son dossier n'existe pas —, leurs balises restent en clair, et
    `balises_non_remplacees` les rend, avec où corriger chacune.
    """
    generee = await generation.generer(
        db,
        etude_id=donnees.etude_id,
        **donnees.cible,
        confirmation=donnees.confirmation,
        sans_photo=donnees.sans_photo,
        forcer=donnees.forcer,
        principal=principal,
        request=request,
    )
    sortie = await run_in_threadpool(documents.document_gestion_out, generee.document)
    return DocumentGenereOut(
        **sortie.model_dump(),
        avertissements=[
            AvertissementGenerationOut.model_validate(a) for a in generee.avertissements
        ],
        balises_non_remplacees=[
            generation.donnee_manquante_out(m) for m in generee.balises_non_remplacees
        ],
    )

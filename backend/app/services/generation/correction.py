"""Fenêtre de correction des phases, des livrables et des éléments client — GEN-17 (§5.7).

La génération d'une PC, d'une CE, d'un BC ou d'un PVF propose de corriger les listes que fixe la
nature du document (`core/natures.listes_corrigees`) : l'aperçu les sert, pré-remplies du JSON
d'étude (`demandes.corrections`). Confirmer la fenêtre **écrit les corrections dans le JSON**, à
part et avant la génération (décision du 2026-10-19) : un échec de la génération qui suit ne
perd jamais une correction enregistrée.

**Hors génération**, l'onglet « Contenu » de la carte fait la même écriture (`_ecrire`) sans
type de document ni aperçu : `corrections_contenu` pré-remplit l'éditeur, `enregistrer_contenu`
écrit — une étude au phasage appliqué se corrige sans relancer d'analyse.

Séquence de `enregistrer` — la confirmation, puis celle des autres fenêtres
(`fenetre.enregistrer_fenetre`) :

1. la confirmation — l'avertissement bref « le JSON d'étude sera modifié » a été lu — sinon
   `422`, avant toute lecture ;
2. le type : générable pour l'étude, et les listes envoyées sont de celles que l'aperçu
   demande — celles de sa nature, aucune sur une étude sans phase si elle corrige les phases —,
   sinon `422` sur la liste refusée ; puis le document d'origine d'un avenant (le BC d'un BC
   rectificatif). Rien n'est encore lu dans HubSpot ;
3. la **resynchronisation** (MET-10), au nom de la correction : elle tolère un phasage
   incohérent seul, puisque c'est elle qui le répare (`ACTION_CORRECTION`) ;
4. l'écriture (`etudes_json.corriger`) : validation (MET-07), recalcul (MET-06), incohérences
   ouvertes ou levées — **annoncées, sans refuser l'écriture** (MET-17) — et journal
   (`json.correction`).
   Elle est validée aussitôt — une correction des phases, une fois ses lignes et ses montants
   écrits dans HubSpot : un refus de HubSpot refuse la correction (`_porter_dans_hubspot`) ;
5. l'**aperçu recalculé** de la même cible, sur la ligne écrite et la transaction déjà lue :
   sans seconde resynchronisation ni lecture de HubSpot, seul le contrôle d'incohérence de
   l'aperçu est rejoué (`synchronisation_action.admettre`) — la correction a pu ouvrir ou lever
   un contenu incohérent.

**Enregistrer, puis bloquer** (décision du 2026-10-19). Une incohérence de phasage que
la correction crée est enregistrée avec elle et annoncée ; l'aperçu recalculé dit alors la
génération impossible, avec le motif, et la génération la refuse (MET-10) jusqu'à ce que JSON
et transaction concordent — par une nouvelle correction, ou dans HubSpot. Une correction qui
rétablit la concordance lève l'incohérence, et l'aperçu qu'elle rend redevient générable.

**Exception, refuser avant d'écrire** (décision du 2026-10-21) : à plusieurs
intervenants, une répartition qui en omet un de la transaction relue — ajouté dans HubSpot
pendant que la fenêtre était ouverte — est refusée en `409 correction_incoherente` sans rien
écrire (`etudes_json.refuser_repartition_non_couvrante`) : écrite, elle donnerait 0 JEH en
silence à l'intervenant omis. L'admin et la carte relancent alors l'aperçu, qui ajoute
l'intervenant à l'éditeur, saisie gardée. Des JEH donnés à un contact qui n'est plus
intervenant suivent la règle commune : enregistrés, puis signalés.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core import libelles, natures
from app.core.errors import TYPE_CONFIRMATION_REQUISE, champ_refuse
from app.integrations.hubspot import HubSpotClient
from app.models import Etude, EtudeJson, Incoherence, TypeDocument
from app.schemas.corrections import (
    CorrectionsContenuIn,
    CorrectionsContenuOut,
    ElementClientACorrigerOut,
    ElementClientCorrigeIn,
    LivrableACorrigerOut,
    LivrableCorrigeIn,
    PhaseContenuACorrigerOut,
    PhaseCorrigeeIn,
    SyntheseCorrigeeIn,
)
from app.schemas.etude_json import EtudeJsonV7
from app.schemas.generation import CorrectionGenerationOut
from app.services import (
    analyse_phasage,
    audit,
    etudes,
    etudes_json,
    incoherences,
    montants_hubspot,
    parametres,
    synchronisation_action,
)
from app.services.generation import demandes
from app.services.generation.fenetre import enregistrer_fenetre
from app.services.generation.preparation import Apercu
from app.services.generation.sorties import apercu_out

#: `details.errors[0].type` d'une liste que la nature du type ne fait pas corriger.
TYPE_LISTE_NON_CORRIGEE: Final[str] = "liste_non_corrigee"

#: Refus d'une correction sur une étude sans phase : la correction ne crée pas de phase.
MESSAGE_SANS_PHASE: Final[str] = "Cette étude n'a aucune phase : il n'y a rien à corriger."


@dataclass(frozen=True, slots=True)
class Enregistrement:
    """Issue d'une correction : l'aperçu recalculé et les incohérences créées (GEN-17)."""

    apercu: Apercu
    constats_crees: list[incoherences.Constat]


def _exiger_listes(
    db: Session,
    etude: Etude,
    type_document: TypeDocument,
    *,
    phases: Sequence[PhaseCorrigeeIn] | None,
    livrables: Sequence[LivrableCorrigeIn] | None,
    elements_client: Sequence[ElementClientCorrigeIn] | None,
) -> None:
    """Chaque liste envoyée est une de celles que l'aperçu demande (`demandes.listes_demandees`,
    sur le JSON en base, comme l'onglet « Contenu »), et une liste au moins est envoyée — sinon
    `422` sur la liste refusée. Synchrone : lit la base, seulement si la nature corrige les
    phases."""
    corrigees = natures.listes_corrigees(type_document.nature)
    a_des_phases = natures.LISTE_PHASES not in corrigees or _a_des_phases_en_base(db, etude)
    demandees = demandes.listes_demandees(type_document, a_des_phases=a_des_phases)
    envoyees = (
        (natures.LISTE_PHASES, phases),
        (natures.LISTE_LIVRABLES, livrables),
        (natures.LISTE_ELEMENTS_CLIENT, elements_client),
    )
    for liste, valeur in envoyees:
        if valeur is None or liste in demandees:
            continue
        if liste in corrigees:
            # La nature la corrige, mais l'étude n'a pas de phase : la fenêtre n'en crée pas.
            message = MESSAGE_SANS_PHASE
        else:
            message = (
                f"La génération d'un document « {type_document.code_affiche} » ne corrige pas "
                f"les {libelles.libelle(libelles.CHAMPS_PHASAGE, liste)}."
            )
        raise champ_refuse(liste, message, type_=TYPE_LISTE_NON_CORRIGEE)
    _exiger_une_liste(phases, livrables, elements_client)


def _exiger_une_liste(*listes: Sequence[Any] | None) -> None:
    """Une liste au moins est envoyée — sinon `422 liste_non_corrigee`."""
    if all(liste is None for liste in listes):
        raise champ_refuse(
            "phases", "Aucune correction à enregistrer.", type_=TYPE_LISTE_NON_CORRIGEE
        )


async def _porter_dans_hubspot(
    db: Session,
    hubspot: HubSpotClient,
    *,
    etude_id: int,
    correction: etudes_json.Correction,
    principal: Principal,
    request: Any,
) -> etudes_json.Correction:
    """Écrit dans HubSpot les lignes et les montants des phases corrigées (§15.41, MET-19) — la
    ligne fait foi, et une correction qu'elle ne porterait pas serait défaite par la
    resynchronisation suivante —, puis resynchronise.

    La correction n'est pas encore validée : `montants_hubspot.ecrire` la valide avec son
    audit une fois HubSpot écrit. **Un refus de HubSpot refuse la correction** (`502`) — ce qui
    était déjà écrit dans HubSpot est défait, la transaction de la base annulée, rien n'est
    corrigé ; la resynchronisation qui précède, validée avant (`enregistrer`), reste. La ligne
    du JSON, verrouillée par la correction (`etudes_json.corriger`), le reste pendant les appels
    à HubSpot, bornés par leurs délais : deux corrections ne s'écrivent pas l'une sur
    l'autre. Une panne de la seule resynchronisation qui suit ne défait rien (`retard_admis`) :
    HubSpot porte la correction, et seul le JSON a une synchronisation de retard (les lignes
    créées n'y sont pas encore reliées), que la suivante rattrape.

    Les incohérences annoncées sont celles de la correction. Écriture et resynchronisation
    faites, ce sont celles qu'elle laisse **après** l'écriture, pour cette étude : une phase
    sans ligne que l'écriture a reliée n'en est pas une.
    """
    ecriture = await montants_hubspot.ecrire(
        db,
        hubspot,
        etude_id=etude_id,
        cible=await run_in_threadpool(montants_hubspot.cible_etude, db, correction.modele),
        action=audit.ACTION_CORRECTION_HUBSPOT,
        details={},
        principal=principal,
        request=request,
        retard_admis=True,
    )
    resynchronisee = ecriture.resynchronisation
    if resynchronisee is None:
        return correction
    etude = await run_in_threadpool(etudes.obtenir, db, etude_id)
    ouvertes = await run_in_threadpool(
        incoherences.ouvertes_pour_transaction, db, etude.hubspot_deal_id
    )
    return etudes_json.Correction(
        ligne=resynchronisee.ligne,
        modele=resynchronisee.modele,
        constats_crees=_restees(ouvertes, etude_id=etude_id, creees=correction.constats_crees),
    )


def _restees(
    ouvertes: Iterable[Incoherence], *, etude_id: int, creees: Iterable[incoherences.Constat]
) -> list[incoherences.Constat]:
    """Les incohérences que la correction a ouvertes, telles qu'elles restent sur la transaction
    écrite — une incohérence dont l'écriture a résorbé l'écart n'est plus citée —, de cette
    étude seule. Des `details` vides se lisent comme un dictionnaire vide."""
    natures_creees = {constat.nature for constat in creees}
    return [
        incoherences.Constat(
            nature=ouverte.nature, etude_id=ouverte.etude_id, details=dict(ouverte.details or {})
        )
        for ouverte in ouvertes
        if ouverte.etude_id == etude_id and ouverte.nature in natures_creees
    ]


def _exiger_confirmation(confirmation: bool) -> None:
    """L'avertissement « le JSON d'étude sera modifié » a été lu — sinon `422`."""
    if not confirmation:
        raise champ_refuse(
            "confirmation",
            "Cette correction modifie le JSON d'étude : confirmez-la avant de l'enregistrer.",
            type_=TYPE_CONFIRMATION_REQUISE,
        )


async def _ecrire(
    db: Session,
    hubspot: HubSpotClient,
    *,
    etude_id: int,
    phases: Sequence[PhaseCorrigeeIn] | None,
    livrables: Sequence[LivrableCorrigeIn] | None,
    elements_client: Sequence[ElementClientCorrigeIn] | None,
    contexte_audit: dict[str, Any],
    principal: Principal,
    request: Any,
    synthese: SyntheseCorrigeeIn | None = None,
    phases_modulables: bool = False,
) -> etudes_json.Correction:
    """L'écriture d'une correction, MET-10 passée avec `hubspot` : JSON (`etudes_json.corriger`),
    puis lignes et montants des phases corrigées dans HubSpot (`_porter_dans_hubspot`).
    `phases_modulables` : les phases s'ajoutent, se retirent et prennent leur prix du JEH
    (onglet « Contenu », `etudes_json.payload_avec_correction`)."""
    # La resynchronisation de MET-10, validée seule : un refus qui suit — de la correction ou
    # de HubSpot (`_porter_dans_hubspot`) — n'annule que la correction.
    await run_in_threadpool(db.commit)
    correction = await etudes_json.corriger(
        db,
        etude=await run_in_threadpool(etudes.obtenir, db, etude_id),
        # Le prix du JEH n'est envoyé que là où le client l'a écrit (`phases_envoyees`).
        phases=None if phases is None else analyse_phasage.phases_envoyees(phases),
        phases_modulables=phases_modulables,
        livrables=None if livrables is None else [livrable.model_dump() for livrable in livrables],
        elements_client=(
            None if elements_client is None else [elt.model_dump() for elt in elements_client]
        ),
        synthese=None if synthese is None else synthese.model_dump(),
        principal=principal,
        hubspot=hubspot,
        contexte_audit=contexte_audit,
        request=request,
    )
    if phases is not None:
        correction = await _porter_dans_hubspot(
            db,
            hubspot,
            etude_id=etude_id,
            correction=correction,
            principal=principal,
            request=request,
        )
    return correction


def _contenu_corrigeable(etude: Etude, modele: EtudeJsonV7) -> bool:
    """Vrai si l'onglet « Contenu » corrige l'étude : elle a un phasage (pas une CC) et des
    phases — comme la fenêtre de génération, la correction ne crée pas de phase."""
    return analyse_phasage.attend_un_phasage(etude) and bool(modele.phases)


def _a_des_phases_en_base(db: Session, etude: Etude) -> bool:
    """Vrai si le JSON d'étude en base a des phases ; faux sans JSON. Lu sur le payload brut :
    le modèle se valide à l'écriture."""
    ligne = etudes_json.chercher(db, etude.id)
    return ligne is not None and bool((ligne.payload or {}).get("phases"))


def _corrigeable_en_base(db: Session, etude: Etude) -> bool:
    """`_contenu_corrigeable` sur le JSON d'étude en base ; faux sans JSON."""
    return analyse_phasage.attend_un_phasage(etude) and _a_des_phases_en_base(db, etude)


def corrections_contenu(
    db: Session, etude: Etude, modele: EtudeJsonV7
) -> CorrectionsContenuOut | None:
    """Ce que « Corriger » de l'onglet « Contenu » pré-remplit : les trois listes du JSON et les
    intervenants à répartir ; `None` si rien n'est à corriger (`_contenu_corrigeable`)."""
    if not _contenu_corrigeable(etude, modele):
        return None
    return CorrectionsContenuOut(
        phases=[PhaseContenuACorrigerOut.model_validate(phase) for phase in modele.phases],
        livrables=[LivrableACorrigerOut.model_validate(liv) for liv in modele.livrables],
        elements_client=[
            ElementClientACorrigerOut.model_validate(elt) for elt in modele.elements_client
        ],
        intervenants=list(demandes.intervenants_a_repartir(modele)),
        prix_jeh_defaut=parametres.prix_jeh_defaut(db),
    )


@dataclass(frozen=True, slots=True)
class ContenuACorriger:
    """Le JSON d'étude et ce que « Corriger » en pré-remplit (`corrections_contenu`) — ce que
    servent l'onglet « Contenu » de la carte et « Corriger le contenu » de l'admin, à la lecture
    comme après une correction."""

    modele: EtudeJsonV7
    corrections: CorrectionsContenuOut | None


def contenu_de(db: Session, etude: Etude, modele: EtudeJsonV7) -> ContenuACorriger:
    """`ContenuACorriger` d'un modèle déjà lu — celui qu'une correction vient d'écrire."""
    return ContenuACorriger(modele=modele, corrections=corrections_contenu(db, etude, modele))


def contenu_en_vigueur(db: Session, etude: Etude) -> ContenuACorriger | None:
    """`ContenuACorriger` du JSON d'étude en vigueur ; `None` sans JSON d'étude. Lecture en
    base seule."""
    ligne = etudes_json.chercher(db, etude.id)
    if ligne is None:
        return None
    return contenu_de(db, etude, etudes_json.modele_valide(ligne))


async def enregistrer_contenu(
    db: Session,
    *,
    etude: Etude,
    corrections: CorrectionsContenuIn,
    confirmation: bool,
    principal: Principal,
    request: Any = None,
) -> etudes_json.Correction:
    """La correction de l'onglet « Contenu » (GEN-17) : celle de la fenêtre de génération, sans
    document à générer — les trois listes et la synthèse se corrigent, sur une étude qui a des
    phases. Rend la correction écrite, dont le modèle est celui que HubSpot porte désormais.

    Refus, avant l'écriture, dans cet ordre : `422` sur `confirmation` ; `422
    liste_non_corrigee` sans liste envoyée, ou pour une étude sans phase à corriger
    (`_contenu_corrigeable`) ; `502` / `409` de MET-10 au nom de la correction — un phasage
    incohérent seul n'en est pas : c'est elle qui le répare ; puis
    ceux de `etudes_json.corriger` (`nombre_de_phases`, `correction_incoherente`,
    `json_schema_invalid`) et de HubSpot (`502`, rien d'enregistré).
    """
    _exiger_confirmation(confirmation)
    _exiger_une_liste(
        corrections.phases, corrections.livrables, corrections.elements_client, corrections.synthese
    )
    # Sur le JSON en base, avant HubSpot : les phases ne viennent pas de la resynchronisation.
    if not await run_in_threadpool(_corrigeable_en_base, db, etude):
        raise champ_refuse("phases", MESSAGE_SANS_PHASE, type_=TYPE_LISTE_NON_CORRIGEE)
    hubspot = HubSpotClient()
    await synchronisation_action.resynchroniser_avant(
        db,
        etude_id=etude.id,
        action=synchronisation_action.ACTION_CORRECTION,
        principal=principal,
        hubspot=hubspot,
        request=request,
    )
    correction = await _ecrire(
        db,
        hubspot,
        etude_id=etude.id,
        phases=corrections.phases,
        livrables=corrections.livrables,
        elements_client=corrections.elements_client,
        synthese=corrections.synthese,
        # Ajouter, retirer, renuméroter : seulement avec les trois listes, que les numéros
        # nouveaux engagent ; une liste visée seule (bouton du bandeau) corrige en place.
        phases_modulables=(
            corrections.livrables is not None
            and corrections.elements_client is not None
            and analyse_phasage.phases_modulables(corrections.phases)
        ),
        contexte_audit={"origine": "contenu"},
        principal=principal,
        request=request,
    )
    await run_in_threadpool(db.commit)
    return correction


async def enregistrer(
    db: Session,
    *,
    etude_id: int,
    type_document_id: int,
    phases: Sequence[PhaseCorrigeeIn] | None,
    livrables: Sequence[LivrableCorrigeIn] | None,
    confirmation: bool,
    principal: Principal,
    elements_client: Sequence[ElementClientCorrigeIn] | None = None,
    hubspot_contact_id: str | None = None,
    livrable_id: str | None = None,
    signataire_contact_id: str | None = None,
    document_parent_id: int | None = None,
    request: Any = None,
) -> Enregistrement:
    """Écrit les corrections de la fenêtre dans le JSON d'étude, puis rend l'aperçu recalculé.

    `hubspot_contact_id`, `livrable_id`, `signataire_contact_id`, `document_parent_id` : la
    cible de l'aperçu — ses désignations et le document d'origine d'un avenant qui fait
    corriger les listes (le BC d'un BC rectificatif) —, reprise par l'aperçu recalculé, comme
    pour l'acompte et le type de client.

    Refus, tous avant l'écriture, dans cet ordre : `422` sur `confirmation` ; `404` étude ou
    type ; `400` type archivé ; `409` type sans template ; `422` sur une liste que l'aperçu ne
    demande pas (`_exiger_listes`) ; ceux du document d'origine (`avenants.verifier_parent`) ;
    `502` / `409` de MET-10 ; `422` sur `phases` si leur nombre a changé (`nombre_de_phases`) ; `409
    correction_incoherente` si, à plusieurs intervenants, la répartition en omet un de la
    transaction relue ; `json_schema_invalid` (422) pour un livrable
    à l'identifiant inconnu ou une valeur que le JSON refuse.
    """
    _exiger_confirmation(confirmation)

    async def exiger_listes(etude: Etude, type_document: TypeDocument) -> None:
        await run_in_threadpool(
            _exiger_listes,
            db,
            etude,
            type_document,
            phases=phases,
            livrables=livrables,
            elements_client=elements_client,
        )

    ecrites: list[etudes_json.Correction] = []

    async def ecrire(
        type_document: TypeDocument, hubspot: HubSpotClient
    ) -> tuple[EtudeJson, EtudeJsonV7]:
        correction = await _ecrire(
            db,
            hubspot,
            etude_id=etude_id,
            phases=phases,
            livrables=livrables,
            elements_client=elements_client,
            contexte_audit={"type_code": type_document.code},
            principal=principal,
            request=request,
        )
        ecrites.append(correction)
        return correction.ligne, correction.modele

    recalcule = await enregistrer_fenetre(
        db,
        etude_id=etude_id,
        type_document_id=type_document_id,
        action=synchronisation_action.ACTION_CORRECTION,
        controler=exiger_listes,
        ecrire=ecrire,
        principal=principal,
        hubspot_contact_id=hubspot_contact_id,
        livrable_id=livrable_id,
        signataire_contact_id=signataire_contact_id,
        document_parent_id=document_parent_id,
        request=request,
    )
    return Enregistrement(apercu=recalcule, constats_crees=ecrites[0].constats_crees)


def sortie(enregistrement: Enregistrement) -> CorrectionGenerationOut:
    """Forme publique, commune à l'admin et à la carte : l'aperçu recalculé et les incohérences
    créées, rédigées comme celles qu'annonce l'édition du JSON (MET-17)."""
    return CorrectionGenerationOut(
        apercu=apercu_out(enregistrement.apercu),
        incoherences_creees=[
            incoherences.annonce(constat) for constat in enregistrement.constats_crees
        ],
    )

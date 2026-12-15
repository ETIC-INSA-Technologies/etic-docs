"""Envoi en signature électronique, annulation et relance (SIG-01 à SIG-04, SIG-08, SIG-10).

**L'envoi**, dans l'ordre (SIG-04) :

1. contrôles du document : envoyable (SIG-01, `sortie.envoyable` — nature signable, document
   généré), au statut `brouillon`, sans envoi ouvert ;
2. resynchronisation de l'étude (MET-10), comme toute action qui produit un document ;
3. signataires, dans l'ordre (SIG-02) : le **président** en poste (annuaire ETIC Members, lu
   pendant la resynchronisation ; sa demande part à l'adresse de signature fixe quand le
   paramètre `signature.adresse_president` est coché, sinon à la sous-adresse `+signature` de
   son adresse d'annuaire, `adresse_de_signature`), puis la contrepartie — le contact de
   rôle « Signataire » (règle « un et un seul » de `resolution_balises.contact_unique`) ou
   l'intervenant du document, que son type de contact HubSpot doit dire intervenant valide. Un
   signataire manquant ou non valide refuse l'envoi, avec la correction à faire ;
4. PDF à jour (GEN-05) : exporté, et les emplacements des signatures cherchés dans les octets
   que l'export rend (SIG-03, `emplacements.trouver_emplacements`) ;
5. **le dossier est créé `envoye` avant l'appel au prestataire** et validé : l'index unique
   partiel `uq_dossiers_signature_ouvert` départage deux envois simultanés du même document ;
6. appel au prestataire, puis, dans une transaction : identifiant externe et suivi du dossier,
   document `brouillon → envoye` (mise à jour conditionnelle), audit, `commit` ;
7. notification dans le canal Slack de l'étude, au mieux, sans attendre Slack (INT-12,
   `notifications_slack.signaler`).

**Compensation** (NFR-06) : l'appel au prestataire échoue nettement (`4xx`) — le dossier est
supprimé, rien n'a changé ; son issue est **incertaine** (délai, réseau, `5xx`) — la demande est
cherchée par sa référence (`FournisseurSignature.retrouver`) : trouvée, l'envoi se termine ;
absente, le dossier est supprimé ; recherche en échec, le dossier reste ouvert sans identifiant
et le balayage lèvera le doute (`suivi.reprendre_envoi`). L'écriture qui suit l'appel échoue —
la demande est annulée chez le prestataire, puis le dossier supprimé (ou clos `annule` s'il n'a
pas pu l'être, pour garder la trace de la demande).

**Données personnelles** (MET-18) : les noms et e-mails des signataires sont lus à l'instant,
transmis au prestataire et servis par l'aperçu, jamais persistés ni journalisés — le suivi ne
garde que l'ordre et le rôle de chacun.
"""

from __future__ import annotations

import io
import logging
import secrets
from dataclasses import dataclass, replace
from typing import Any, Final

from pypdf.errors import PdfReadError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core import libelles, natures
from app.core.asynchrone import ensemble
from app.core.constants import (
    PROPRIETE_TYPE_CONTACT,
    TYPE_CONTACT_INTERVENANT_VALIDE,
    VALIDITE_VALIDE,
)
from app.core.db import nom_contrainte
from app.core.errors import (
    AppError,
    conflict,
    deja_journalisee,
    external_service_unavailable,
)
from app.core.horloge import en_utc, maintenant
from app.integrations import signature as integration_signature
from app.integrations.annuaire import AnnuaireClient
from app.integrations.base import SERVICE_ANNUAIRE, SERVICE_SIGNATURE, IntegrationError
from app.integrations.drive import DriveClient, client_drive_partage
from app.integrations.hubspot import (
    PROPRIETES_CONTACT_INTERVENANT_SIGNATAIRE,
    HubSpotClient,
    correspondance_active,
)
from app.integrations.signature.base import (
    CODE_CREDITS_INSUFFISANTS,
    CODE_DEMANDE_REFUSEE,
    ROLE_PRESIDENT,
    DemandeSignature,
    EmplacementSignature,
    FournisseurSignature,
    SignataireSignature,
    StatutSignature,
)
from app.integrations.signature.base import DossierSignature as EtatSignature
from app.models import Document, DossierSignature
from app.models.dossier_signature import INDEX_DOSSIER_OUVERT, STATUT_DOSSIER_OUVERT
from app.services import (
    audit,
    contexte_etude,
    documents,
    etudes,
    notifications_slack,
    parametres,
    resolution_balises,
    roles_hubspot,
    statuts_document,
    synchronisation_action,
)
from app.services.coherence_json import texte_hubspot
from app.services.generation import export_pdf
from app.services.rendus.marqueurs import ROLES_SIGNATURE
from app.services.signature import sortie, suivi
from app.services.signature.emplacements import EmplacementSignatureError, trouver_emplacements

logger = logging.getLogger(__name__)

#: `details.raison` des refus de cette action, chaînes machine stables.
RAISON_SIGNATURE_DESACTIVEE: Final[str] = "signature_desactivee"
RAISON_DOCUMENT_NON_SIGNABLE: Final[str] = "document_non_signable"
RAISON_SIGNATAIRE_MANQUANT: Final[str] = "signataire_manquant"
RAISON_EMPLACEMENT_ABSENT: Final[str] = "emplacement_signature_absent"
RAISON_PDF_ILLISIBLE: Final[str] = "pdf_illisible"
RAISON_CREDITS_INSUFFISANTS: Final[str] = CODE_CREDITS_INSUFFISANTS
RAISON_DEMANDE_REFUSEE: Final[str] = CODE_DEMANDE_REFUSEE
RAISON_AUCUN_ENVOI: Final[str] = "aucun_envoi_en_cours"
RAISON_SIGNATURE_TERMINEE: Final[str] = "signature_terminee"
RAISON_FOURNISSEUR_CHANGE: Final[str] = "fournisseur_change"

#: Code du prestataire qui dit qu'un dossier n'est plus en cours chez lui (`INTEGRATIONS.md` §4).
_CODE_STATUT_INCOMPATIBLE: Final[str] = "statut_incompatible"

#: Échecs d'un envoi refusé **avant** tout appel au prestataire (`INTEGRATIONS.md` §4.6) : rien
#: n'a pu y être créé, inutile de chercher la demande.
_CODES_SANS_APPEL: Final[frozenset[str]] = frozenset({"configuration_absente", "invalid_request"})

MESSAGE_SIGNATURE_DESACTIVEE: Final[str] = (
    "L'envoi en signature électronique n'est pas activé sur ETIC Docs : aucun prestataire de "
    "signature n'est configuré."
)


# --- Fournisseur ---------------------------------------------------------------------------


def fournisseur_actif() -> FournisseurSignature:
    """Le fournisseur câblé (`integrations.signature.fournisseur_signature`, remplaçable par les
    tests), ou `409 signature_desactivee` : l'action n'est pas proposée, et l'API la refuse."""
    try:
        return integration_signature.fournisseur_signature()
    except integration_signature.SignatureDesactiveeError as exc:
        raise conflict(MESSAGE_SIGNATURE_DESACTIVEE, raison=RAISON_SIGNATURE_DESACTIVEE) from exc


# --- Contrôles du document -----------------------------------------------------------------


def _refus_document(document: Document, message: str) -> AppError:
    return conflict(message, raison=RAISON_DOCUMENT_NON_SIGNABLE, document_id=document.id)


def document_a_envoyer(db: Session, document_id: int) -> Document:
    """Le document, s'il peut partir en signature (SIG-01, SIG-10) ; sinon `404` ou `409`."""
    document = documents.obtenir(db, document_id)
    if not sortie.envoyable(document):
        # La règle est celle de `sortie.envoyable` ; seul le message dit laquelle manque.
        raise _refus_document(
            document,
            "Ce document n'a pas été généré par ETIC Docs : seul un document généré s'exporte en "
            "PDF et s'envoie en signature."
            if natures.nature_signable(document.type_document.nature)
            else f"Un document « {document.type_document.code_affiche} » ne s'envoie pas en "
            "signature électronique : seuls les documents contractuels et ceux des intervenants "
            "s'y envoient.",
        )
    if documents.document_en_signature(db, Document.id == document_id) is not None:
        raise documents.refus_signature_en_cours(document_id)
    if document.statut != statuts_document.STATUT_BROUILLON:
        statut = libelles.libelle(libelles.STATUTS_DOCUMENT, document.statut)
        raise _refus_document(
            document,
            f"Seul un brouillon s'envoie en signature : ce document est déjà « {statut} ».",
        )
    return document


# --- Signataires ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SignatairePrevu:
    """Un signataire tel que l'envoi le retient, ou pourquoi il ne le peut pas (`refus`)."""

    ordre: int
    role: str
    prenom: str | None = None
    nom: str | None = None
    email: str | None = None
    refus: str | None = None

    @property
    def nom_complet(self) -> str | None:
        return resolution_balises.sans_vide(self.prenom, self.nom)


#: Sous-adresse à laquelle part la demande de signature du président sans adresse fixe (cahier
#: §15.35) : `prenom.nom@…` reçoit à `prenom.nom+signature@…`, que sa messagerie trie à part.
SOUS_ADRESSE_SIGNATURE: Final[str] = "+signature"


def adresse_de_signature(email: str) -> str:
    """`email` avec `+signature` à la fin de sa partie locale ; inchangée si elle y est déjà,
    quelle que soit la casse."""
    locale, arobase, domaine = email.rpartition("@")
    if not arobase or locale.lower().endswith(SOUS_ADRESSE_SIGNATURE):
        return email
    return f"{locale}{SOUS_ADRESSE_SIGNATURE}@{domaine}"


async def _president(annuaire: AnnuaireClient, adresse_fixe: str | None) -> SignatairePrevu:
    """Le président en poste, lu dans l'annuaire avec ses coordonnées. Siège vacant ou scope
    refusé : un refus, avec la correction ; annuaire indisponible : `502`. `adresse_fixe`
    (`parametres.adresse_signature_president`) remplace son e-mail : il signe toujours, sous son
    nom, mais la demande part à cette adresse, telle quelle. Sans elle, la demande part à la
    sous-adresse `+signature` de son adresse d'annuaire (`adresse_de_signature`)."""
    lu = await contexte_etude.lire_coordonnees_president(annuaire)
    if lu == resolution_balises.MOTIF_POSTE_VACANT:
        return SignatairePrevu(
            1,
            ROLE_PRESIDENT,
            refus="Le poste de président n'est pas pourvu dans ETIC Members : il signe en "
            "premier. Renseignez le président de l'année en cours, puis renvoyez.",
        )
    if lu == resolution_balises.MOTIF_ANNUAIRE_REFUSE:
        return SignatairePrevu(
            1,
            ROLE_PRESIDENT,
            refus="ETIC Members refuse de servir les coordonnées du président à ETIC Docs "
            "(statut 403). Causes possibles : application révoquée, ou droit de lire "
            "l'annuaire ou les contacts des membres non accordé. Le motif d'ETIC Members est "
            "au journal des erreurs.",
        )
    if isinstance(lu, str):
        raise external_service_unavailable(
            "L'annuaire ETIC Members est indisponible : le président, premier signataire, n'a "
            "pas pu être lu. Réessayez dans quelques instants.",
            service=SERVICE_ANNUAIRE,
        )
    # `MembreEtic` : chaque champ vide y vaut déjà `None` (`contexte_etude._membre_etic`).
    email = adresse_fixe or (adresse_de_signature(lu.email) if lu.email else None)
    prevu = SignatairePrevu(1, ROLE_PRESIDENT, prenom=lu.prenom, nom=lu.nom, email=email)
    if prevu.email is None:
        return _sans_email(prevu, "Le président n'a pas d'adresse e-mail dans ETIC Members")
    return prevu


def _sans_email(prevu: SignatairePrevu, debut: str) -> SignatairePrevu:
    return replace(
        prevu,
        email=None,
        refus=f"{debut} : renseignez-la, puis renvoyez. La demande de signature lui est "
        "adressée par e-mail.",
    )


def _intervenant_non_valide(prevu: SignatairePrevu, proprietes: dict[str, Any]) -> SignatairePrevu:
    """Un intervenant que son type de contact ne dit pas valide ne signe pas de document de
    mission (SIG-02) : le refus cite la valeur attendue, telle que sur le portail, et la
    valeur lue."""
    attendu = correspondance_active().valeur_type_contact(TYPE_CONTACT_INTERVENANT_VALIDE)
    # Vide, ou valeur d'ETIC remplacée sur ce portail (rendue `None`) : rien à citer.
    actuel = texte_hubspot(proprietes, PROPRIETE_TYPE_CONTACT)
    lu = f" (type de contact : « {actuel} »)" if actuel else ""
    return replace(
        prevu,
        email=None,
        refus=f"{prevu.nom_complet or "L'intervenant"} n'est pas « {attendu} » dans "
        f"HubSpot{lu} : il doit l'être pour signer un document de mission. Mettez à jour son "
        "type de contact une fois son dossier validé, puis renvoyez.",
    )


async def _contrepartie(document: Document, hubspot: HubSpotClient) -> SignatairePrevu:
    """Le second signataire (SIG-02) : l'intervenant que désigne le document, le contact
    « Signataire » retenu à sa génération, ou le contact du rôle, un et un seul."""
    role = roles_hubspot.role_contrepartie(document.type_document.nature)
    if role == roles_hubspot.ROLE_INTERVENANT:
        contact_id = document.hubspot_contact_id
        if not contact_id:
            return SignatairePrevu(
                2,
                role,
                refus="Aucun intervenant désigné pour ce document : régénérez-le pour son "
                "intervenant.",
            )
        proprietes = (
            await hubspot.contacts(
                [contact_id], proprietes=PROPRIETES_CONTACT_INTERVENANT_SIGNATAIRE
            )
        ).get(contact_id)
        if proprietes is None:
            return SignatairePrevu(
                2,
                role,
                refus="L'intervenant de ce document n'est plus dans HubSpot (contact supprimé ou "
                "fusionné) : régénérez le document pour l'intervenant actuel.",
            )
        # Un alumni n'est pas valide ici : il ne signe plus de document de mission.
        valide = etudes.validite_intervenant(proprietes) == VALIDITE_VALIDE
        sans_email = "L'intervenant n'a pas d'adresse e-mail dans HubSpot"
    else:
        bruts = await hubspot.contacts_associes(document.etude.hubspot_deal_id)
        contacts = contexte_etude.contacts_par_role(bruts)
        consigne = None
        if role == roles_hubspot.ROLE_SIGNATAIRE:
            consigne = resolution_balises.CONSIGNE_REGENERER_SIGNATAIRE
            if retenu := document.signataire_contact_id:
                if retenu not in {
                    candidat.hubspot_contact_id
                    for candidat in resolution_balises.candidats_signataire(contacts)
                }:
                    return SignatairePrevu(
                        2,
                        role,
                        refus="Le signataire choisi à la génération ne porte plus le libellé "
                        "« Signataire » sur la transaction : régénérez le document.",
                    )
                contacts = resolution_balises.avec_le_signataire(contacts, retenu)
        trouve = resolution_balises.contact_unique(contacts, role, si_plusieurs=consigne)
        if isinstance(trouve, str):
            return SignatairePrevu(2, role, refus=trouve)
        proprietes = trouve.proprietes
        valide = True
        libelle = roles_hubspot.libelle_hubspot(role)
        sans_email = f"Le contact « {libelle} » n'a pas d'adresse e-mail dans HubSpot"
    prevu = SignatairePrevu(
        2,
        role,
        prenom=texte_hubspot(proprietes, "firstname"),
        nom=texte_hubspot(proprietes, "lastname"),
        email=texte_hubspot(proprietes, "email"),
    )
    if not valide:
        return _intervenant_non_valide(prevu, proprietes)
    return prevu if prevu.email is not None else _sans_email(prevu, sans_email)


async def signataires_prevus(
    document: Document,
    *,
    hubspot: HubSpotClient | None = None,
    annuaire: AnnuaireClient | None = None,
    adresse_president: str | None,
) -> list[SignatairePrevu]:
    """Les deux signataires du document, dans l'ordre, lus ensemble (SIG-02). `adresse_president`
    (`parametres.adresse_signature_president`) est exigé : un appelant qui l'oublierait
    adresserait la demande à l'annuaire, case cochée."""
    return await ensemble(
        _president(annuaire or AnnuaireClient(), adresse_president),
        _contrepartie(document, hubspot or HubSpotClient()),
    )


def refus_signataires(document_id: int, prevus: list[SignatairePrevu]) -> AppError | None:
    """`409 signataire_manquant` citant le premier refus, tous dans `details.refus` ; `None`
    si tous les signataires sont prêts."""
    refuses = [prevu for prevu in prevus if prevu.refus]
    if not refuses:
        return None
    return conflict(
        refuses[0].refus or "",
        raison=RAISON_SIGNATAIRE_MANQUANT,
        document_id=document_id,
        refus=[{"role": prevu.role, "message": prevu.refus} for prevu in refuses],
    )


async def apercu(
    db: Session,
    *,
    document_id: int,
    hubspot: HubSpotClient | None = None,
    annuaire: AnnuaireClient | None = None,
) -> tuple[Document, list[SignatairePrevu]]:
    """Les signataires que l'envoi retiendrait, pour la confirmation (SIG-04). Rien n'est écrit,
    ni la transaction resynchronisée : l'envoi le fera, et relira les signataires."""
    fournisseur_actif()
    document = await run_in_threadpool(document_a_envoyer, db, document_id)
    adresse = await run_in_threadpool(parametres.adresse_signature_president, db)
    return document, await signataires_prevus(
        document, hubspot=hubspot, annuaire=annuaire, adresse_president=adresse
    )


# --- Envoi ---------------------------------------------------------------------------------


async def _pdf_et_emplacements(
    db: Session,
    *,
    document_id: int,
    principal: Principal,
    drive: DriveClient,
    request: Any,
) -> tuple[bytes, dict[str, EmplacementSignature]]:
    """Exporte le PDF à jour (GEN-05, validé par l'export) et cherche, dans les octets exportés,
    les emplacements des signatures (SIG-03). Un document qui porte encore une balise en clair
    (GEN-21) est refusé par l'export, donc ne part pas chez le signataire."""
    exporte = await export_pdf.exporter_pdf(
        db, document_id=document_id, principal=principal, drive=drive, request=request
    )
    pdf = exporte.contenu
    try:
        trouves = await run_in_threadpool(trouver_emplacements, pdf)
    except EmplacementSignatureError as exc:
        raise conflict(
            str(exc),
            raison=RAISON_EMPLACEMENT_ABSENT,
            document_id=document_id,
            directive=exc.role,
            occurrences=exc.occurrences,
        ) from exc
    except PdfReadError as exc:
        raise conflict(
            "Le PDF exporté de ce document ne se lit pas : les emplacements des signatures n'ont "
            "pas pu y être cherchés. Réexportez-le, ou régénérez le document.",
            raison=RAISON_PDF_ILLISIBLE,
            document_id=document_id,
        ) from exc
    return pdf, trouves


def _ouvrir_dossier(
    db: Session, *, document_id: int, fournisseur: str, empreinte: str, principal: Principal
) -> int:
    """Crée le dossier **ouvert** et le valide, avant l'appel au prestataire : un second envoi
    simultané du même document heurte l'index unique partiel (`409 signature_en_cours`)."""
    dossier = DossierSignature(
        document_id=document_id,
        fournisseur=fournisseur,
        dossier_externe_id=None,
        statut=STATUT_DOSSIER_OUVERT,
        suivi=[],
        jeton_retour_empreinte=empreinte,
        envoye_par=principal.membre_id,
        envoye_le=maintenant(),
    )
    db.add(dossier)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if nom_contrainte(exc) == INDEX_DOSSIER_OUVERT:
            raise documents.refus_signature_en_cours(document_id) from exc
        raise
    return dossier.id


def _enregistrer_envoi(
    db: Session,
    *,
    dossier_id: int,
    document_id: int,
    cree: EtatSignature,
    prevus: list[SignatairePrevu],
    principal: Principal,
    request: Any,
) -> None:
    """Identifiant externe et suivi du dossier, document `brouillon → envoye`, audit, `commit`.
    Le suivi initial est celui que rend le prestataire à la création (`base.DossierSignature`),
    ou la recherche qui a levé le doute sur elle ; seuls les rôles connus y sont écrits.
    Un dossier qui n'est plus ouvert sans identifiant (repris par le balayage) refuse l'écriture,
    et l'appelant annule la demande."""
    cree = suivi.normaliser(cree)
    resultat = db.execute(
        update(DossierSignature)
        .where(
            DossierSignature.id == dossier_id,
            DossierSignature.statut == STATUT_DOSSIER_OUVERT,
            DossierSignature.dossier_externe_id.is_(None),
        )
        .values(
            dossier_externe_id=cree.dossier_id,
            suivi=suivi.suivi_json(cree.signataires),
            expire_le=suivi.echeance(db, cree, depuis=maintenant()),
        )
        .execution_options(synchronize_session=False)
    )
    if resultat.rowcount != 1 or not statuts_document.appliquer(  # type: ignore[attr-defined]
        db,
        document_id=document_id,
        depuis=statuts_document.STATUT_BROUILLON,
        vers=statuts_document.STATUT_ENVOYE,
        voie=statuts_document.VOIE_SIGNATURE,
    ):
        raise conflict(
            "Ce document a changé pendant l'envoi en signature : l'envoi est annulé. Rouvrez-le, "
            "puis renvoyez-le.",
            raison=RAISON_DOCUMENT_NON_SIGNABLE,
            document_id=document_id,
        )
    document = documents.obtenir(db, document_id)
    db.refresh(document)
    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_DOCUMENT_SIGNATURE_ENVOI,
        cible_type=audit.CIBLE_DOCUMENT,
        cible_id=str(document_id),
        details={
            "etude_id": document.etude_id,
            "dossier_id": dossier_id,
            "fournisseur": cree.fournisseur,
            "dossier_externe_id": cree.dossier_id,
            # Rôles seulement : ni nom ni e-mail au journal (MET-18, NFR-05).
            "signataires": [prevu.role for prevu in prevus],
            "statut_avant": statuts_document.STATUT_BROUILLON,
            "statut_apres": statuts_document.STATUT_ENVOYE,
        },
        request=request,
    )
    db.commit()


def _abandonner_dossier(
    db: Session, dossier_id: int, *, dossier_externe_id: str | None = None
) -> None:
    """Compensation : supprime le dossier — ou, si la demande existe encore chez le prestataire
    (`dossier_externe_id`), le clôt `annule` pour en garder la trace. Jamais levant : l'erreur
    d'origine est celle que l'utilisateur doit lire."""
    try:
        db.rollback()
        dossier = db.get(DossierSignature, dossier_id)
        if (
            dossier is None
            or dossier.statut != STATUT_DOSSIER_OUVERT
            or dossier.dossier_externe_id is not None
        ):
            return  # repris ou clos par ailleurs : rien n'est à compenser ici
        if dossier_externe_id is None:
            db.delete(dossier)
        else:
            dossier.dossier_externe_id = dossier_externe_id
            dossier.statut = StatutSignature.ANNULE.value
            dossier.termine_le = maintenant()
            dossier.motif_fin = (
                "Envoi interrompu : la demande n'a pas pu être annulée chez le prestataire de "
                "signature. Vérifiez-la chez lui."
            )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception(
            "compensation d'un envoi en signature en échec", extra={"dossier_id": dossier_id}
        )


async def envoyer(
    db: Session,
    *,
    document_id: int,
    principal: Principal,
    request: Any = None,
    hubspot: HubSpotClient | None = None,
    annuaire: AnnuaireClient | None = None,
    drive: DriveClient | None = None,
) -> Document:
    """Envoie le document en signature (voir l'en-tête du module) et le rend, `envoye`.

    Refus, tous avant l'appel au prestataire : `409 signature_desactivee` ; `404` ;
    `409 document_non_signable` (nature, origine, statut) ; `409 signature_en_cours` ; ceux de
    la resynchronisation (MET-10) ; `409 signataire_manquant` (`details.refus`) ; ceux de l'export
    PDF ; `409 emplacement_signature_absent` ; `502` si un service est indisponible. Refus net
    du prestataire : `409 credits_insuffisants` s'il dit manquer de crédits, sinon `409
    demande_refusee`, son motif dans `details.motif_service`.
    """
    fournisseur = fournisseur_actif()
    document = await run_in_threadpool(document_a_envoyer, db, document_id)
    client_hubspot = hubspot or HubSpotClient()
    client_drive = drive or client_drive_partage()
    adresse_president = await run_in_threadpool(parametres.adresse_signature_president, db)

    # MET-10 au titre de la génération : l'envoi exporte et adresse un document produit sur le
    # JSON d'étude, et se refuse dans les mêmes cas qu'elle. Le président, lu dans l'annuaire,
    # ne dépend pas de la transaction : il est lu pendant ce temps ; la contrepartie, après.
    # Une erreur de la resynchronisation reste la première rendue (`ensemble`).
    _, president = await ensemble(
        synchronisation_action.resynchroniser_avant(
            db,
            etude_id=document.etude_id,
            action=synchronisation_action.ACTION_GENERATION,
            principal=principal,
            hubspot=client_hubspot,
            request=request,
        ),
        _president(annuaire or AnnuaireClient(), adresse_president),
    )
    prevus = [president, await _contrepartie(document, client_hubspot)]
    if (refus := refus_signataires(document_id, prevus)) is not None:
        raise refus
    pdf, emplacements = await _pdf_et_emplacements(
        db, document_id=document_id, principal=principal, drive=client_drive, request=request
    )
    nom_document = document.nom_fichier
    # Contrôles rejoués : l'export a validé la session, un autre envoi a pu s'ouvrir entre-temps.
    await run_in_threadpool(document_a_envoyer, db, document_id)

    jeton = secrets.token_urlsafe(32)
    dossier_id = await run_in_threadpool(
        lambda: _ouvrir_dossier(
            db,
            document_id=document_id,
            fournisseur=fournisseur.nom,
            empreinte=suivi.empreinte(jeton),
            principal=principal,
        )
    )
    demande = DemandeSignature(
        document_id=str(document_id),
        nom_document=nom_document,
        contenu=io.BytesIO(pdf),
        signataires=[
            SignataireSignature(
                nom_complet=prevu.nom_complet or prevu.email or "",
                email=prevu.email or "",
                role=prevu.role,
                ordre=prevu.ordre,
                emplacements=(emplacements[directive],),
                prenom=prevu.prenom,
                nom=prevu.nom,
            )
            for prevu, directive in zip(prevus, ROLES_SIGNATURE, strict=True)
        ],
        url_retour=suivi.url_retour(jeton),
        reference=str(dossier_id),
    )
    try:
        cree = await fournisseur.envoyer(demande)
    except Exception as exc:
        # Une annulation de la tâche (`BaseException`) n'est pas interceptée : le dossier reste
        # ouvert sans identifiant, et le balayage lèvera le doute (`suivi.reprendre_envoi`).
        cree = await _apres_echec_envoi(db, fournisseur, dossier_id, document_id, exc)

    try:
        await run_in_threadpool(
            lambda: _enregistrer_envoi(
                db,
                dossier_id=dossier_id,
                document_id=document_id,
                cree=cree,
                prevus=prevus,
                principal=principal,
                request=request,
            )
        )
    except BaseException:
        await run_in_threadpool(db.rollback)
        annulee = await _annuler_sans_lever(fournisseur, cree.dossier_id, dossier_id)
        await run_in_threadpool(
            lambda: _abandonner_dossier(
                db, dossier_id, dossier_externe_id=None if annulee else cree.dossier_id
            )
        )
        raise
    logger.info(
        "document envoyé en signature",
        extra={"document_id": document_id, "dossier_id": dossier_id},
    )
    notifications_slack.signaler(dossier_id, StatutSignature.ENVOYE)
    return await run_in_threadpool(documents.obtenir, db, document_id)


def _issue_incertaine(exc: Exception) -> bool:
    """La demande a-t-elle pu être créée malgré l'échec ? Oui, sauf refus net du prestataire
    (`4xx`) ou refus avant tout appel (configuration, demande invalide)."""
    if not isinstance(exc, IntegrationError):
        return True
    return exc.code not in _CODES_SANS_APPEL and exc.issue_incertaine


async def _apres_echec_envoi(
    db: Session,
    fournisseur: FournisseurSignature,
    dossier_id: int,
    document_id: int,
    exc: Exception,
) -> EtatSignature:
    """L'envoi a échoué. Issue certaine : le dossier est supprimé et l'erreur rendue (refus net
    du prestataire : `409`, son motif dans les détails et au journal des erreurs). Issue
    incertaine (délai, réseau, `5xx`) : la demande est cherchée par sa référence — trouvée,
    elle est rendue et l'envoi se termine ; absente, comme une issue certaine ; recherche en
    échec, le dossier reste ouvert sans identifiant, à reprendre par le balayage, et un `502`
    le dit."""
    if _issue_incertaine(exc):
        try:
            trouve = await fournisseur.retrouver(str(dossier_id))
        except Exception as recherche:
            logger.warning(
                "envoi en signature incertain : demande non vérifiée, le balayage reprendra",
                extra={
                    "service": SERVICE_SIGNATURE,
                    **suivi.contexte_echec(recherche),
                    "dossier_id": dossier_id,
                },
            )
            raise deja_journalisee(
                external_service_unavailable(
                    "Le prestataire de signature n'a pas confirmé l'envoi, et il n'a pas pu être "
                    "vérifié. Ne renvoyez pas le document : ETIC Docs vérifiera de lui-même, à "
                    "sa prochaine vérification automatique, si la demande est partie. Dans dix "
                    "minutes, vous pourrez aussi annuler cet envoi, si la vérification aboutit.",
                    service=SERVICE_SIGNATURE,
                    document_id=document_id,
                )
            ) from exc
        if trouve is not None:
            logger.info(
                "envoi en signature incertain : demande retrouvée", extra={"dossier_id": dossier_id}
            )
            return trouve
    await run_in_threadpool(_abandonner_dossier, db, dossier_id)
    if isinstance(exc, IntegrationError) and exc.code in (
        RAISON_CREDITS_INSUFFISANTS,
        RAISON_DEMANDE_REFUSEE,
    ):
        if exc.code == RAISON_CREDITS_INSUFFISANTS:
            notifications_slack.alerter_credits_signature()
        raise _refus_prestataire(exc, exc.message, exc.code, document_id) from exc
    raise exc


def _refus_prestataire(
    exc: IntegrationError, message: str, raison: str, document_id: int
) -> AppError:
    """`409` d'un refus net du prestataire, son statut et son motif en détails. Inscrit au
    journal des erreurs, que le `409` n'atteint pas : un refus se diagnostique sur ce que le
    prestataire a écrit."""
    logger.warning(
        "action de signature refusée par le prestataire",
        extra={**exc.contexte_journal, "raison": raison, "document_id": document_id},
    )
    return conflict(
        message,
        raison=raison,
        document_id=document_id,
        statut_service=exc.status,
        motif_service=exc.motif,
        **exc.precisions_service,
    )


async def _annuler_sans_lever(
    fournisseur: FournisseurSignature, dossier_externe_id: str, dossier_id: int
) -> bool:
    try:
        await fournisseur.annuler(dossier_externe_id, motif="envoi interrompu")
    except Exception:
        logger.exception(
            "demande de signature non annulée après un envoi interrompu",
            extra={"dossier_id": dossier_id},
        )
        return False
    return True


# --- Annulation et relance -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Ouvert:
    dossier_id: int
    #: `None` : envoi interrompu (`DossierSignature.envoi_interrompu`), seul cas rendu sans lui.
    dossier_externe_id: str | None
    fournisseur: str


def _dossier_ouvert_du_document(db: Session, document_id: int) -> _Ouvert:
    """Le dossier ouvert du document ; `404` ou `409` sinon — dont un envoi encore en train de
    partir (sans identifiant externe, en deçà de `DELAI_REPRISE_ENVOI`)."""
    documents.obtenir(db, document_id)
    dossier = db.scalar(
        select(DossierSignature).where(
            DossierSignature.document_id == document_id,
            DossierSignature.statut == STATUT_DOSSIER_OUVERT,
        )
    )
    if dossier is None:
        raise conflict(
            "Ce document n'a pas d'envoi en signature en cours.",
            raison=RAISON_AUCUN_ENVOI,
            document_id=document_id,
        )
    if not dossier.dossier_externe_id and not dossier.envoi_interrompu:
        raise conflict(
            "L'envoi de ce document est en train de partir chez le prestataire : réessayez dans "
            "quelques instants.",
            raison=RAISON_AUCUN_ENVOI,
            document_id=document_id,
        )
    return _Ouvert(dossier.id, dossier.dossier_externe_id, dossier.fournisseur)


def _refus_clos_par_ailleurs(document_id: int) -> AppError:
    return conflict(
        "Cet envoi vient d'être clos par ailleurs : rouvrez le document.",
        raison=RAISON_SIGNATURE_TERMINEE,
        document_id=document_id,
    )


async def _signature_terminee(
    db: Session,
    ouvert: _Ouvert,
    fournisseur: FournisseurSignature,
    document_id: int,
    exc: IntegrationError,
) -> AppError:
    """Le prestataire refuse l'action, sans doute parce que le dossier est terminé : son état est
    relu et son issue appliquée. Toujours en cours, le refus a une autre cause : son motif."""
    statut = await suivi.appliquer_statut(db, ouvert.dossier_id, fournisseur=fournisseur)
    if statut is not None and not statut.est_terminal:
        return _refus_prestataire(
            exc,
            f"Le prestataire de signature a refusé l'action (HTTP {exc.status}){exc.cause}. "
            "La demande est toujours en cours.",
            RAISON_DEMANDE_REFUSEE,
            document_id,
        )
    return conflict(
        "Cet envoi n'est plus en cours chez le prestataire de signature : son issue vient d'être "
        "relue. Rouvrez le document.",
        raison=RAISON_SIGNATURE_TERMINEE,
        document_id=document_id,
    )


async def annuler(
    db: Session, *, document_id: int, principal: Principal, request: Any = None
) -> Document:
    """Annule l'envoi en cours (SIG-08) : la demande est abandonnée chez le prestataire, le
    dossier clos `annule`, le document revient en `brouillon`, et l'annulation est journalisée.

    Deux cas sans demande à abandonner, pour qu'aucun document ne reste bloqué : un dossier d'un
    **autre** fournisseur que celui configuré est clos localement, sans appel
    (`MOTIF_FOURNISSEUR_CHANGE`) ; un **envoi interrompu** est d'abord recherché chez le
    prestataire (`suivi.reprendre_envoi`) — absent, il est clos ; trouvé, il est annulé."""
    fournisseur = fournisseur_actif()
    ouvert = await run_in_threadpool(_dossier_ouvert_du_document, db, document_id)
    if ouvert.fournisseur != fournisseur.nom:
        clos = await run_in_threadpool(
            lambda: suivi.clore_sans_appel(
                db,
                ouvert.dossier_id,
                fournisseur=ouvert.fournisseur,
                motif=suivi.MOTIF_FOURNISSEUR_CHANGE,
                principal=principal,
                request=request,
            )
        )
        if not clos:
            raise _refus_clos_par_ailleurs(document_id)
        return await run_in_threadpool(documents.obtenir, db, document_id)
    dossier_externe_id = ouvert.dossier_externe_id
    if dossier_externe_id is None:
        # Retrouvée, la demande est annulée aussitôt : son envoi n'est pas notifié (INT-12).
        trouve = await suivi.reprendre_envoi(
            db,
            ouvert.dossier_id,
            fournisseur=fournisseur,
            principal=principal,
            request=request,
            signaler_envoi=False,
        )
        if trouve is None:
            return await run_in_threadpool(documents.obtenir, db, document_id)
        dossier_externe_id = trouve.dossier_id
    try:
        etat = await fournisseur.annuler(dossier_externe_id, motif=suivi.MOTIF_ANNULE_ETIC)
    except IntegrationError as exc:
        if exc.code == _CODE_STATUT_INCOMPATIBLE:
            raise await _signature_terminee(db, ouvert, fournisseur, document_id, exc) from exc
        raise
    etat = suivi.normaliser(etat)
    clos = await run_in_threadpool(
        lambda: suivi.clore(
            db,
            ouvert.dossier_id,
            replace(etat, statut=StatutSignature.ANNULE),
            motif=suivi.MOTIF_ANNULE_ETIC,
            principal=principal,
            request=request,
        )
    )
    if not clos:
        raise _refus_clos_par_ailleurs(document_id)
    return await run_in_threadpool(documents.obtenir, db, document_id)


async def relancer(
    db: Session, *, document_id: int, principal: Principal, request: Any = None
) -> Document:
    """Relance les signataires d'un envoi en cours (SIG-08) : nouvelle notification, validité
    prolongée chez le prestataire ; journalisé. `409` pour un dossier d'un autre fournisseur que
    celui configuré, ou dont l'envoi a été interrompu : rien à relancer, il s'annule."""
    fournisseur = fournisseur_actif()
    ouvert = await run_in_threadpool(_dossier_ouvert_du_document, db, document_id)
    if ouvert.fournisseur != fournisseur.nom:
        raise conflict(
            "Cet envoi a été fait chez un autre prestataire de signature que celui configuré "
            "aujourd'hui : il ne peut plus être relancé. Annulez-le, puis renvoyez le document.",
            raison=RAISON_FOURNISSEUR_CHANGE,
            document_id=document_id,
        )
    if ouvert.dossier_externe_id is None:
        raise conflict(
            "L'envoi de ce document a été interrompu avant d'être confirmé par le prestataire : "
            "il ne peut pas être relancé. Annulez-le, puis renvoyez le document.",
            raison=RAISON_AUCUN_ENVOI,
            document_id=document_id,
        )
    try:
        etat = await fournisseur.relancer(ouvert.dossier_externe_id)
    except IntegrationError as exc:
        if exc.code == _CODE_STATUT_INCOMPATIBLE:
            raise await _signature_terminee(db, ouvert, fournisseur, document_id, exc) from exc
        raise
    expire_le = etat.expire_le

    def journaliser() -> Document:
        # La nouvelle échéance, et un nouveau rappel avant elle (INT-12).
        db.execute(
            update(DossierSignature)
            .where(DossierSignature.id == ouvert.dossier_id)
            .values(
                expire_le=suivi.echeance(db, etat, depuis=maintenant()),
                rappel_expiration_le=None,
            )
            .execution_options(synchronize_session=False)
        )
        document = documents.obtenir(db, document_id)
        audit.enregistrer_membre(
            db,
            principal,
            action=audit.ACTION_DOCUMENT_SIGNATURE_RELANCE,
            cible_type=audit.CIBLE_DOCUMENT,
            cible_id=str(document_id),
            details={
                "etude_id": document.etude_id,
                "dossier_id": ouvert.dossier_id,
                "fournisseur": etat.fournisseur,
                **({} if expire_le is None else {"expire_le": en_utc(expire_le).isoformat()}),
            },
            request=request,
        )
        db.commit()
        return document

    return await run_in_threadpool(journaliser)

"""Envoi en signature électronique — service, routes, rappel et balayage (cahier §6.4, SIG-01 à
SIG-10).

Le prestataire est le double factice (`integrations/signature/factice.py`), celui que la fabrique
câble en développement ; `respx` simule HubSpot et l'annuaire ETIC Members, et bloque tout le
reste. Deux étapes sont remplacées, chacune testée ailleurs : la resynchronisation de MET-10
(`test_synchronisation_action.py`) et l'export PDF de GEN-05 (`test_generation.py`) — l'export
d'ici pose un identifiant de PDF, et le Drive simulé sert un vrai PDF, porteur des directives
d'emplacement, que `emplacements.trouver_emplacements` lit pour de bon.
"""

from __future__ import annotations

import asyncio
import io
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.horloge import en_utc, maintenant
from app.integrations import signature as integration_signature
from app.integrations.base import IntegrationError
from app.integrations.drive import FichierDrive, lien_fichier
from app.integrations.hubspot import CorrespondanceHubSpot, installer_correspondance
from app.integrations.signature.base import (
    DossierSignature as EtatSignature,
)
from app.integrations.signature.base import (
    StatutSignataire,
    StatutSignature,
    SuiviSignataire,
)
from app.integrations.signature.factice import FournisseurSignatureFactice
from app.main import create_app
from app.models import Document, DossierSignature, Parametre
from app.services import audit, notifications_slack, parametres, synchronisation_action
from app.services.generation import export_pdf
from app.services.signature import envoi, suivi
from tests.aides import erreur, evenements_audit
from tests.test_signature_emplacements import PRESIDENT, RECIPIENT, _pdf, _texte

CARTE = "/api/v1/carte/documents/signature"
INTERVENANT = "C-INTERVENANT"
SIGNATAIRE = "C-SIGNATAIRE"

#: Valeurs reconnaissables, cherchées ensuite dans la base et le journal (MET-18).
PRESIDENT_ANNUAIRE: dict[str, Any] = {
    "id": "6f1c5b0e-0000-4000-8000-0000000000a1",
    "first_name": "Prisca",
    "last_name": "Temoinpresidente",
    "display_name": "Prisca Temoinpresidente",
    "gender": "female",
    "position": {"code": "pre", "name": "Présidente", "category": "board"},
    "email": "prisca.presidente@temoin.test",
    "phone": "+33 6 00 00 00 01",
}
#: Le président reçoit la demande à la sous-adresse `+signature` de son adresse (§15.35).
EMAIL_SIGNATURE_PRESIDENT = "prisca.presidente+signature@temoin.test"
CONTACTS: tuple[tuple[str, tuple[str, ...], dict[str, Any]], ...] = (
    (
        SIGNATAIRE,
        ("Signataire",),
        {"firstname": "Paul", "lastname": "Temoinsignataire", "email": "paul@client.test"},
    ),
    (
        INTERVENANT,
        ("Intervenant.e",),
        {
            "firstname": "Jeanne",
            "lastname": "Temoinintervenante",
            "email": "jeanne@etic.test",
            "type_de_contact": "intervenant valide",
        },
    ),
)
#: Le PDF exporté : les deux directives d'emplacement, en texte blanc (SIG-03).
PDF_SIGNABLE = _pdf(_texte(100, 200, PRESIDENT) + _texte(350, 200, RECIPIENT))


class FauxDrive:
    """Ce que l'envoi et le retour demandent au Drive : le PDF exporté (`pdf`, rendu par
    l'export), le dossier du document, y déposer le signé et le certificat, jeter ce qui ne
    sert plus."""

    def __init__(self) -> None:
        self.pdf = PDF_SIGNABLE
        self.deposes: list[tuple[str, str, bytes]] = []
        self.jetes: list[str] = []
        self.panne_depot = False

    async def fichier(self, file_id: str) -> FichierDrive:
        return FichierDrive(
            id=file_id, nom="doc", mime_type="application/pdf", parents=("DOSSIER-DOC",)
        )

    async def dossier_etude(self, numero: str, type_contrat: str) -> str:
        return "DOSSIER-ETUDE"

    async def televerser(self, *, dossier_id: str, nom: str, flux: Any, mime_type: str) -> Any:
        if self.panne_depot:
            raise IntegrationError("drive", "http_500", "panne", 500)
        self.deposes.append((dossier_id, nom, flux.read()))
        return FichierDrive(id=f"DEPOT-{len(self.deposes)}", nom=nom, mime_type=mime_type)

    async def supprimer(self, file_id: str) -> bool:
        self.jetes.append(file_id)
        return True


@pytest.fixture
def drive(monkeypatch: pytest.MonkeyPatch) -> FauxDrive:
    faux = FauxDrive()
    monkeypatch.setattr(envoi, "client_drive_partage", lambda: faux)
    monkeypatch.setattr(suivi, "client_drive_partage", lambda: faux)
    return faux


@pytest.fixture
def resynchronisations(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """MET-10 : la resynchronisation est appelée, avant toute écriture (testée ailleurs)."""
    appels: list[int] = []

    async def resynchroniser(db: Session, *, etude_id: int, **_: Any) -> None:
        appels.append(etude_id)

    monkeypatch.setattr(synchronisation_action, "resynchroniser_avant", resynchroniser)
    return appels


@pytest.fixture
def exports(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """GEN-05 : l'export pose le PDF du document et valide la session, comme le vrai, et rend
    les octets du PDF que le Drive simulé sert."""
    appels: list[int] = []

    async def exporter(
        db: Session, *, document_id: int, drive: FauxDrive, **_: Any
    ) -> export_pdf.PdfExporte:
        appels.append(document_id)

        def ecrire() -> Document:
            document = db.get(Document, document_id)
            assert document is not None
            document.pdf_drive_file_id = f"PDF-{document_id}"
            db.commit()
            return document

        return export_pdf.PdfExporte(await run_in_threadpool(ecrire), drive.pdf)

    monkeypatch.setattr(export_pdf, "exporter_pdf", exporter)
    return appels


@pytest.fixture
def sources(contacts_hubspot, officiers_annuaire):
    """HubSpot et l'annuaire répondent : président en poste, un contact « Signataire »."""

    def _installer(*, president: dict[str, Any] | None = PRESIDENT_ANNUAIRE, contacts=CONTACTS):
        contacts_hubspot(contacts)
        officiers_annuaire(president=president)

    _installer()
    return _installer


@pytest.fixture
def pret(drive, resynchronisations, exports, sources) -> FauxDrive:
    return drive


@pytest.fixture
def document_genere(db: Session, make_document, make_etude, type_reference):
    """Un document généré, en brouillon, d'un type de référence."""

    def _make(code: str = "CE", **champs: Any) -> Document:
        document = make_document(
            etude=champs.pop("etude", None) or make_etude(),
            type_document=type_reference(code),
            **champs,
        )
        document.origine = "genere"
        db.commit()
        return document

    return _make


def _dossiers(db: Session, document: Document) -> list[DossierSignature]:
    db.expire_all()
    return list(
        db.scalars(
            select(DossierSignature)
            .where(DossierSignature.document_id == document.id)
            .order_by(DossierSignature.id)
        )
    )


def _envoyer(client, entetes, document: Document):
    return client.post(f"/api/v1/documents/{document.id}/signature", headers=entetes)


# --- Envoi ---------------------------------------------------------------------------------


def test_sig04_envoi_complet_depuis_l_admin(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature, resynchronisations
) -> None:
    document = document_genere("CE")

    reponse = _envoyer(client, entetes_manage, document)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["statut"] == "envoye"
    assert corps["transitions_possibles"] == []
    signature = corps["signature"]
    assert signature["statut"] == "envoye"
    assert signature["actions"] == ["relancer", "annuler"]
    assert [(s["ordre"], s["role"], s["statut"]) for s in signature["signataires"]] == [
        (1, "president", "envoye"),
        (2, "signataire", "en_attente"),
    ]
    assert resynchronisations == [document.etude_id]

    (dossier,) = _dossiers(db, document)
    assert dossier.statut == "envoye"
    assert dossier.dossier_externe_id
    assert dossier.envoye_par == "membre-gestionnaire"
    # SIG-02 : le président d'abord, puis le contact « Signataire », chacun sur sa directive.
    etat = fournisseur_signature._dossiers[dossier.dossier_externe_id]
    assert [(s.ordre, s.role, s.email) for s in etat.signataires] == [
        (1, "president", EMAIL_SIGNATURE_PRESIDENT),
        (2, "signataire", "paul@client.test"),
    ]
    assert [s.emplacements[0].page for s in etat.signataires] == [1, 1]
    assert [s.emplacements[0].x for s in etat.signataires] == [100, 350]
    assert etat.url_retour.startswith(f"{get_settings().ADMIN_BASE_URL}/api/v1/signature/retour/")
    assert etat.contenu == PDF_SIGNABLE
    (evenement,) = evenements_audit(db, action=audit.ACTION_DOCUMENT_SIGNATURE_ENVOI)
    assert evenement.details["signataires"] == ["president", "signataire"]


def test_sig02_un_rm_part_a_son_intervenant(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature
) -> None:
    document = document_genere("RM", hubspot_contact_id=INTERVENANT)

    reponse = _envoyer(client, entetes_manage, document)

    assert reponse.status_code == 200, reponse.text
    (dossier,) = _dossiers(db, document)
    etat = fournisseur_signature._dossiers[dossier.dossier_externe_id]
    assert [(s.role, s.email) for s in etat.signataires] == [
        ("president", EMAIL_SIGNATURE_PRESIDENT),
        ("intervenant", "jeanne@etic.test"),
    ]


def _intervenant(type_de_contact: str | None) -> tuple[tuple[str, tuple[str, ...], dict], ...]:
    """Les contacts de `CONTACTS`, l'intervenant portant ce type de contact (absent si `None`)."""
    signataire, (identifiant, libelles, proprietes) = CONTACTS
    proprietes = {cle: valeur for cle, valeur in proprietes.items() if cle != "type_de_contact"}
    if type_de_contact is not None:
        proprietes["type_de_contact"] = type_de_contact
    return signataire, (identifiant, libelles, proprietes)


#: La règle tient au code (tout document de mission) ; le message, au seul type de contact. Les
#: trois types sur `RM`, puis les deux autres codes sur un seul type.
@pytest.mark.parametrize(
    ("code", "type_de_contact", "lu"),
    [
        ("RM", "intervenant invalide", " (type de contact : « intervenant invalide »)"),
        ("RM", "intervenant alumni", " (type de contact : « intervenant alumni »)"),
        ("RM", None, ""),
        ("RMAV", "intervenant invalide", " (type de contact : « intervenant invalide »)"),
        ("RMRU", "intervenant invalide", " (type de contact : « intervenant invalide »)"),
    ],
)
def test_sig02_un_intervenant_non_valide_ne_signe_pas_de_document_de_mission(
    client, entetes_manage, db, pret, sources, document_genere, code, type_de_contact, lu
) -> None:
    sources(contacts=_intervenant(type_de_contact))
    document = document_genere(code, hubspot_contact_id=INTERVENANT)

    reponse = _envoyer(client, entetes_manage, document)

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["raison"] == "signataire_manquant"
    assert corps["message"] == (
        f"Jeanne Temoinintervenante n'est pas « intervenant valide » dans HubSpot{lu} : il doit "
        "l'être pour signer un document de mission. Mettez à jour son type de contact une fois "
        "son dossier validé, puis renvoyez."
    )
    assert _dossiers(db, document) == []


def test_sig02_la_valeur_intervenant_valide_suit_la_correspondance(
    client, entetes_manage, db, pret, sources, document_genere
) -> None:
    """Sur un portail qui nomme autrement la valeur, c'est la sienne qui fait l'intervenant
    valide ; la valeur d'ETIC, remplacée, n'y vaut plus rien."""
    installer_correspondance(
        CorrespondanceHubSpot(valeurs_type_contact={"intervenant valide": "Validé"})
    )
    sources(contacts=_intervenant("intervenant valide"))
    refuse = document_genere("RM", hubspot_contact_id=INTERVENANT)

    reponse = _envoyer(client, entetes_manage, refuse)

    assert reponse.status_code == 409, reponse.text
    assert "n'est pas « Validé » dans HubSpot" in erreur(reponse)["message"]

    sources(contacts=_intervenant("Validé"))
    accepte = document_genere("RM", hubspot_contact_id=INTERVENANT)
    assert _envoyer(client, entetes_manage, accepte).status_code == 200


def test_sig02_l_apercu_dit_l_intervenant_non_valide(
    client, entetes_manage, pret, sources, document_genere
) -> None:
    sources(contacts=_intervenant("intervenant invalide"))
    document = document_genere("RM", hubspot_contact_id=INTERVENANT)

    reponse = client.get(
        f"/api/v1/documents/{document.id}/signature/apercu", headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    assert "n'est pas « intervenant valide »" in reponse.text


def test_sig02_un_rm_sans_intervenant_designe(
    client, entetes_manage, db, pret, document_genere
) -> None:
    """Pas d'intervenant désigné : un refus qui le dit, distinct du contact supprimé."""
    document = document_genere("RM")

    reponse = _envoyer(client, entetes_manage, document)

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["raison"] == "signataire_manquant"
    assert corps["message"].startswith("Aucun intervenant désigné pour ce document")
    assert _dossiers(db, document) == []


@pytest.mark.parametrize("code", ["PC", None])
def test_sig01_la_pc_et_un_type_libre_ne_s_envoient_pas(
    client, entetes_manage, db, pret, make_document, make_type_document, type_reference, code
) -> None:
    type_document = make_type_document() if code is None else type_reference(code)
    document = make_document(type_document=type_document)
    document.origine = "genere"
    db.commit()

    reponse = _envoyer(client, entetes_manage, document)

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == "document_non_signable"
    assert _dossiers(db, document) == []
    listee = client.get(
        "/api/v1/documents", params={"etude": document.etude_id}, headers=entetes_manage
    ).json()["items"][0]
    assert listee["signature"] is None


@pytest.mark.parametrize(("origine", "statut"), [("importe", "brouillon"), ("genere", "envoye")])
def test_sig01_seul_un_brouillon_genere_s_envoie(
    client, entetes_manage, db, pret, document_genere, origine, statut
) -> None:
    document = document_genere("CE", statut=statut)
    document.origine = origine
    db.commit()

    reponse = _envoyer(client, entetes_manage, document)

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == "document_non_signable"


@pytest.mark.parametrize(
    ("contacts", "attendu"),
    [
        ((), "Aucun contact associé à la transaction ne porte le libellé « Signataire »"),
        (
            (CONTACTS[0], ("C-AUTRE", ("Signataire",), {"email": "autre@client.test"})),
            "Plusieurs contacts associés à la transaction portent le libellé « Signataire »",
        ),
        (
            (("C-SANS", ("Signataire",), {"firstname": "Sans", "lastname": "Email"}),),
            "Le contact « Signataire » n'a pas d'adresse e-mail dans HubSpot",
        ),
    ],
)
def test_sig02_contact_signataire_absent_en_double_ou_sans_email(
    client, entetes_manage, db, pret, sources, document_genere, contacts, attendu
) -> None:
    sources(contacts=contacts)
    document = document_genere("CE")

    reponse = _envoyer(client, entetes_manage, document)

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["raison"] == "signataire_manquant"
    assert corps["message"].startswith(attendu)
    assert _dossiers(db, document) == []
    db.refresh(document)
    assert document.statut == "brouillon"


_AUTRE_SIGNATAIRE = ("C-AUTRE", ("Signataire",), {"email": "autre@client.test"})


def _avec_signataire_retenu(db: Session, document: Document, contact_id: str) -> Document:
    document.signataire_contact_id = contact_id
    db.commit()
    return document


def test_sig02_plusieurs_signataires_l_envoi_va_au_contact_retenu_a_la_generation(
    client, entetes_manage, db, pret, sources, document_genere, fournisseur_signature
) -> None:
    sources(contacts=(*CONTACTS, _AUTRE_SIGNATAIRE))
    document = _avec_signataire_retenu(db, document_genere("CE"), "C-AUTRE")

    reponse = _envoyer(client, entetes_manage, document)

    assert reponse.status_code == 200, reponse.text
    (dossier,) = _dossiers(db, document)
    etat = fournisseur_signature._dossiers[dossier.dossier_externe_id]
    assert [(s.role, s.email) for s in etat.signataires] == [
        ("president", EMAIL_SIGNATURE_PRESIDENT),
        ("signataire", "autre@client.test"),
    ]


def test_sig02_plusieurs_signataires_sans_choix_retenu_fait_regenerer(
    client, entetes_manage, db, pret, sources, document_genere
) -> None:
    sources(contacts=(*CONTACTS, _AUTRE_SIGNATAIRE))
    document = document_genere("CE")

    reponse = _envoyer(client, entetes_manage, document)

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["message"].endswith(
        "régénérez le document pour choisir celui qui signe."
    )


def test_sig02_le_signataire_retenu_n_a_plus_le_libelle(
    client, entetes_manage, db, pret, sources, document_genere
) -> None:
    document = _avec_signataire_retenu(db, document_genere("CE"), "C-AUTRE")

    reponse = _envoyer(client, entetes_manage, document)

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["raison"] == "signataire_manquant"
    assert corps["message"] == (
        "Le signataire choisi à la génération ne porte plus le libellé « Signataire » sur la "
        "transaction : régénérez le document."
    )


def test_sig02_president_vacant(client, entetes_manage, db, pret, sources, document_genere):
    sources(president=None)
    document = document_genere("CE")

    reponse = _envoyer(client, entetes_manage, document)

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["raison"] == "signataire_manquant"
    assert corps["details"]["refus"][0]["role"] == "president"
    assert "président n'est pas pourvu" in corps["message"]


def test_sig02_annuaire_indisponible(
    client, entetes_manage, db, pret, officiers_annuaire, document_genere
) -> None:
    officiers_annuaire(statut_http=503)

    reponse = _envoyer(client, entetes_manage, document_genere("CE"))

    assert reponse.status_code == 502, reponse.text
    assert erreur(reponse)["details"]["service"] == "annuaire"


ADRESSE_SIGNATURE = "signature@etic.test"


def _regler_adresse_president(db: Session, *, active: bool, email: str | None) -> None:
    db.add(
        Parametre(
            cle=parametres.CLE_SIGNATURE_ADRESSE_PRESIDENT,
            valeur={"active": active, "email": email},
        )
    )
    db.commit()


def test_sig02_l_adresse_de_signature_fixe_remplace_celle_du_president(
    client, entetes_manage, db, pret, sources, document_genere, fournisseur_signature
) -> None:
    """Cochée, l'adresse fixe reçoit telle quelle (sans `+signature`) la demande du président,
    qui signe sous son nom — même sans adresse dans l'annuaire ; l'aperçu le montre."""
    _regler_adresse_president(db, active=True, email=ADRESSE_SIGNATURE)
    sources(president={**PRESIDENT_ANNUAIRE, "email": None})
    document = document_genere("CE")

    apercu = client.get(f"/api/v1/documents/{document.id}/signature/apercu", headers=entetes_manage)
    assert apercu.status_code == 200, apercu.text
    president = apercu.json()["signataires"][0]
    assert (president["nom"], president["email"]) == (
        "Prisca Temoinpresidente",
        ADRESSE_SIGNATURE,
    )

    reponse = _envoyer(client, entetes_manage, document)

    assert reponse.status_code == 200, reponse.text
    (dossier,) = _dossiers(db, document)
    etat = fournisseur_signature._dossiers[dossier.dossier_externe_id]
    assert [(s.role, s.email, s.nom) for s in etat.signataires] == [
        ("president", ADRESSE_SIGNATURE, "Temoinpresidente"),
        ("signataire", "paul@client.test", "Temoinsignataire"),
    ]


def test_sig02_decochee_l_adresse_fixe_est_ignoree(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature
) -> None:
    _regler_adresse_president(db, active=False, email=ADRESSE_SIGNATURE)
    document = document_genere("CE")

    reponse = _envoyer(client, entetes_manage, document)

    assert reponse.status_code == 200, reponse.text
    (dossier,) = _dossiers(db, document)
    etat = fournisseur_signature._dossiers[dossier.dossier_externe_id]
    assert etat.signataires[0].email == EMAIL_SIGNATURE_PRESIDENT


@pytest.mark.parametrize(
    ("adresse", "attendue"),
    [
        ("prenom.nom@etic-insa.com", "prenom.nom+signature@etic-insa.com"),
        ("prenom.nom+signature@etic-insa.com", "prenom.nom+signature@etic-insa.com"),
        ("Prenom.Nom+Signature@etic-insa.com", "Prenom.Nom+Signature@etic-insa.com"),
        ("signature+dsi@etic-insa.com", "signature+dsi+signature@etic-insa.com"),
    ],
)
def test_sig02_la_demande_du_president_part_a_sa_sous_adresse_signature(
    adresse: str, attendue: str
) -> None:
    assert envoi.adresse_de_signature(adresse) == attendue


def test_sig03_directive_absente(client, entetes_manage, db, pret, document_genere) -> None:
    pret.pdf = _pdf(_texte(100, 200, PRESIDENT))
    document = document_genere("CE")

    reponse = _envoyer(client, entetes_manage, document)

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["raison"] == "emplacement_signature_absent"
    assert corps["details"]["directive"] == "recipient"
    assert _dossiers(db, document) == []


def test_sig10_un_seul_envoi_ouvert(client, entetes_manage, db, pret, document_genere) -> None:
    document = document_genere("CE")
    assert _envoyer(client, entetes_manage, document).status_code == 200

    reponse = _envoyer(client, entetes_manage, document)

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == "signature_en_cours"
    assert len(_dossiers(db, document)) == 1


def test_sig04_signature_desactivee(
    client, entetes_manage, db, pret, document_genere, monkeypatch
) -> None:
    monkeypatch.setenv("SIGNATURE_FOURNISSEUR", "aucun")
    get_settings.cache_clear()
    document = document_genere("CE")

    reponse = _envoyer(client, entetes_manage, document)

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == "signature_desactivee"
    listee = client.get(
        "/api/v1/documents", params={"etude": document.etude_id}, headers=entetes_manage
    ).json()["items"][0]
    assert listee["signature"]["actions"] == []


def test_sig04_un_echec_du_prestataire_ne_laisse_rien(
    client, entetes_manage, db, pret, document_genere, monkeypatch, fournisseur_signature
) -> None:
    async def panne(demande: Any) -> Any:
        raise IntegrationError("signature", "http_500", "panne", 500)

    monkeypatch.setattr(fournisseur_signature, "envoyer", panne)
    document = document_genere("CE")

    reponse = _envoyer(client, entetes_manage, document)

    assert reponse.status_code == 502, reponse.text
    assert _dossiers(db, document) == []
    db.refresh(document)
    assert document.statut == "brouillon"


def test_sig04_credits_insuffisants(
    client, entetes_manage, db, pret, document_genere, monkeypatch, fournisseur_signature
) -> None:
    async def sans_credit(demande: Any) -> Any:
        raise IntegrationError("signature", "credits_insuffisants", "Crédits insuffisants.", 412)

    monkeypatch.setattr(fournisseur_signature, "envoyer", sans_credit)

    alertes: list[str] = []
    monkeypatch.setattr(
        notifications_slack, "alerter_credits_signature", lambda: alertes.append("credits")
    )

    reponse = _envoyer(client, entetes_manage, document_genere("CE"))

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == "credits_insuffisants"
    assert alertes == ["credits"]  # INT-13


def test_sig04_refus_du_prestataire_avec_son_motif(
    client, entetes_manage, db, pret, document_genere, monkeypatch, fournisseur_signature
) -> None:
    """Un refus net autre que les crédits : `409 demande_refusee`, le motif du prestataire
    dans les détails, aucune alerte de crédits, rien de créé."""

    async def refus(demande: Any) -> Any:
        raise IntegrationError(
            "signature",
            "demande_refusee",
            "LiveConsent a refusé la demande de signature (HTTP 412) : « Invalid email ».",
            412,
            motif="Invalid email",
        )

    monkeypatch.setattr(fournisseur_signature, "envoyer", refus)
    alertes: list[str] = []
    monkeypatch.setattr(
        notifications_slack, "alerter_credits_signature", lambda: alertes.append("credits")
    )
    document = document_genere("CE")

    reponse = _envoyer(client, entetes_manage, document)

    assert reponse.status_code == 409, reponse.text
    details = erreur(reponse)["details"]
    assert details["raison"] == "demande_refusee"
    assert details["motif_service"] == "Invalid email"
    assert details["statut_service"] == 412
    assert "Invalid email" in erreur(reponse)["message"]
    assert alertes == []
    assert _dossiers(db, document) == []


def test_nfr06_un_echec_apres_l_appel_annule_la_demande(
    client, entetes_manage, db, pret, document_genere, monkeypatch, fournisseur_signature
) -> None:
    """Compensation : l'écriture qui suit la création échoue — la demande est annulée chez le
    prestataire, le dossier supprimé, le document reste en brouillon, rien n'est journalisé."""

    def panne(*_: Any, **__: Any) -> None:
        raise RuntimeError("commit refusé")

    monkeypatch.setattr(envoi, "_enregistrer_envoi", panne)
    document = document_genere("CE")

    with pytest.raises(RuntimeError):
        _envoyer(client, entetes_manage, document)

    assert _dossiers(db, document) == []
    (etat,) = fournisseur_signature._dossiers.values()
    assert etat.statut is StatutSignature.ANNULE
    db.refresh(document)
    assert document.statut == "brouillon"
    assert evenements_audit(db, action=audit.ACTION_DOCUMENT_SIGNATURE_ENVOI) == []


def _envoi_perdu(fournisseur: FournisseurSignatureFactice):
    """`envoyer` crée la demande, puis sa réponse se perd (délai dépassé)."""
    origine = fournisseur.envoyer

    async def envoyer(demande: Any) -> Any:
        await origine(demande)
        raise IntegrationError("signature", "timeout", "Délai dépassé.")

    return envoyer


def test_nfr06_un_envoi_incertain_retrouve_se_termine(
    client, entetes_manage, db, pret, document_genere, monkeypatch, fournisseur_signature
) -> None:
    """Issue incertaine : la demande est cherchée par sa référence ; trouvée, l'envoi se termine
    normalement — jamais un dossier supprimé pour une demande créée (et facturée)."""
    monkeypatch.setattr(fournisseur_signature, "envoyer", _envoi_perdu(fournisseur_signature))
    document = document_genere("CE")

    reponse = _envoyer(client, entetes_manage, document)

    assert reponse.status_code == 200, reponse.text
    (dossier,) = _dossiers(db, document)
    (externe,) = fournisseur_signature._dossiers
    assert dossier.dossier_externe_id == externe
    assert [e["role"] for e in dossier.suivi] == ["president", "signataire"]
    db.refresh(document)
    assert document.statut == "envoye"
    assert evenements_audit(db, action=audit.ACTION_DOCUMENT_SIGNATURE_ENVOI)


def test_nfr06_un_envoi_incertain_non_verifie_reste_ouvert(
    client, entetes_manage, db, pret, document_genere, monkeypatch, fournisseur_signature, caplog
) -> None:
    """Recherche en échec : le dossier reste ouvert sans identifiant (le balayage le reprendra),
    un `502` le dit, et la réponse du prestataire est au journal."""
    monkeypatch.setattr(fournisseur_signature, "envoyer", _envoi_perdu(fournisseur_signature))

    async def recherche_en_panne(reference: str) -> Any:
        raise IntegrationError("signature", "not_found", "Refus.", 404, motif="No route")

    monkeypatch.setattr(fournisseur_signature, "retrouver", recherche_en_panne)
    document = document_genere("CE")

    with caplog.at_level("WARNING"):
        reponse = _envoyer(client, entetes_manage, document)

    assert reponse.status_code == 502, reponse.text
    assert "Ne renvoyez pas le document" in erreur(reponse)["message"]
    (ligne,) = [r for r in caplog.records if "demande non vérifiée" in r.getMessage()]
    assert (ligne.status, ligne.motif_amont) == (404, "No route")
    (dossier,) = _dossiers(db, document)
    assert dossier.statut == "envoye"
    assert dossier.dossier_externe_id is None
    db.refresh(document)
    assert document.statut == "brouillon"


def test_nfr06_un_refus_net_du_prestataire_ne_cherche_pas_la_demande(
    client, entetes_manage, db, pret, document_genere, monkeypatch, fournisseur_signature
) -> None:
    async def refus(demande: Any) -> Any:
        raise IntegrationError("signature", "http_400", "refus", 400)

    async def interdit(reference: str) -> Any:
        raise AssertionError("une issue certaine ne se vérifie pas")

    monkeypatch.setattr(fournisseur_signature, "envoyer", refus)
    monkeypatch.setattr(fournisseur_signature, "retrouver", interdit)
    document = document_genere("CE")

    reponse = _envoyer(client, entetes_manage, document)

    assert reponse.status_code == 502, reponse.text
    assert _dossiers(db, document) == []


def test_met18_aucune_coordonnee_persistee_ni_journalisee(
    client, entetes_manage, db, pret, document_genere, caplog
) -> None:
    document = document_genere("CE")
    with caplog.at_level("DEBUG"):
        assert _envoyer(client, entetes_manage, document).status_code == 200

    (dossier,) = _dossiers(db, document)
    persiste = repr(dossier.suivi) + repr(
        [e.details for e in evenements_audit(db, action=audit.ACTION_DOCUMENT_SIGNATURE_ENVOI)]
    )
    for temoin in (
        PRESIDENT_ANNUAIRE["email"],
        PRESIDENT_ANNUAIRE["last_name"],
        "paul@client.test",
        "Temoinsignataire",
    ):
        assert temoin not in persiste
        assert temoin not in caplog.text


# --- Aperçu --------------------------------------------------------------------------------


def test_sig04_l_apercu_nomme_les_signataires(
    client, entetes_manage, db, pret, document_genere, resynchronisations
) -> None:
    document = document_genere("CE")

    reponse = client.get(
        f"/api/v1/documents/{document.id}/signature/apercu", headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json() == {
        "document_id": document.id,
        "envoyable": True,
        "signataires": [
            {
                "ordre": 1,
                "role": "president",
                "role_libelle": "Président",
                "nom": "Prisca Temoinpresidente",
                "email": EMAIL_SIGNATURE_PRESIDENT,
                "refus": None,
            },
            {
                "ordre": 2,
                "role": "signataire",
                "role_libelle": "Signataire",
                "nom": "Paul Temoinsignataire",
                "email": "paul@client.test",
                "refus": None,
            },
        ],
    }
    assert resynchronisations == []
    assert _dossiers(db, document) == []


def test_sig04_l_apercu_dit_chaque_refus(
    client, entetes_manage, db, pret, sources, document_genere
) -> None:
    sources(president=None, contacts=())

    apercu = client.get(
        f"/api/v1/documents/{document_genere('CE').id}/signature/apercu", headers=entetes_manage
    ).json()

    assert apercu["envoyable"] is False
    assert [s["refus"] is not None for s in apercu["signataires"]] == [True, True]


# --- Carte ---------------------------------------------------------------------------------


def test_sig04_la_carte_envoie_relance_et_annule(
    requete_carte, liaison_carte, entetes_write, db, pret, document_genere, fournisseur_signature
) -> None:
    document = document_genere("CE")
    corps = {"hubspot_deal_id": document.etude.hubspot_deal_id, "document_id": document.id}

    apercu = requete_carte(f"{CARTE}/apercu", corps=corps, entetes_droits=entetes_write)
    assert apercu.status_code == 200, apercu.text
    assert apercu.json()["envoyable"] is True

    envoye = requete_carte(CARTE, corps=corps, entetes_droits=entetes_write)
    assert envoye.status_code == 200, envoye.text
    ligne = envoye.json()["documents"]["contractuels"][0]
    assert ligne["statut"] == "envoye"
    assert ligne["signature"]["actions"] == ["relancer", "annuler"]
    assert [s["statut_libelle"] for s in ligne["signature"]["signataires"]] == [
        "à signer",
        "en attente",
    ]

    relance = requete_carte(f"{CARTE}/relance", corps=corps, entetes_droits=entetes_write)
    assert relance.status_code == 200, relance.text
    assert evenements_audit(db, action=audit.ACTION_DOCUMENT_SIGNATURE_RELANCE)

    annule = requete_carte(f"{CARTE}/annulation", corps=corps, entetes_droits=entetes_write)
    assert annule.status_code == 200, annule.text
    ligne = annule.json()["documents"]["contractuels"][0]
    assert ligne["statut"] == "brouillon"
    assert ligne["signature"]["statut"] == "annule"
    assert ligne["signature"]["motif_fin"] == suivi.MOTIF_ANNULE_ETIC
    assert ligne["signature"]["actions"] == ["envoyer"]
    (etat,) = fournisseur_signature._dossiers.values()
    assert etat.statut is StatutSignature.ANNULE
    assert evenements_audit(db, action=audit.ACTION_DOCUMENT_SIGNATURE_ANNULATION)


def test_sig04_la_carte_en_lecture_sert_l_etat_mais_l_envoi_est_refuse(
    requete_carte, liaison_carte, entetes_read, db, pret, document_genere, sources_externes
) -> None:
    """Les actions ne dépendent que de l'état : la carte ne les montre qu'avec `eticdocs.write`
    (`ecritureOuverte`), et la route, elle, refuse (`403`)."""
    document = document_genere("CE")
    sources_externes()

    contexte = requete_carte(
        "/api/v1/carte/contexte",
        hubspot_deal_id=document.etude.hubspot_deal_id,
        entetes_droits=entetes_read,
    )

    assert contexte.status_code == 200, contexte.text
    signature = contexte.json()["documents"]["contractuels"][0]["signature"]
    assert signature == {
        "statut": None,
        "statut_libelle": None,
        "signataires": [],
        "motif_fin": None,
        "lien_pdf_signe": None,
        "actions": ["envoyer"],
    }
    corps = {"hubspot_deal_id": document.etude.hubspot_deal_id, "document_id": document.id}
    refus = requete_carte(CARTE, corps=corps, entetes_droits=entetes_read)
    assert refus.status_code == 403


def test_la_carte_n_envoie_pas_le_document_d_une_autre_etude(
    requete_carte, liaison_carte, entetes_write, db, pret, document_genere, make_etude
) -> None:
    document = document_genere("CE")
    autre = make_etude()
    corps = {"hubspot_deal_id": autre.hubspot_deal_id, "document_id": document.id}

    reponse = requete_carte(CARTE, corps=corps, entetes_droits=entetes_write)

    assert reponse.status_code == 404, reponse.text
    assert _dossiers(db, document) == []


# --- Retour de statut ----------------------------------------------------------------------


def _envoye(client, entetes, db, document) -> DossierSignature:
    assert _envoyer(client, entetes, document).status_code == 200
    (dossier,) = _dossiers(db, document)
    return dossier


def _jeton(fournisseur: FournisseurSignatureFactice, dossier: DossierSignature) -> str:
    url = fournisseur._dossiers[dossier.dossier_externe_id].url_retour
    return url.rsplit("/", 1)[-1]


def test_sig05_un_rappel_repond_ok_et_relit_le_statut(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature
) -> None:
    """Un rappel n'est qu'un signal : le statut relu chez le prestataire fait foi (SIG-05)."""
    document = document_genere("CE")
    dossier = _envoye(client, entetes_manage, db, document)
    jeton = _jeton(fournisseur_signature, dossier)

    # Le rappel « ment » : rien n'a changé chez le prestataire, le document reste envoyé.
    reponse = client.get(f"/api/v1/signature/retour/{jeton}")
    assert reponse.status_code == 200
    assert reponse.text == "OK"
    assert reponse.headers["content-type"].startswith("text/plain")
    db.refresh(document)
    assert document.statut == "envoye"

    fournisseur_signature.avancer(dossier.dossier_externe_id, StatutSignature.SIGNE)
    assert client.get(f"/api/v1/signature/retour/{jeton}").text == "OK"

    db.refresh(document)
    assert document.statut == "signe"


def test_sig05_un_jeton_inconnu_ne_change_rien(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature
) -> None:
    document = document_genere("CE")
    dossier = _envoye(client, entetes_manage, db, document)
    fournisseur_signature.avancer(dossier.dossier_externe_id, StatutSignature.SIGNE)

    reponse = client.get("/api/v1/signature/retour/" + "x" * 43)

    assert reponse.status_code == 200
    assert reponse.text == "OK"
    db.refresh(document)
    assert document.statut == "envoye"


def test_sig06_signe_depose_le_pdf_et_la_date_reelle(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature, monkeypatch
) -> None:
    document = document_genere("CE")
    dossier = _envoye(client, entetes_manage, db, document)
    signe_le = datetime(2026, 10, 30, 23, 30, tzinfo=UTC)  # le 31 à Paris
    etat = EtatSignature(
        fournisseur="factice",
        dossier_id=dossier.dossier_externe_id,
        statut=StatutSignature.SIGNE,
        horodatage=datetime(2026, 11, 2, tzinfo=UTC),
        signataires=(
            SuiviSignataire(
                1, "president", StatutSignataire.SIGNE, datetime(2026, 10, 29, tzinfo=UTC)
            ),
            SuiviSignataire(2, "signataire", StatutSignataire.SIGNE, signe_le),
        ),
    )
    fournisseur_signature.avancer(dossier.dossier_externe_id, StatutSignature.SIGNE)

    async def statut(_: str) -> EtatSignature:
        return etat

    monkeypatch.setattr(fournisseur_signature, "statut", statut)

    assert asyncio.run(suivi.balayer()) == 1

    db.refresh(document)
    assert document.statut == "signe"
    assert document.signe_le == date(2026, 10, 31)
    (clos,) = _dossiers(db, document)
    assert clos.statut == "signe"
    assert clos.termine_le is not None
    assert clos.pdf_signe_drive_file_id == "DEPOT-1"
    (depot,) = pret.deposes
    assert depot[0] == "DOSSIER-DOC"
    assert depot[1] == f"{document.nom_fichier} - signé.pdf"
    assert depot[2] == PDF_SIGNABLE
    (evenement,) = evenements_audit(db, action=audit.ACTION_DOCUMENT_SIGNATURE_SIGNE)
    assert evenement.acteur_type == "systeme"
    sortie = client.get(
        "/api/v1/documents", params={"etude": document.etude_id}, headers=entetes_manage
    ).json()["items"][0]
    assert sortie["signature"]["lien_pdf_signe"] == lien_fichier("DEPOT-1")
    assert sortie["signature"]["actions"] == []


def test_sig06_le_certificat_est_depose_quand_le_prestataire_le_sert(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature, monkeypatch
) -> None:
    async def certificat(dossier_id: str, destination: io.BytesIO) -> int:
        return destination.write(b"%PDF certificat")

    monkeypatch.setattr(fournisseur_signature, "telecharger_certificat", certificat, raising=False)
    document = document_genere("CE")
    dossier = _envoye(client, entetes_manage, db, document)
    fournisseur_signature.avancer(dossier.dossier_externe_id, StatutSignature.SIGNE)

    asyncio.run(suivi.balayer())

    (clos,) = _dossiers(db, document)
    assert clos.certificat_drive_file_id == "DEPOT-2"
    assert pret.deposes[1][1] == f"{document.nom_fichier} - certificat.pdf"


@pytest.mark.parametrize("etape", ["telechargement", "depot"])
def test_sig06_un_echec_quelconque_du_certificat_n_empeche_pas_la_cloture(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature, monkeypatch, etape
) -> None:
    """Le certificat est un complément : une erreur **quelconque** (pas seulement une
    `IntegrationError`), au téléchargement ou au dépôt, est journalisée et tolérée."""

    async def certificat(dossier_id: str, destination: io.BytesIO) -> int:
        if etape == "telechargement":
            raise RuntimeError("archive inattendue")
        return destination.write(b"%PDF certificat")

    monkeypatch.setattr(fournisseur_signature, "telecharger_certificat", certificat, raising=False)
    televerser = pret.televerser

    async def televerser_sauf_certificat(*, nom: str, **kw: Any) -> Any:
        if nom.endswith("certificat.pdf"):
            raise RuntimeError("dépôt du certificat refusé")
        return await televerser(nom=nom, **kw)

    monkeypatch.setattr(pret, "televerser", televerser_sauf_certificat)
    document = document_genere("CE")
    dossier = _envoye(client, entetes_manage, db, document)
    fournisseur_signature.avancer(dossier.dossier_externe_id, StatutSignature.SIGNE)

    asyncio.run(suivi.balayer())

    db.refresh(document)
    assert document.statut == "signe"
    (clos,) = _dossiers(db, document)
    assert clos.statut == "signe"
    assert clos.pdf_signe_drive_file_id == "DEPOT-1"
    assert clos.certificat_drive_file_id is None


def test_sig06_un_depot_en_panne_laisse_le_dossier_ouvert(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature, monkeypatch
) -> None:
    bloques: list[int] = []
    monkeypatch.setattr(
        notifications_slack,
        "alerter_dossier_bloque",
        lambda dossier_id, _: bloques.append(dossier_id),
    )
    document = document_genere("CE")
    dossier = _envoye(client, entetes_manage, db, document)
    fournisseur_signature.avancer(dossier.dossier_externe_id, StatutSignature.SIGNE)
    pret.panne_depot = True

    asyncio.run(suivi.balayer())

    db.refresh(document)
    assert document.statut == "envoye"
    assert _dossiers(db, document)[0].statut == "envoye"
    # INT-13 : alerté au troisième échec d'affilée, pas sur une panne passagère.
    assert bloques == []
    for _ in range(suivi.ECHECS_AVANT_ALERTE - 1):
        asyncio.run(suivi.balayer())
    assert bloques == [dossier.id]

    pret.panne_depot = False
    asyncio.run(suivi.balayer())
    db.refresh(document)
    assert document.statut == "signe"


@pytest.mark.parametrize(
    ("issue", "motif"),
    [
        (StatutSignature.REFUSE, "La demande de signature a été refusée (Président)."),
        (StatutSignature.EXPIRE, suivi.MOTIF_EXPIRE),
        (StatutSignature.ANNULE, suivi.MOTIF_ANNULE_PRESTATAIRE),
    ],
)
def test_sig07_refus_expiration_annulation_rendent_le_brouillon(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature, issue, motif
) -> None:
    document = document_genere("CE")
    dossier = _envoye(client, entetes_manage, db, document)
    fournisseur_signature.avancer(dossier.dossier_externe_id, issue)

    asyncio.run(suivi.balayer())

    db.refresh(document)
    assert document.statut == "brouillon"
    assert document.signe_le is None
    (clos,) = _dossiers(db, document)
    assert clos.statut == issue.value
    assert clos.motif_fin == motif
    (evenement,) = evenements_audit(db, action=audit.ACTION_DOCUMENT_SIGNATURE_ECHEC)
    assert evenement.details["motif_fin"] == motif
    assert pret.deposes == []
    # SIG-07 : le document est à nouveau envoyable.
    assert _envoyer(client, entetes_manage, document).status_code == 200


@pytest.fixture
def notifications(monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, StatutSignature]]:
    """INT-12 : les étapes signalées à `notifications_slack` (testé dans
    `test_notifications_slack.py`), dans l'ordre."""
    signalees: list[tuple[int, StatutSignature]] = []

    def signaler(dossier_id: int, statut: StatutSignature) -> None:
        signalees.append((dossier_id, statut))

    monkeypatch.setattr(notifications_slack, "signaler", signaler)
    return signalees


@pytest.mark.parametrize(
    "issue",
    [StatutSignature.SIGNE, StatutSignature.REFUSE, StatutSignature.EXPIRE, StatutSignature.ANNULE],
)
def test_int12_l_envoi_et_son_issue_sont_signales_une_fois(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature, notifications, issue
) -> None:
    document = document_genere("CE")
    dossier = _envoye(client, entetes_manage, db, document)
    assert notifications == [(dossier.id, StatutSignature.ENVOYE)]

    fournisseur_signature.avancer(dossier.dossier_externe_id, issue)
    asyncio.run(suivi.balayer())
    jeton = _jeton(fournisseur_signature, dossier)
    assert client.get(f"/api/v1/signature/retour/{jeton}").text == "OK"

    # Le rappel qui suit le balayage ne trouve plus rien à clore : rien de plus n'est signalé.
    # `annule` l'est aussi, et `notifications_slack` l'écarte.
    assert notifications == [(dossier.id, StatutSignature.ENVOYE), (dossier.id, issue)]


def test_int12_une_annulation_par_un_membre_n_est_pas_signalee(
    client, entetes_manage, db, pret, document_genere, notifications
) -> None:
    document = document_genere("CE")
    dossier = _envoye(client, entetes_manage, db, document)

    reponse = client.post(
        f"/api/v1/documents/{document.id}/signature/annulation", headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    assert notifications == [(dossier.id, StatutSignature.ENVOYE)]


def test_int12_un_envoi_refuse_n_est_pas_signale(
    client, entetes_manage, db, pret, document_genere, notifications
) -> None:
    document = document_genere("CE")
    _envoyer(client, entetes_manage, document)
    assert _envoyer(client, entetes_manage, document).status_code == 409

    assert len(notifications) == 1


def test_sig08_annuler_un_dossier_deja_signe_applique_son_issue(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature
) -> None:
    document = document_genere("CE")
    dossier = _envoye(client, entetes_manage, db, document)
    fournisseur_signature.avancer(dossier.dossier_externe_id, StatutSignature.SIGNE)

    reponse = client.post(
        f"/api/v1/documents/{document.id}/signature/annulation", headers=entetes_manage
    )

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == "signature_terminee"
    db.refresh(document)
    assert document.statut == "signe"


def test_sig08_refus_d_annuler_une_demande_toujours_en_cours(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature, monkeypatch
) -> None:
    """Le prestataire refuse l'annulation mais la relecture montre la demande en cours : le
    refus n'est pas présenté comme une demande terminée, son motif est cité."""
    document = document_genere("CE")
    _envoye(client, entetes_manage, db, document)

    async def refus(*_: Any, **__: Any) -> Any:
        raise IntegrationError(
            "signature",
            "statut_incompatible",
            "refus",
            412,
            motif="Too many requests today",
        )

    monkeypatch.setattr(fournisseur_signature, "annuler", refus)

    reponse = client.post(
        f"/api/v1/documents/{document.id}/signature/annulation", headers=entetes_manage
    )

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["raison"] == "demande_refusee"
    assert corps["details"]["motif_service"] == "Too many requests today"
    assert "toujours en cours" in corps["message"]
    db.refresh(document)
    assert document.statut == "envoye"


def test_sig08_rien_a_annuler(client, entetes_manage, db, pret, document_genere) -> None:
    document = document_genere("CE")

    for action in ("annulation", "relance"):
        reponse = client.post(
            f"/api/v1/documents/{document.id}/signature/{action}", headers=entetes_manage
        )
        assert reponse.status_code == 409, reponse.text
        assert erreur(reponse)["details"]["raison"] == "aucun_envoi_en_cours"


def test_sig05_le_balayage_ignore_les_dossiers_clos_et_en_creation(
    db, make_document, fournisseur_signature
) -> None:
    from tests.aides import dossier_signature

    document = make_document(statut="envoye")
    # « En création » : sans identifiant externe, envoyé à l'instant — dans le délai de grâce.
    db.add_all(
        [
            dossier_signature(document, envoye_le=maintenant()),
            dossier_signature(make_document(), statut="annule"),
        ]
    )
    db.commit()

    assert asyncio.run(suivi.balayer()) == 0


def test_sig05_le_balayage_ne_demarre_pas_dans_les_tests_ni_sans_signature(monkeypatch) -> None:
    assert get_settings().SIGNATURE_BALAYAGE_MINUTES == 0
    assert suivi.demarrer_balayage() is None
    monkeypatch.setenv("SIGNATURE_BALAYAGE_MINUTES", "60")
    monkeypatch.setenv("SIGNATURE_FOURNISSEUR", "aucun")
    get_settings.cache_clear()
    assert suivi.demarrer_balayage() is None


def test_sig05_le_balayage_s_arrete_avec_l_application(monkeypatch) -> None:
    """Lancé par le `lifespan`, annulé à l'arrêt, sans erreur."""
    from starlette.testclient import TestClient

    monkeypatch.setenv("SIGNATURE_BALAYAGE_MINUTES", "60")
    get_settings.cache_clear()
    taches: list[asyncio.Task[None]] = []
    origine = suivi.demarrer_balayage

    def demarrer() -> asyncio.Task[None] | None:
        tache = origine()
        assert tache is not None
        taches.append(tache)
        return tache

    monkeypatch.setattr(suivi, "demarrer_balayage", demarrer)
    with TestClient(create_app()):
        pass

    (tache,) = taches
    assert tache.cancelled()


def test_l_adresse_de_rappel_est_celle_de_la_route(application) -> None:
    """L'adresse donnée au prestataire est bien servie, sans session : celle de la route."""
    assert f"{suivi.CHEMIN_RETOUR}/{{jeton}}" in application.openapi()["paths"]
    assert suivi.url_retour("abc") == f"{get_settings().ADMIN_BASE_URL}{suivi.CHEMIN_RETOUR}/abc"


def _liste(client, entetes, document: Document) -> dict[str, Any]:
    reponse = client.get("/api/v1/documents", params={"etude": document.etude_id}, headers=entetes)
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["items"][0]


# --- Rôles du suivi ------------------------------------------------------------------------


def test_sig09_un_role_inconnu_du_prestataire_est_ecarte_du_suivi(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature, monkeypatch
) -> None:
    """Le prestataire rend un signataire sans rôle connu : il est écarté du suivi, jamais
    rattaché par son rang au rôle enregistré à l'envoi — le rang n'est pas fiable."""
    document = document_genere("CE")
    _envoye(client, entetes_manage, db, document)

    async def statut(dossier_id: str) -> EtatSignature:
        return EtatSignature(
            fournisseur="factice",
            dossier_id=dossier_id,
            statut=StatutSignature.ENVOYE,
            signataires=(
                SuiviSignataire(1, None, StatutSignataire.SIGNE),
                SuiviSignataire(2, "president", StatutSignataire.SIGNE),
            ),
        )

    monkeypatch.setattr(fournisseur_signature, "statut", statut)

    asyncio.run(suivi.balayer())

    (relu,) = _dossiers(db, document)
    assert [(e["ordre"], e["role"], e["statut"]) for e in relu.suivi] == [(1, "president", "signe")]
    signataires = _liste(client, entetes_manage, document)["signature"]["signataires"]
    assert [s["role"] for s in signataires] == ["president"]


def test_sig06_un_signataire_sans_role_compte_pour_la_date_de_signature(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature, monkeypatch
) -> None:
    """Le dernier à signer est rendu sans rôle connu : sa date fait celle de la signature
    (SIG-06), bien qu'il ne soit pas persisté dans le suivi."""
    document = document_genere("CE")
    dossier = _envoye(client, entetes_manage, db, document)
    fournisseur_signature.avancer(dossier.dossier_externe_id, StatutSignature.SIGNE)

    async def statut(dossier_id: str) -> EtatSignature:
        return EtatSignature(
            fournisseur="factice",
            dossier_id=dossier_id,
            statut=StatutSignature.SIGNE,
            signataires=(
                SuiviSignataire(1, None, StatutSignataire.SIGNE, datetime(2026, 11, 3, tzinfo=UTC)),
                SuiviSignataire(
                    2, "president", StatutSignataire.SIGNE, datetime(2026, 10, 29, tzinfo=UTC)
                ),
            ),
        )

    monkeypatch.setattr(fournisseur_signature, "statut", statut)

    assert asyncio.run(suivi.balayer()) == 1

    db.refresh(document)
    assert document.signe_le == date(2026, 11, 3)
    (clos,) = _dossiers(db, document)
    assert [(e["ordre"], e["role"]) for e in clos.suivi] == [(1, "president")]


def test_sig09_le_president_reste_premier_quel_que_soit_le_rang_rendu(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature, monkeypatch
) -> None:
    """Le prestataire rend ses destinataires dans un autre ordre que celui de la création : l'ordre
    du suivi est celui de SIG-02, le président d'abord."""
    document = document_genere("CE")
    _envoye(client, entetes_manage, db, document)

    async def statut(dossier_id: str) -> EtatSignature:
        return EtatSignature(
            fournisseur="factice",
            dossier_id=dossier_id,
            statut=StatutSignature.ENVOYE,
            signataires=(
                SuiviSignataire(1, "signataire", StatutSignataire.EN_ATTENTE),
                SuiviSignataire(2, "president", StatutSignataire.ENVOYE),
            ),
        )

    monkeypatch.setattr(fournisseur_signature, "statut", statut)

    asyncio.run(suivi.balayer())

    (relu,) = _dossiers(db, document)
    assert [(e["ordre"], e["role"], e["statut"]) for e in relu.suivi] == [
        (1, "president", "envoye"),
        (2, "signataire", "en_attente"),
    ]


def test_sig09_une_entree_de_suivi_invalide_ne_fait_pas_tomber_la_liste(
    client, entetes_manage, db, make_document, caplog
) -> None:
    from tests.aides import dossier_signature

    document = make_document(statut="envoye")
    db.add(
        dossier_signature(
            document,
            dossier_externe_id="EXT-1",
            suivi=[
                {"ordre": 1, "role": "president", "statut": "signe", "horodatage": None},
                {"ordre": 2, "role": "signataire_2", "statut": "envoye", "horodatage": None},
                "pas un objet",
            ],
        )
    )
    db.commit()

    with caplog.at_level("WARNING"):
        signature = _liste(client, entetes_manage, document)["signature"]

    assert [s["role"] for s in signature["signataires"]] == ["president"]
    assert "entrée de suivi de signature invalide" in caplog.text


def test_sig09_un_suivi_enregistre_dans_l_ordre_du_prestataire_sert_le_president_d_abord(
    client, entetes_manage, db, make_document
) -> None:
    """Un dossier clos avant que l'ordre ne soit rétabli garde en base le rang du prestataire."""
    from tests.aides import dossier_signature

    document = make_document(statut="signe")
    db.add(
        dossier_signature(
            document,
            dossier_externe_id="EXT-1",
            statut="signe",
            suivi=[
                {"ordre": 1, "role": "signataire", "statut": "signe", "horodatage": None},
                {"ordre": 2, "role": "president", "statut": "signe", "horodatage": None},
            ],
        )
    )
    db.commit()

    signature = _liste(client, entetes_manage, document)["signature"]

    assert [(s["ordre"], s["role"]) for s in signature["signataires"]] == [
        (1, "president"),
        (2, "signataire"),
    ]


def test_le_role_d_un_signataire_est_un_vocabulaire_unique() -> None:
    """Les rôles de l'interface neutre, des libellés et du schéma exposé sont les mêmes."""
    from typing import get_args

    from app.core import libelles
    from app.integrations.signature.base import ROLES_SIGNATAIRE
    from app.schemas.signature import SuiviSignataireOut

    role = SuiviSignataireOut.model_fields["role"].annotation
    assert set(get_args(role)) == set(libelles.ROLES_SIGNATAIRE) == ROLES_SIGNATAIRE


# --- Envoi interrompu ----------------------------------------------------------------------


def _interrompu(db: Session, document: Document, **champs: Any) -> DossierSignature:
    """Un dossier ouvert sans identifiant externe, envoyé il y a une heure (au-delà du délai)."""
    from tests.aides import dossier_signature

    dossier = dossier_signature(
        document, suivi=[], envoye_le=maintenant() - timedelta(hours=1), **champs
    )
    db.add(dossier)
    db.commit()
    return dossier


def test_sig05_le_balayage_clot_un_envoi_interrompu_jamais_parti(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature
) -> None:
    document = document_genere("CE")
    dossier = _interrompu(db, document)
    assert _liste(client, entetes_manage, document)["signature"]["actions"] == ["annuler"]

    assert asyncio.run(suivi.balayer()) == 1

    (clos,) = _dossiers(db, document)
    assert clos.id == dossier.id
    assert clos.statut == "annule"
    assert clos.motif_fin == suivi.MOTIF_ENVOI_INTERROMPU
    db.refresh(document)
    assert document.statut == "brouillon"
    (evenement,) = evenements_audit(db, action=audit.ACTION_DOCUMENT_SIGNATURE_ECHEC)
    assert evenement.acteur_type == "systeme"
    assert _envoyer(client, entetes_manage, document).status_code == 200


def _parti_chez_le_prestataire(
    fournisseur: FournisseurSignatureFactice, document: Document, dossier: DossierSignature
) -> EtatSignature:
    """La demande d'un envoi interrompu est bien partie, sous la référence du dossier."""
    return asyncio.run(
        fournisseur.envoyer(
            envoi.DemandeSignature(
                document_id=str(document.id),
                nom_document="CE",
                contenu=io.BytesIO(PDF_SIGNABLE),
                signataires=[
                    envoi.SignataireSignature("P", "p@etic.test", role="president", ordre=1),
                    envoi.SignataireSignature("S", "s@client.test", role="signataire", ordre=2),
                ],
                reference=str(dossier.id),
            )
        )
    )


def test_int12_un_envoi_interrompu_retrouve_puis_annule_n_est_pas_signale(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature, notifications
) -> None:
    document = document_genere("CE")
    dossier = _interrompu(db, document)
    _parti_chez_le_prestataire(fournisseur_signature, document, dossier)

    reponse = client.post(
        f"/api/v1/documents/{document.id}/signature/annulation", headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    (clos,) = _dossiers(db, document)
    assert clos.statut == "annule"
    assert notifications == []


def test_sig05_le_balayage_rattache_un_envoi_interrompu_retrouve(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature, notifications
) -> None:
    document = document_genere("CE")
    dossier = _interrompu(db, document)
    cree = _parti_chez_le_prestataire(fournisseur_signature, document, dossier)

    assert asyncio.run(suivi.balayer()) == 1

    (rattache,) = _dossiers(db, document)
    assert rattache.statut == "envoye"
    assert rattache.dossier_externe_id == cree.dossier_id
    assert [e["role"] for e in rattache.suivi] == ["president", "signataire"]
    db.refresh(document)
    assert document.statut == "envoye"
    (evenement,) = evenements_audit(db, action=audit.ACTION_DOCUMENT_SIGNATURE_ENVOI)
    assert evenement.details["repris"] is True
    # INT-12 : un envoi retrouvé se notifie comme un envoi.
    assert notifications == [(dossier.id, StatutSignature.ENVOYE)]

    # Rattaché, il est suivi comme les autres.
    fournisseur_signature.avancer(cree.dossier_id, StatutSignature.SIGNE)
    asyncio.run(suivi.balayer())
    db.refresh(document)
    assert document.statut == "signe"
    assert notifications[-1] == (dossier.id, StatutSignature.SIGNE)


def test_sig08_annuler_un_envoi_interrompu_le_clot(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature
) -> None:
    """Plus de `409` perpétuel : l'annulation lève le doute, puis clôt."""
    document = document_genere("CE")
    _interrompu(db, document)

    reponse = client.post(
        f"/api/v1/documents/{document.id}/signature/annulation", headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["statut"] == "brouillon"
    (clos,) = _dossiers(db, document)
    assert clos.statut == "annule"
    assert clos.motif_fin == suivi.MOTIF_ENVOI_INTERROMPU
    (evenement,) = evenements_audit(db, action=audit.ACTION_DOCUMENT_SIGNATURE_ANNULATION)
    assert evenement.acteur_type == "membre"


def test_sig08_un_envoi_en_train_de_partir_ne_s_annule_pas(
    client, entetes_manage, db, pret, document_genere
) -> None:
    from tests.aides import dossier_signature

    document = document_genere("CE")
    db.add(dossier_signature(document, envoye_le=maintenant()))
    db.commit()
    assert _liste(client, entetes_manage, document)["signature"]["actions"] == []

    reponse = client.post(
        f"/api/v1/documents/{document.id}/signature/annulation", headers=entetes_manage
    )

    assert reponse.status_code == 409, reponse.text
    assert "en train de partir" in erreur(reponse)["message"]


# --- Fournisseur changé --------------------------------------------------------------------


def test_sig08_un_dossier_d_un_autre_fournisseur(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature
) -> None:
    """Relancer : `409` clair. Annuler : clôture locale, sans appel, pour débloquer le document."""
    from tests.aides import dossier_signature

    document = document_genere("CE", statut="envoye")
    db.add(dossier_signature(document, fournisseur="ancien", dossier_externe_id="EXT-ANCIEN"))
    db.commit()

    relance = client.post(
        f"/api/v1/documents/{document.id}/signature/relance", headers=entetes_manage
    )
    assert relance.status_code == 409, relance.text
    assert erreur(relance)["details"]["raison"] == "fournisseur_change"

    annule = client.post(
        f"/api/v1/documents/{document.id}/signature/annulation", headers=entetes_manage
    )
    assert annule.status_code == 200, annule.text
    assert annule.json()["statut"] == "brouillon"
    (clos,) = _dossiers(db, document)
    assert clos.statut == "annule"
    assert clos.motif_fin == suivi.MOTIF_FOURNISSEUR_CHANGE
    assert fournisseur_signature._dossiers == {}
    assert evenements_audit(db, action=audit.ACTION_DOCUMENT_SIGNATURE_ANNULATION)


# --- Relance -------------------------------------------------------------------------------


def test_sig08_la_relance_journalise_la_nouvelle_echeance(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature
) -> None:
    """L'échéance vient du champ neutre `expire_le`, plus de `details` du prestataire."""
    document = document_genere("CE")
    dossier = _envoye(client, entetes_manage, db, document)

    reponse = client.post(
        f"/api/v1/documents/{document.id}/signature/relance", headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    attendu = fournisseur_signature._dossiers[dossier.dossier_externe_id].expire_le
    (evenement,) = evenements_audit(db, action=audit.ACTION_DOCUMENT_SIGNATURE_RELANCE)
    assert evenement.details["expire_le"] == attendu.isoformat()


@pytest.fixture
def rappels(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """INT-12 : les rappels d'expiration signalés, avec l'app Slack configurée."""
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-test")
    get_settings.cache_clear()
    signales: list[int] = []
    monkeypatch.setattr(notifications_slack, "signaler_expiration_proche", signales.append)
    return signales


def _echeance_dans(db: Session, dossier: DossierSignature, jours: int) -> None:
    dossier.expire_le = maintenant() + timedelta(days=jours)
    db.commit()


def test_int12_l_envoi_pose_l_echeance_du_prestataire(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature
) -> None:
    document = document_genere("CE")
    dossier = _envoye(client, entetes_manage, db, document)

    attendu = fournisseur_signature._dossiers[dossier.dossier_externe_id].expire_le
    assert dossier.expire_le is not None
    assert abs(en_utc(dossier.expire_le) - attendu) < timedelta(seconds=1)
    assert dossier.rappel_expiration_le is None


def test_int12_sans_echeance_du_prestataire_la_validite_reglee_compte(
    db, fournisseur_signature
) -> None:
    db.add(Parametre(cle=parametres.CLE_SIGNATURE_VALIDITE_JOURS, valeur=10))
    db.commit()
    etat = EtatSignature(fournisseur="factice", dossier_id="X", statut=StatutSignature.ENVOYE)
    depuis = datetime(2026, 11, 1, tzinfo=UTC)

    assert suivi.echeance(db, etat, depuis=depuis) == datetime(2026, 11, 11, tzinfo=UTC)


def test_int12_le_balayage_rappelle_une_fois_l_echeance_proche_et_la_relance_rearme(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature, rappels
) -> None:
    document = document_genere("CE")
    dossier = _envoye(client, entetes_manage, db, document)

    asyncio.run(suivi.balayer())
    assert rappels == []  # échéance à 30 jours, rappel à 5

    _echeance_dans(db, dossier, 3)
    asyncio.run(suivi.balayer())
    asyncio.run(suivi.balayer())
    assert rappels == [dossier.id]

    reponse = client.post(
        f"/api/v1/documents/{document.id}/signature/relance", headers=entetes_manage
    )
    assert reponse.status_code == 200, reponse.text
    db.refresh(dossier)
    assert dossier.rappel_expiration_le is None
    assert en_utc(dossier.expire_le) > maintenant() + timedelta(days=25)

    _echeance_dans(db, dossier, 2)
    asyncio.run(suivi.balayer())
    assert rappels == [dossier.id, dossier.id]


def test_int12_le_rappel_reste_en_deca_de_la_validite(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature, rappels
) -> None:
    """Rappel réglé à 5 jours pour une validité de 3 : il ne tombe pas dès l'envoi."""
    db.add(Parametre(cle=parametres.CLE_SIGNATURE_VALIDITE_JOURS, valeur=3))
    db.commit()
    dossier = _envoye(client, entetes_manage, db, document_genere("CE"))

    _echeance_dans(db, dossier, 3)
    asyncio.run(suivi.balayer())
    assert rappels == []

    _echeance_dans(db, dossier, 1)
    asyncio.run(suivi.balayer())
    assert rappels == [dossier.id]


def test_int12_ni_echeance_inconnue_ni_echeance_passee_ni_sans_slack(
    client, entetes_manage, db, pret, document_genere, fournisseur_signature, rappels, monkeypatch
) -> None:
    dossier = _envoye(client, entetes_manage, db, document_genere("CE"))

    dossier.expire_le = None
    db.commit()
    asyncio.run(suivi.balayer())
    _echeance_dans(db, dossier, -1)
    asyncio.run(suivi.balayer())
    monkeypatch.setenv("SLACK_BOT_TOKEN", "")
    get_settings.cache_clear()
    _echeance_dans(db, dossier, 2)
    asyncio.run(suivi.balayer())

    assert rappels == []
    db.refresh(dossier)
    assert dossier.rappel_expiration_le is None


def test_la_fabrique_est_le_point_de_remplacement(monkeypatch) -> None:
    """Les tests remplacent `integrations.signature.fournisseur_signature` : l'envoi le lit là."""
    remplacant = FournisseurSignatureFactice()
    monkeypatch.setattr(integration_signature, "fournisseur_signature", lambda: remplacant)
    assert envoi.fournisseur_actif() is remplacant

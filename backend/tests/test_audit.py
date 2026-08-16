"""Journal d'audit — NFR-04 (`ARCHITECTURE.md` §10, `DATABASE.md` §4.7).

Trois propriétés, et rien d'autre n'a d'intérêt : **une** entrée exacte par action sensible,
**aucune** entrée pour une mutation annulée, et **aucun** endpoint de modification.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.services import audit
from tests.aides import evenements_audit

#: Méthodes qu'un journal append-only peut exposer.
METHODES_LECTURE = {"GET", "HEAD", "OPTIONS"}

_VERBES_HTTP = {"GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE", "TRACE"}


def _ecart_secondes(horodatage: datetime) -> float:
    """Écart à maintenant, en tolérant les horodatages naïfs restitués par SQLite."""
    reference = datetime.now(UTC)
    if horodatage.tzinfo is None:
        reference = reference.replace(tzinfo=None)
    return abs((reference - horodatage).total_seconds())


# --- Une entrée exacte par action sensible ---------------------------------------------------


def test_nfr04_changement_de_statut_produit_une_entree_exacte(
    client, entetes_manage, make_document, db: Session
) -> None:
    """NFR-04 : horodatage, acteur, action, cible — une entrée, et une seule."""
    document = make_document()

    reponse = client.patch(
        f"/api/v1/documents/{document.id}/statut",
        json={"statut": "envoye"},
        headers=entetes_manage,
    )

    assert reponse.status_code == 200, reponse.text
    entrees = list(evenements_audit(db))
    assert len(entrees) == 1

    entree = entrees[0]
    assert _ecart_secondes(entree.horodatage) < 60
    assert entree.acteur_type == "membre"
    assert entree.acteur_id == "membre-gestionnaire"
    assert entree.action == "document.statut"
    assert entree.cible_type == "document"
    assert entree.cible_id == str(document.id)
    assert entree.details["statut_avant"] == "brouillon"
    assert entree.details["statut_apres"] == "envoye"


def test_nfr04_edition_du_json_produit_une_entree_exacte(
    client, entetes_manage, make_etude, db: Session
) -> None:
    """NFR-04 : `json.edition` cible l'étude et porte une empreinte, jamais le contenu."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    reponse = client.put(
        f"/api/v1/etudes/{etude.id}/json",
        json={
            "payload": {
                "phases": [{"numero": 1, "titre": "Cadrage", "nb_jeh": 4, "prix_jeh": 100.0}],
                "personnes": {"clients": [{"hubspot_contact_id": "C-1"}]},
            }
        },
        headers=entetes_manage,
    )

    assert reponse.status_code == 200, reponse.text
    entrees = list(evenements_audit(db))
    assert len(entrees) == 1

    entree = entrees[0]
    assert entree.action == "json.edition"
    assert entree.cible_type == "etude"
    assert entree.cible_id == str(etude.id)
    assert entree.details["creation"] is True
    assert entree.details["numero"] == "0421"
    assert entree.details["nb_phases"] == 1
    assert entree.details["prix_total"] == 400.0
    # Empreinte, pas contenu : aucun identifiant de contact ne rejoint le journal (NFR-05).
    assert "C-1" not in str(entree.details)


def test_nfr04_modification_de_parametre_journalise_avant_et_apres(
    client, entetes_manage, db: Session
) -> None:
    """NFR-04 : un paramètre change le comportement du système — l'audit dit qui et depuis quoi."""
    client.put(
        "/api/v1/parametres/taux.frais_gestion", json={"valeur": 0.05}, headers=entetes_manage
    )
    client.put(
        "/api/v1/parametres/taux.frais_gestion", json={"valeur": 0.07}, headers=entetes_manage
    )

    entrees = list(evenements_audit(db, action="parametre.modification"))
    assert len(entrees) == 2
    assert entrees[0].details == {"creation": True, "valeur_avant": None, "valeur_apres": 0.05}
    assert entrees[1].details == {"creation": False, "valeur_avant": 0.05, "valeur_apres": 0.07}
    assert entrees[1].cible_type == "parametre"
    assert entrees[1].cible_id == "taux.frais_gestion"


def test_nfr08_correlation_id_capture(client, entetes_manage, make_document, db: Session) -> None:
    """NFR-08 : l'entrée d'audit porte le `correlation_id` de la requête — suivi de bout en bout."""
    document = make_document()

    client.patch(
        f"/api/v1/documents/{document.id}/statut",
        json={"statut": "envoye"},
        headers={**entetes_manage, "X-Request-ID": "corr-audit-1"},
    )

    assert evenements_audit(db)[0].correlation_id == "corr-audit-1"


# --- Aucune entrée pour une mutation annulée --------------------------------------------------


@pytest.mark.parametrize(
    ("cas", "statut_attendu"),
    [("transition-refusee", 409), ("json-invalide", 422), ("document-inexistant", 404)],
)
def test_nfr04_mutation_annulee_ne_laisse_aucune_entree(
    client, entetes_manage, make_document, make_etude, db: Session, cas: str, statut_attendu: int
) -> None:
    """NFR-04 : un journal qui affirmerait une action qui n'a pas eu lieu serait pire que rien."""
    document = make_document(statut="envoye")
    etude = make_etude()

    reponses = {
        "transition-refusee": lambda: client.patch(
            f"/api/v1/documents/{document.id}/statut",
            json={"statut": "brouillon"},
            headers=entetes_manage,
        ),
        "json-invalide": lambda: client.put(
            f"/api/v1/etudes/{etude.id}/json",
            json={"payload": {"cle_inventee": 1}},
            headers=entetes_manage,
        ),
        "document-inexistant": lambda: client.patch(
            "/api/v1/documents/999999/statut", json={"statut": "envoye"}, headers=entetes_manage
        ),
    }

    reponse = reponses[cas]()

    assert reponse.status_code == statut_attendu, reponse.text
    assert list(evenements_audit(db)) == []


def test_nfr04_flush_sans_commit_rejoint_la_transaction_de_l_appelant(
    db: Session, principal_manage
) -> None:
    """NFR-04 : l'entrée vit et meurt avec la transaction — un `rollback` l'emporte."""
    audit.enregistrer_membre(
        db,
        principal_manage,
        action=audit.ACTION_DOCUMENT_IMPORT,
        cible_type=audit.CIBLE_DOCUMENT,
        cible_id="42",
    )
    assert len(list(evenements_audit(db))) == 1

    db.rollback()

    assert list(evenements_audit(db)) == []


# --- Aucun endpoint de modification -------------------------------------------------------------


def test_nfr04_aucun_endpoint_n_ecrit_dans_le_journal(application) -> None:
    """NFR-04 : le journal est consultable, jamais modifiable via l'API.

    La vérification porte sur l'**OpenAPI** et non sur la table de routage interne : c'est le
    contrat publié, celui dont le front dérive ses types (`ARCHITECTURE.md` §8), et il ne
    dépend pas de la façon dont FastAPI imbrique ses routeurs.
    """
    chemins = application.openapi()["paths"]
    chemins_audit = {
        chemin: operations for chemin, operations in chemins.items() if "audit" in chemin
    }

    assert chemins_audit, "aucun chemin d'audit trouvé — le test ne vérifie plus rien"
    for chemin, operations in chemins_audit.items():
        verbes = {verbe.upper() for verbe in operations if verbe.upper() in _VERBES_HTTP}
        assert verbes <= METHODES_LECTURE, f"NFR-04 : {chemin} expose {sorted(verbes)}"


def test_nfr04_service_audit_n_expose_ni_modification_ni_suppression() -> None:
    """NFR-04 : le module lui-même n'offre aucune porte de sortie (`ARCHITECTURE.md` §10)."""
    interdits = [
        nom
        for nom in dir(audit)
        if not nom.startswith("_")
        and any(verbe in nom for verbe in ("modifier", "supprimer", "purger", "effacer"))
    ]

    assert interdits == []


def test_nfr04_journal_consultable_par_un_manage(
    client, entetes_manage, make_document, db: Session
) -> None:
    """NFR-04 : un `manage` lit le journal, filtres compris."""
    document = make_document()
    client.patch(
        f"/api/v1/documents/{document.id}/statut",
        json={"statut": "envoye"},
        headers=entetes_manage,
    )

    reponse = client.get(
        "/api/v1/audit", params={"action": "document.statut"}, headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    charge = reponse.json()
    assert charge["total"] == 1
    assert charge["items"][0]["cible_id"] == str(document.id)
    assert charge["items"][0]["acteur_id"] == "membre-gestionnaire"


def test_nfr04_ecriture_sur_le_journal_refusee_par_le_routage(client, entetes_manage) -> None:
    """NFR-04 : aucune méthode d'écriture n'existe sur `/api/v1/audit`."""
    for methode in ("POST", "PUT", "PATCH", "DELETE"):
        reponse = client.request(methode, "/api/v1/audit", headers=entetes_manage, json={})
        assert reponse.status_code == 405, f"{methode} : {reponse.status_code}"


# --- Rédaction des valeurs sensibles --------------------------------------------------------------


def test_nfr04_secrets_rediges_avant_ecriture(db: Session, principal_manage) -> None:
    """NFR-04 : filet de sécurité — une clé sensible est masquée, jamais journalisée en clair."""
    audit.enregistrer_membre(
        db,
        principal_manage,
        action=audit.ACTION_TYPE_MODIFICATION,
        cible_type=audit.CIBLE_TYPE_DOCUMENT,
        cible_id="1",
        details={"api_key": "sk-secret", "imbrique": {"jeton": "abc"}, "libelle": "Convention"},
    )

    details = evenements_audit(db)[0].details
    assert details["api_key"] == audit.VALEUR_REDIGEE
    assert details["imbrique"]["jeton"] == audit.VALEUR_REDIGEE
    assert details["libelle"] == "Convention"


def test_nfr04_action_hors_vocabulaire_refusee(db: Session, principal_manage) -> None:
    """NFR-04 : une coquille créerait une action fantôme, invisible des filtres."""
    with pytest.raises(AppError) as capture:
        audit.enregistrer_membre(
            db,
            principal_manage,
            action="Document.Import",
            cible_type="document",
            cible_id="1",
        )

    assert capture.value.code == "invalid_request"


def test_nfr04_cible_obligatoire(db: Session, principal_manage) -> None:
    """NFR-04 : une entrée sans cible ne documente rien."""
    with pytest.raises(AppError):
        audit.enregistrer_membre(
            db, principal_manage, action=audit.ACTION_JSON_EDITION, cible_type="etude", cible_id=""
        )


def test_nfr04_acteur_systeme_sans_identifiant(db: Session) -> None:
    """NFR-04 : une action non imputable à un membre porte `acteur_id = NULL`, pas `""`."""
    audit.enregistrer_systeme(
        db, action=audit.ACTION_JSON_RESYNCHRONISATION, cible_type="etude", cible_id="1"
    )

    entree = evenements_audit(db)[0]
    assert entree.acteur_type == "systeme"
    assert entree.acteur_id is None

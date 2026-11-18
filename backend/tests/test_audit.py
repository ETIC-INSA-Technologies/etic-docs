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
from tests.aides import evenements_audit, modules_applicatifs, source
from tests.conftest import CHEMIN_CARTE_CONTEXTE, USER_ID_CARTE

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
    """NFR-04 : horodatage, acteur, action, cible — une entrée, et une seule. NFR-08 : elle
    porte le `correlation_id` de la requête, pour un suivi de bout en bout."""
    document = make_document()

    reponse = client.patch(
        f"/api/v1/documents/{document.id}/statut",
        json={"statut": "envoye"},
        headers={**entetes_manage, "X-Request-ID": "corr-audit-1"},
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
    assert entree.correlation_id == "corr-audit-1"


def test_nfr04_edition_du_json_produit_une_entree_exacte(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot, db: Session
) -> None:
    """NFR-04 : `json.edition` cible l'étude et porte une empreinte, jamais le contenu.

    HubSpot est déclaré **cohérent** avec l'édition : le contrôle d'incohérence (MET-17) ne
    constate rien, et l'édition reste la seule entrée du journal."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    # Frais négociés à zéro : sans eux, le pourcentage par défaut s'appliquerait au prix des
    # phases, et l'édition, qui n'en porte pas, divergerait de la référence.
    transaction_hubspot(
        proprietes={"amount": "", "frais_de_gestion": "0", "eco_participation": "0"}
    )
    contacts_hubspot((("C-1", ("Client.e",), {}),))

    reponse = client.put(
        f"/api/v1/etudes/{etude.id}/json",
        json={
            "payload": {
                "transaction": {"montant_frais_gestion": 0, "montant_eco_participation": 0},
                "phases": [{"numero": 1, "titre": "Cadrage", "nb_jeh": 4, "prix_jeh": 100.0}],
                "personnes": {"clients": [{"hubspot_contact_id": "C-1"}]},
            },
            "confirmation": True,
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
    chemin = "/api/v1/parametres/pourcentage.eco_participation_defaut"
    client.put(chemin, json={"valeur": 4}, headers=entetes_manage)
    client.put(chemin, json={"valeur": 5}, headers=entetes_manage)

    entrees = list(evenements_audit(db, action="parametre.modification"))
    assert len(entrees) == 2
    assert entrees[0].details == {"creation": True, "valeur_avant": None, "valeur_apres": 4}
    assert entrees[1].details == {"creation": False, "valeur_avant": 4, "valeur_apres": 5}
    assert entrees[1].cible_type == "parametre"
    assert entrees[1].cible_id == "pourcentage.eco_participation_defaut"


# --- Les six actions sensibles de §11.2, depuis leurs endpoints réels -------------------------


def test_nfr04_les_six_actions_sensibles_sont_journalisees_depuis_leur_endpoint(
    client,
    entetes_manage,
    requete_carte,
    make_etude,
    make_type_document,
    annuaire_route,
    droits_carte,
    sources_externes,
    drive_simule,
    db: Session,
) -> None:
    """§11.2 : les **six** actions sensibles produisent une entrée, déclenchées par HTTP.

    Ce test existe parce que le contraire avait été démontré : trois constantes d'action
    (`document.import`, `json.resynchronisation`, `type.modification`) servaient d'étiquettes
    dans des tests appelant directement le service d'audit, sans aucun site d'appel en
    production. Les suites étaient vertes et la moitié de NFR-04 n'existait pas.

    Les actions sont donc déclenchées **par leurs endpoints**, et l'assertion porte sur
    l'ensemble obtenu — pas sur chaque appel pris isolément.
    """
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    type_document = make_type_document(code="CX")
    sources_externes()

    # 1. Liage de compte (AUTH-04) : une requête de carte signée, dont le `userId` est inscrit
    # comme `hubspot_id` sur une fiche de l'annuaire, crée la liaison sans aucune interaction.
    annuaire_route(par_hubspot_id=[{"id": "M-1", "hubspot_id": USER_ID_CARTE}])
    droits_carte("M-1", permissions=("eticdocs.read", "eticdocs.manage"))
    carte = requete_carte(CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id)
    assert carte.status_code == 200, carte.text

    # 2. Modification du référentiel des types (ADM-03).
    assert (
        client.patch(
            f"/api/v1/types-document/{type_document.id}",
            headers=entetes_manage,
            json={"libelle": "Convention d'étude"},
        ).status_code
        == 200
    )

    # 3. Import de document (ADM-02).
    import_ = client.post(
        "/api/v1/documents",
        headers=entetes_manage,
        files={"fichier": ("convention.pdf", b"%PDF-1.7", "application/pdf")},
        data={"etude_id": etude.id, "type_document_id": type_document.id, "statut": "brouillon"},
    )
    assert import_.status_code == 201, import_.text

    # 4. Changement de statut d'un document (DATA-03).
    assert (
        client.patch(
            f"/api/v1/documents/{import_.json()['id']}/statut",
            headers=entetes_manage,
            json={"statut": "envoye"},
        ).status_code
        == 200
    )

    # 5. Édition du JSON d'étude (ADM-05).
    assert (
        client.put(
            f"/api/v1/etudes/{etude.id}/json",
            headers=entetes_manage,
            json={
                "payload": {"synthese": {"description": "Refonte"}},
                "confirmation": True,
                # Verrou optimiste : l'import a resynchronisé, l'étude a donc un JSON.
                "updated_at_lu": client.get(
                    f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage
                ).json()["updated_at"],
            },
        ).status_code
        == 200
    )

    # 6. Resynchronisation (MET-09).
    assert (
        client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage).status_code
        == 200
    )

    actions = {entree.action for entree in evenements_audit(db)}
    assert actions >= {
        audit.ACTION_COMPTE_LIAGE,
        audit.ACTION_DOCUMENT_IMPORT,
        audit.ACTION_DOCUMENT_STATUT,
        audit.ACTION_JSON_EDITION,
        audit.ACTION_JSON_RESYNCHRONISATION,
        audit.ACTION_TYPE_MODIFICATION,
    }
    # Chaque entrée désigne sa cible et son acteur : un journal sans cible est illisible.
    assert all(entree.cible_type and entree.cible_id for entree in evenements_audit(db))


def test_nfr04_aucune_constante_d_action_sans_site_d_appel_en_production() -> None:
    """Chaque action du vocabulaire est écrite quelque part dans `app/`, pas seulement testée.

    Le piège de couverture qu'a révélé l'audit : une constante utilisée uniquement comme
    étiquette dans les tests donne l'illusion d'une action journalisée.
    """
    sites = {source(chemin) for chemin in modules_applicatifs() if chemin.name not in {"audit.py"}}
    corpus = "\n".join(sites)

    orphelines = [nom for nom in dir(audit) if nom.startswith("ACTION_") and nom not in corpus]
    assert orphelines == [], f"actions sans site d'appel applicatif : {orphelines}"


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
    assert charge["items"][0]["cible_libelle"] == "Document"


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


def test_nfr04_le_journal_nomme_ses_acteurs_par_l_annuaire(
    client, entetes_manage, db: Session, noms_annuaire
) -> None:
    """Le nom de l'acteur est lu dans l'annuaire à la lecture, jamais stocké (NFR-05) ; une
    action système n'en a pas, un membre que l'annuaire ne connaît pas non plus."""
    ada, inconnu = "00000000-0000-4000-8000-00000000000a", "00000000-0000-4000-8000-00000000000b"
    noms_annuaire[ada] = "Ada Lovelace"
    for acteur_id in (ada, inconnu):
        audit.enregistrer(
            db,
            acteur_type=audit.ACTEUR_MEMBRE,
            acteur_id=acteur_id,
            action=audit.ACTION_JSON_RESYNCHRONISATION,
            cible_type="etude",
            cible_id="1",
        )
    audit.enregistrer_systeme(
        db, action=audit.ACTION_JSON_RESYNCHRONISATION, cible_type="etude", cible_id="1"
    )
    db.commit()

    reponse = client.get("/api/v1/audit", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    noms = {ligne["acteur_id"]: ligne["acteur_nom"] for ligne in reponse.json()["items"]}
    assert noms == {ada: "Ada Lovelace", inconnu: None, None: None}


def test_les_auteurs_du_journal_nommes_puis_le_systeme(
    client, entetes_manage, db: Session, noms_annuaire
) -> None:
    """Le filtre par auteur propose chaque membre présent au journal une seule fois, nommé par
    l'annuaire (les nommés par ordre alphabétique, accents compris, puis les autres), puis
    l'acteur système."""
    zoe, emile, inconnu = (f"00000000-0000-4000-8000-00000000000{c}" for c in "abc")
    noms_annuaire[zoe] = "Zoé Martin"
    noms_annuaire[emile] = "Émile Responsable DSI"
    for acteur_id in (zoe, inconnu, emile, zoe):
        audit.enregistrer(
            db,
            acteur_type=audit.ACTEUR_MEMBRE,
            acteur_id=acteur_id,
            action=audit.ACTION_JSON_RESYNCHRONISATION,
            cible_type="etude",
            cible_id="1",
        )
    audit.enregistrer_systeme(
        db, action=audit.ACTION_JSON_RESYNCHRONISATION, cible_type="etude", cible_id="1"
    )
    db.commit()

    reponse = client.get("/api/v1/audit/acteurs", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert [
        (a["acteur_id"], a["acteur_nom"], a["acteur_type_libelle"]) for a in reponse.json()
    ] == [
        (emile, "Émile Responsable DSI", "Membre"),
        (zoe, "Zoé Martin", "Membre"),
        (inconnu, None, "Membre"),
        (None, None, "Système"),
    ]


def test_le_journal_filtre_les_actions_systeme(
    client, entetes_manage, db: Session, principal_manage
) -> None:
    """`acteur_type=systeme` ne garde que les actions automatiques, qui n'ont pas d'identifiant
    d'acteur à filtrer."""
    audit.enregistrer_membre(
        db,
        principal_manage,
        action=audit.ACTION_JSON_RESYNCHRONISATION,
        cible_type="etude",
        cible_id="1",
    )
    audit.enregistrer_systeme(
        db, action=audit.ACTION_JSON_RESYNCHRONISATION, cible_type="etude", cible_id="2"
    )
    db.commit()

    reponse = client.get("/api/v1/audit", params={"acteur_type": "systeme"}, headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert [ligne["cible_id"] for ligne in reponse.json()["items"]] == ["2"]


def test_les_auteurs_du_journal_reserves_a_un_manage(client, entetes_read) -> None:
    """Comme le journal : ses auteurs sont des identifiants de membres."""
    assert client.get("/api/v1/audit/acteurs", headers=entetes_read).status_code == 403


def test_nfr04_acteur_systeme_sans_identifiant(db: Session) -> None:
    """NFR-04 : une action non imputable à un membre porte `acteur_id = NULL`, pas `""`."""
    audit.enregistrer_systeme(
        db, action=audit.ACTION_JSON_RESYNCHRONISATION, cible_type="etude", cible_id="1"
    )

    entree = evenements_audit(db)[0]
    assert entree.acteur_type == "systeme"
    assert entree.acteur_id is None

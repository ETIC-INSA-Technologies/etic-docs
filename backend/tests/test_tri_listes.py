"""Tri et recherche des listes paginées — études, documents, incohérences, journal d'audit.

Le contrat (`Literal` des schémas) et les services (tables `TRIS`) déclarent chacun les clés
de tri ; le premier test garde les deux alignés, les autres vérifient qu'une clé triée l'est
réellement, que les valeurs absentes vont en fin de liste et qu'une clé inconnue est refusée
plutôt qu'ignorée.
"""

from __future__ import annotations

from typing import get_args

import pytest
from sqlalchemy import select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from app.models import EvenementAudit, Incoherence
from app.schemas.audit import TriAudit
from app.schemas.document import TriDocuments
from app.schemas.etude import TriEtudes
from app.schemas.incoherence import NatureIncoherence, TriIncoherences
from app.services import audit, documents, etudes, incoherences
from app.services.tri import ACCENTUEES, SANS_ACCENT, motif_recherche, ordonner
from tests.aides import erreur, requetes_sql


def _numeros(reponse) -> list[str]:
    return [item["numero"] for item in reponse.json()["items"]]


@pytest.mark.parametrize(
    ("contrat", "service"),
    [
        (TriAudit, audit.TRIS),
        (TriEtudes, etudes.TRIS),
        (TriDocuments, documents.TRIS),
        (TriIncoherences, incoherences.TRIS),
    ],
    ids=["audit", "etudes", "documents", "incoherences"],
)
def test_les_cles_du_contrat_et_du_service_sont_les_memes(contrat, service) -> None:
    """Une clé exposée par l'OpenAPI sans colonne derrière lèverait un `KeyError` en prod."""
    assert set(get_args(contrat)) == set(service)


def test_motif_de_recherche_neutralise_les_jokers() -> None:
    assert motif_recherche("100%") == "%100\\%%"
    assert motif_recherche("a_b") == "%a\\_b%"


def test_table_sans_accent_rang_pour_rang() -> None:
    """`translate()` supprimerait les lettres sans correspondante : les deux chaînes vont
    ensemble, sans doublon (PostgreSQL garderait la première, Python la dernière)."""
    assert len(ACCENTUEES) == len(SANS_ACCENT) == len(set(ACCENTUEES))


# --- Études -------------------------------------------------------------------------------


def test_etudes_triees_par_identifiant_croissant(client, entetes_manage, make_etude) -> None:
    for numero in ("4117", "0421", "41171"):
        make_etude(numero=numero)

    reponse = client.get(
        "/api/v1/etudes", params={"tri": "numero", "sens": "asc"}, headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    assert _numeros(reponse) == ["0421", "4117", "41171"]


def test_etudes_tri_par_defaut_inchange(client, entetes_manage, make_etude) -> None:
    """Sans paramètre, l'ordre historique reste : identifiant décroissant, lexicographique."""
    for numero in ("0421", "41171", "4117"):
        make_etude(numero=numero)

    reponse = client.get("/api/v1/etudes", headers=entetes_manage)

    assert _numeros(reponse) == ["41171", "4117", "0421"]


def test_etudes_cle_de_tri_inconnue_refusee(client, entetes_manage) -> None:
    reponse = client.get("/api/v1/etudes", params={"tri": "couleur"}, headers=entetes_manage)

    assert reponse.status_code == 422
    assert erreur(reponse)["code"] == "validation_error"


def test_etudes_recherche_par_fragment_du_numero_ou_du_titre(
    client, entetes_manage, make_etude
) -> None:
    make_etude(numero="4036", hubspot_deal_id="1001", titre="Application de transition")
    make_etude(numero="3645", hubspot_deal_id="2002", titre="Flacons pour L’Oréal")
    make_etude(numero="4198", hubspot_deal_id="9936")

    def chercher(saisie: str) -> list[str]:
        reponse = client.get("/api/v1/etudes", params={"recherche": saisie}, headers=entetes_manage)
        return sorted(_numeros(reponse))

    assert chercher("36") == ["3645", "4036"]
    assert chercher("FLACON") == ["3645"]
    assert chercher("l'oreal") == ["3645"]
    assert chercher("1001") == []


# --- Documents ----------------------------------------------------------------------------


def test_documents_tries_par_nom_de_fichier(client, entetes_manage, make_document) -> None:
    for nom in ("c.pdf", "a.pdf", "b.pdf"):
        make_document(nom_fichier=nom)

    reponse = client.get(
        "/api/v1/documents", params={"tri": "nom_fichier", "sens": "asc"}, headers=entetes_manage
    )

    assert [item["nom_fichier"] for item in reponse.json()["items"]] == ["a.pdf", "b.pdf", "c.pdf"]


def test_documents_tries_par_code_de_type_via_la_jointure(
    client, entetes_manage, make_type_document, make_document
) -> None:
    facture = make_type_document(code="FA")
    convention = make_type_document(code="CX")
    make_document(type_document=facture)
    make_document(type_document=convention)

    reponse = client.get(
        "/api/v1/documents", params={"tri": "type_code", "sens": "asc"}, headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    assert [item["type_code"] for item in reponse.json()["items"]] == ["CX", "FA"]
    assert reponse.json()["total"] == 2


def test_documents_recherche_sur_le_nom_de_fichier(client, entetes_manage, make_document) -> None:
    make_document(nom_fichier="Convention 0421.pdf")
    make_document(nom_fichier="Facture 12.pdf")

    reponse = client.get(
        "/api/v1/documents", params={"recherche": "convention"}, headers=entetes_manage
    )

    assert [item["nom_fichier"] for item in reponse.json()["items"]] == ["Convention 0421.pdf"]


def test_documents_recherche_sans_accents(client, entetes_manage, make_document) -> None:
    make_document(nom_fichier="Procès-verbal Étude 0421.pdf")
    make_document(nom_fichier="Facture 12.pdf")

    for saisie in ("proces-verbal etude", "PROCÈS", "Étude"):
        reponse = client.get(
            "/api/v1/documents", params={"recherche": saisie}, headers=entetes_manage
        )
        noms = [item["nom_fichier"] for item in reponse.json()["items"]]
        assert noms == ["Procès-verbal Étude 0421.pdf"], saisie


# --- Incohérences -------------------------------------------------------------------------


def test_incoherences_triees_par_etude_les_orphelines_en_dernier(
    client, entetes_manage, make_etude, db: Session
) -> None:
    """Jointure externe : une incohérence sans étude ne disparaît pas, elle ferme la liste."""
    tardive = make_etude(numero="4117")
    precoce = make_etude(numero="0421")
    db.add_all(
        [
            Incoherence(nature="numero_divergent", hubspot_deal_id="D-1", etude_id=tardive.id),
            Incoherence(nature="identifiant_en_double", hubspot_deal_id="D-2", etude_id=None),
            Incoherence(nature="numero_divergent", hubspot_deal_id="D-3", etude_id=precoce.id),
        ]
    )
    db.commit()

    reponse = client.get(
        "/api/v1/incoherences",
        params={"tri": "etude_numero", "sens": "asc"},
        headers=entetes_manage,
    )

    assert reponse.status_code == 200, reponse.text
    assert [item["etude_numero"] for item in reponse.json()["items"]] == ["0421", "4117", None]


def test_incoherences_triees_dans_l_ordre_ou_les_traiter(
    client, entetes_manage, make_etude, db: Session
) -> None:
    """« À traiter » de la fiche : celle qui bloque le plus d'abord, quelle que soit la date."""
    etude = make_etude(numero="0421")
    db.add_all(
        [
            Incoherence(nature=nature, hubspot_deal_id=f"D-{rang}", etude_id=etude.id)
            for rang, nature in enumerate(
                ("livrables_a_rattacher", "contenu_incoherent", "numero_divergent")
            )
        ]
    )
    db.commit()

    reponse = client.get(
        "/api/v1/incoherences",
        params={"etude": etude.id, "tri": "priorite", "sens": "asc"},
        headers=entetes_manage,
    )

    assert reponse.status_code == 200, reponse.text
    assert [item["nature"] for item in reponse.json()["items"]] == [
        "numero_divergent",
        "contenu_incoherent",
        "livrables_a_rattacher",
    ]


def test_l_ordre_de_traitement_range_chaque_nature() -> None:
    assert set(incoherences.ORDRE_DE_TRAITEMENT) == set(get_args(NatureIncoherence))


# --- Journal d'audit ----------------------------------------------------------------------


def test_audit_trie_par_action_croissante(client, entetes_manage, make_document) -> None:
    document = make_document()
    client.patch(
        f"/api/v1/documents/{document.id}/statut", json={"statut": "envoye"}, headers=entetes_manage
    )
    client.put(
        "/api/v1/parametres/pourcentage.eco_participation_defaut",
        json={"valeur": 4},
        headers=entetes_manage,
    )

    reponse = client.get(
        "/api/v1/audit", params={"tri": "action", "sens": "asc"}, headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    actions = [item["action"] for item in reponse.json()["items"]]
    assert actions == sorted(actions)
    assert len(actions) >= 2


def test_audit_cle_de_tri_inconnue_refusee(client, entetes_manage) -> None:
    reponse = client.get("/api/v1/audit", params={"tri": "details"}, headers=entetes_manage)

    assert reponse.status_code == 422


def test_documents_filtre_et_tri_sur_la_meme_table_jointe(
    client, entetes_manage, catalogue_tri
) -> None:
    """Le filtre passe par une sous-requête sur la table que le tri joint : les deux se cumulent
    sans que la sous-requête soit corrélée à la jointure (ce qui viderait son `FROM`)."""
    par_etude = client.get(
        "/api/v1/documents",
        params={"etude_numero": "0421", "tri": "etude_numero", "sens": "asc"},
        headers=entetes_manage,
    )
    par_type = client.get(
        "/api/v1/documents",
        params={"type": "FA", "tri": "type_code", "sens": "desc", "etude_numero": "0421"},
        headers=entetes_manage,
    )

    assert par_etude.status_code == 200, par_etude.text
    assert {item["etude_numero"] for item in par_etude.json()["items"]} == {"0421"}
    assert par_etude.json()["total"] == 2
    assert par_type.status_code == 200, par_type.text
    assert [item["type_code"] for item in par_type.json()["items"]] == ["FA"]


@pytest.fixture
def catalogue_tri(make_etude, make_type_document, make_document) -> None:
    etude_a = make_etude(numero="0421")
    etude_b = make_etude(numero="0422")
    convention = make_type_document(code="CX")
    facture = make_type_document(code="FA")
    make_document(etude=etude_a, type_document=convention)
    make_document(etude=etude_a, type_document=facture)
    make_document(etude=etude_b, type_document=convention)


# --- Coût du tri et de la pagination ------------------------------------------------------


def _order_by_postgresql(ordre) -> str:
    """`ORDER BY` tel que PostgreSQL le recevrait — c'est lui qui choisit (ou non) l'index."""
    return str(
        select(EvenementAudit.id).order_by(*ordre).compile(dialect=postgresql.dialect())
    ).split("ORDER BY", 1)[1]


def test_nulls_last_seulement_la_ou_un_null_peut_survenir() -> None:
    """`DESC NULLS LAST` n'est pas l'ordre inverse d'un B-tree : sur une colonne `NOT NULL`,
    la clause ne change rien au résultat mais oblige PostgreSQL à trier toute la table."""
    horodatage = _order_by_postgresql(
        ordonner(audit.TRIS, tri="horodatage", sens="desc", departage=EvenementAudit.id)
    )
    acteur = _order_by_postgresql(
        ordonner(audit.TRIS, tri="acteur_id", sens="asc", departage=EvenementAudit.id)
    )
    levee = _order_by_postgresql(
        ordonner(incoherences.TRIS, tri="levee_at", sens="desc", departage=Incoherence.id)
    )
    par_etude = _order_by_postgresql(
        ordonner(incoherences.TRIS, tri="etude_numero", sens="asc", departage=Incoherence.id)
    )

    assert "NULLS" not in horodatage
    assert "horodatage DESC" in horodatage
    assert "NULLS LAST" in acteur
    assert "NULLS LAST" in levee
    # Colonne `NOT NULL`, mais lue à travers une jointure externe : le `NULL` y est possible.
    assert "NULLS LAST" in par_etude


@pytest.mark.parametrize("tri", ["etude_numero", "type_code", "created_at"])
def test_documents_une_seule_jointure_par_table(client, entetes_manage, catalogue_tri, tri) -> None:
    """Le tri par libellé réutilise sa jointure pour charger la relation (`contains_eager`)
    au lieu d'en poser une seconde, sous alias, sur la même table."""
    with requetes_sql() as requetes:
        reponse = client.get("/api/v1/documents", params={"tri": tri}, headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert {item["etude_numero"] for item in reponse.json()["items"]} == {"0421", "0422"}
    assert {item["type_code"] for item in reponse.json()["items"]} == {"CX", "FA"}
    # Puis des chargements groupés pour toute la page (§15.14) : les types d'avenant de chaque
    # type, les avenants des lignes — jamais une requête par ligne. Sans avenant dans la page,
    # aucun document d'origine à lire. Enfin les derniers dossiers de signature (SIG-09).
    comptage, page, *avenants, dossiers = requetes
    assert len(avenants) == 2
    assert "DOSSIERS_SIGNATURE" in dossiers.upper()
    assert comptage.upper().startswith("SELECT COUNT(*)")
    assert "JOIN" not in comptage.upper()
    assert page.upper().count("JOIN ETUDES") == 1
    assert page.upper().count("JOIN TYPES_DOCUMENT") == 1


def test_export_une_seule_jointure_sur_les_etudes(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot
) -> None:
    etude = make_etude()
    transaction_hubspot(proprietes={"amount": ""})
    contacts_hubspot()
    ecriture = client.put(
        f"/api/v1/etudes/{etude.id}/json",
        json={"payload": {}, "confirmation": True},
        headers=entetes_manage,
    )
    assert ecriture.status_code == 200, ecriture.text

    with requetes_sql() as requetes:
        reponse = client.get("/api/v1/etudes/export", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["nombre"] == 1
    assert [requete.upper().count("JOIN ETUDES") for requete in requetes] == [1]

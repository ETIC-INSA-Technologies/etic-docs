"""Explorateur de documents et cycle de vie — ADM-01, DATA-03, INT-04.

ADM-01 exige des filtres **combinables** ; le test le prouve en croisant les quatre — étude,
type, statut et intervenant (MET-16) —, pas en les vérifiant un par un. DATA-03 est repris ici
au niveau de l'API : la machine à états n'a d'intérêt que si le endpoint la respecte.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.services import statuts_document
from tests.aides import erreur, evenements_audit

#: Intervenants du catalogue, par leur seul identifiant de contact HubSpot (MET-18) : la base
#: n'en connaît rien d'autre, et le filtre d'ADM-01 porte sur cet identifiant.
CONTACT_JEANNE = "CONTACT-1"
CONTACT_PAUL = "CONTACT-2"


@pytest.fixture
def catalogue(make_etude, make_type_document, type_reference, make_document) -> dict[str, object]:
    """Trois études, trois types, six documents — de quoi croiser tous les filtres.

    Les deux récapitulatifs de mission vivent sur une **troisième** étude : le filtre
    intervenant se croise ainsi avec les autres sans changer ce que les autres retournent
    seuls.
    """
    etude_a = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    etude_b = make_etude(numero="0422", hubspot_deal_id="DEAL-0422")
    etude_c = make_etude(numero="0423", hubspot_deal_id="DEAL-0423")
    convention = type_reference("CE")
    facture = make_type_document(code="FA", famille="tresorerie", role_destinataire="payeur")
    recapitulatif = type_reference("RM")

    return {
        "etude_a": etude_a,
        "etude_b": etude_b,
        "etude_c": etude_c,
        "ce": convention,
        "fa": facture,
        "rm": recapitulatif,
        "a_ce_brouillon": make_document(etude=etude_a, type_document=convention),
        "a_ce_envoye": make_document(etude=etude_a, type_document=convention, statut="envoye"),
        "a_fa_brouillon": make_document(etude=etude_a, type_document=facture),
        "b_ce_brouillon": make_document(etude=etude_b, type_document=convention),
        "c_rm_jeanne": make_document(
            etude=etude_c, type_document=recapitulatif, hubspot_contact_id=CONTACT_JEANNE
        ),
        "c_rm_paul": make_document(
            etude=etude_c,
            type_document=recapitulatif,
            statut="envoye",
            hubspot_contact_id=CONTACT_PAUL,
        ),
    }


def _ids(reponse) -> set[int]:
    return {item["id"] for item in reponse.json()["items"]}


# --- ADM-01 : filtres combinables -----------------------------------------------------------


def test_adm01_sans_filtre_tout_est_liste(client, entetes_manage, catalogue) -> None:
    """ADM-01 : l'explorateur sert tout par défaut, avec le total avant pagination."""
    reponse = client.get("/api/v1/documents", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["total"] == 6
    assert len(reponse.json()["items"]) == 6


#: Cas d'ADM-01 : (nom, filtres, documents attendus du `catalogue`).
CAS_FILTRES: list[tuple[str, dict[str, str], set[str]]] = [
    ("etude", {"etude": "{etude_a}"}, {"a_ce_brouillon", "a_ce_envoye", "a_fa_brouillon"}),
    ("etude_numero", {"etude_numero": "0421"}, {"a_ce_brouillon", "a_ce_envoye", "a_fa_brouillon"}),
    ("etude_numero-autre", {"etude_numero": "0422"}, {"b_ce_brouillon"}),
    ("type-CE", {"type": "CE"}, {"a_ce_brouillon", "a_ce_envoye", "b_ce_brouillon"}),
    ("type-FA", {"type": "FA"}, {"a_fa_brouillon"}),
    (
        "statut-brouillon",
        {"statut": "brouillon"},
        {"a_ce_brouillon", "a_fa_brouillon", "b_ce_brouillon", "c_rm_jeanne"},
    ),
    ("statut-envoye", {"statut": "envoye"}, {"a_ce_envoye", "c_rm_paul"}),
    ("etude+type", {"etude_numero": "0421", "type": "CE"}, {"a_ce_brouillon", "a_ce_envoye"}),
    (
        "etude+statut",
        {"etude_numero": "0421", "statut": "brouillon"},
        {"a_ce_brouillon", "a_fa_brouillon"},
    ),
    ("type+statut", {"type": "CE", "statut": "brouillon"}, {"a_ce_brouillon", "b_ce_brouillon"}),
    (
        "etude+type+statut",
        {"etude": "{etude_a}", "type": "CE", "statut": "brouillon"},
        {"a_ce_brouillon"},
    ),
    ("combinaison-vide", {"etude_numero": "0421", "type": "CE", "statut": "signe"}, set()),
    ("cles-contradictoires", {"etude": "{etude_b}", "etude_numero": "0421"}, set()),
    ("intervenant-jeanne", {"intervenant": CONTACT_JEANNE}, {"c_rm_jeanne"}),
    ("intervenant-paul", {"intervenant": CONTACT_PAUL}, {"c_rm_paul"}),
    ("intervenant-inconnu", {"intervenant": "CONTACT-INCONNU"}, set()),
    (
        "etude+intervenant",
        {"etude_numero": "0423", "intervenant": CONTACT_JEANNE},
        {"c_rm_jeanne"},
    ),
    (
        "etude+intervenant-sans-croisement",
        {"etude_numero": "0421", "intervenant": CONTACT_JEANNE},
        set(),
    ),
    ("type+intervenant", {"type": "RM", "intervenant": CONTACT_PAUL}, {"c_rm_paul"}),
    ("intervenant+statut", {"intervenant": CONTACT_PAUL, "statut": "brouillon"}, set()),
    (
        "etude+type+statut+intervenant",
        {"etude": "{etude_c}", "type": "RM", "statut": "envoye", "intervenant": CONTACT_PAUL},
        {"c_rm_paul"},
    ),
    (
        "intervenant-sur-famille-sans-intervenant",
        {"type": "CE", "intervenant": CONTACT_JEANNE},
        set(),
    ),
]


def test_adm01_filtres_combinables(client, entetes_manage, catalogue, subtests) -> None:
    """ADM-01 : `etude` / `etude_numero` / `type` / `statut` / `intervenant` se cumulent et
    s'intersectent. Un seul `catalogue` pour tous les cas : sous-tests, chacun rapporté à part."""
    etudes = {
        nom: catalogue[nom].id  # type: ignore[attr-defined]
        for nom in ("etude_a", "etude_b", "etude_c")
    }
    for cas, filtres, attendus in CAS_FILTRES:
        with subtests.test(cas=cas):
            params = {cle: valeur.format(**etudes) for cle, valeur in filtres.items()}

            reponse = client.get("/api/v1/documents", params=params, headers=entetes_manage)

            assert reponse.status_code == 200, (cas, reponse.text)
            ids_attendus = {catalogue[cle].id for cle in attendus}  # type: ignore[attr-defined]
            assert _ids(reponse) == ids_attendus, cas
            assert reponse.json()["total"] == len(attendus), cas


def test_adm01_document_porte_type_code_et_etude_numero(client, entetes_manage, catalogue) -> None:
    """ADM-01 : chaque ligne porte le code du type et le numéro d'étude, pas des clés techniques."""
    reponse = client.get("/api/v1/documents", params={"type": "FA"}, headers=entetes_manage)

    assert reponse.status_code == 200
    document = reponse.json()["items"][0]
    assert document["type_code"] == "FA"
    assert document["etude_numero"] == "0421"


def test_met16_seul_un_document_intervenant_porte_un_intervenant(
    client, entetes_manage, catalogue
) -> None:
    """MET-16 : l'explorateur sert l'identifiant de contact d'un document intervenant, et `null`
    pour les autres familles — jamais un nom (MET-18)."""
    charge = client.get("/api/v1/documents", headers=entetes_manage).json()["items"]
    intervenants = {ligne["type_code"]: ligne["hubspot_contact_id"] for ligne in charge}

    assert intervenants["CE"] is None
    assert intervenants["FA"] is None
    assert intervenants["RM"] in {CONTACT_JEANNE, CONTACT_PAUL}
    assert not any("Jeanne" in str(valeur) for ligne in charge for valeur in ligne.values())


def test_int04_lien_drive_deduit_et_aucun_contenu_binaire(
    client, entetes_manage, catalogue
) -> None:
    """INT-04 : la base ne sert que des métadonnées ; le lien Drive est déduit de l'identifiant."""
    reponse = client.get("/api/v1/documents", params={"type": "FA"}, headers=entetes_manage)

    document = reponse.json()["items"][0]
    assert document["lien_drive"].startswith("https://drive.google.com/open?id=")
    assert document["drive_file_id"] in document["lien_drive"]
    assert "contenu" not in document


def test_adm01_statut_inconnu_signale_au_lieu_de_liste_vide(client, entetes_manage):
    """ADM-01 : une faute de frappe dans un filtre doit se voir, pas produire un vide trompeur."""
    reponse = client.get("/api/v1/documents", params={"statut": "brouilon"}, headers=entetes_manage)

    assert reponse.status_code == 422
    assert erreur(reponse)["code"] == "validation_error"


def test_adm01_numero_d_etude_mal_forme_refuse(client, entetes_manage) -> None:
    """ADM-01/MET-13 : `etude_numero` est un numéro à 4 chiffres, pas un texte libre."""
    reponse = client.get("/api/v1/documents", params={"etude_numero": "42"}, headers=entetes_manage)

    assert reponse.status_code == 422


def test_adm01_pagination(client, entetes_manage, catalogue) -> None:
    """ADM-01 : `total` est le total **avant** découpage — seul chiffre non déductible."""
    reponse = client.get(
        "/api/v1/documents", params={"limit": 2, "offset": 1}, headers=entetes_manage
    )

    charge = reponse.json()
    assert charge["total"] == 6
    assert len(charge["items"]) == 2
    assert (charge["limit"], charge["offset"]) == (2, 1)


# --- DATA-03 au niveau de l'API ---------------------------------------------------------------


def test_data03_transition_valide_par_l_api(client, entetes_manage, catalogue, db: Session) -> None:
    """DATA-03 : `brouillon → envoye` est appliqué et persisté."""
    document = catalogue["a_ce_brouillon"]

    reponse = client.patch(
        f"/api/v1/documents/{document.id}/statut",  # type: ignore[attr-defined]
        json={"statut": "envoye"},
        headers=entetes_manage,
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["statut"] == "envoye"
    # La réponse porte les transitions depuis le NOUVEAU statut : l'admin s'en sert telle quelle.
    assert reponse.json()["transitions_possibles"] == ["signe"]
    db.expire_all()
    assert db.get(type(document), document.id).statut == "envoye"  # type: ignore[attr-defined]


def test_data03_l_explorateur_expose_les_transitions_admissibles(
    client, entetes_manage, catalogue, make_document
) -> None:
    """DATA-03 : chaque document listé porte les statuts atteignables depuis le sien.

    L'admin ne propose que ces transitions-là, sans recopier la machine à états ; `signe`,
    état final, n'en porte aucune.
    """
    make_document(etude=catalogue["etude_b"], type_document=catalogue["fa"], statut="signe")

    reponse = client.get("/api/v1/documents", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    par_statut = {item["statut"]: item["transitions_possibles"] for item in reponse.json()["items"]}
    assert par_statut == {"brouillon": ["envoye"], "envoye": ["signe"], "signe": []}


def test_data03_transition_refusee_par_l_api(client, entetes_manage, catalogue, db) -> None:
    """DATA-03 : retour arrière refusé — 409 `invalid_status_transition`, rien n'est écrit."""
    document = catalogue["a_ce_envoye"]

    reponse = client.patch(
        f"/api/v1/documents/{document.id}/statut",  # type: ignore[attr-defined]
        json={"statut": "brouillon"},
        headers=entetes_manage,
    )

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["code"] == "invalid_status_transition"
    assert corps["details"]["statut_actuel"] == "envoye"
    assert corps["details"]["transitions_possibles"] == ["signe"]

    db.expire_all()
    assert db.get(type(document), document.id).statut == "envoye"  # type: ignore[attr-defined]
    assert list(evenements_audit(db)) == []


def test_data03_statut_hors_contrat_refuse_par_le_schema(client, entetes_manage, catalogue):
    """DATA-03 : `statut` est un `Literal` du contrat public — pas un texte libre."""
    document = catalogue["a_ce_brouillon"]

    reponse = client.patch(
        f"/api/v1/documents/{document.id}/statut",  # type: ignore[attr-defined]
        json={"statut": "archive"},
        headers=entetes_manage,
    )

    assert reponse.status_code == 422
    assert erreur(reponse)["code"] == "validation_error"


def test_le_passage_a_signe_pose_la_date_de_signature_presumee(
    client, entetes_manage, make_document, db: Session, monkeypatch
):
    """§15.16 : le document signé est daté du jour où il passe à `signe`, et lui seul."""
    aujourd_hui = date(2026, 10, 19)
    monkeypatch.setattr(
        statuts_document, "maintenant", lambda: datetime(2026, 10, 19, 23, 59, tzinfo=UTC)
    )
    document = make_document(statut="brouillon")
    chemin = f"/api/v1/documents/{document.id}/statut"

    client.patch(chemin, json={"statut": "envoye"}, headers=entetes_manage).raise_for_status()
    db.refresh(document)
    assert document.signe_le is None

    client.patch(chemin, json={"statut": "signe"}, headers=entetes_manage).raise_for_status()
    db.refresh(document)
    assert document.signe_le == aujourd_hui
    assert [e.details["signe_le"] for e in evenements_audit(db)] == [None, str(aujourd_hui)]


def test_un_document_signe_sans_date_est_refuse_par_la_base(make_document, db: Session):
    """`ck_documents_signe_le` : signé et daté vont ensemble, dans les deux sens."""
    signe = make_document(statut="signe")
    signe.signe_le = None
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    brouillon = make_document(statut="brouillon")
    brouillon.signe_le = date(2026, 9, 1)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_gen06_un_seul_brouillon_genere_par_cible(make_document, db: Session):
    """`uq_documents_brouillon_genere` : un brouillon **généré** par étude, type et cible —
    intervenant, livrable, document d'origine, `NULL` compris. Un brouillon importé, un document
    envoyé, une autre cible n'y comptent pas."""
    premier = make_document(statut="brouillon")
    premier.origine = "genere"
    db.commit()

    def _autre(*, statut: str = "brouillon", origine: str = "genere", **cible: object):
        document = make_document(
            etude=premier.etude, type_document=premier.type_document, statut=statut
        )
        document.origine = origine
        for champ, valeur in cible.items():
            setattr(document, champ, valeur)
        return document

    _autre(origine="importe")
    _autre(statut="envoye")
    _autre(hubspot_contact_id="C-1")
    _autre(livrable_id="L-1")
    db.commit()

    _autre()
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    _autre(hubspot_contact_id="C-1")
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_document_inexistant_donne_404(client, entetes_manage) -> None:
    """Un identifiant inconnu produit un 404 explicite, pas un 500."""
    reponse = client.patch(
        "/api/v1/documents/999999/statut", json={"statut": "envoye"}, headers=entetes_manage
    )

    assert reponse.status_code == 404
    assert erreur(reponse)["code"] == "not_found"


def test_adm01_filtre_par_identifiant_de_bon_de_commande(
    client, entetes_manage, make_etude, make_document
):
    """§5.1.1 : un BC a un identifiant de 5 chiffres ou plus — l'explorateur doit le filtrer."""
    convention = make_etude(numero="4117", type_contrat="CC")
    bon = make_etude(numero="41171", type_contrat="BC", convention_cadre=convention)
    make_document(etude=bon, nom_fichier="bon.pdf")
    make_document(etude=convention, nom_fichier="cadre.pdf")

    reponse = client.get(
        "/api/v1/documents", params={"etude_numero": "41171"}, headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    assert [ligne["nom_fichier"] for ligne in reponse.json()["items"]] == ["bon.pdf"]


def test_data03_deux_transitions_concurrentes_n_en_appliquent_qu_une(
    catalogue, db: Session, principal_manage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Deux `brouillon → envoye` simultanés : un seul passe, une seule entrée d'audit.

    La course est rejouée de façon déterministe : l'autre requête écrit `envoye` **entre** la
    lecture du statut et l'écriture de celle-ci. Sans mise à jour conditionnelle, la seconde
    transition, validée contre un statut périmé, passait aussi — deux audits `document.statut`
    pour un seul changement réel, et un `envoye → envoye` que la machine à états interdit.
    """
    from sqlalchemy import update

    from app.core.errors import AppError
    from app.models import Document
    from app.services import documents, statuts_document

    document = catalogue["a_ce_brouillon"]
    verifier = statuts_document.verifier_transition

    def verifier_puis_perdre_la_course(*, depuis: str, vers: str) -> str:
        arrivee = verifier(depuis=depuis, vers=vers)
        # La requête concurrente valide la même transition, sans passer par l'ORM.
        db.execute(
            update(Document.__table__)
            .where(Document.__table__.c.id == document.id)  # type: ignore[attr-defined]
            .values(statut=arrivee)
        )
        return arrivee

    monkeypatch.setattr(statuts_document, "verifier_transition", verifier_puis_perdre_la_course)

    with pytest.raises(AppError) as capture:
        documents.changer_statut(
            db,
            document_id=document.id,  # type: ignore[attr-defined]
            statut="envoye",
            principal=principal_manage,
        )

    assert capture.value.http_status == 409
    assert capture.value.code == "invalid_status_transition"
    assert capture.value.details["statut_actuel"] == "envoye"
    assert list(evenements_audit(db, action="document.statut")) == []

"""Documents de livrable — le PVFR désigne un livrable de l'étude (MET-20, ADM-02, GEN-03, GEN-06).

Critère d'acceptation de MET-20 : « import ou génération d'un PVFR sans livrable, ou pour un
livrable inconnu → refus explicite ; un PVFR généré pour L2 désigne toujours le même livrable
après un renommage ; le livrable d'un PVFR retiré du JSON → signalement qui nomme le PVFR,
régénération de ce PVFR refusée, génération des autres documents possible ; rattaché par l'admin
à un autre livrable → signalement levé ; un document d'une autre cible ne désigne aucun
livrable. » S'y ajoutent la section « Livrables » de la carte, les balises `livrable.*` et la
restauration d'un livrable cité par un PVFR.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.models import Document
from app.services import (
    audit,
    contexte_etude,
    documents,
    incoherences,
    resolution_balises,
    statuts_document,
)
from app.services.resolution_balises import ContexteLivrable
from tests import VARIABLES
from tests.aides import erreur, evenements_audit, rattacher_balise
from tests.aides_generation import _simuler
from tests.conftest import CHEMIN_CARTE_CONTEXTE, CHEMIN_CARTE_RESUME
from tests.reglages_generation import contexte_generation

DOCUMENTS = "/api/v1/documents"
GENERATION = "/api/v1/generation"
CHEMIN_CARTE_GENERATION = "/api/v1/carte/generation"
RACINE_DRIVE = VARIABLES["GOOGLE_SHARED_DRIVE_ID"]
DEAL = "DEAL-0421"

#: Transaction cohérente avec 30 JEH facturés à 410 € (`test_phases_livrables.py`).
TRANSACTION = {
    "amount": "13790",
    "montant_total_sans_frais": "12300",
    "frais_de_gestion": "1360",
    "eco_participation": "130",
    "date_signature": "2026-01-07",
    "date_de_fin": "2026-04-29",
}
CONTACTS = (("C-1", ("Signataire",), {"firstname": "Paul", "lastname": "Durand"}),)
PHASES = [{"numero": 1, "titre": "Réalisation", "nb_jeh": 30, "prix_jeh": 410.0}]
LIVRABLES = [
    {"nom": "Maquettes", "phase": 1, "format": "PDF"},
    {"nom": "Site", "phase": 1, "format": "Web"},
]


@pytest.fixture(autouse=True)
def _sources(transaction_hubspot, contacts_hubspot, entreprise_hubspot, officiers_annuaire) -> None:
    transaction_hubspot(proprietes=TRANSACTION)
    contacts_hubspot(CONTACTS)
    entreprise_hubspot("E-1", proprietes={"name": "Cliente SA"})
    officiers_annuaire()


def _lire(client, entetes, etude_id: int) -> dict[str, Any]:
    reponse = client.get(f"/api/v1/etudes/{etude_id}/json", headers=entetes)
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def _editer(client, entetes, etude_id: int, modifier, *, lu: dict[str, Any] | None = None) -> Any:
    """`PUT` du JSON d'étude, `modifier` appliqué au payload `lu` (relu s'il n'est pas donné)."""
    lu = lu or _lire(client, entetes, etude_id)
    return client.put(
        f"/api/v1/etudes/{etude_id}/json",
        json={
            "payload": modifier(lu["payload"]),
            "confirmation": True,
            "updated_at_lu": lu["updated_at"],
        },
        headers=entetes,
    )


@pytest.fixture
def etude(client, entetes_manage, make_etude):
    """Une étude synchronisée, avec une phase et deux livrables identifiés : L1 et L2."""
    etude = make_etude(numero="0421", hubspot_deal_id=DEAL)
    reponse = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage)
    assert reponse.status_code == 200, reponse.text
    # La resynchronisation rend le JSON d'étude comme sa lecture : pas de `GET` de plus.
    reponse = _editer(
        client,
        entetes_manage,
        etude.id,
        lambda payload: {**payload, "phases": PHASES, "livrables": LIVRABLES},
        lu=reponse.json(),
    )
    assert reponse.status_code == 200, reponse.text
    return etude


def _ids(client, entetes, etude_id: int) -> list[str]:
    return [livrable["id"] for livrable in _lire(client, entetes, etude_id)["payload"]["livrables"]]


@pytest.fixture
def type_pvfr(db: Session, type_reference, drive_simule):
    """Le PVFR de référence, template à balises de livrable."""
    type_document = type_reference(
        "PVFR",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle PVFR",
            racine=RACINE_DRIVE,
            texte="PV {{numero}} FR{{num_liv}} — {{liv_nom}} ({{liv_format}}, phase {{liv_phase}})",
        ),
    )
    rattacher_balise(db, type_document, "numero", "etude.numero")
    rattacher_balise(db, type_document, "num_liv", "livrable.numero")
    rattacher_balise(db, type_document, "liv_nom", "livrable.nom")
    rattacher_balise(db, type_document, "liv_format", "livrable.format")
    rattacher_balise(db, type_document, "liv_phase", "livrable.phase")
    return type_document


@pytest.fixture
def type_ce(db: Session, type_reference, drive_simule):
    type_document = type_reference(
        "CE",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle CE", racine=RACINE_DRIVE, texte="Convention {{numero}}."
        ),
    )
    rattacher_balise(db, type_document, "numero", "etude.numero")
    return type_document


def _importer(client, entetes, etude, type_document, **champs):
    donnees = {"etude_id": etude.id, "type_document_id": type_document.id, "statut": "brouillon"}
    donnees |= champs
    if donnees["statut"] == "signe":
        donnees.setdefault("signe_le", "2026-01-15")
    return client.post(
        DOCUMENTS,
        headers=entetes,
        files={"fichier": ("pv.pdf", b"%PDF-1.7 pv", "application/pdf")},
        data=donnees,
    )


def _generer(client, entetes, etude, type_document, **champs):
    return client.post(
        GENERATION,
        json={"etude_id": etude.id, "type_document_id": type_document.id, **champs},
        headers=entetes,
    )


def _refus(reponse) -> str:
    assert reponse.status_code == 422, reponse.text
    (motif,) = erreur(reponse)["details"]["errors"]
    assert motif["loc"] == ["body", "livrable_id"]
    return motif["type"]


def _rien_depose(drive_simule) -> bool:
    """Seul le template du PVFR est sur le Drive : le fichier importé n'y a pas été déposé."""
    return all(fichier["name"] != "pv.pdf" for fichier in drive_simule.fichiers)


def _orphelins(db: Session) -> list[dict[str, Any]]:
    db.expire_all()
    for incoherence in incoherences.ouvertes_pour_transaction(db, DEAL):
        if incoherence.nature == "livrables_a_rattacher":
            valeurs = incoherence.details["valeurs"]
            return (valeurs.get("livrable_pvfr_orphelin") or {}).get("documents", [])
    return []


# --- Import (ADM-02) ----------------------------------------------------------------------


def test_met20_un_pvfr_importe_sans_livrable_est_refuse_sans_rien_deposer(
    client, entetes_manage, etude, type_pvfr, drive_simule
):
    assert _refus(_importer(client, entetes_manage, etude, type_pvfr)) == "livrable_obligatoire"
    assert _rien_depose(drive_simule)


def test_met20_un_pvfr_importe_pour_un_livrable_inconnu_est_refuse(
    client, entetes_manage, etude, type_pvfr, drive_simule
):
    reponse = _importer(client, entetes_manage, etude, type_pvfr, livrable_id="deadbeef")

    assert _refus(reponse) == "livrable_inconnu"
    assert _rien_depose(drive_simule)


def test_met20_un_document_d_une_autre_cible_ne_designe_aucun_livrable(
    client, entetes_manage, etude, type_ce, drive_simule
):
    (premier, _) = _ids(client, entetes_manage, etude.id)

    reponse = _importer(client, entetes_manage, etude, type_ce, livrable_id=premier)

    assert _refus(reponse) == "livrable_non_attendu"


def test_met20_un_pvfr_importe_designe_son_livrable(
    client, entetes_manage, etude, type_pvfr, drive_simule, db: Session
):
    (_, second) = _ids(client, entetes_manage, etude.id)

    reponse = _importer(client, entetes_manage, etude, type_pvfr, livrable_id=second)

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["livrable"] == {"id": second, "numero": 2, "nom": "Site"}
    assert reponse.json()["nom_fichier"].startswith("0421 - PVFR L2 - "), "§15.29"
    assert db.get(Document, reponse.json()["id"]).livrable_id == second
    (entree,) = evenements_audit(db, action=audit.ACTION_DOCUMENT_IMPORT)
    assert entree.details["livrable_id"] == second


def _pvfr(db: Session, etude, type_pvfr, livrable_id: str, **champs: Any) -> Document:
    """Un PVFR référencé en base sans passer par l'API — celui d'un geste concurrent."""
    document = Document(
        etude_id=etude.id,
        type_document_id=type_pvfr.id,
        drive_file_id=champs.pop("drive_file_id", f"pv-{livrable_id}"),
        nom_fichier="PV concurrent",
        statut="brouillon",
        origine=champs.pop("origine", "importe"),
        livrable_id=livrable_id,
        **champs,
    )
    db.add(document)
    db.flush()
    return document


def test_seul_un_pvfr_envoye_ou_signe_fait_la_piece_de_validation(
    client, entetes_manage, etude, type_pvfr, db: Session
):
    """§15.29 : la pièce de validation d'un livrable est son PVFR envoyé en signature ou signé,
    le PVF sinon. Un brouillon n'en est pas une."""
    premier, second = _ids(client, entetes_manage, etude.id)
    pv_premier = _pvfr(db, etude, type_pvfr, premier)
    pv_second = _pvfr(db, etude, type_pvfr, second)
    pv_second.statut = "envoye"
    db.flush()
    assert documents.livrables_avec_pvfr(db, etude) == {second}

    pv_premier.statut = "signe"
    pv_premier.signe_le = statuts_document.signe_le("signe")
    db.flush()
    assert documents.livrables_avec_pvfr(db, etude) == {premier, second}
    assert contexte_etude.lire_contexte_generation(db, etude).livrables_avec_pvfr == {
        premier,
        second,
    }


def _deja_documente(reponse) -> dict[str, Any]:
    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["raison"] == "livrable_deja_documente"
    return corps


@pytest.mark.parametrize("statut", ["brouillon", "signe"])
def test_met20_un_second_pvfr_importe_sur_un_livrable_documente_est_refuse(
    client, entetes_manage, etude, type_pvfr, drive_simule, db: Session, statut
):
    """Un document vivant par livrable (décision du 2026-10-21) : L1 a son PVFR, quel qu'en soit
    le statut ; un second importé pour L1 est refusé avant tout dépôt. L2, libre, l'accepte.
    Le contrôle ne filtre aucun statut : les deux extrêmes suffisent à détecter un filtre."""
    premier, second = _ids(client, entetes_manage, etude.id)
    existant = _importer(
        client, entetes_manage, etude, type_pvfr, livrable_id=premier, statut=statut
    )
    assert existant.status_code == 201, existant.text
    deposes = len(drive_simule.fichiers)

    corps = _deja_documente(
        _importer(client, entetes_manage, etude, type_pvfr, livrable_id=premier)
    )

    assert "L1" in corps["message"]
    assert corps["details"]["document_existant_id"] == existant.json()["id"]
    assert len(drive_simule.fichiers) == deposes
    assert len(evenements_audit(db, action=audit.ACTION_DOCUMENT_IMPORT)) == 1
    libre = _importer(client, entetes_manage, etude, type_pvfr, livrable_id=second)
    assert libre.status_code == 201, libre.text


def test_met20_un_pvfr_importe_pendant_l_import_d_un_autre_est_refuse_au_referencement(
    client, entetes_manage, etude, type_pvfr, drive_simule, db: Session, monkeypatch
):
    """Le contrôle d'avant le dépôt passe, puis un autre PVFR prend L1 pendant le téléversement :
    le référencement le recontrôle sous verrou de l'étude et refuse, sans rien référencer."""
    from app.services import documents

    premier, _ = _ids(client, entetes_manage, etude.id)
    vrai_referencer = documents._referencer
    concurrents: list[int] = []

    def _concurrent_pendant(session: Session, **kwargs: Any) -> Document:
        concurrents.append(_pvfr(session, etude, type_pvfr, premier).id)
        return vrai_referencer(session, **kwargs)

    monkeypatch.setattr(documents, "_referencer", _concurrent_pendant)

    corps = _deja_documente(
        _importer(client, entetes_manage, etude, type_pvfr, livrable_id=premier)
    )

    assert corps["details"]["document_existant_id"] == concurrents[0]
    assert evenements_audit(db, action=audit.ACTION_DOCUMENT_IMPORT) == []


# --- Génération (GEN-03, GEN-06) ------------------------------------------------------------


def test_met20_l_apercu_demande_le_livrable_puis_annonce_le_pvfr_de_ce_livrable(
    client, entetes_manage, etude, type_pvfr, drive_simule, docs_slides_simule
):
    """§5.7 × MET-20 : sans livrable, l'aperçu le demande et s'arrête avant le Drive ; avec, la
    demande est répondue et l'aperçu annonce le fichier du livrable, sans rien qui manque."""
    premier, second = _ids(client, entetes_manage, etude.id)

    sans = _simuler(client, entetes_manage, etude, type_pvfr)
    assert sans.status_code == 200, sans.text
    assert sans.json()["demandes"] == [
        {
            "sorte": "livrable",
            "livrable_id": None,
            "options": [
                {"id": premier, "numero": "L1", "nom": "Maquettes"},
                {"id": second, "numero": "L2", "nom": "Site"},
            ],
        }
    ]
    assert sans.json()["generation_possible"] is False
    assert drive_simule.parametres("get") == []

    avec = _simuler(client, entetes_manage, etude, type_pvfr, livrable_id=second).json()
    assert avec["demandes"][0]["livrable_id"] == second
    assert avec["generation_possible"] is True
    assert avec["donnees_manquantes"] == []
    assert avec["nom_fichier"] == "0421 - PVFR L2 - Procès-verbal de fin de recette"
    assert drive_simule.parametres("copy") == []


def test_met20_l_apercu_refuse_un_livrable_repondu_mais_inconnu(
    client, entetes_manage, etude, type_pvfr, drive_simule
):
    """Une réponse n'échappe pas à l'invariant de MET-20 : seule l'absence se demande."""
    assert (
        _refus(_simuler(client, entetes_manage, etude, type_pvfr, livrable_id="deadbeef"))
        == "livrable_inconnu"
    )


def test_met20_un_pvfr_genere_porte_le_numero_et_les_champs_de_son_livrable(
    client, entetes_manage, etude, type_pvfr, drive_simule, docs_slides_simule
):
    (_, second) = _ids(client, entetes_manage, etude.id)

    reponse = _generer(client, entetes_manage, etude, type_pvfr, livrable_id=second)

    assert reponse.status_code == 201, reponse.text
    corps = reponse.json()
    assert corps["nom_fichier"] == "0421 - PVFR L2 - Procès-verbal de fin de recette"
    assert corps["livrable"] == {"id": second, "numero": 2, "nom": "Site"}
    assert docs_slides_simule.texte(corps["drive_file_id"]) == "PV 0421 FR2 — Site (Web, phase 1)"


@pytest.mark.parametrize(
    ("livrable_id", "motif"), [(None, "livrable_obligatoire"), ("deadbeef", "livrable_inconnu")]
)
def test_met20_un_pvfr_genere_sans_livrable_connu_est_refuse_avant_la_copie(
    client, entetes_manage, etude, type_pvfr, drive_simule, docs_slides_simule, livrable_id, motif
):
    reponse = _generer(client, entetes_manage, etude, type_pvfr, livrable_id=livrable_id)

    assert _refus(reponse) == motif
    assert drive_simule.parametres("copy") == []


def test_gen06_meme_document_veut_dire_meme_livrable(
    client, entetes_manage, etude, type_pvfr, drive_simule, docs_slides_simule, db: Session
):
    """Régénérer le PVFR de L2 remplace son brouillon ; celui de L1 est un autre document."""
    premier, second = _ids(client, entetes_manage, etude.id)
    pv_l2 = _generer(client, entetes_manage, etude, type_pvfr, livrable_id=second).json()

    regenere = _generer(client, entetes_manage, etude, type_pvfr, livrable_id=second)
    assert regenere.status_code == 201, regenere.text
    assert regenere.json()["id"] == pv_l2["id"]

    autre = _generer(client, entetes_manage, etude, type_pvfr, livrable_id=premier)
    assert autre.status_code == 201, autre.text
    assert autre.json()["id"] != pv_l2["id"]
    assert sorted(d.livrable_id for d in db.query(Document)) == sorted([premier, second])


def test_gen06_apres_un_pvfr_signe_la_regeneration_confirmee_en_cree_un_second(
    client, entetes_manage, etude, type_pvfr, drive_simule, docs_slides_simule, db: Session
):
    """La génération ne suit pas la règle de l'import (décision du 2026-10-21) : après un PVFR
    signé, la régénération confirmée crée un nouveau document du même livrable, l'ancien
    conservé — seul chemin vers un second PVFR d'un livrable."""
    (_, second) = _ids(client, entetes_manage, etude.id)
    signe = _generer(client, entetes_manage, etude, type_pvfr, livrable_id=second).json()
    for statut in ("envoye", "signe"):
        reponse = client.patch(
            f"{DOCUMENTS}/{signe['id']}/statut", headers=entetes_manage, json={"statut": statut}
        )
        assert reponse.status_code == 200, reponse.text

    nouveau = _generer(
        client, entetes_manage, etude, type_pvfr, livrable_id=second, confirmation=True
    )

    assert nouveau.status_code == 201, nouveau.text
    assert nouveau.json()["id"] != signe["id"]
    db.expire_all()
    assert sorted((d.livrable_id, d.statut) for d in db.query(Document)) == [
        (second, "brouillon"),
        (second, "signe"),
    ]


def test_met20_un_pvfr_suit_son_livrable_renomme_et_deplace(
    client, entetes_manage, etude, type_pvfr, drive_simule, docs_slides_simule
):
    """Le livrable désigné ne change pas ; son numéro suit sa nouvelle position."""
    (_, second) = _ids(client, entetes_manage, etude.id)
    pv = _generer(client, entetes_manage, etude, type_pvfr, livrable_id=second).json()

    def renommer_et_permuter(payload: dict[str, Any]) -> dict[str, Any]:
        maquettes, site = payload["livrables"]
        return {**payload, "livrables": [{**site, "nom": "Site en ligne"}, maquettes]}

    assert _editer(client, entetes_manage, etude.id, renommer_et_permuter).status_code == 200

    (ligne,) = client.get(DOCUMENTS, params={"etude": etude.id}, headers=entetes_manage).json()[
        "items"
    ]
    assert ligne["id"] == pv["id"]
    assert ligne["livrable"] == {"id": second, "numero": 1, "nom": "Site en ligne"}


# --- Livrable disparu (MET-20) --------------------------------------------------------------


@pytest.fixture
def pvfr_orphelin(client, entetes_manage, etude, type_pvfr, drive_simule, docs_slides_simule):
    """Un PVFR généré pour L2, puis L2 retiré du JSON d'étude."""
    premier, second = _ids(client, entetes_manage, etude.id)
    pv = _generer(client, entetes_manage, etude, type_pvfr, livrable_id=second).json()
    reponse = _editer(
        client, entetes_manage, etude.id, lambda p: {**p, "livrables": p["livrables"][:1]}
    )
    assert reponse.status_code == 200, reponse.text
    return pv, premier, second


def test_met20_le_pvfr_orphelin_signale_sous_son_nom_et_sans_numero_dans_l_admin_et_la_carte(
    client, entetes_manage, requete_carte, liaison_carte, etude, pvfr_orphelin, db: Session
):
    """Lectures seules de l'état de `pvfr_orphelin`, dans l'ordre : le signalement (incohérence
    nommant le fichier), la liste de l'admin, l'aperçu de la barre latérale de la carte
    (désignation sans numéro), puis le contexte de la carte (ligne sans numéro ni nom)."""
    pv, _, second = pvfr_orphelin

    assert _orphelins(db) == [{"document_id": pv["id"], "nom_fichier": pv["nom_fichier"]}], (
        "signalement : l'orphelin est nommé dans l'incohérence"
    )
    (signale,) = client.get(
        "/api/v1/incoherences", params={"ouvertes": True}, headers=entetes_manage
    ).json()["items"]
    assert pv["nom_fichier"] in signale["message"], "signalement : message de l'incohérence"
    assert "admin" not in signale["message"], "signalement : la carte rattache aussi"
    assert signale["destination"] == {
        "libelle": "Rattacher le document",
        "onglet": "documents",
    }, "signalement : bouton vers l'onglet Documents"
    ligne = client.get(DOCUMENTS, params={"etude": etude.id}, headers=entetes_manage).json()
    assert ligne["items"][0]["livrable"]["numero"] is None, "liste de l'admin : sans numéro"

    resume = requete_carte(CHEMIN_CARTE_RESUME, hubspot_deal_id=DEAL, entetes_droits=entetes_manage)
    assert resume.status_code == 200, f"aperçu de la carte : {resume.text}"
    assert [document["designation"] for document in resume.json()["documents"]] == ["PVFR"], (
        "aperçu de la carte : le PVFR orphelin désigné sans numéro"
    )

    carte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=DEAL, entetes_droits=entetes_manage
    ).json()
    derniere = carte["livrables"][-1]
    assert (derniere["id"], derniere["numero"], derniere["nom"]) == (second, None, None), (
        "contexte de la carte : ligne de l'orphelin sans numéro ni nom"
    )
    assert [document["id"] for document in derniere["documents"]] == [pv["id"]], (
        "contexte de la carte : le PVFR orphelin reste sur sa ligne"
    )
    (bandeau,) = carte["incoherences"]
    assert bandeau["destination"] == signale["destination"], (
        "contexte de la carte : même bouton que dans l'admin"
    )


def test_met20_seule_la_regeneration_de_l_orphelin_est_refusee(
    client, entetes_manage, etude, type_pvfr, type_ce, pvfr_orphelin, drive_simule
):
    _, premier, second = pvfr_orphelin

    assert (
        _refus(_generer(client, entetes_manage, etude, type_pvfr, livrable_id=second))
        == "livrable_disparu"
    )
    assert (
        _refus(_simuler(client, entetes_manage, etude, type_pvfr, livrable_id=second))
        == "livrable_disparu"
    )
    # Le livrable retiré n'est plus proposé.
    (demande,) = _simuler(client, entetes_manage, etude, type_pvfr).json()["demandes"]
    assert [option["id"] for option in demande["options"]] == [premier]
    # Signalement non bloquant : les autres documents se génèrent.
    assert _generer(client, entetes_manage, etude, type_ce).status_code == 201
    assert (
        _generer(client, entetes_manage, etude, type_pvfr, livrable_id=premier).status_code == 201
    )


def test_met20_supprime_le_signalement_se_leve(
    client, entetes_manage, pvfr_orphelin, drive_simule, db: Session
):
    pv, _, _ = pvfr_orphelin

    reponse = client.delete(f"{DOCUMENTS}/{pv['id']}", headers=entetes_manage)

    assert reponse.status_code == 204, reponse.text
    assert _orphelins(db) == []


def test_met20_rattache_par_l_admin_le_signalement_se_leve(
    client, entetes_manage, etude, type_pvfr, pvfr_orphelin, db: Session
):
    pv, premier, second = pvfr_orphelin

    reponse = client.patch(
        f"{DOCUMENTS}/{pv['id']}/livrable", json={"livrable_id": premier}, headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["livrable"] == {"id": premier, "numero": 1, "nom": "Maquettes"}
    assert _orphelins(db) == []
    (entree,) = evenements_audit(db, action=audit.ACTION_DOCUMENT_LIVRABLE)
    assert (entree.details["livrable_avant"], entree.details["livrable_apres"]) == (
        second,
        premier,
    )


def test_met20_rattache_depuis_la_carte_en_write_le_signalement_se_leve(
    requete_carte, liaison_carte, entetes_write, pvfr_orphelin, db: Session
):
    """La carte rattache avec `eticdocs.write` (l'admin demande `manage`) et rend le contexte :
    le PVFR a rejoint L1, la ligne de l'orphelin a disparu. Cité deux fois, il n'est rattaché
    et journalisé qu'une fois."""
    pv, premier, _ = pvfr_orphelin

    reponse = requete_carte(
        "/api/v1/carte/documents/livrable",
        corps={
            "hubspot_deal_id": DEAL,
            "document_ids": [pv["id"], pv["id"]],
            "livrable_id": premier,
        },
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    (ligne,) = reponse.json()["livrables"]
    assert (ligne["id"], [document["id"] for document in ligne["documents"]]) == (
        premier,
        [pv["id"]],
    )
    assert _orphelins(db) == []
    assert len(evenements_audit(db, action=audit.ACTION_DOCUMENT_LIVRABLE)) == 1


def test_met20_la_carte_refuse_le_rattachement_en_read(
    requete_carte, liaison_carte, entetes_read, pvfr_orphelin
):
    pv, premier, _ = pvfr_orphelin

    reponse = requete_carte(
        "/api/v1/carte/documents/livrable",
        corps={"hubspot_deal_id": DEAL, "document_ids": [pv["id"]], "livrable_id": premier},
        entetes_droits=entetes_read,
    )

    assert reponse.status_code == 403, reponse.text


def test_met20_la_carte_rattache_tout_ou_rien(
    requete_carte,
    liaison_carte,
    entetes_write,
    etude,
    type_ce,
    pvfr_orphelin,
    make_document,
    db: Session,
):
    """Le PVFR passe, la CE (autre cible) est refusée : aucun des deux n'est rattaché."""
    pv, premier, _ = pvfr_orphelin
    convention = make_document(etude=etude, type_document=type_ce)

    reponse = requete_carte(
        "/api/v1/carte/documents/livrable",
        corps={
            "hubspot_deal_id": DEAL,
            "document_ids": [pv["id"], convention.id],
            "livrable_id": premier,
        },
        entetes_droits=entetes_write,
    )

    assert _refus(reponse) == "livrable_non_attendu"
    assert _orphelins(db) == [{"document_id": pv["id"], "nom_fichier": pv["nom_fichier"]}]
    assert evenements_audit(db, action=audit.ACTION_DOCUMENT_LIVRABLE) == []


def test_met20_le_rattachement_refuse_un_livrable_absent_ou_un_autre_type(
    client, entetes_manage, etude, type_ce, pvfr_orphelin, make_document
):
    pv, premier, _ = pvfr_orphelin
    convention = make_document(etude=etude, type_document=type_ce)

    inconnu = client.patch(
        f"{DOCUMENTS}/{pv['id']}/livrable", json={"livrable_id": "deadbeef"}, headers=entetes_manage
    )
    hors_cible = client.patch(
        f"{DOCUMENTS}/{convention.id}/livrable",
        json={"livrable_id": premier},
        headers=entetes_manage,
    )

    assert _refus(inconnu) == "livrable_inconnu"
    assert _refus(hors_cible) == "livrable_non_attendu"


def test_met20_le_rattachement_refuse_un_livrable_qui_a_deja_son_pvfr(
    client, entetes_manage, etude, type_pvfr, pvfr_orphelin, db: Session
):
    """L1 a déjà son PVFR : l'orphelin ne s'y rattache pas, deux PVFR ne valident pas un même
    livrable. Rien n'est écrit, le signalement de l'orphelin reste ouvert."""
    pv, premier, _ = pvfr_orphelin
    assert (
        _generer(client, entetes_manage, etude, type_pvfr, livrable_id=premier).status_code == 201
    )

    reponse = client.patch(
        f"{DOCUMENTS}/{pv['id']}/livrable", json={"livrable_id": premier}, headers=entetes_manage
    )

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["raison"] == "livrable_deja_documente"
    assert "L1" in corps["message"]
    assert evenements_audit(db, action=audit.ACTION_DOCUMENT_LIVRABLE) == []
    assert _orphelins(db) == [{"document_id": pv["id"], "nom_fichier": pv["nom_fichier"]}]


def test_met20_deux_rattachements_simultanes_au_meme_livrable_donnent_un_409(
    client, entetes_manage, etude, type_pvfr, pvfr_orphelin, db: Session, monkeypatch
):
    """Le contrôle passe, puis un autre brouillon généré est rattaché à L1 avant l'écriture —
    ce que verrait la seconde de deux requêtes simultanées. La base tranche (index des
    brouillons générés) et l'écriture, sous `conflit_si_doublon`, répond `409
    livrable_deja_documente` plutôt qu'une erreur interne ; rien n'est journalisé."""
    from sqlalchemy import update

    from app.services import documents

    pv, premier, _ = pvfr_orphelin
    autre = _pvfr(db, etude, type_pvfr, "ailleurs", origine="genere")
    vrai_controle = documents.refuser_livrable_deja_documente

    def _rattache_pendant(session: Session, **kwargs: Any) -> None:
        vrai_controle(session, **kwargs)
        session.execute(update(Document).where(Document.id == autre.id).values(livrable_id=premier))

    monkeypatch.setattr(documents, "refuser_livrable_deja_documente", _rattache_pendant)

    reponse = client.patch(
        f"{DOCUMENTS}/{pv['id']}/livrable", json={"livrable_id": premier}, headers=entetes_manage
    )

    assert _deja_documente(reponse)["details"]["contrainte"] == "uq_documents_brouillon_genere"
    assert evenements_audit(db, action=audit.ACTION_DOCUMENT_LIVRABLE) == []


def test_met20_un_document_se_rattache_de_nouveau_a_son_propre_livrable(
    client, entetes_manage, etude, type_pvfr, drive_simule, docs_slides_simule
):
    """Le document lui-même ne compte pas : le rattacher au livrable qu'il désigne déjà passe."""
    premier, _ = _ids(client, entetes_manage, etude.id)
    pv = _generer(client, entetes_manage, etude, type_pvfr, livrable_id=premier).json()

    reponse = client.patch(
        f"{DOCUMENTS}/{pv['id']}/livrable", json={"livrable_id": premier}, headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text


def test_met20_restaurer_le_livrable_avec_son_identifiant_leve_le_signalement(
    client, entetes_manage, etude, pvfr_orphelin, db: Session
):
    """Un identifiant que cite un PVFR se reprend, même absent du JSON persisté."""
    _, _, second = pvfr_orphelin

    reponse = _editer(
        client,
        entetes_manage,
        etude.id,
        lambda p: {**p, "livrables": [*p["livrables"], {"nom": "Site", "phase": 1, "id": second}]},
    )

    assert reponse.status_code == 200, reponse.text
    assert _ids(client, entetes_manage, etude.id)[1] == second
    assert _orphelins(db) == []


# --- Carte (MET-20, « Dans la carte ») ------------------------------------------------------


def test_met20_la_carte_range_le_pvfr_sous_son_livrable_et_l_apercu_le_designe_par_son_numero(
    client,
    entetes_manage,
    requete_carte,
    liaison_carte,
    etude,
    type_pvfr,
    drive_simule,
    docs_slides_simule,
):
    """Le PVFR de L2 généré, deux lectures : le contexte de la carte le range sous la ligne de
    L2, et l'aperçu de la barre latérale le désigne comme son nom de fichier, `PVFR L2`. (Le
    PVFR orphelin, sans numéro : `test_met20_le_pvfr_orphelin_signale_sous_son_nom_…`.)"""
    premier, second = _ids(client, entetes_manage, etude.id)
    pv = _generer(client, entetes_manage, etude, type_pvfr, livrable_id=second).json()

    carte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=DEAL, entetes_droits=entetes_manage
    ).json()

    assert [(ligne["id"], ligne["numero"], ligne["nom"]) for ligne in carte["livrables"]] == [
        (premier, 1, "Maquettes"),
        (second, 2, "Site"),
    ], "contexte de la carte : une ligne par livrable, numérotée"
    assert carte["livrables"][0]["documents"] == [], "contexte de la carte : L1 sans document"
    assert [document["id"] for document in carte["livrables"][1]["documents"]] == [pv["id"]], (
        "contexte de la carte : le PVFR rangé sous L2"
    )
    assert carte["documents"]["contractuels"] == [], "contexte de la carte : hors contractuels"
    assert carte["documents"]["tronque"] is False, "contexte de la carte : liste non tronquée"

    resume = requete_carte(CHEMIN_CARTE_RESUME, hubspot_deal_id=DEAL, entetes_droits=entetes_manage)
    assert resume.status_code == 200, f"aperçu de la carte : {resume.text}"
    assert [document["designation"] for document in resume.json()["documents"]] == ["PVFR L2"], (
        "aperçu de la carte : le PVFR désigné par le numéro de son livrable"
    )


def test_met20_la_carte_genere_le_pvfr_du_livrable_de_la_ligne(
    client,
    entetes_manage,
    entetes_write,
    requete_carte,
    liaison_carte,
    etude,
    type_pvfr,
    drive_simule,
    docs_slides_simule,
):
    (premier, _) = _ids(client, entetes_manage, etude.id)

    reponse = requete_carte(
        CHEMIN_CARTE_GENERATION,
        corps={"hubspot_deal_id": DEAL, "type_document_id": type_pvfr.id, "livrable_id": premier},
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    (ligne, _) = reponse.json()["livrables"]
    assert [document["type_code"] for document in ligne["documents"]] == ["PVFR"]


def test_met20_l_apercu_de_la_carte_lance_d_une_ligne_a_sa_demande_repondue(
    client,
    entetes_manage,
    entetes_write,
    requete_carte,
    liaison_carte,
    etude,
    type_pvfr,
    drive_simule,
    docs_slides_simule,
):
    """La fenêtre ouverte depuis la ligne d'un livrable envoie son `livrable_id` : la demande
    de livrable de l'aperçu arrive répondue, rien n'est à choisir."""
    (_, second) = _ids(client, entetes_manage, etude.id)

    reponse = requete_carte(
        f"{CHEMIN_CARTE_GENERATION}/simulation",
        corps={"hubspot_deal_id": DEAL, "type_document_id": type_pvfr.id, "livrable_id": second},
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    (demande,) = reponse.json()["demandes"]
    assert (demande["sorte"], demande["livrable_id"]) == ("livrable", second)
    assert reponse.json()["generation_possible"] is True


# --- Balises de livrable (ADM-03) -----------------------------------------------------------


def test_met20_une_balise_de_livrable_est_refusee_hors_cible_livrable(
    client, entetes_manage, db: Session, type_reference
):
    convention = type_reference("CE")
    balise = rattacher_balise(db, type_reference("PVFR"), "liv_nom", "livrable.nom")

    reponse = client.put(
        f"/api/v1/types-document/{convention.id}/balises",
        json={"balise_ids": [balise.id]},
        headers=entetes_manage,
    )

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["type"] == "balises_hors_livrable"


def test_met20_les_balises_de_livrable_lisent_le_livrable_designe() -> None:
    from app.schemas.etude_json import Livrable

    livrable = ContexteLivrable(
        numero=3, livrable=Livrable(nom="Rapport", format="PDF", phase=2, id="0000abcd")
    )
    vue = resolution_balises._Vue(
        contexte=None,  # type: ignore[arg-type]
        generation=contexte_generation(),
        livrable=livrable,
    )

    lus = {
        chemin: resolution_balises.CHAMPS[chemin].extraire(vue)
        for chemin in ("livrable.numero", "livrable.nom", "livrable.format", "livrable.phase")
    }

    assert lus == {
        "livrable.numero": 3,
        "livrable.nom": "Rapport",
        "livrable.format": "PDF",
        "livrable.phase": 2,
    }
    assert resolution_balises.source_livrable("livrable.nom")
    assert resolution_balises.provenance("livrable.numero") == "livrable"


def test_met20_balise_de_livrable_et_balise_d_element_sont_une_meme_grammaire() -> None:
    """GEN-09 × MET-20 : `livrable.<champ>` a un seul jeu de champs — l'élément courant dans la
    ligne modèle d'un rendu, le livrable désigné ailleurs —, `numero` (L<n>) compris."""
    from tests.test_resolution_balises import _payload, contexte

    designees = {
        chemin.removeprefix("livrable.")
        for chemin in resolution_balises.CHAMPS
        if chemin.startswith("livrable.")
    }
    assert designees == resolution_balises.champs_element("livrables")
    assert {"numero", "phase"} <= designees
    assert resolution_balises.analyser_balise_element("livrable.numero") == ("livrables", "numero")

    vue = resolution_balises.resoudre(
        contexte(payload=_payload(livrables=[{"nom": "Maquettes"}, {"nom": "Site", "phase": 1}])),
        [],
        generation=contexte_generation(),
    ).vue
    assert vue is not None
    assert resolution_balises.texte_element("livrables", 1, "numero", vue) == "2"
    assert resolution_balises.texte_element("livrables", 1, "phase", vue) == "1"
    assert resolution_balises.texte_element("livrables", 1, "nom", vue) == "Site"
    assert resolution_balises.libelle_source("livrables[2].numero") == (
        "Livrable - numéro (L1, L2…) n° 2"
    )

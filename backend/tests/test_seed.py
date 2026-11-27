"""Seed d'initialisation — ADM-04.

Le seed est joué au démarrage du conteneur : ce qu'il crée conditionne la première utilisation de
l'application, et ce qu'il **ne réécrit pas** conditionne toutes les suivantes. Un seed qui
écraserait un réglage modifié par un administrateur à chaque redéploiement serait pire qu'absent.
"""

from __future__ import annotations

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core import natures
from app.core.db import engine
from app.models import EvenementAudit, Parametre, TypeDocument
from app.services import parametres
from seeds.seed import executer_seed


def _seeder() -> dict[str, list[str]]:
    with engine.begin() as connexion:
        return executer_seed(connexion)


def _liens(db: Session) -> set[tuple[str, str]]:
    return {
        (avenant.code, parent.code)
        for avenant in db.query(TypeDocument)
        for parent in avenant.types_parents
    }


#: Liens d'avenant de départ (MET-04 amendée, §5.3).
LIENS_DE_DEPART = {
    ("CEAV", "CE"),
    ("CERU", "CE"),
    ("CCAV", "CC"),
    ("BCAV", "BC"),
    ("BCRE", "BC"),
    ("BCRU", "BC"),
    ("RMAV", "RM"),
    ("RMRU", "RM"),
}


def test_met04_une_base_neuve_demarre_avec_les_dix_sept_types_de_reference(db: Session) -> None:
    """MET-04 amendée, §15.19 : un type par nature, avec la famille, la cible, le destinataire
    et les liens d'avenant de sa nature — sans template ni balise, que l'admin associe."""
    resultat = _seeder()

    db.expire_all()
    types = {t.code: t for t in db.query(TypeDocument)}
    assert list(types) == list(natures.CODES_NATURE) == resultat["types_crees"]
    for code, definition in natures.NATURES.items():
        type_document = types[code]
        assert type_document.nature == code
        assert type_document.libelle == definition.libelle
        assert type_document.famille == definition.famille
        assert type_document.role_destinataire == definition.role_destinataire
        assert type_document.accepte_avenants is definition.accepte_avenants
        assert type_document.cible == definition.cible
        assert type_document.template_drive_file_id is None
        assert type_document.templates_contrat == {}
        assert type_document.balises == []
        assert type_document.archive is False
    assert (types["PC"].role_destinataire, types["RM"].role_destinataire) == (
        "client",
        "intervenant",
    )
    assert (types["RM"].cible, types["PVFR"].cible, types["CE"].cible) == (
        "intervenant",
        "livrable",
        "etude",
    )
    assert _liens(db) == LIENS_DE_DEPART
    assert sorted(resultat["liens_crees"]) == sorted(f"{a} → {p}" for a, p in LIENS_DE_DEPART)
    assert resultat["types_adoptes"] == []


def test_met04_le_seed_des_types_est_idempotent_et_ne_reecrit_pas_l_admin(db: Session) -> None:
    """Un redéploiement ne défait rien : libellé, destinataire, archivage réglés dans l'admin, et
    un lien de départ retiré par l'admin, restent tels quels."""
    _seeder()
    db.expire_all()
    rm = db.query(TypeDocument).filter_by(code="RM").one()
    rm.libelle = "Récap"
    rm.archive = True
    rm.types_avenant = [t for t in rm.types_avenant if t.code != "RMRU"]
    db.commit()

    second = _seeder()

    assert second == {
        "types_crees": [],
        "types_adoptes": [],
        "liens_crees": [],
    }
    db.expire_all()
    rm = db.query(TypeDocument).filter_by(code="RM").one()
    assert (rm.libelle, rm.archive) == ("Récap", True)
    assert _liens(db) == LIENS_DE_DEPART - {("RMRU", "RM")}


def test_met04_un_type_de_reference_manquant_est_recree_avec_ses_liens(db: Session) -> None:
    """Un type de référence effacé hors de l'application revient au démarrage, et ses liens de
    départ avec lui — ceux des autres types ne sont pas touchés."""
    _seeder()
    db.expire_all()
    db.delete(db.query(TypeDocument).filter_by(code="CERU").one())
    db.commit()

    resultat = _seeder()

    assert resultat["types_crees"] == ["CERU"]
    assert resultat["liens_crees"] == ["CERU → CE"]
    db.expire_all()
    assert _liens(db) == LIENS_DE_DEPART


def test_met04_un_type_libre_qui_porte_le_code_d_une_nature_est_adopte(
    db: Session, make_type_document
) -> None:
    """Base de développement d'avant les natures : un « RM » libre classé `contractuel` devient
    le type de référence RM — sa nature, sa famille, donc sa cible —, et garde le reste. Ses
    liens ne sont pas inventés : il ne recevait pas d'avenants, RMAV et RMRU restent sans lien."""
    libre = make_type_document(code="T01", libelle="Récap maison", famille="contractuel")
    db.execute(update(TypeDocument).where(TypeDocument.id == libre.id).values(code="RM"))
    db.commit()

    resultat = _seeder()

    assert resultat["types_adoptes"] == ["RM"]
    assert "RM" not in resultat["types_crees"]
    db.expire_all()
    rm = db.get(TypeDocument, libre.id)
    assert (rm.nature, rm.famille, rm.cible) == ("RM", "intervenant", "intervenant")
    assert rm.libelle == "Récap maison"
    assert _liens(db) == LIENS_DE_DEPART - {("RMAV", "RM"), ("RMRU", "RM")}
    adoption = db.query(EvenementAudit).filter(EvenementAudit.cible_id == str(libre.id)).one()
    assert adoption.details["operation"] == "adoption"


def test_15_59_un_type_libre_autre_adopte_perd_template_et_liens(
    db: Session, make_type_document
) -> None:
    """§15.59 : adopté par l'autre document, un type libre « AUTRE » perd ce que la nature
    exclut — template, `accepte_avenants` et liens d'avenant."""
    libre = make_type_document(code="T02", famille="contractuel", accepte_avenants=True)
    avenant = make_type_document(code="T03", famille="contractuel")
    libre.template_drive_file_id = "T-AUTRE"
    libre.types_avenant = [avenant]
    db.commit()
    db.execute(update(TypeDocument).where(TypeDocument.id == libre.id).values(code="AUTRE"))
    db.commit()

    resultat = _seeder()

    assert "AUTRE" in resultat["types_adoptes"]
    db.expire_all()
    autre = db.get(TypeDocument, libre.id)
    assert (autre.nature, autre.famille, autre.hors_categorie) == ("AUTRE", "autre", True)
    assert (autre.template_drive_file_id, autre.accepte_avenants) == (None, False)
    assert autre.types_avenant == []


def test_met04_le_seed_journalise_chaque_type_cree_par_l_acteur_systeme(db: Session) -> None:
    """NFR-04 : le référentiel des types ne change jamais sans trace, même au démarrage."""
    _seeder()

    entrees = {
        e.details["code"]: e
        for e in db.query(EvenementAudit).filter(EvenementAudit.action == "type.modification")
    }
    assert set(entrees) == set(natures.CODES_NATURE)
    ce = entrees["CE"]
    assert (ce.acteur_type, ce.acteur_id, ce.cible_type) == ("systeme", None, "type_document")
    assert ce.details["operation"] == "creation"
    assert entrees["CEAV"].details["liens"] == ["CEAV → CE"]
    _seeder()
    assert db.query(EvenementAudit).count() == len(entrees)


def test_adm04_le_seed_ne_pose_aucun_parametre(db: Session) -> None:
    """Un réglage vaut son défaut tant qu'il n'est pas enregistré : le poser au défaut le
    figerait, et un défaut changé dans le code ne s'appliquerait plus. Un secret, lui, ne
    s'invente pas. Un réglage d'administrateur n'est pas touché par un redéploiement."""
    db.add(Parametre(cle=parametres.CLE_PRIX_JEH_DEFAUT, valeur=500))
    db.commit()

    _seeder()

    db.expire_all()
    assert [(p.cle, p.valeur) for p in db.query(Parametre).all()] == [
        (parametres.CLE_PRIX_JEH_DEFAUT, 500)
    ]

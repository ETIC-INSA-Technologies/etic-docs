"""Seed d'initialisation — MET-04, MET-05, ADM-04.

Le seed est joué au démarrage du conteneur : ce qu'il crée conditionne la première utilisation de
l'application, et ce qu'il **ne réécrit pas** conditionne toutes les suivantes. Un seed qui
écraserait un libellé modifié par un administrateur à chaque redéploiement serait pire qu'absent.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.db import engine
from app.models import Parametre, TypeDocument
from app.services import documents, etudes_json, parametres
from seeds.seed import executer_seed


def _seeder() -> dict[str, list[str]]:
    with engine.begin() as connexion:
        return executer_seed(connexion)


def test_met04_le_seed_cree_les_six_types_du_referentiel(db: Session) -> None:
    """MET-04 : les six types de `DATABASE.md` §7 existent dès l'initialisation."""
    resultat = _seeder()

    db.expire_all()
    codes = {ligne.code for ligne in db.query(TypeDocument).all()}
    assert codes == {"CE", "CC", "BC", "FA", "FI", "FS"}
    assert sorted(resultat["types_document_crees"]) == sorted(codes)


def test_adm04_le_seed_pose_les_parametres_dont_le_socle_depend(db: Session) -> None:
    """ADM-04 / ADM-02, MET-08 : le statut à l'import et le seuil de fraîcheur sont
    **paramétrables**, donc ils doivent exister.

    Sans eux, la page Paramètres afficherait « Aucun paramètre enregistré » sur une base neuve et
    le critère d'ADM-04 — « modifier au moins un paramètre persisté » — ne serait démontrable que
    par un appel hors interface. Le seuil posé est celui du repli du code (24 h) : le seed rend
    le réglage visible sans en changer l'effet.
    """
    resultat = _seeder()

    db.expire_all()
    statut = db.get(Parametre, parametres.CLE_STATUT_IMPORT)
    assert statut is not None
    assert statut.valeur == "brouillon"
    seuil = db.get(Parametre, parametres.CLE_SEUIL_FRAICHEUR_HEURES)
    assert seuil is not None
    assert seuil.valeur * 3600 == etudes_json.SEUIL_FRAICHEUR_SECONDES
    assert resultat["parametres_crees"] == [
        parametres.CLE_STATUT_IMPORT,
        parametres.CLE_SEUIL_FRAICHEUR_HEURES,
    ]


def test_le_seed_est_idempotent_et_n_ecrase_jamais_une_valeur_administree(db: Session) -> None:
    """*Create-only* : un redéploiement ne défait pas ce qu'un administrateur a réglé."""
    _seeder()

    db.expire_all()
    type_document = db.query(TypeDocument).filter(TypeDocument.code == "CE").one()
    type_document.libelle = "Convention d'étude (modèle 2026)"
    parametre = db.get(Parametre, documents.CLE_STATUT_IMPORT)
    parametre.valeur = "signe"
    db.commit()

    second = _seeder()

    assert second == {"types_document_crees": [], "parametres_crees": []}
    db.expire_all()
    assert (
        db.query(TypeDocument).filter(TypeDocument.code == "CE").one().libelle
        == "Convention d'étude (modèle 2026)"
    )
    assert db.get(Parametre, documents.CLE_STATUT_IMPORT).valeur == "signe"

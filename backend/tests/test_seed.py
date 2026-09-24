"""Seed d'initialisation — MET-04, MET-05, ADM-04.

Le seed est joué au démarrage du conteneur : ce qu'il crée conditionne la première utilisation de
l'application, et ce qu'il **ne réécrit pas** conditionne toutes les suivantes. Un seed qui
écraserait un libellé modifié par un administrateur à chaque redéploiement serait pire qu'absent.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.db import engine
from app.models import Parametre, TypeDocument
from app.services import etudes_json, parametres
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


def test_adm04_le_seed_pose_les_parametres_dont_le_code_porte_le_repli(db: Session) -> None:
    """ADM-04 / MET-08, INT-09 : le seuil de fraîcheur et le modèle d'IA doivent exister.

    Sans eux, la page Paramètres afficherait « Aucun paramètre enregistré » sur une base neuve et
    le critère d'ADM-04 — « modifier au moins un paramètre persisté » — ne serait démontrable que
    par un appel hors interface. Les deux valeurs posées sont celles du repli du code : le seed
    rend le réglage visible sans en changer l'effet.
    """
    resultat = _seeder()

    db.expire_all()
    seuil = db.get(Parametre, parametres.CLE_SEUIL_FRAICHEUR_HEURES)
    assert seuil is not None
    assert seuil.valeur * 3600 == etudes_json.SEUIL_FRAICHEUR_SECONDES
    modele = db.get(Parametre, parametres.CLE_IA_MODELE)
    assert modele is not None
    assert modele.valeur == parametres.MODELE_IA_DEFAUT
    assert resultat["parametres_crees"] == [
        parametres.CLE_SEUIL_FRAICHEUR_HEURES,
        parametres.CLE_IA_MODELE,
    ]


def test_adm04_le_seed_n_invente_ni_montant_ni_secret(db: Session) -> None:
    """Des frais posés ici s'appliqueraient en silence à un devis, et ils seraient faux : les
    montants sont négociés au cas par cas (§5.4.4).

    Même raison pour la clé API : un secret ne se sème pas. Les trois se règlent dans la page
    Paramètres, et tant qu'ils ne le sont pas, l'action qui en dépend est refusée explicitement.
    """
    _seeder()

    db.expire_all()
    for cle in (
        parametres.CLE_MONTANT_FRAIS_GESTION_DEFAUT,
        parametres.CLE_MONTANT_ECO_PARTICIPATION_DEFAUT,
        parametres.CLE_IA_CLE_API,
    ):
        assert db.get(Parametre, cle) is None


def test_le_seed_est_idempotent_et_n_ecrase_jamais_une_valeur_administree(db: Session) -> None:
    """*Create-only* : un redéploiement ne défait pas ce qu'un administrateur a réglé."""
    _seeder()

    db.expire_all()
    type_document = db.query(TypeDocument).filter(TypeDocument.code == "CE").one()
    type_document.libelle = "Convention d'étude (modèle 2026)"
    parametre = db.get(Parametre, parametres.CLE_SEUIL_FRAICHEUR_HEURES)
    parametre.valeur = 48
    db.commit()

    second = _seeder()

    assert second == {"types_document_crees": [], "parametres_crees": []}
    db.expire_all()
    assert (
        db.query(TypeDocument).filter(TypeDocument.code == "CE").one().libelle
        == "Convention d'étude (modèle 2026)"
    )
    assert db.get(Parametre, parametres.CLE_SEUIL_FRAICHEUR_HEURES).valeur == 48

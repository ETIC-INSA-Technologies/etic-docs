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


#: Référentiel complet (`DATABASE.md` §7, cahier §5.3) : code → (famille, rôle destinataire).
#: Les rôles sont des **clés métier** : `signataire` y désigne le signataire des documents
#: légaux, dont le nom interne HubSpot est `signataire_decideur` (MET-03).
REFERENTIEL_ATTENDU: dict[str, tuple[str, str]] = {
    "PC": ("commercial", "client"),
    "NDA": ("contractuel", "signataire"),
    "CE": ("contractuel", "signataire"),
    "CC": ("contractuel", "signataire"),
    "BC": ("contractuel", "signataire"),
    "AV": ("contractuel", "signataire"),
    "RM": ("intervenant", "intervenant"),
    "ARM": ("intervenant", "intervenant"),
    "FA": ("tresorerie", "payeur"),
    "FI": ("tresorerie", "payeur"),
    "FS": ("tresorerie", "payeur"),
    "PT": ("autre", "intervenant"),
}


def test_met04_le_seed_cree_les_douze_types_du_referentiel(db: Session) -> None:
    """MET-04 : les douze types de `DATABASE.md` §7 existent dès l'initialisation.

    Six viennent de `0002` (Lot 1), six de `0011` (Lot 2) : le seed rejoue les deux migrations
    de données plutôt que de recopier la liste.
    """
    resultat = _seeder()

    db.expire_all()
    codes = {ligne.code for ligne in db.query(TypeDocument).all()}
    assert codes == set(REFERENTIEL_ATTENDU)
    assert sorted(resultat["types_document_crees"]) == sorted(codes)


def test_met05_chaque_type_porte_sa_famille_et_son_role_destinataire(db: Session) -> None:
    """MET-05 : PC → Client ; NDA/CE/CC/BC/AV → Signataire ; RM/ARM → Intervenant ;
    FA/FI/FS → payeur. Chacun dans sa famille (MET-04)."""
    _seeder()

    db.expire_all()
    obtenu = {
        ligne.code: (ligne.famille, ligne.role_destinataire)
        for ligne in db.query(TypeDocument).all()
    }
    assert obtenu == REFERENTIEL_ATTENDU


def test_met04_le_type_de_phasage_technique_est_reference(db: Session) -> None:
    """Le phasage technique (PT) est **référencé** comme un document d'étude, jamais généré
    (§5.3) : il existe au référentiel, sans template associé."""
    _seeder()

    db.expire_all()
    phasage = db.query(TypeDocument).filter_by(code="PT").one()
    assert phasage.actif is True
    assert phasage.template_drive_file_id is None


def test_adm04_le_seed_pose_les_parametres_dont_le_code_porte_le_repli(db: Session) -> None:
    """ADM-04 / MET-08, INT-09, §5.4.4 : seuil de fraîcheur, modèle d'IA et pourcentages de
    frais par défaut doivent exister.

    Sans eux, la page Paramètres afficherait « Aucun paramètre enregistré » sur une base neuve et
    le critère d'ADM-04 — « modifier au moins un paramètre persisté » — ne serait démontrable que
    par un appel hors interface. Les valeurs posées sont celles du repli du code : le seed rend
    le réglage visible sans en changer l'effet.
    """
    resultat = _seeder()

    db.expire_all()
    seuil = db.get(Parametre, parametres.CLE_SEUIL_FRAICHEUR_HEURES)
    assert seuil is not None
    assert seuil.valeur * 3600 == etudes_json.SEUIL_FRAICHEUR_SECONDES
    modele = db.get(Parametre, parametres.CLE_IA_MODELE)
    assert modele is not None
    assert modele.valeur == parametres.MODELE_IA_DEFAUT
    assert parametres.pourcentage_frais_gestion_defaut(db) == (
        parametres.POURCENTAGE_FRAIS_GESTION_DEFAUT
    )
    assert db.get(Parametre, parametres.CLE_POURCENTAGE_FRAIS_GESTION_DEFAUT).valeur == 15
    assert db.get(Parametre, parametres.CLE_POURCENTAGE_ECO_PARTICIPATION_DEFAUT).valeur == 3
    assert resultat["parametres_crees"] == [
        parametres.CLE_SEUIL_FRAICHEUR_HEURES,
        parametres.CLE_IA_MODELE,
        parametres.CLE_POURCENTAGE_FRAIS_GESTION_DEFAUT,
        parametres.CLE_POURCENTAGE_ECO_PARTICIPATION_DEFAUT,
    ]


def test_adm04_le_seed_ne_seme_pas_de_secret(db: Session) -> None:
    """Un secret ne se sème pas : la clé API se règle dans la page Paramètres, et tant qu'elle
    ne l'est pas, l'analyse qui en dépend est refusée explicitement."""
    _seeder()

    db.expire_all()
    assert db.get(Parametre, parametres.CLE_IA_CLE_API) is None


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

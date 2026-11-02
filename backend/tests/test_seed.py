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
from app.services import correspondance_hubspot, etudes_json, parametres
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


def test_met04_une_base_neuve_demarre_avec_les_seize_types_de_reference(db: Session) -> None:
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
        "parametres_crees": [],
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
    assert db.get(Parametre, parametres.CLE_IA_EFFORT).valeur == parametres.EFFORT_IA_DEFAUT
    assert parametres.pourcentage_frais_gestion_defaut(db) == (
        parametres.POURCENTAGE_FRAIS_GESTION_DEFAUT
    )
    assert db.get(Parametre, parametres.CLE_POURCENTAGE_FRAIS_GESTION_DEFAUT).valeur == 15
    assert db.get(Parametre, parametres.CLE_POURCENTAGE_ECO_PARTICIPATION_DEFAUT).valeur == 3
    # Génération composée (GEN-13, GEN-18) : 30 % d'acompte, 2 semaines de recette.
    assert parametres.pourcentage_acompte_defaut(db) == parametres.POURCENTAGE_ACOMPTE_DEFAUT
    assert db.get(Parametre, parametres.CLE_POURCENTAGE_ACOMPTE_DEFAUT).valeur == 30
    # Phasage (PHA-04) : 450 € le JEH d'une phase dont le phasage ne donne pas le prix.
    assert parametres.prix_jeh_defaut(db) == parametres.PRIX_JEH_DEFAUT
    assert db.get(Parametre, parametres.CLE_PRIX_JEH_DEFAUT).valeur == 450
    assert parametres.duree_recette_intermediaire_semaines(db) == (
        parametres.DUREE_RECETTE_INTERMEDIAIRE_SEMAINES_DEFAUT
    )
    assert db.get(Parametre, parametres.CLE_DUREE_RECETTE_INTERMEDIAIRE_SEMAINES).valeur == 1
    assert parametres.duree_recette_finale_semaines(db) == (
        parametres.DUREE_RECETTE_FINALE_SEMAINES_DEFAUT
    )
    assert db.get(Parametre, parametres.CLE_DUREE_RECETTE_FINALE_SEMAINES).valeur == 2
    # Proposition commerciale : valable 30 jours après sa génération.
    assert parametres.delai_validite_proposition_jours(db) == (
        parametres.DELAI_VALIDITE_PROPOSITION_JOURS_DEFAUT
    )
    assert db.get(Parametre, parametres.CLE_DELAI_VALIDITE_PROPOSITION_JOURS).valeur == 30
    assert resultat["parametres_crees"] == [
        parametres.CLE_SEUIL_FRAICHEUR_HEURES,
        parametres.CLE_IA_MODELE,
        parametres.CLE_IA_EFFORT,
        parametres.CLE_POURCENTAGE_FRAIS_GESTION_DEFAUT,
        parametres.CLE_POURCENTAGE_ECO_PARTICIPATION_DEFAUT,
        parametres.CLE_POURCENTAGE_ACOMPTE_DEFAUT,
        parametres.CLE_PRIX_JEH_DEFAUT,
        parametres.CLE_DUREE_RECETTE_INTERMEDIAIRE_SEMAINES,
        parametres.CLE_DUREE_RECETTE_FINALE_SEMAINES,
        parametres.CLE_DELAI_VALIDITE_PROPOSITION_JOURS,
        CLE_MONTANT_TOTAL_SANS_FRAIS,
    ]


#: Correspondance HubSpot du montant total sans frais (§15.12) : le portail d'ETIC a renommé la
#: propriété, le seed y pose son nom.
CLE_MONTANT_TOTAL_SANS_FRAIS = "hubspot.propriete_transaction.total_signe_sans_frais"


def test_le_seed_pose_le_nom_du_montant_total_sans_frais_sur_le_portail_d_etic(
    db: Session,
) -> None:
    """La clé est celle de la page Correspondance HubSpot, et sa valeur le nom du portail."""
    _seeder()

    db.expire_all()
    assert CLE_MONTANT_TOTAL_SANS_FRAIS in {e.cle for e in correspondance_hubspot.ENTREES}
    assert db.get(Parametre, CLE_MONTANT_TOTAL_SANS_FRAIS).valeur == "montant_total_sans_frais"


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
    parametre = db.get(Parametre, parametres.CLE_SEUIL_FRAICHEUR_HEURES)
    parametre.valeur = 48
    db.commit()

    second = _seeder()

    assert second["parametres_crees"] == []
    db.expire_all()
    assert db.get(Parametre, parametres.CLE_SEUIL_FRAICHEUR_HEURES).valeur == 48

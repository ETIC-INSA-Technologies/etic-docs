"""Prompts IA — textes donnés au fournisseur d'IA, réglables par un administrateur (ADM-04).

La page (`/api/v1/prompts-ia`) : lecture des défauts, remplacement, retour au défaut (le texte
par défaut supprime le réglage), refus, journal d'audit, et routes génériques fermées aux clés
`ia.prompt.*`. Que l'analyse emploie
les textes réglés est vérifié dans `test_analyse_phasage.py` et `test_ia_claude.py`.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.integrations.ia import prompt
from app.models import Parametre
from app.schemas.prompt_ia import LONGUEUR_MAX_PROMPT
from app.services import analyse_phasage, prompts_ia
from app.services.audit import ACTION_PARAMETRE_MODIFICATION
from tests.aides import erreur, evenements_audit

CHEMIN = "/api/v1/prompts-ia"
CLE = prompts_ia.cle(prompts_ia.ANALYSE_PHASAGE, "systeme")
CLE_CC = prompts_ia.cle(prompts_ia.ANALYSE_CONVENTION_CADRE, "systeme")


def _par_cle(reponse) -> dict[str, dict]:
    return {entree["cle"]: entree for entree in reponse.json()}


def test_sans_reglage_les_textes_par_defaut_sont_en_vigueur(client, entetes_manage) -> None:
    reponse = client.get(CHEMIN, headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    entrees = _par_cle(reponse)
    assert list(entrees) == [entree.cle for entree in prompts_ia.PROMPTS]
    systeme = entrees[CLE]
    assert systeme["valeur"] == systeme["defaut"] == prompt.PROMPT_SYSTEME
    assert systeme["modifie"] is False
    assert systeme["groupe"] == "Analyse d'un document"
    # La page dit ce que l'analyse lit et extrait, sources commerciales et garantie comprises.
    for source in ("proposition commerciale", "convention d'étude", "bon de commande"):
        assert source in systeme["description"]
        assert source in systeme["defaut"]
    assert "garantie" in systeme["description"]
    assert "garantie" in systeme["defaut"]


def test_seul_le_prompt_systeme_se_regle(client, entetes_manage) -> None:
    """§15.42 : consigne d'analyse et introductions structurent la requête, et restent au code —
    un prompt système par analyse."""
    assert [entree.cle for entree in prompts_ia.PROMPTS] == [CLE, CLE_CC]
    for analyse in (prompts_ia.ANALYSE_PHASAGE, prompts_ia.ANALYSE_CONVENTION_CADRE):
        for champ in ("analyse", "introduction_contextes", "introduction_fiche_precedente"):
            cle = prompts_ia.cle(analyse, champ)
            reponse = client.put(f"{CHEMIN}/{cle}", json={"texte": "x"}, headers=entetes_manage)
            assert reponse.status_code == 404


def test_la_convention_cadre_a_son_propre_prompt_systeme(client, entetes_manage) -> None:
    """§5.6 : l'analyse d'une CC a son groupe sur la page, et son texte dit ce qu'elle lit — et
    que les dates ne se calculent pas."""
    systeme = _par_cle(client.get(CHEMIN, headers=entetes_manage))[CLE_CC]

    assert systeme["groupe"] == "Analyse d'une convention cadre"
    assert systeme["valeur"] == systeme["defaut"] == prompt.PROMPT_SYSTEME_CONVENTION_CADRE
    assert systeme["defaut"] != prompt.PROMPT_SYSTEME
    for terme in ("objectifs", "type de client", "cartouches de signature", "durée"):
        assert terme in systeme["description"]
    assert "Ne calcule jamais de date de fin" in systeme["defaut"]


def test_une_analyse_lit_les_consignes_de_sa_source(db: Session) -> None:
    """Chaque source lit le prompt de son analyse : la CC le sien, toute autre celui du
    phasage — et un réglage de l'un ne touche pas l'autre."""
    db.add(Parametre(cle=CLE_CC, valeur="Prompt de la CC."))
    db.commit()

    for source, attendu in (
        ("CC", "Prompt de la CC."),
        ("CE", prompt.PROMPT_SYSTEME),
        ("phasage", prompt.PROMPT_SYSTEME),
    ):
        analyse = analyse_phasage.sorte_analyse(source).analyse
        assert prompts_ia.consignes(db, analyse).systeme == attendu


def test_les_prompts_sont_reserves_a_manage(client, entetes_read) -> None:
    assert client.get(CHEMIN, headers=entetes_read).status_code == 403
    reponse = client.put(f"{CHEMIN}/{CLE}", json={"texte": "x"}, headers=entetes_read)
    assert reponse.status_code == 403


def test_un_texte_modifie_est_enregistre_et_journalise(client, entetes_manage, db: Session) -> None:
    reponse = client.put(f"{CHEMIN}/{CLE}", json={"texte": "Nouveau."}, headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["valeur"] == "Nouveau."
    assert reponse.json()["modifie"] is True
    assert db.get(Parametre, CLE).valeur == "Nouveau."
    [evenement] = evenements_audit(db, action=ACTION_PARAMETRE_MODIFICATION)
    assert evenement.cible_id == CLE
    assert evenement.details["valeur_apres"] == "Nouveau."
    assert _par_cle(client.get(CHEMIN, headers=entetes_manage))[CLE]["valeur"] == "Nouveau."


def _retablir(client, entetes) -> object:
    """Le retour au défaut tel que l'admin le fait : le texte par défaut, enregistré."""
    return client.put(f"{CHEMIN}/{CLE}", json={"texte": prompt.PROMPT_SYSTEME}, headers=entetes)


def test_le_retour_au_defaut_supprime_le_reglage_et_se_journalise(
    client, entetes_manage, db: Session
) -> None:
    client.put(f"{CHEMIN}/{CLE}", json={"texte": "Nouveau."}, headers=entetes_manage)

    reponse = _retablir(client, entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["valeur"] == prompt.PROMPT_SYSTEME
    assert reponse.json()["modifie"] is False
    db.expire_all()
    assert db.get(Parametre, CLE) is None
    *_, evenement = evenements_audit(db, action=ACTION_PARAMETRE_MODIFICATION)
    assert evenement.details["valeur_avant"] == "Nouveau."
    assert evenement.details["valeur_apres"] is None


def test_retablir_un_texte_non_modifie_ne_journalise_rien(
    client, entetes_manage, db: Session
) -> None:
    reponse = _retablir(client, entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert evenements_audit(db, action=ACTION_PARAMETRE_MODIFICATION) == []


def test_un_texte_identique_au_defaut_supprime_le_reglage(
    client, entetes_manage, db: Session
) -> None:
    db.add(Parametre(cle=CLE, valeur="Ancien."))
    db.commit()

    reponse = client.put(
        f"{CHEMIN}/{CLE}", json={"texte": prompt.PROMPT_SYSTEME}, headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["modifie"] is False
    db.expire_all()
    assert db.get(Parametre, CLE) is None


def test_un_texte_egal_au_defaut_aux_espaces_pres_supprime_le_reglage(
    client, entetes_manage, db: Session
) -> None:
    db.add(Parametre(cle=CLE, valeur="Ancien."))
    db.commit()

    texte = f"{prompt.PROMPT_SYSTEME}\n"
    reponse = client.put(f"{CHEMIN}/{CLE}", json={"texte": texte}, headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    db.expire_all()
    assert db.get(Parametre, CLE) is None


def test_un_reglage_n_est_modifie_que_s_il_s_ecarte_du_defaut(
    client, entetes_manage, db: Session
) -> None:
    """Un réglage que le défaut du code a rejoint ne change rien : il n'est pas dit modifié. Si
    le défaut évolue encore, il s'en écarte, se montre modifié, et le retour au défaut le retire."""
    db.add(Parametre(cle=CLE, valeur=f"  {prompt.PROMPT_SYSTEME}\n"))
    db.commit()
    assert _par_cle(client.get(CHEMIN, headers=entetes_manage))[CLE]["modifie"] is False

    db.get(Parametre, CLE).valeur = "Ancien défaut."
    db.commit()
    assert _par_cle(client.get(CHEMIN, headers=entetes_manage))[CLE]["modifie"] is True
    reponse = _retablir(client, entetes_manage)
    assert reponse.json()["modifie"] is False
    db.expire_all()
    assert db.get(Parametre, CLE) is None


def test_un_texte_vide_ou_trop_long_est_refuse(client, entetes_manage, db: Session) -> None:
    for texte in ("   ", "x" * (LONGUEUR_MAX_PROMPT + 1)):
        reponse = client.put(f"{CHEMIN}/{CLE}", json={"texte": texte}, headers=entetes_manage)
        assert reponse.status_code == 422, reponse.text
        assert erreur(reponse)["details"]["errors"][0]["loc"] == ["body", "texte"]
    assert db.get(Parametre, CLE) is None


def test_une_cle_inconnue_est_introuvable(client, entetes_manage) -> None:
    cle = "ia.prompt.phasage.inconnu"
    assert (
        client.put(f"{CHEMIN}/{cle}", json={"texte": "x"}, headers=entetes_manage).status_code
        == 404
    )


def test_les_routes_generiques_ne_touchent_pas_les_prompts(
    client, entetes_manage, db: Session
) -> None:
    db.add(Parametre(cle=CLE, valeur="Réglé."))
    db.commit()

    assert client.get("/api/v1/parametres", headers=entetes_manage).json() == []
    reponse = client.put(f"/api/v1/parametres/{CLE}", json={"valeur": "x"}, headers=entetes_manage)
    assert reponse.status_code == 400
    assert "Prompts IA" in erreur(reponse)["message"]
    db.expire_all()
    assert db.get(Parametre, CLE).valeur == "Réglé."


def test_une_valeur_illisible_vaut_le_defaut(db: Session) -> None:
    db.add(Parametre(cle=CLE, valeur=42))
    db.commit()

    consignes = prompts_ia.consignes(db, prompts_ia.ANALYSE_PHASAGE)
    assert consignes == prompt.CONSIGNES_PHASAGE

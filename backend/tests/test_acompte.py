"""Acompte et modalités de paiement d'une PC, CE ou BC — GEN-18 (cahier §5.7, §15.25).

Critère d'acceptation, mot pour mot : « CE à 13 000 € HT, acompte à 30 % → acompte de
3 900 € HT, "trois mille neuf cents euros", solde de 9 100 € HT ; acompte désactivé → solde de
13 000 € HT ; le choix est pré-rempli à la génération suivante. »

Trois étages, du plus pur au bout en bout :

- le calcul (`services/acompte.py`) et les balises du catalogue (`resolution_balises`), sur un
  contexte construit à la main ;
- la demande de l'aperçu, pré-remplie du dernier choix ou du défaut des Paramètres (ADM-04),
  et décidée par la nature du type (`core/natures.py`) ;
- l'enregistrement (`/generation/acompte`, `/carte/generation/acompte`) : écriture du bloc,
  journal, resynchronisation conservée, aperçu recalculé rendu — puis la génération qui imprime
  les montants.

La base de l'étude de bout en bout vaut 13 000 € HT, frais compris : 12 000 € de total signé sans
frais, 800 € de frais de gestion, 200 € d'éco-participation.
"""

from __future__ import annotations

import itertools
import operator
import random
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core import natures
from app.core.constants import (
    FORMAT_BALISE_MONTANT,
    FORMAT_BALISE_MONTANT_COURT,
    FORMAT_BALISE_MONTANT_LETTRES,
    ORIGINE_DONNEE_ACOMPTE,
    ORIGINE_DONNEE_HUBSPOT,
    ORIGINE_DONNEE_PHASAGE,
)
from app.core.errors import AppError
from app.core.typographie import INSECABLE, montant_document
from app.models import EtudeJson
from app.schemas.etude_json import valider_payload
from app.services import acompte, audit, resolution_balises
from app.services.generation import demandes
from tests import VARIABLES
from tests.aides import (
    erreur,
    evenements_audit,
    lectures_associations_contacts,
    lectures_etudes_json,
    lectures_transaction,
    rattacher_balise,
    requetes_sql,
)
from tests.aides_generation import simulation_reussie
from tests.reglages_generation import contexte_generation
from tests.test_resolution_balises import Balise, _payload, contexte

RACINE_DRIVE = VARIABLES["GOOGLE_SHARED_DRIVE_ID"]
SIMULATION = "/api/v1/generation/simulation"
ENREGISTREMENT = "/api/v1/generation/acompte"
GENERATION = "/api/v1/generation"
CHEMIN_CARTE_ACOMPTE = "/api/v1/carte/generation/acompte"


# --- Le calcul -----------------------------------------------------------------------------


def _jeh(*lots: tuple[int, float]) -> tuple[acompte.JehAcompte, ...]:
    return tuple(acompte.JehAcompte(nb_jeh=nb, prix_jeh=prix) for nb, prix in lots)


def _calculer(
    frais: float, *lots: tuple[int, float], pourcentage: float, actif: bool = True
) -> acompte.MontantsAcompte | acompte.SansMontants:
    """L'acompte d'une étude faite de `frais` et de `lots` de JEH (nombre, prix)."""
    total = frais + sum(nb * prix for nb, prix in lots)
    return acompte.calculer(
        round(total, 2), frais=frais, jeh=_jeh(*lots), actif=actif, pourcentage=pourcentage
    )


def test_gen18_le_critere_d_acceptation_sur_13_000_euros() -> None:
    """1 000 € de frais et 30 JEH à 400 € : atteindre 30 % (3 900 €), c'est les frais et 8 JEH
    — 7 n'y suffisent pas (3 800 €)."""
    calcul = _calculer(1000.0, (30, 400.0), pourcentage=30)

    assert isinstance(calcul, acompte.MontantsAcompte)
    assert (calcul.acompte_ht, calcul.solde_ht) == (4200.0, 8800.0)
    assert (calcul.frais_ht, calcul.jeh) == (1000.0, _jeh((8, 400.0)))
    assert calcul.pourcentage_reel == 32.31
    # TTC indicatif, TVA à 20 % : le solde est le reste, acompte et solde font le total.
    assert (calcul.acompte_ttc, calcul.solde_ttc) == (5040.0, 10560.0)


def test_gen18_un_acompte_qui_tombe_juste_vaut_le_pourcentage_demande() -> None:
    calcul = _calculer(1000.0, (30, 400.0), pourcentage=40)

    assert isinstance(calcul, acompte.MontantsAcompte)
    # 5 200 € : 10 JEH s'arrêtent à 5 000 €, il en faut 11.
    assert (calcul.acompte_ht, calcul.pourcentage_reel) == (5400.0, 41.54)
    juste = _calculer(1000.0, (30, 400.0), pourcentage=20)
    assert isinstance(juste, acompte.MontantsAcompte)
    assert (juste.acompte_ht, juste.pourcentage_reel, juste.jeh) == (2600.0, 20.0, _jeh((4, 400.0)))


def test_gen18_sans_acompte_le_solde_porte_le_total() -> None:
    calcul = _calculer(1000.0, (30, 400.0), pourcentage=30, actif=False)

    assert isinstance(calcul, acompte.MontantsAcompte)
    assert (calcul.acompte_ht, calcul.solde_ht, calcul.solde_ttc) == (0.0, 13000.0, 15600.0)
    assert (calcul.pourcentage_reel, calcul.frais_ht, calcul.jeh) == (0.0, 0.0, ())


def test_gen18_plusieurs_prix_l_acompte_est_le_plus_petit_qui_atteint_la_cible() -> None:
    """Cible : 3 882 €. Les JEH d'un seul prix ne l'atteignent qu'à 4 040 € (9 JEH à 400 €,
    ou 8 à 450 €) ; le mélange des deux s'arrête à 3 890 €."""
    calcul = _calculer(440.0, (20, 400.0), (10, 450.0), pourcentage=30)

    assert isinstance(calcul, acompte.MontantsAcompte)
    assert calcul.jeh == _jeh((3, 400.0), (5, 450.0))
    assert (calcul.acompte_ht, calcul.solde_ht) == (3890.0, 9050.0)
    assert calcul.pourcentage_reel == 30.06


def test_gen18_l_acompte_n_est_pas_sous_la_cible_meme_d_un_euro() -> None:
    """201 € visés, des JEH à 100 € : 200 € en est tout près, mais en dessous — 300 €."""
    calcul = _calculer(0.0, (10, 100.0), pourcentage=20.1)

    assert isinstance(calcul, acompte.MontantsAcompte)
    assert (calcul.acompte_ht, calcul.pourcentage_reel) == (300.0, 30.0)


def test_gen18_a_montant_egal_les_jeh_des_premiers_prix() -> None:
    """600 € se font de deux JEH à 300 € ou d'un seul à 600 € : ceux du premier prix."""
    calcul = _calculer(0.0, (2, 300.0), (1, 600.0), pourcentage=50)

    assert isinstance(calcul, acompte.MontantsAcompte)
    assert calcul.jeh == _jeh((2, 300.0))


def test_gen18_l_acompte_laisse_toujours_un_jeh_au_solde() -> None:
    """L'exception : atteindre 99 % demanderait les deux JEH ; l'acompte reste en dessous."""
    calcul = _calculer(100.0, (2, 500.0), pourcentage=99)

    assert isinstance(calcul, acompte.MontantsAcompte)
    assert (calcul.acompte_ht, calcul.solde_ht, calcul.jeh) == (600.0, 500.0, _jeh((1, 500.0)))


def test_gen18_des_frais_au_dela_de_la_cible_font_tout_l_acompte() -> None:
    calcul = _calculer(500.0, (5, 100.0), pourcentage=30)

    assert isinstance(calcul, acompte.MontantsAcompte)
    assert (calcul.acompte_ht, calcul.frais_ht, calcul.jeh) == (500.0, 500.0, ())
    assert calcul.pourcentage_reel == 50.0


def test_gen18_sans_frais_l_acompte_facture_au_moins_un_jeh() -> None:
    """1 % de 3 000 € : rien serait plus près que 1 000 €, mais un acompte n'est pas nul."""
    calcul = _calculer(0.0, (3, 1000.0), pourcentage=1)

    assert isinstance(calcul, acompte.MontantsAcompte)
    assert (calcul.acompte_ht, calcul.jeh) == (1000.0, _jeh((1, 1000.0)))


@pytest.mark.parametrize("lots", [(), ((1, 400.0),)])
def test_gen18_sans_jeh_a_retenir_l_acompte_actif_n_a_pas_de_montants(lots) -> None:
    """Sans JEH facturé, ou avec un seul et sans frais : rien à mettre dans l'acompte sans
    facturer toute l'étude. Désactivé, il n'a besoin d'aucun JEH."""
    assert _calculer(0.0, *lots, pourcentage=30) is acompte.SansMontants.SANS_JEH
    sans = _calculer(0.0, *lots, pourcentage=30, actif=False)
    assert isinstance(sans, acompte.MontantsAcompte)


def test_gen18_un_prix_nul_n_entre_pas_dans_la_composition() -> None:
    assert _calculer(0.0, (3, 0.0), pourcentage=30) is acompte.SansMontants.SANS_JEH
    calcul = _calculer(100.0, (3, 0.0), (4, 100.0), pourcentage=50)
    assert isinstance(calcul, acompte.MontantsAcompte)
    assert (calcul.jeh, calcul.nb_jeh_acompte, calcul.nb_jeh_solde) == (_jeh((2, 100.0)), 2, 2)


def test_gen18_le_pourcentage_reel_n_est_ni_0_ni_100_pour_un_acompte_partiel() -> None:
    """Des frais écrasants : 99,998 % du total s'arrondirait à 100 %, et le solde à 0 %."""
    calcul = _calculer(1_000_000.0, (2, 10.0), pourcentage=50)

    assert isinstance(calcul, acompte.MontantsAcompte)
    assert (calcul.solde_ht, calcul.pourcentage_reel) == (20.0, 99.99)


def test_gen18_chaque_motif_sans_montants_a_sa_phrase_et_sa_consigne() -> None:
    assert set(demandes._PHRASES_SANS_MONTANTS) == set(acompte.SansMontants)
    assert set(resolution_balises._ACOMPTE_SANS_MONTANTS) == set(acompte.SansMontants)


def test_gen18_un_acompte_desactive_sans_total_n_explique_rien() -> None:
    """Désactivé, il n'a pas besoin de montants : la fenêtre n'invite à aucune action."""
    payload = _payload(transaction={"montant_total_sans_frais": 1800.0})
    actif = demandes.acompte_propose(valider_payload(payload), pourcentage_defaut=30)
    payload["acompte"] = {"actif": False, "pourcentage": 30}
    inactif = demandes.acompte_propose(valider_payload(payload), pourcentage_defaut=30)

    assert (actif.montants, inactif.montants) == (None, None)
    assert actif.sans_montants is not None
    assert inactif.sans_montants is None


def test_gen18_au_centime_acompte_et_solde_font_le_total() -> None:
    calcul = _calculer(12.34, (3, 333.33), pourcentage=30)

    assert isinstance(calcul, acompte.MontantsAcompte)
    assert (calcul.acompte_ht, calcul.solde_ht) == (345.67, 666.66)
    assert calcul.acompte_ttc + calcul.solde_ttc == pytest.approx(1214.80)


@pytest.mark.parametrize("lots", [((10**9, 400.01), (10**9, 399.99)), ((10**6, 1.0),)])
def test_gen18_une_etude_demesuree_n_a_pas_de_composition(lots) -> None:
    """Un JSON édité à la main, trop de montants ou trop de JEH : le calcul renonce plutôt que
    de tourner sans borne de mémoire ni de temps."""
    assert _calculer(0.0, *lots, pourcentage=30) is acompte.SansMontants.DEMESURE


def test_gen18_l_acompte_est_celui_d_une_enumeration_exhaustive() -> None:
    """Sur des études tirées au hasard, à plusieurs prix : le montant retenu est, parmi toutes
    les compositions, le plus petit qui atteint la cible, à défaut le plus grand en dessous."""
    hasard = random.Random(18)
    for _ in range(300):
        lots = [
            (hasard.randint(1, 7), hasard.choice([300.0, 320.0, 350.0, 400.0, 450.5, 380.33]))
            for _ in range(hasard.randint(1, 4))
        ]
        lots = list({prix: (nb, prix) for nb, prix in lots}.values())
        frais = hasard.choice([0.0, 50.0, 123.45, 900.0, 4000.0])
        centiemes = hasard.randint(100, 9900)
        total = round((frais + sum(nb * prix for nb, prix in lots)) * 100)
        centimes = [round(prix * 100) for _, prix in lots]
        candidats = [
            round(frais * 100) + sum(map(operator.mul, pris, centimes))
            for pris in itertools.product(*(range(nb + 1) for nb, _ in lots))
        ]
        candidats = [m for m in candidats if 0 < m < total]
        calcul = _calculer(frais, *lots, pourcentage=centiemes / 100)
        if not candidats:
            assert calcul is acompte.SansMontants.SANS_JEH
            continue
        atteignent = [m for m in candidats if 10_000 * m >= centiemes * total]
        attendu = min(atteignent) if atteignent else max(candidats)
        assert isinstance(calcul, acompte.MontantsAcompte)
        assert round(calcul.acompte_ht * 100) == attendu, (frais, lots, centiemes)
        assert calcul.acompte_ht == pytest.approx(
            calcul.frais_ht + sum(lot.nb_jeh * lot.prix_jeh for lot in calcul.jeh)
        )


def test_gen18_les_jeh_factures_se_comptent_par_prix() -> None:
    """Ni les phases offertes ni les optionnelles, ni un prix nul ; l'ordre est celui du
    phasage."""
    phases = [
        {"numero": 1, "titre": "A", "nb_jeh": 4, "prix_jeh": 400.0},
        {"numero": 2, "titre": "B", "nb_jeh": 3, "prix_jeh": 450.0},
        {"numero": 3, "titre": "C", "nb_jeh": 6, "prix_jeh": 400.0},
        {"numero": 4, "titre": "D", "nb_jeh": 2, "prix_jeh": 400.0, "offerte": True},
        {"numero": 5, "titre": "E", "nb_jeh": 5, "prix_jeh": 400.0, "optionnelle": True},
        {"numero": 6, "titre": "F", "nb_jeh": 1, "prix_jeh": 0.0},
    ]
    modele = valider_payload(_payload(phases=phases, livrables=[], elements_client=[]))

    assert acompte.jeh_factures(modele) == _jeh((10, 400.0), (3, 450.0))


def test_gen18_les_montants_de_l_etude_partent_de_ses_frais_et_de_ses_phases() -> None:
    """205 € de frais, 10 JEH à 400 € : viser 30 % de 4 205 €, c'est les frais et 3 JEH."""
    calcul = acompte.montants(valider_payload(_payload()), actif=True, pourcentage=30)

    assert isinstance(calcul, acompte.MontantsAcompte)
    assert (calcul.acompte_ht, calcul.solde_ht) == (1405.0, 2800.0)
    assert (calcul.frais_ht, calcul.jeh) == (205.0, _jeh((3, 400.0)))
    assert calcul.pourcentage_reel == 33.41


def test_gen18_avant_le_phasage_un_acompte_actif_n_a_pas_de_montants() -> None:
    """Le total est connu, mais aucun JEH : seul un acompte désactivé a des montants."""
    modele = valider_payload(_payload(phases=[], livrables=[], elements_client=[]))

    avec = acompte.montants(modele, actif=True, pourcentage=30)
    assert avec is acompte.SansMontants.SANS_JEH
    sans = acompte.montants(modele, actif=False, pourcentage=30)
    assert isinstance(sans, acompte.MontantsAcompte)
    assert sans.solde_ht == 2005.0


def test_gen18_la_base_est_le_prix_des_phases_frais_compris() -> None:
    """§15.39 : avec des phases, c'est leur prix que le budget additionne, et le total HT en est
    la somme frais compris — le total signé ne sert qu'avant le phasage."""
    modele = valider_payload(_payload())

    # 4 000 € de phases, 200 € de frais de gestion, 5 € d'éco-participation.
    assert acompte.total_ht(modele) == 4205.0


def test_gen18_avant_le_phasage_la_base_est_le_total_signe() -> None:
    modele = valider_payload(_payload(phases=[], livrables=[], elements_client=[]))

    # 1 800 € de total signé sans frais, 200 € de frais de gestion, 5 € d'éco-participation.
    assert acompte.total_ht(modele) == 2005.0


def test_gen18_sans_total_signe_la_base_part_du_prix_des_phases() -> None:
    transaction = {"montant_frais_gestion": 200.0, "montant_eco_participation": 0.0}
    modele = valider_payload(_payload(transaction=transaction))

    # Deux phases de 4 et 6 JEH à 400 € ; un frais à 0 est un montant, pas une absence.
    assert acompte.total_ht(modele) == 4200.0


@pytest.mark.parametrize("actif", [True, False])
@pytest.mark.parametrize(
    ("pourcentage", "motif"),
    [
        (-1, "pourcentage_hors_plage"),
        (0, "pourcentage_hors_plage"),
        (1e-300, "pourcentage_hors_plage"),
        (0.5, "pourcentage_hors_plage"),
        (99.5, "pourcentage_hors_plage"),
        (100, "pourcentage_hors_plage"),
        (30.123, "pourcentage_au_centieme"),
    ],
)
def test_gen18_le_json_refuse_un_acompte_hors_plage_actif_ou_non(
    actif: bool, pourcentage: float, motif: str
) -> None:
    """La plage de la fenêtre tient aussi pour une édition du JSON, que l'acompte soit actif ou
    non (décision du 2026-10-21). Le bloc `acompte` et les entrées de la fenêtre (admin, carte)
    ont le même type, `PourcentageAcompte` : les bornes se balaient ici, la route n'en rejoue
    que deux."""
    with pytest.raises(AppError) as refus:
        valider_payload(_payload(acompte={"actif": actif, "pourcentage": pourcentage}))
    (erreur_json,) = refus.value.details["erreurs"]
    assert (erreur_json["champ"], erreur_json["type"]) == ("acompte.pourcentage", motif)
    assert erreur_json["message"] == "De 1 % à 99 %, au centième."


@pytest.mark.parametrize("actif", [True, False])
@pytest.mark.parametrize("pourcentage", [1, 99, 30.25])
def test_gen18_le_json_admet_un_acompte_dans_la_plage(actif: bool, pourcentage: float) -> None:
    modele = valider_payload(_payload(acompte={"actif": actif, "pourcentage": pourcentage}))
    assert modele.acompte is not None
    assert (modele.acompte.actif, modele.acompte.pourcentage) == (actif, pourcentage)


def test_gen18_un_total_signe_a_zero_rend_la_base_inconnue() -> None:
    """La base des frais et celle de l'acompte sont une seule règle (`prix_sans_frais`) : avant
    le phasage, un total signé à 0 est une valeur, et un prix nul rend la base de l'acompte
    inconnue."""
    transaction = {
        "montant_total_sans_frais": 0.0,
        "montant_frais_gestion": 200.0,
        "montant_eco_participation": 0.0,
    }
    modele = valider_payload(
        _payload(transaction=transaction, phases=[], livrables=[], elements_client=[])
    )

    assert acompte.prix_sans_frais(modele) == 0.0
    assert acompte.total_ht(modele) is None


def test_gen18_un_frais_inconnu_rend_la_base_inconnue() -> None:
    transaction = {"montant_total_sans_frais": 1800.0, "montant_frais_gestion": 200.0}
    modele = valider_payload(_payload(transaction=transaction))

    assert acompte.total_ht(modele) is None
    sans = acompte.montants(modele, actif=True, pourcentage=30)
    assert sans is acompte.SansMontants.SANS_TOTAL


# --- Les balises ---------------------------------------------------------------------------


def _treize_mille(choix: dict[str, Any] | None) -> dict[str, object]:
    """Payload à 13 000 € HT frais compris — 30 JEH à 400 €, 1 000 € de frais —, avec le choix
    d'acompte donné."""
    return _payload(
        transaction={
            "montant_total_sans_frais": 12000.0,
            "montant_frais_gestion": 800.0,
            "montant_eco_participation": 200.0,
        },
        phases=[{"numero": 1, "titre": "Développement", "nb_jeh": 30, "prix_jeh": 400.0}],
        livrables=[],
        elements_client=[],
        acompte=choix,
    )


def _resoudre(payload: dict[str, object], *balises: Balise) -> resolution_balises.Resolution:
    return resolution_balises.resoudre(
        contexte(payload=payload), balises, generation=contexte_generation()
    )


def test_gen18_les_balises_d_acompte_en_chiffres_et_en_lettres() -> None:
    resolution = _resoudre(
        _treize_mille({"actif": True, "pourcentage": 30}),
        Balise("a", "acompte.montant_ht", FORMAT_BALISE_MONTANT),
        Balise("a_lettres", "acompte.montant_ht", FORMAT_BALISE_MONTANT_LETTRES),
        Balise("a_ttc", "acompte.montant_ttc", FORMAT_BALISE_MONTANT),
        Balise("s", "solde.montant_ht", FORMAT_BALISE_MONTANT),
        Balise("s_ttc", "solde.montant_ttc", FORMAT_BALISE_MONTANT),
        Balise("p", "acompte.pourcentage"),
        Balise("sp", "solde.pourcentage"),
        Balise("n", "acompte.nombre_factures"),
        Balise("aj", "acompte.nb_jeh"),
        Balise("sj", "solde.nb_jeh"),
    )

    assert resolution.manquantes == ()
    valeurs = resolution.valeurs
    # Les 30 JEH facturés se partagent entre l'acompte et le solde.
    assert (valeurs["aj"], valeurs["sj"]) == ("8", "22")
    # 30 % demandés : les 1 000 € de frais et 8 JEH à 400 €.
    assert valeurs["a"] == montant_document(4200)
    assert valeurs["a_lettres"] == "quatre mille deux cents euros"
    assert valeurs["a_ttc"] == montant_document(5040)
    assert valeurs["s"] == montant_document(8800)
    assert valeurs["s_ttc"] == montant_document(10560)
    # Le pourcentage imprimé est celui de l'acompte obtenu, pas la cible.
    assert valeurs["p"] == f"32,31{INSECABLE}%"
    # Modalités de paiement d'une PC (§15.25) : « 2 factures », « … HT - 67,69 % ».
    assert valeurs["sp"] == f"67,69{INSECABLE}%"
    assert valeurs["n"] == "2 factures"


def test_gen18_acompte_desactive_le_solde_porte_le_total() -> None:
    resolution = _resoudre(
        _treize_mille({"actif": False, "pourcentage": 30}),
        Balise("s", "solde.montant_ht", FORMAT_BALISE_MONTANT),
        Balise("a", "acompte.montant_ht", FORMAT_BALISE_MONTANT),
        Balise("p", "acompte.pourcentage"),
        Balise("sp", "solde.pourcentage"),
        Balise("n", "acompte.nombre_factures"),
    )

    assert resolution.valeurs == {
        "s": montant_document(13000),
        "a": montant_document(0),
        "p": f"0{INSECABLE}%",
        "sp": f"100{INSECABLE}%",
        "n": "1 facture",
    }


def test_gen18_le_pourcentage_du_solde_complete_celui_de_l_acompte() -> None:
    resolution = _resoudre(
        _treize_mille({"actif": True, "pourcentage": 12.5}), Balise("sp", "solde.pourcentage")
    )

    # 12,5 % visés : 1 000 € de frais et 2 JEH à 400 €, soit 13,85 % de 13 000 €.
    assert resolution.valeurs == {"sp": f"86,15{INSECABLE}%"}


def test_gen18_un_acompte_actif_sans_jeh_renvoie_a_l_analyse() -> None:
    """Avant le phasage, le total est connu mais l'acompte n'a aucun JEH à retenir."""
    payload = _payload(
        phases=[], livrables=[], elements_client=[], acompte={"actif": True, "pourcentage": 30}
    )

    balise = Balise("a", "acompte.montant_ht", FORMAT_BALISE_MONTANT)
    (manquante,) = _resoudre(payload, balise).manquantes
    assert manquante.origine == ORIGINE_DONNEE_PHASAGE
    assert "nombre entier de JEH" in manquante.message


def test_gen18_un_acompte_desactive_s_imprime_avant_le_phasage() -> None:
    payload = _payload(
        phases=[], livrables=[], elements_client=[], acompte={"actif": False, "pourcentage": 30}
    )

    resolution = _resoudre(payload, Balise("s", "solde.montant_ht", FORMAT_BALISE_MONTANT))
    assert resolution.valeurs == {"s": montant_document(2005)}


@pytest.mark.parametrize(
    "balise",
    [
        Balise("a", "acompte.montant_ht", FORMAT_BALISE_MONTANT),
        Balise("sp", "solde.pourcentage"),
        Balise("n", "acompte.nombre_factures"),
    ],
)
def test_gen18_un_acompte_non_enregistre_est_une_donnee_manquante(balise) -> None:
    resolution = _resoudre(_treize_mille(None), balise)

    (manquante,) = resolution.manquantes
    assert manquante.origine == ORIGINE_DONNEE_ACOMPTE
    assert "fenêtre de génération" in manquante.message


def test_gen18_un_total_inconnu_renvoie_a_hubspot() -> None:
    payload = _payload(
        transaction={"montant_total_sans_frais": 1800.0}, acompte={"actif": True, "pourcentage": 30}
    )

    balise = Balise("s", "solde.montant_ht", FORMAT_BALISE_MONTANT)
    (manquante,) = _resoudre(payload, balise).manquantes
    assert manquante.origine == ORIGINE_DONNEE_HUBSPOT
    assert "total" in manquante.message


def test_gen18_le_catalogue_propose_les_montants_dans_les_deux_formats() -> None:
    for source in ("acompte.montant_ht", "acompte.montant_ttc", "solde.montant_ht"):
        assert resolution_balises.formats_admis(source) == (
            FORMAT_BALISE_MONTANT,
            FORMAT_BALISE_MONTANT_COURT,
            FORMAT_BALISE_MONTANT_LETTRES,
        )
    assert resolution_balises.provenance("solde.montant_ttc") == "etude"


# --- La nature décide ----------------------------------------------------------------------


def test_gen18_seuls_la_pc_la_ce_le_bc_et_le_bc_rectificatif_demandent_l_acompte() -> None:
    """Le BC Rectificatif réécrit tout le BC, acompte compris (§15.27)."""
    assert {code for code in natures.CODES_NATURE if natures.demande_acompte(code)} == {
        "PC",
        "CE",
        "BC",
        "BCRE",
    }
    assert natures.demande_acompte(None) is False


# --- De bout en bout -----------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _sources(
    transaction_hubspot, contacts_hubspot, entreprise_hubspot, officiers_annuaire, lignes_hubspot
) -> None:
    """Une transaction à 13 000 € HT frais compris : 30 JEH à 400 €, 1 000 € de frais."""
    creation = {"createdate": "2026-06-04T19:17:20.000Z", "quantity": "1"}
    lignes_hubspot["DEAL-0421"] = {
        "P1": {
            **creation,
            "name": "Développement",
            "numero_de_phase": "1",
            "quantity": "30",
            "price": "400",
            "amount": "12000",
        },
        "F1": {**creation, "name": "Frais de gestion", "price": "800", "amount": "800"},
        "F2": {**creation, "name": "Éco-participation", "price": "200", "amount": "200"},
    }
    transaction_hubspot(
        proprietes={
            "date_de_signature": "2026-09-01",
            "amount": "13000",
            "montant_total_sans_frais": "12000",
            "frais_de_gestion": "800",
            "eco_participation": "200",
        }
    )
    contacts_hubspot(())
    entreprise_hubspot("E-1", proprietes={"name": "Cliente SA"})
    officiers_annuaire()


@pytest.fixture
def type_ce(db: Session, type_reference, drive_simule, docs_slides_simule):
    """Une CE dont le template imprime l'acompte et le solde."""
    type_document = type_reference(
        "CE",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle CE",
            racine=RACINE_DRIVE,
            texte="Acompte {{acompte}} ({{acompte_lettres}}), solde {{solde}}.",
        ),
    )
    rattacher_balise(db, type_document, "acompte", "acompte.montant_ht", FORMAT_BALISE_MONTANT)
    rattacher_balise(
        db,
        type_document,
        "acompte_lettres",
        "acompte.montant_ht",
        FORMAT_BALISE_MONTANT_LETTRES,
    )
    rattacher_balise(db, type_document, "solde", "solde.montant_ht", FORMAT_BALISE_MONTANT)
    return type_document


@pytest.fixture
def type_pc(db: Session, type_reference, drive_simule, docs_slides_simule):
    """Une proposition commerciale dont les modalités de paiement impriment l'acompte et le
    solde, avec leurs pourcentages (§15.25)."""
    type_document = type_reference(
        "PC",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle PC",
            racine=RACINE_DRIVE,
            texte=(
                "{{factures}} : acompte {{acompte}} HT - {{pct}}, "
                "solde {{solde}} HT - {{pct_solde}}."
            ),
        ),
    )
    rattacher_balise(db, type_document, "factures", "acompte.nombre_factures")
    rattacher_balise(db, type_document, "acompte", "acompte.montant_ht", FORMAT_BALISE_MONTANT)
    rattacher_balise(db, type_document, "pct", "acompte.pourcentage")
    rattacher_balise(db, type_document, "solde", "solde.montant_ht", FORMAT_BALISE_MONTANT)
    rattacher_balise(db, type_document, "pct_solde", "solde.pourcentage")
    return type_document


@pytest.fixture
def type_nda(db: Session, type_reference, drive_simule, docs_slides_simule):
    """Un accord de confidentialité : il ne demande pas d'acompte."""
    type_document = type_reference(
        "NDA",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle NDA", racine=RACINE_DRIVE, texte="Accord {{numero}}"
        ),
    )
    rattacher_balise(db, type_document, "numero", "etude.numero")
    return type_document


def _demande_acompte(apercu: dict[str, Any]) -> dict[str, Any]:
    (demande,) = [d for d in apercu["demandes"] if d["sorte"] == "acompte"]
    return demande


def _enregistrer(client, entetes, etude, type_document, **choix):
    corps = {"etude_id": etude.id, "type_document_id": type_document.id, **choix}
    return client.post(ENREGISTREMENT, headers=entetes, json=corps)


def test_gen18_la_ce_propose_le_defaut_tant_que_rien_n_est_enregistre(
    client, entetes_manage, etude, type_ce
):
    reponse = client.post(
        SIMULATION,
        headers=entetes_manage,
        json={"etude_id": etude.id, "type_document_id": type_ce.id},
    )

    assert reponse.status_code == 200, reponse.text
    apercu = reponse.json()
    assert _demande_acompte(apercu) == {
        "sorte": "acompte",
        "actif": True,
        "pourcentage": 30.0,
        "enregistre": False,
        "montants": {
            "total_ht": 13000.0,
            "acompte_ht": 4200.0,
            "solde_ht": 8800.0,
            "acompte_ttc": 5040.0,
            "solde_ttc": 10560.0,
            "pourcentage_reel": 32.31,
            "frais_ht": 1000.0,
            "jeh": [{"nb_jeh": 8, "prix_jeh": 400.0}],
        },
        "sans_montants": None,
    }
    # Le choix n'est pas enregistré : le document ne l'imprimerait pas.
    assert apercu["generation_possible"] is False
    assert {m["origine"] for m in apercu["donnees_manquantes"]} == {ORIGINE_DONNEE_ACOMPTE}


def test_gen18_l_enregistrement_garde_le_signataire_choisi(
    client, entetes_manage, etude, type_ce, contacts_hubspot
):
    """L'aperçu recalculé porte sur la même cible : le signataire choisi n'est pas perdu."""
    contacts_hubspot(
        (
            ("C-S1", ("Signataire",), {"firstname": "Paul", "lastname": "Durand"}),
            ("C-S2", ("Signataire",), {"firstname": "Lina", "lastname": "Roux"}),
        )
    )

    reponse = _enregistrer(
        client,
        entetes_manage,
        etude,
        type_ce,
        actif=True,
        pourcentage=30,
        signataire_contact_id="C-S2",
    )

    assert reponse.status_code == 200, reponse.text
    apercu = reponse.json()
    assert apercu["cible"]["signataire_contact_id"] == "C-S2"
    (demande,) = [d for d in apercu["demandes"] if d["sorte"] == "signataire"]
    assert demande["signataire_contact_id"] == "C-S2"


def test_gen18_avant_le_phasage_la_fenetre_dit_pourquoi_l_acompte_n_a_pas_de_montants(
    client, entetes_manage, etude, type_ce, lignes_hubspot
):
    """Sans ligne de phase, l'étude n'a aucun JEH : l'acompte, proposé actif, n'a pas de
    montants, et la fenêtre en reçoit la raison à afficher."""
    lignes_hubspot.clear()

    demande = _demande_acompte(simulation_reussie(client, entetes_manage, etude, type_ce))

    assert demande["montants"] is None
    assert "nombre entier de JEH" in demande["sans_montants"]


def test_gen18_un_nda_ne_demande_pas_d_acompte(client, entetes_manage, etude, type_nda):
    apercu = simulation_reussie(client, entetes_manage, etude, type_nda)

    assert all(demande["sorte"] != "acompte" for demande in apercu["demandes"])


def test_gen18_la_pc_demande_l_acompte_sans_date_de_signature(
    client, entetes_manage, etude, type_pc, transaction_hubspot
):
    """La PC précède la signature (§15.25) : les montants ne dépendent pas de sa date."""
    transaction_hubspot(
        proprietes={
            "amount": "13000",
            "montant_total_sans_frais": "12000",
            "frais_de_gestion": "800",
            "eco_participation": "200",
        }
    )

    apercu = simulation_reussie(client, entetes_manage, etude, type_pc)

    demande = _demande_acompte(apercu)
    assert (demande["actif"], demande["pourcentage"], demande["enregistre"]) == (True, 30.0, False)
    assert (demande["montants"]["acompte_ht"], demande["montants"]["solde_ht"]) == (
        4200.0,
        8800.0,
    )
    # Comme la CE : un choix non enregistré n'est pas imprimé.
    assert {m["origine"] for m in apercu["donnees_manquantes"]} == {ORIGINE_DONNEE_ACOMPTE}


@pytest.mark.parametrize(
    ("actif", "attendu"),
    [
        (
            True,
            f"2 factures : acompte {montant_document(4200)} HT - 32,31{INSECABLE}%, "
            f"solde {montant_document(8800)} HT - 67,69{INSECABLE}%.",
        ),
        (
            False,
            f"1 facture : acompte {montant_document(0)} HT - 0{INSECABLE}%, "
            f"solde {montant_document(13000)} HT - 100{INSECABLE}%.",
        ),
    ],
)
def test_gen18_la_pc_imprime_ses_modalites_de_paiement(
    client, entetes_manage, etude, type_pc, docs_slides_simule, db: Session, actif, attendu
):
    enregistrement = _enregistrer(
        client, entetes_manage, etude, type_pc, actif=actif, pourcentage=30
    )
    assert enregistrement.status_code == 200, enregistrement.text
    assert enregistrement.json()["generation_possible"] is True
    (entree,) = evenements_audit(db, action=audit.ACTION_ACOMPTE_CONFIRMATION)
    assert entree.details["type_code"] == "PC"

    reponse = client.post(
        GENERATION,
        headers=entetes_manage,
        json={"etude_id": etude.id, "type_document_id": type_pc.id},
    )

    assert reponse.status_code == 201, reponse.text
    assert docs_slides_simule.texte(reponse.json()["drive_file_id"]) == attendu


def test_gen18_l_acompte_de_la_pc_pre_remplit_la_ce(
    client, entetes_manage, etude, type_pc, type_ce
):
    """Un seul bloc `acompte` du JSON pour la PC, la CE et le BC (§15.25)."""
    _enregistrer(client, entetes_manage, etude, type_pc, actif=True, pourcentage=40)

    demande = _demande_acompte(simulation_reussie(client, entetes_manage, etude, type_ce))

    assert (demande["actif"], demande["pourcentage"], demande["enregistre"]) == (True, 40.0, True)


def test_gen18_l_acompte_de_la_ce_pre_remplit_la_pc(
    client, entetes_manage, etude, type_pc, type_ce
):
    _enregistrer(client, entetes_manage, etude, type_ce, actif=False, pourcentage=20)

    demande = _demande_acompte(simulation_reussie(client, entetes_manage, etude, type_pc))

    assert (demande["actif"], demande["pourcentage"], demande["enregistre"]) == (False, 20.0, True)


def test_gen18_enregistrer_ecrit_le_json_journalise_et_rend_l_apercu_recalcule(
    client, entetes_manage, etude, type_ce, db: Session
):
    reponse = _enregistrer(client, entetes_manage, etude, type_ce, actif=True, pourcentage=30)

    assert reponse.status_code == 200, reponse.text
    apercu = reponse.json()
    demande = _demande_acompte(apercu)
    assert (demande["actif"], demande["pourcentage"], demande["enregistre"]) == (True, 30.0, True)
    assert apercu["generation_possible"] is True
    assert apercu["donnees_manquantes"] == []

    db.expire_all()
    ligne = db.get(EtudeJson, etude.id)
    assert ligne is not None
    assert ligne.payload["acompte"] == {"actif": True, "pourcentage": 30.0}
    (entree,) = evenements_audit(db, action=audit.ACTION_ACOMPTE_CONFIRMATION)
    assert entree.details["type_code"] == "CE"
    assert (entree.details["actif"], entree.details["pourcentage"]) == (True, 30.0)


def test_gen18_l_enregistrement_ne_resynchronise_qu_une_fois(
    client, entetes_manage, etude, type_ce, respx_router
):
    """L'aperçu recalculé reprend la ligne écrite et le client HubSpot de la resynchronisation :
    une lecture de la transaction, une des contacts associés, deux lectures du JSON d'étude —
    celle de la resynchronisation, celle de l'écriture du bloc `acompte`."""
    with requetes_sql() as requetes:
        reponse = _enregistrer(client, entetes_manage, etude, type_ce, actif=True, pourcentage=30)

    assert reponse.status_code == 200, reponse.text
    assert lectures_transaction(respx_router, "DEAL-0421") == 1
    assert lectures_associations_contacts(respx_router, "DEAL-0421") == 1
    assert len(lectures_etudes_json(requetes)) == 2


def test_gen18_le_choix_survit_a_la_resynchronisation_et_pre_remplit_la_suivante(
    client, entetes_manage, etude, type_ce
):
    _enregistrer(client, entetes_manage, etude, type_ce, actif=False, pourcentage=25)

    # La simulation resynchronise (MET-10) : le bloc, propre à ETIC Docs, est conservé.
    apercu = client.post(
        SIMULATION,
        headers=entetes_manage,
        json={"etude_id": etude.id, "type_document_id": type_ce.id},
    ).json()

    demande = _demande_acompte(apercu)
    assert (demande["actif"], demande["pourcentage"], demande["enregistre"]) == (False, 25.0, True)
    assert demande["montants"]["solde_ht"] == 13000.0


def test_gen18_la_generation_imprime_les_montants(
    client, entetes_manage, etude, type_ce, docs_slides_simule
):
    _enregistrer(client, entetes_manage, etude, type_ce, actif=True, pourcentage=30)

    reponse = client.post(
        GENERATION,
        headers=entetes_manage,
        json={"etude_id": etude.id, "type_document_id": type_ce.id},
    )

    assert reponse.status_code == 201, reponse.text
    assert docs_slides_simule.texte(reponse.json()["drive_file_id"]) == (
        f"Acompte {montant_document(4200)} (quatre mille deux cents euros), "
        f"solde {montant_document(8800)}."
    )


def test_gen18_sans_acompte_enregistre_la_generation_est_refusee(
    client, entetes_manage, etude, type_ce
):
    reponse = client.post(
        GENERATION,
        headers=entetes_manage,
        json={"etude_id": etude.id, "type_document_id": type_ce.id},
    )

    assert reponse.status_code == 409, reponse.text
    manquantes = erreur(reponse)["details"]["donnees_manquantes"]
    assert {m["origine"] for m in manquantes} == {ORIGINE_DONNEE_ACOMPTE}


@pytest.mark.parametrize(
    ("actif", "pourcentage", "motif"),
    [(False, 0.5, "pourcentage_hors_plage"), (True, 30.123, "pourcentage_au_centieme")],
)
def test_gen18_un_pourcentage_hors_plage_est_refuse_actif_ou_non(
    client, entetes_manage, etude, type_ce, db: Session, actif, pourcentage, motif
):
    """Une seule plage, de 1 % à 99 % au centième, que l'acompte soit actif ou non (décision du
    2026-10-21) : sous 1 %, une CE « 2 factures » imprimerait un acompte à 0,00 €. Rien n'est
    écrit. Les bornes, actif ou non, se balaient sur le type partagé
    (`test_gen18_le_json_refuse_un_acompte_hors_plage_actif_ou_non`) ; ici, une raison de
    chaque sorte, pour le branchement de la route. Les bornes admises (1, 99, 30,25) le sont
    sur le type partagé, et un pourcentage admis s'enregistre par la route, actif ou non, dans
    les tests de pré-remplissage plus haut."""
    reponse = _enregistrer(
        client, entetes_manage, etude, type_ce, actif=actif, pourcentage=pourcentage
    )

    assert reponse.status_code == 422, reponse.text
    (refus,) = erreur(reponse)["details"]["errors"]
    assert (refus["loc"], refus["type"]) == (["body", "pourcentage"], motif)
    assert evenements_audit(db, action=audit.ACTION_ACOMPTE_CONFIRMATION) == []


def test_gen18_la_carte_refuse_un_acompte_actif_infime(
    requete_carte, liaison_carte, entetes_write, etude, type_ce
):
    reponse = requete_carte(
        CHEMIN_CARTE_ACOMPTE,
        corps={
            "hubspot_deal_id": etude.hubspot_deal_id,
            "type_document_id": type_ce.id,
            "actif": True,
            "pourcentage": 1e-300,
        },
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["type"] == "pourcentage_hors_plage"


def test_gen18_un_read_n_enregistre_rien_depuis_la_carte(
    requete_carte, liaison_carte, entetes_read, etude, type_ce, db: Session
):
    reponse = requete_carte(
        CHEMIN_CARTE_ACOMPTE,
        corps={
            "hubspot_deal_id": etude.hubspot_deal_id,
            "type_document_id": type_ce.id,
            "actif": True,
            "pourcentage": 40,
        },
        entetes_droits=entetes_read,
    )

    assert reponse.status_code == 403, reponse.text
    assert evenements_audit(db, action=audit.ACTION_ACOMPTE_CONFIRMATION) == []


def test_gen18_un_type_sans_acompte_est_refuse(client, entetes_manage, etude, type_nda, db):
    reponse = _enregistrer(client, entetes_manage, etude, type_nda, actif=True, pourcentage=30)

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["type"] == "acompte_non_attendu"
    assert evenements_audit(db, action=audit.ACTION_ACOMPTE_CONFIRMATION) == []
    # Le type est contrôlé avant HubSpot (`fenetre.enregistrer_fenetre`).
    assert evenements_audit(db, action=audit.ACTION_JSON_RESYNCHRONISATION) == []


def test_gen18_une_designation_que_le_type_n_attend_pas_est_refusee_avant_l_ecriture(
    client, entetes_manage, etude, type_ce, respx_router, db: Session
):
    """Une CE ne désigne ni livrable ni intervenant : le refus de l'aperçu est opposé **avant**
    la resynchronisation et l'écriture (`fenetre.enregistrer_fenetre`), pas après — rien n'est
    lu dans HubSpot, le bloc `acompte` n'est pas écrit. Livrable et intervenant passent par le
    même contrôle (`fenetre._verifier_cible`) : l'intervenant suffit à en éprouver la place ;
    `livrable_non_attendu` l'est par `test_documents_livrable.py`."""
    _enregistrer(client, entetes_manage, etude, type_ce, actif=True, pourcentage=30)
    lectures = lectures_transaction(respx_router, "DEAL-0421")

    reponse = _enregistrer(
        client, entetes_manage, etude, type_ce, actif=True, pourcentage=40, hubspot_contact_id="C-1"
    )

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["type"] == "intervenant_non_attendu"
    assert lectures_transaction(respx_router, "DEAL-0421") == lectures
    db.expire_all()
    assert db.get(EtudeJson, etude.id).payload["acompte"] == {"actif": True, "pourcentage": 30.0}
    assert len(evenements_audit(db, action=audit.ACTION_ACOMPTE_CONFIRMATION)) == 1


def test_gen18_la_carte_enregistre_et_recoit_l_apercu_recalcule(
    requete_carte, liaison_carte, entetes_write, etude, type_ce
):
    reponse = requete_carte(
        CHEMIN_CARTE_ACOMPTE,
        corps={
            "hubspot_deal_id": etude.hubspot_deal_id,
            "type_document_id": type_ce.id,
            "actif": True,
            "pourcentage": 40,
        },
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    demande = _demande_acompte(reponse.json())
    assert (demande["pourcentage"], demande["enregistre"]) == (40.0, True)
    # 40 % demandés, 5 200 € : 10 JEH s'arrêtent à 5 000 €, il en faut 11.
    assert demande["montants"]["acompte_ht"] == 5400.0
